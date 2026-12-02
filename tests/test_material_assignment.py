# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Per-material choices, Content Browser selection and exact UE slot assignment."""
import copy
import importlib
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
from test_master_materials import MasterTests, Material, Instance, masters
from test_payload import Object, SkeletalMesh, Skeleton


class AssignmentTests(MasterTests):
    def setUp(self):
        super().setUp()
        self.selection = [self.master]
        self.unreal.EditorUtilityLibrary = SimpleNamespace(get_selected_assets=lambda: self.selection)
        self.direct = dict(mode="EXISTING", source="Paint", slot_names=["Paint"], asset=self.master.path,
                           project="C:/Test/Test.uproject")

    def query(self, path=None, master=False):
        output = io.StringIO()
        with patch.dict("sys.modules", {"unreal": self.unreal}), redirect_stdout(output):
            exec(masters.build_asset_query(path, master=master), {})
        response = {"success": True, "output": [{"output": output.getvalue()}]}
        return (masters.parse_master_result if master else masters.parse_asset_result)(response)

    def test_content_browser_selection_accepts_exact_material_or_instance(self):
        self.assertEqual(self.query()["path"], self.master.path)
        instance = Instance("/Game/MI_Artist.MI_Artist", parent=self.master)
        self.selection = [instance]
        result = self.query()
        self.assertEqual(result["path"], instance.path)
        self.assertEqual(result["type"], "MaterialInstanceConstant")
        with self.assertRaisesRegex(RuntimeError, "New instance requires"):
            self.query(master=True)
        for selected in ([], [self.master, instance], [self.texture]):
            self.selection = selected
            with self.assertRaises(RuntimeError):
                self.query()
        self.assertFalse(self.created or self.edits or self.saved)

    def test_direct_assignment_never_creates_edits_or_saves_external_asset(self):
        for target in (self.master, Instance("/Game/ArtistMI.ArtistMI", parent=self.master)):
            self.existing[target.path] = target
            self.direct["asset"] = target.path
            before = copy.deepcopy(target.props)
            self.run_payload("SM_Cube", material_bindings=[self.direct], external_materials=True)
            self.assertIs(self.slot.props["material_interface"], target)
            self.assertEqual(target.props.keys(), before.keys())
            self.assertNotIn(target, self.saved)
        self.assertFalse(self.created or self.edits)
        pipeline = self.pipelines[-1].props["material_pipeline"]
        self.assertFalse(pipeline.props["import_materials"])
        self.assertFalse(pipeline.props["texture_pipeline"].props["import_textures"])

    def test_direct_asset_used_by_skeletal_slots_and_automatic_mode_is_preserved(self):
        self.output_assets = [SkeletalMesh("/Game/Test/SK_Rig.SK_Rig", skeleton=Skeleton("/Game/Test/Skeleton"), materials=[self.slot])]
        self.run_payload("SK_Rig", kind="SKELETAL", material_bindings=[self.direct])
        self.assertIs(self.slot.props["material_interface"], self.master)
        self.assertTrue(self.pipelines[-1].props["material_pipeline"].props["import_materials"])

    def test_missing_wrong_type_or_other_project_never_falls_back(self):
        for target, project in (("/Game/Missing", self.direct["project"]), (self.texture.path, self.direct["project"]),
                                (self.master.path, "Other.uproject")):
            self.direct.update(asset=target, project=project)
            with self.assertRaises(RuntimeError):
                self.run_payload("SM_Cube", material_bindings=[self.direct], external_materials=True)
        self.assertEqual(self.imported, 0)
        self.assertFalse(self.created or self.edits or self.saved)

    def test_mixed_automatic_import_cannot_overwrite_the_chosen_material(self):
        self.direct["asset"] = "/Game/Test/Paint.Paint"
        with self.assertRaisesRegex(RuntimeError, "conflicts with chosen"):
            self.run_payload("SM_Cube", material_bindings=[self.direct], source_material_names=["Paint"])
        self.assertEqual(self.imported, 0)

    def test_mesh_assignment_readback_failure_is_not_success(self):
        class IgnoringMesh(type(self.mesh)):
            def set_editor_property(mesh, key, value):
                # Simulate a setter that silently fails to apply the changed struct array.
                mesh.props[key] = [Object(imported_material_slot_name="Paint", material_slot_name="Paint", material_interface=None)]
        self.output_assets = [IgnoringMesh(self.mesh.path, static_materials=[self.slot])]
        with self.assertRaisesRegex(RuntimeError, "not retained"):
            self.run_payload("SM_Cube", material_bindings=[self.direct], external_materials=True)
        self.assertFalse(self.saved)

    def test_generated_master_first_push_only_shared_directly_or_by_instances(self):
        graph_module = importlib.import_module("_send2ue_tests.ue_graph")
        compiled = []
        def create(request):
            compiled.append(request)
            path = request["path"]
            material = Material(path + "." + path.rsplit("/", 1)[1])
            material.props["ModernSend2UE.GraphOwner"] = request["owner"]
            self.existing[path] = self.existing[material.path] = material
            return material
        self.unreal._test_create_graph = create
        stub = "\nimport unreal\ndef _s2u_compile_graph(request):\n    return unreal._test_create_graph(request)\n"
        binding = dict(mode="GRAPH_MATERIAL", source="Paint", slot_names=["Paint"], asset="/Game/M_Paint",
                       graph={}, graph_owner="Paint")
        with patch.object(graph_module, "GRAPH_SCRIPT", stub):
            with patch("builtins.open", side_effect=PermissionError("source locked")):
                with self.assertRaisesRegex(RuntimeError, "Cannot read source"):
                    self.run_payload("SM_Cube", material_bindings=[binding], external_materials=True)
            self.assertFalse(compiled)
            self.run_payload("SM_Cube", material_bindings=[binding], external_materials=True)
            self.run_payload("SM_Cube", material_bindings=[binding], external_materials=True)
            self.assertEqual(len(compiled), 1)
            self.assertFalse(self.created)
            self.assertIs(self.slot.props["material_interface"], self.existing[binding["asset"]])
            # Another mesh can receive a child of that same master, without rebuilding it.
            child = dict(self.binding, mode="GRAPH_INSTANCE", graph={}, graph_owner="Paint", master=binding["asset"])
            self.run_payload("SM_Cube", material_bindings=[child], external_materials=True)
            self.assertEqual(len(compiled), 1)
            self.assertIs(self.created[0].props["parent"], self.existing[binding["asset"]])
            self.assertIs(self.slot.props["material_interface"], self.created[0])
            another = dict(child, source="Trim", slot_names=["Trim"], instance="MI_SM_Cube_Trim", owner="SM_Cube|Trim")
            other_slot = Object(imported_material_slot_name="Trim", material_slot_name="Trim", material_interface=None)
            self.mesh.props["static_materials"].append(other_slot)
            self.run_payload("SM_Cube", material_bindings=[binding, another], external_materials=True)
            self.assertEqual(len(compiled), 1)
            self.assertEqual(len(self.created), 2)
            self.assertIs(self.created[1].props["parent"], self.existing[binding["asset"]])
            self.assertIs(other_slot.props["material_interface"], self.created[1])

    def test_generated_path_collision_does_not_adopt_external_master(self):
        binding = dict(mode="GRAPH_MATERIAL", source="Paint", slot_names=["Paint"], asset=self.master.path,
                       graph={}, graph_owner="Paint")
        with self.assertRaisesRegex(RuntimeError, "belongs to another"):
            self.run_payload("SM_Cube", material_bindings=[binding], external_materials=True)
        self.assertEqual(self.imported, 0)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(AssignmentTests(name) for name in AssignmentTests.__dict__ if name.startswith("test_"))
