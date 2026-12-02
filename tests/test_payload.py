# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Execute generated payloads against a strict minimal Unreal test double.

These tests check routing and failure behavior, not real Interchange imports.
"""
from contextlib import redirect_stdout
import io
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from test_core import scripts


class Object:
    def __init__(self, path="", **props):
        self.path = path
        self.props = props
    def set_editor_property(self, key, value):
        self.props[key] = value
    def get_editor_property(self, key):
        return self.props[key]
    def get_path_name(self):
        return self.path


class Skeleton(Object):
    pass


class SkeletalMesh(Object):
    pass


class AnimSequence(Object):
    pass


class StaticMesh(Object):
    pass


class Source(Object):
    pass


class Stack(Object):
    def __init__(self):
        super().__init__(override_pipelines=[])
    def add_pipeline(self, pipeline):
        self.props["override_pipelines"].append(pipeline)


class PayloadRoutingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.existing = {}
        self.saved = []
        self.pipelines = []
        self.mesh_pipelines = []
        self.output_assets = []
        self.imported = 0
        self.modern_enum = False
        owner = self
        class MeshPipeline(Object):
            def set_editor_property(self, key, value):
                if key == "combine_skeletal_meshes" and owner.modern_enum:
                    raise AttributeError("Removed boolean")
                if key == "combine_skeletal_meshes_behavior" and not owner.modern_enum:
                    raise AttributeError("Enum unavailable")
                super().set_editor_property(key, value)
        def pipeline():
            mesh = MeshPipeline()
            value = Object(common_skeletal_meshes_and_animations_properties=Object(),
                           mesh_pipeline=mesh, animation_pipeline=Object(),
                           material_pipeline=Object(import_materials=True, texture_pipeline=Object(import_textures=True)))
            self.pipelines.append(value)
            self.mesh_pipelines.append(mesh)
            return value
        def import_asset(destination, source, params):
            self.imported += 1
            self.assertTrue(params.props["replace_existing"])
            self.assertTrue(params.props["is_automated"])
            return self.output_assets[:]
        manager = SimpleNamespace(create_source_data=lambda path: Source(path),
                                  get_translator_for_source_data=lambda source: True,
                                  import_asset=import_asset)
        self.unreal = SimpleNamespace(
            Skeleton=Skeleton, SkeletalMesh=SkeletalMesh, AnimSequence=AnimSequence, StaticMesh=StaticMesh,
            InterchangeSourceData=Source,
            InterchangeManager=SimpleNamespace(get_interchange_manager_scripted=lambda: manager),
            InterchangeGenericAssetsPipeline=pipeline, InterchangeGLTFPipeline=Object,
            InterchangePipelineStackOverride=Stack, ImportAssetParameters=Object,
            Rotator=lambda **args: args, load_asset=self.existing.get,
            EditorValidatorSubsystem=Object,
            DataValidationUsecase=SimpleNamespace(MANUAL=1), DataValidationResult=SimpleNamespace(VALID=1),
            get_editor_subsystem=lambda cls: SimpleNamespace(is_object_valid=lambda *args: (1, [], [])),
            EditorAssetLibrary=SimpleNamespace(
                does_asset_exist=lambda path: path in self.existing,
                does_directory_exist=lambda path: True,
                save_loaded_asset=lambda asset, **args: self.saved.append(asset) or True))

    def run_payload(self, name, **kwargs):
        source = Path(self.directory.name) / (name + ".glb")
        source.write_bytes(b"glTF")
        script = scripts.build_import_script(source.as_posix(), "/Game/Test", single_group=True, **kwargs)
        with patch.dict("sys.modules", {"unreal": self.unreal}), redirect_stdout(io.StringIO()):
            exec(script, {})

    def test_each_existing_rig_reuses_its_own_skeleton(self):
        for name in ("SK_RigA", "SK_RigB"):
            skeleton = Skeleton("/Game/Test/" + name + "_Skeleton")
            mesh = SkeletalMesh(f"/Game/Test/{name}.{name}", skeleton=skeleton)
            self.existing["/Game/Test/" + name] = mesh
            self.output_assets = [mesh]
            self.run_payload(name, kind="SKELETAL")
            shared = self.pipelines[-1].props["common_skeletal_meshes_and_animations_properties"]
            self.assertIs(shared.props["skeleton"], skeleton)
            self.assertIn(skeleton, self.saved)
            self.assertTrue(self.mesh_pipelines[-1].props["combine_skeletal_meshes"])
        self.assertEqual(self.imported, 2)

    def test_modern_combine_enum(self):
        self.modern_enum = True
        self.unreal.InterchangeCombineSkeletalMeshesBehavior = SimpleNamespace(BY_SKELETON=5)
        mesh = SkeletalMesh("/Game/Test/SK_Rig.SK_Rig", skeleton=Skeleton("/Game/Test/RigSkeleton"))
        self.output_assets = [mesh]
        self.run_payload("SK_Rig", kind="SKELETAL")
        self.assertEqual(self.mesh_pipelines[0].props["combine_skeletal_meshes_behavior"], 5)

    def test_animation_auto_lookup_and_missing_mesh(self):
        skeleton = Skeleton("/Game/Rig/Skeleton")
        mesh = SkeletalMesh("/Game/Rig/SK_A.SK_A", skeleton=skeleton)
        self.existing["/Game/Rig/SK_A"] = mesh
        self.output_assets = [AnimSequence("/Game/Test/SK_A_Walk.SK_A_Walk", skeleton=skeleton)]
        self.run_payload("SK_A", kind="ANIMATION", skeleton_mesh="/Game/Rig/SK_A")
        shared = self.pipelines[0].props["common_skeletal_meshes_and_animations_properties"]
        self.assertIs(shared.props["skeleton"], skeleton)
        self.assertTrue(shared.props["import_only_animations"])
        with self.assertRaisesRegex(RuntimeError, "Push this rig's Skeletal Mesh first"):
            self.run_payload("SK_B", kind="ANIMATION", skeleton_mesh="/Game/Rig/SK_B")
        self.assertEqual(self.imported, 1)

    def test_wrong_skeleton_or_mesh_name_never_acknowledges_success(self):
        expected = Skeleton("/Game/Test/Expected")
        self.existing["/Game/Test/Expected"] = expected
        self.output_assets = [SkeletalMesh("/Game/Test/SK_A.SK_A", skeleton=Skeleton("/Game/Wrong"))]
        with self.assertRaisesRegex(RuntimeError, "expected Skeleton"):
            self.run_payload("SK_A", kind="SKELETAL", skeleton="/Game/Test/Expected")
        self.output_assets = [SkeletalMesh("/Game/Test/Wrong.Wrong", skeleton=expected)]
        with self.assertRaisesRegex(RuntimeError, "Expected one mesh"):
            self.run_payload("SK_A", kind="SKELETAL", skeleton="/Game/Test/Expected")
        self.assertFalse(self.saved)

    def test_animation_skeleton_override_wins_over_automatic_lookup(self):
        skeleton = Skeleton("/Game/Custom/Skeleton")
        self.existing[skeleton.path] = skeleton
        self.output_assets = [AnimSequence("/Game/Test/Walk.Walk", skeleton=skeleton)]
        self.run_payload("SK_A", kind="ANIMATION", skeleton=skeleton.path, skeleton_mesh="/Game/Missing")
        shared = self.pipelines[0].props["common_skeletal_meshes_and_animations_properties"]
        self.assertIs(shared.props["skeleton"], skeleton)

    def test_new_mesh_and_its_clips_must_share_the_skeleton(self):
        skeleton = Skeleton("/Game/Test/NewSkeleton")
        mesh = SkeletalMesh("/Game/Test/SK_New.SK_New", skeleton=skeleton)
        clip = AnimSequence("/Game/Test/Walk.Walk", skeleton=Skeleton("/Game/WrongSkeleton"))
        self.output_assets = [clip, mesh]
        with self.assertRaisesRegex(RuntimeError, "Animation assigned to another Skeleton"):
            self.run_payload("SK_New", kind="SKELETAL")
        self.assertFalse(self.saved)
        clip.props["skeleton"] = skeleton
        self.run_payload("SK_New", kind="SKELETAL")
        self.assertIn(skeleton, self.saved)


if __name__ == "__main__":
    unittest.main()
