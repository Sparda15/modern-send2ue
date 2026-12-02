# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Regressions for artist edits, inherited values and pending material targets."""
import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.material_bridge import receive_instance, resolve_conflicts, local_snapshot
from modern_send2ue.material_preview import capture_preview, update_preview


class RoundTripTests(unittest.TestCase):
    def setUp(self):
        self.mat = bpy.data.materials.new("RoundTrip")
        self.settings = self.mat.modern_send2ue
        self.path = "/Game/MI_RoundTrip.MI_RoundTrip"
        self.base = dict(path=self.path, parent="/Game/M_Master.M_Master", project="Test.uproject", owner="Mesh|RoundTrip",
                         scalar={"Roughness": 0.5}, vector={"Tint": [1, 0.5, 0.1, 1]}, texture={},
                         overrides={"scalar": [], "vector": [], "texture": []})
        self.settings.instance_path = self.path
        receive_instance(self.settings, self.path, self.base)
        self.settings.parameters["Roughness"].preview_socket = "Roughness"
        self.settings.parameters["Tint"].preview_socket = "Base Color"
        self.bsdf = self.mat.node_tree.nodes.get("Principled BSDF")
        self.settings.preview_enabled = True

    def tearDown(self):
        bpy.data.materials.remove(self.mat)

    def test_capture_does_not_override_unchanged_inherited_parameters(self):
        self.assertEqual(capture_preview(self.mat), 0)
        self.assertTrue(all(not p.override for p in self.settings.parameters))
        self.bsdf.inputs["Roughness"].default_value = 0.7
        self.assertEqual(capture_preview(self.mat), 1)
        self.assertTrue(self.settings.parameters["Roughness"].override)
        self.assertFalse(self.settings.parameters["Tint"].override)

    def test_capture_preserves_inherited_out_of_unit_range_values(self):
        remote = copy.deepcopy(self.base)
        remote["scalar"]["Roughness"] = 2.0
        receive_instance(self.settings, self.path, remote)
        self.assertAlmostEqual(self.bsdf.inputs["Roughness"].default_value, 2.0)
        self.assertEqual(capture_preview(self.mat), 0)
        self.assertEqual(self.settings.parameters["Roughness"].scalar, 2.0)
        self.assertFalse(self.settings.parameters["Roughness"].override)

    def test_remote_read_preserves_uncaptured_artist_node_edits(self):
        self.bsdf.inputs["Roughness"].default_value = 0.7
        remote = copy.deepcopy(self.base)
        remote["vector"]["Tint"] = [0, 1, 0, 1]
        receive_instance(self.settings, self.path, remote)
        self.assertAlmostEqual(self.bsdf.inputs["Roughness"].default_value, 0.7)
        self.assertIn("Capture", self.settings.preview_status)
        self.assertTrue(self.settings.preview_pending)
        self.assertIn("Capture", self.settings.status)
        self.assertEqual(tuple(self.bsdf.inputs["Base Color"].default_value), (0, 1, 0, 1))
        self.assertEqual(capture_preview(self.mat), 1)
        self.assertFalse(self.settings.preview_pending)
        self.settings.parameters["Roughness"].scalar = 0.3
        self.assertAlmostEqual(self.bsdf.inputs["Roughness"].default_value, 0.3)

    def test_capture_rejects_ambiguous_socket_mappings_without_changes(self):
        item = self.settings.parameters.add()
        item.name, item.kind = "Other", "scalar"
        item.scalar = 0.2
        item.preview_socket = "Roughness"
        before = local_snapshot(self.settings)
        with self.assertRaisesRegex(ValueError, "Several parameters"):
            capture_preview(self.mat)
        self.assertEqual(local_snapshot(self.settings), before)

    def test_exposed_value_node_edits_survive_read_then_capture(self):
        self.settings.parameters["Roughness"].preview_socket = "NONE"
        value = self.mat.node_tree.nodes.new("ShaderNodeValue")
        value.modern_send2ue.parameter = "Roughness"
        self.mat.node_tree.links.new(value.outputs[0], self.bsdf.inputs["Roughness"])
        update_preview(self.mat)
        value.outputs[0].default_value = 0.7
        receive_instance(self.settings, self.path, self.base)
        self.assertAlmostEqual(value.outputs[0].default_value, 0.7)
        self.assertEqual(capture_preview(self.mat), 1)
        self.assertAlmostEqual(self.settings.parameters["Roughness"].scalar, 0.7)

    def test_conflict_resolution_cannot_retarget_a_changed_instance_field(self):
        rough = self.settings.parameters["Roughness"]
        rough.override, rough.scalar = True, 0.2
        remote = copy.deepcopy(self.base)
        remote["scalar"]["Roughness"] = 0.8
        remote["overrides"]["scalar"] = ["Roughness"]
        receive_instance(self.settings, self.path, remote)
        self.assertTrue(self.settings.sync_conflicts)
        self.settings.instance_path = "/Game/MI_Other"
        for prefer_unreal in (True, False):
            with self.assertRaisesRegex(ValueError, "target changed"):
                resolve_conflicts(self.settings, prefer_unreal)
            self.assertEqual(self.settings.instance_path, "/Game/MI_Other")
        self.settings.instance_path = self.path
        resolve_conflicts(self.settings, True)
        self.assertAlmostEqual(self.settings.parameters["Roughness"].scalar, 0.8)


addon.register()
try:
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RoundTripTests))
    if not result.wasSuccessful():
        raise RuntimeError("Material round-trip regressions failed")
    print("SEND2UE_ROUNDTRIP_OK: inheritance, out-of-range values, uncaptured sockets/Value nodes, mapping conflicts and target guard")
finally:
    addon.unregister()
