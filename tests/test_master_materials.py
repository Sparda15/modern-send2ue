# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Master-material bridge contract tests; Unreal is simulated."""
from contextlib import redirect_stdout
import io
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from test_core import module
from test_payload import Object, StaticMesh, SkeletalMesh, Skeleton
import test_payload as payload

masters = module("ue_materials")


class Material(Object):
    pass


class Instance(Object):
    def __init__(self, path="", **props):
        super().__init__(path, **props)
        self.props.setdefault("overrides", {})
        for kind in ("scalar", "vector", "texture"):
            self.props.setdefault(kind + "_parameter_values", [])

    def set_editor_property(self, key, value):
        super().set_editor_property(key, value)
        if key in {"scalar_parameter_values", "vector_parameter_values", "texture_parameter_values"}:
            kind = key.split("_", 1)[0]
            self.props["overrides"] = {k: v for k, v in self.props["overrides"].items() if k[0] != kind}
            for entry in value:
                info = entry.props["parameter_info"].props
                if info["association"] == 0:
                    self.props["overrides"][(kind, info["name"])] = entry.props["parameter_value"]


class Texture(Object):
    pass


class MasterTests(unittest.TestCase):
    run_payload = payload.PayloadRoutingTests.run_payload

    def setUp(self):
        payload.PayloadRoutingTests.setUp(self)
        self.master = Material("/Game/M_Master.M_Master")
        self.texture = Texture("/Game/T_Color.T_Color")
        self.existing[self.master.path] = self.master
        self.existing[self.texture.path] = self.texture
        self.edits, self.created = [], []
        self.unreal.Material = Material
        self.unreal.MaterialInstanceConstant = Instance
        self.unreal.Texture = Texture
        self.unreal.MaterialInstanceConstantFactoryNew = Object
        self.unreal.LinearColor = lambda *values: SimpleNamespace(**dict(zip("rgba", values)))
        self.unreal.Paths = SimpleNamespace(get_project_file_path=lambda: "C:/Test/Test.uproject")
        self.unreal.MaterialParameterAssociation = SimpleNamespace(GLOBAL_PARAMETER=0)
        self.defaults = dict(scalar={"Roughness": 0.5}, vector={"Tint": self.unreal.LinearColor(1, 0.5, 0, 1)},
                             texture={"Albedo": self.texture})
        lib = SimpleNamespace(
            get_scalar_parameter_names=lambda mat: ["Roughness"],
            get_vector_parameter_names=lambda mat: ["Tint"],
            get_texture_parameter_names=lambda mat: ["Albedo"],
            get_static_switch_parameter_names=lambda mat: ["UseDetail"],
            get_material_default_scalar_parameter_value=lambda mat, name: 0.5,
            get_material_default_vector_parameter_value=lambda mat, name: self.unreal.LinearColor(1, 0.5, 0, 1),
            get_material_default_texture_parameter_value=lambda mat, name: self.texture,
            set_material_instance_parent=lambda instance, parent: instance.props.update(parent=parent),
            clear_all_material_instance_parameters=lambda instance: self.fail("Must not clear all overrides"),
            update_material_instance=lambda instance: self.edits.append(instance))
        for kind in ("scalar", "vector", "texture"):
            setattr(lib, "get_" + kind + "_parameter_names", lambda mat, kind=kind: list(self.defaults[kind]))
            setattr(lib, "get_material_default_" + kind + "_parameter_value", lambda mat, name, kind=kind: self.defaults[kind][name])
            setattr(lib, "get_material_instance_" + kind + "_parameter_value",
                    lambda instance, name, kind=kind: instance.props["overrides"].get((kind, name), self.defaults[kind][name]))
            def setter(instance, name, value, kind=kind):
                prop = kind + "_parameter_values"
                entries = [entry for entry in instance.props[prop] if not (
                    entry.props["parameter_info"].props["name"] == name and
                    entry.props["parameter_info"].props["association"] == 0)]
                entries.append(Object(parameter_info=Object(name=name, association=0), parameter_value=value))
                instance.set_editor_property(prop, entries)
                return True
            setattr(lib, "set_material_instance_" + kind + "_parameter_value", setter)
        self.unreal.MaterialEditingLibrary = lib
        self.unreal.EditorAssetLibrary.get_metadata_tag = lambda instance, tag: instance.props.get(tag, "")
        self.unreal.EditorAssetLibrary.set_metadata_tag = lambda instance, tag, value: instance.props.update({tag: value})
        def create(name, folder, cls, factory):
            instance = Instance(folder + "/" + name + "." + name)
            self.existing[folder + "/" + name] = instance
            self.existing[instance.path] = instance
            self.created.append(instance)
            return instance
        self.unreal.AssetToolsHelpers = SimpleNamespace(get_asset_tools=lambda: SimpleNamespace(create_asset=create))
        self.binding = dict(source="Paint", slot_names=["Paint"], master=self.master.path,
                            project="C:/Test/Test.uproject",
                            instance="MI_SM_Cube_Paint", owner="SM_Cube|Paint",
                            scalar={"Roughness": 0.2}, vector={"Tint": [0, 1, 0, 1]}, texture={"Albedo": self.texture.path})
        self.slot = Object(imported_material_slot_name="Paint", material_slot_name="Paint", material_interface=None)
        self.mesh = StaticMesh("/Game/Test/SM_Cube.SM_Cube", static_materials=[self.slot])
        self.output_assets = [self.mesh]

    def execute_material(self, script):
        output = io.StringIO()
        with patch.dict("sys.modules", {"unreal": self.unreal}), redirect_stdout(output):
            exec(script, {})
        return masters.parse_master_result({"success": True, "output": [{"output": output.getvalue()}]})

    def snapshot(self, instance):
        return self.execute_material(masters.build_instance_query(instance.path))

    def test_read_master_parameters_without_writes(self):
        output = io.StringIO()
        with patch.dict("sys.modules", {"unreal": self.unreal}), redirect_stdout(output):
            exec(masters.build_master_query("Material'" + self.master.path + "'"), {})
        result = masters.parse_master_result({"success": True, "output": [{"output": output.getvalue()}]})
        self.assertEqual(result["scalar"], {"Roughness": 0.5})
        self.assertEqual(result["vector"]["Tint"], [1, 0.5, 0, 1])
        self.assertEqual(result["texture"]["Albedo"], self.texture.path)
        self.assertEqual(result["static_switches"], ["UseDetail"])
        self.assertEqual(result["project"], "C:/Test/Test.uproject")
        self.assertFalse(self.created or self.edits or self.saved)

    def test_new_instance_cannot_use_a_master_verified_in_another_project(self):
        self.binding["project"] = "Another.uproject"
        with self.assertRaisesRegex(RuntimeError, "project changed"):
            self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertFalse(self.imported or self.created or self.edits or self.saved)

    def test_create_assign_update_and_revert_to_inheritance(self):
        self.run_payload("SM_Cube", material_bindings=[self.binding])
        instance = self.created[0]
        self.assertIs(instance.props["parent"], self.master)
        self.assertEqual(instance.props["overrides"][("scalar", "Roughness")], 0.2)
        self.assertIs(instance.props["overrides"][("texture", "Albedo")], self.texture)
        self.assertIs(self.slot.props["material_interface"], instance)
        self.assertIn(instance, self.saved)
        self.assertNotIn(self.master, self.saved)
        self.binding["baseline"] = self.snapshot(instance)
        self.binding["local"] = copy.deepcopy(self.binding["baseline"])
        self.binding["local"]["overrides"]["scalar"].remove("Roughness")
        self.binding["scalar"] = {}
        self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertEqual(len(self.created), 1)
        self.assertNotIn(("scalar", "Roughness"), instance.props["overrides"])

    def test_skeletal_slots_are_assigned(self):
        skeleton = Skeleton("/Game/Test/Skeleton")
        self.mesh = SkeletalMesh("/Game/Test/SK_Rig.SK_Rig", skeleton=skeleton, materials=[self.slot])
        self.output_assets = [self.mesh]
        self.run_payload("SK_Rig", kind="SKELETAL", material_bindings=[self.binding])
        self.assertIs(self.mesh.props["materials"][0].props["material_interface"], self.created[0])

    def test_unrelated_instance_collision_is_blocked_before_import(self):
        self.existing["/Game/Test/" + self.binding["instance"]] = Instance("/Game/Test/Other")
        with self.assertRaisesRegex(RuntimeError, "belongs to another asset"):
            self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertEqual(self.imported, 0)
        self.assertFalse(self.edits)

    def test_missing_parameter_or_texture_blocked_before_import(self):
        self.binding["scalar"] = {"Renamed": 0.1}
        with self.assertRaisesRegex(RuntimeError, "parameter changed"):
            self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.binding["scalar"] = {}
        self.binding["texture"]["Albedo"] = "/Game/Missing"
        with self.assertRaisesRegex(RuntimeError, "Texture parameter asset not found"):
            self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertEqual(self.imported, 0)

    def test_unknown_slot_does_not_create_or_edit_instances(self):
        self.slot.props.update(imported_material_slot_name="Unknown", material_slot_name="Unknown")
        with self.assertRaisesRegex(RuntimeError, "Cannot match imported material slot"):
            self.run_payload("SM_Cube", material_bindings=[self.binding])
        self.assertFalse(self.created or self.edits or self.saved)

    def test_bad_parameters_and_paths(self):
        for path in ("", "C:/textures/color.png", "/Game/../Master", "print('bad')"):
            with self.assertRaises(ValueError):
                masters.asset_path(path)
        for kind, value in (("scalar", float("nan")), ("vector", [1, 2]), ("texture", "")):
            with self.assertRaises(ValueError):
                masters.validate_parameter(kind, "Parameter", value)


if __name__ == "__main__":
    unittest.main()
