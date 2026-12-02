# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Cross-editor edits, conflicts, inheritance and preservation of unrelated state."""
import copy
import unittest
from test_core import module
import test_master_materials as fixture
from test_payload import Object

sync = module("material_sync")
masters = module("ue_materials")


class SyncTests(fixture.MasterTests):
    # This module intentionally extends the fixture, but the inherited tests are
    # filtered by load_tests below so each regression runs once.
    def make_instance(self):
        self.run_payload("SM_Cube", material_bindings=[self.binding])
        instance = self.created[0]
        return instance, self.snapshot(instance)

    def test_remote_read_includes_effective_values_and_override_flags(self):
        instance, before = self.make_instance()
        self.unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "Roughness", 0.9)
        result = self.snapshot(instance)
        self.assertEqual(result["scalar"]["Roughness"], 0.9)
        self.assertIn("Roughness", result["overrides"]["scalar"])
        self.assertEqual(result["parent"], self.master.path)
        self.assertEqual(before["scalar"]["Roughness"], 0.2)

    def test_disjoint_edits_merge_without_geometry_or_clearing_other_parameters(self):
        instance, before = self.make_instance()
        local = copy.deepcopy(before)
        local["scalar"]["Roughness"] = 0.4
        remote_tint = self.unreal.LinearColor(1, 0, 0, 1)
        self.unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(instance, "Tint", remote_tint)
        instance.props["static_switches"] = {"UseDetail": True}
        imports = self.imported
        result = self.execute_material(masters.build_instance_update(instance.path, before, local))
        self.assertEqual(result["scalar"]["Roughness"], 0.4)
        self.assertEqual(result["vector"]["Tint"], [1, 0, 0, 1])
        self.assertEqual(instance.props["static_switches"], {"UseDetail": True})
        self.assertEqual(self.imported, imports)

    def test_simultaneous_edit_to_same_parameter_stops_without_writes(self):
        instance, before = self.make_instance()
        local = copy.deepcopy(before)
        local["scalar"]["Roughness"] = 0.4
        self.unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "Roughness", 0.9)
        saved, edits = len(self.saved), len(self.edits)
        with self.assertRaisesRegex(RuntimeError, "Material conflicts: scalar:Roughness"):
            self.execute_material(masters.build_instance_update(instance.path, before, local))
        self.assertEqual((len(self.saved), len(self.edits)), (saved, edits))
        self.assertEqual(self.snapshot(instance)["scalar"]["Roughness"], 0.9)

    def test_remove_one_override_preserves_layer_and_switch_state(self):
        instance, before = self.make_instance()
        layer = Object(parameter_info=Object(name="Roughness", association=1), parameter_value=0.7)
        instance.props["scalar_parameter_values"].append(layer)
        instance.props["static_switches"] = {"UseDetail": True}
        local = copy.deepcopy(before)
        local["overrides"]["scalar"].remove("Roughness")
        result = self.execute_material(masters.build_instance_update(instance.path, before, local))
        self.assertEqual(result["scalar"]["Roughness"], 0.5)
        self.assertNotIn("Roughness", result["overrides"]["scalar"])
        self.assertIn(layer, instance.props["scalar_parameter_values"])
        self.assertEqual(instance.props["static_switches"]["UseDetail"], True)

    def test_master_default_changes_refresh_inherited_values(self):
        instance, before = self.make_instance()
        instance.set_editor_property("scalar_parameter_values", [])
        before = self.snapshot(instance)
        self.defaults["scalar"]["Roughness"] = 0.8
        remote = self.snapshot(instance)
        merged, conflicts = sync._s2u_merge(before, before, remote)
        self.assertEqual(merged["scalar"]["Roughness"], 0.8)
        self.assertFalse(conflicts)
        self.assertFalse(sync._s2u_dirty(remote, merged))

    def test_project_change_and_foreign_instance_are_not_written(self):
        instance, before = self.make_instance()
        before["project"] = "Another.uproject"
        with self.assertRaisesRegex(RuntimeError, "project/owner/parent"):
            self.execute_material(masters.build_instance_update(instance.path, before, before))
        before = self.snapshot(instance)
        instance.props["ModernSend2UE.Owner"] = ""
        with self.assertRaisesRegex(RuntimeError, "project/owner/parent"):
            self.execute_material(masters.build_instance_update(instance.path, before, before))

    def test_full_mesh_push_preserves_unedited_remote_values(self):
        instance, before = self.make_instance()
        self.binding["baseline"] = before
        self.binding["local"] = copy.deepcopy(before)
        self.unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(instance, "Roughness", 0.8)
        self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertEqual(self.snapshot(instance)["scalar"]["Roughness"], 0.8)

    def test_parameter_deleted_remotely_conflicts_with_local_edit(self):
        instance, before = self.make_instance()
        local = copy.deepcopy(before)
        local["scalar"]["Roughness"] = 0.6
        self.defaults["scalar"].clear()
        with self.assertRaisesRegex(RuntimeError, "Material conflicts"):
            self.execute_material(masters.build_instance_update(instance.path, before, local))

    def test_float_rounding_is_not_a_conflict(self):
        instance, before = self.make_instance()
        local, remote = copy.deepcopy(before), copy.deepcopy(before)
        local["scalar"]["Roughness"] = 0.20000000298
        remote["scalar"]["Roughness"] = 0.6
        merged, conflicts = sync._s2u_merge(before, local, remote)
        self.assertFalse(conflicts)
        self.assertEqual(merged["scalar"]["Roughness"], 0.6)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(SyncTests(name) for name in SyncTests.__dict__ if name.startswith("test_"))
