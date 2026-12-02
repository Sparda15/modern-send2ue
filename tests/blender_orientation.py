# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender 5.3: saved-angle migration, signed selectors, UI and real GLB batches."""
from concurrent.futures import Future
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.orientation import AXES, import_rotation

ROOT = Path(__file__).resolve().parents[1] / "test_cache" / "orientation"
ROOT.mkdir(parents=True, exist_ok=True)


class Layout:
    def __init__(self): self.props = []
    def prop(self, settings, key, **kwargs): self.props.append(key)
    def label(self, **kwargs): pass
    def column(self, **kwargs): return self


addon.register()
try:
    addon._initialize_collections()
    settings = bpy.context.scene.modern_send2ue
    assert settings.orientation_mode == "AXES" and import_rotation(settings) == (0, 0, 0)
    # Stored 0.1.18 configurations have angles, but none of the new ID properties.
    settings.yaw = 90
    assert settings.orientation_mode == "AXES"
    assert (settings.axis_forward, settings.axis_up) == ("Y", "Z")
    settings.pitch = 12.5
    assert settings.orientation_mode == "DEGREES" and import_rotation(settings) == (0, 12.5, 90)
    layout = Layout()
    addon._draw_orientation(layout, settings, bpy.context)
    assert "pitch" in layout.props and "axis_forward" not in layout.props
    settings.pitch = 0
    settings.axis_forward = "Z"  # previous Up=Z must be made perpendicular
    assert settings.axis_up == "Y"
    settings.axis_up = "-Z"
    assert settings.axis_forward == "X"
    for forward in AXES:
        for up in AXES:
            settings.axis_forward, settings.axis_up = forward, up
            assert settings.axis_forward[-1] != settings.axis_up[-1]
    settings.axis_forward, settings.axis_up = "Y", "Z"
    settings.orientation_mode = "DEGREES"
    assert import_rotation(settings) == (0, 0, 90), "Switching to angles must retain orientation"
    settings.yaw = -90
    settings.orientation_mode = "AXES"
    assert settings.axis_forward == "-Y"
    layout = Layout()
    addon._draw_orientation(layout, settings, bpy.context)
    assert {"axis_forward", "axis_up"} <= set(layout.props) and "yaw" not in layout.props
    assert hasattr(bpy.types, "S2UE_PT_orientation")
    # Round-trip .blend saves both old arbitrary rotations and the new UI selection.
    legacy = bpy.data.scenes.new("LegacyAngles")
    legacy.modern_send2ue.pitch = 12.5
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "orientation_test.blend"))
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "orientation_test.blend"))
    settings = bpy.context.scene.modern_send2ue
    assert import_rotation(settings) == (0, 0, -90)
    old = bpy.data.scenes["LegacyAngles"].modern_send2ue
    assert old.orientation_mode == "DEGREES" and import_rotation(old) == (0, 12.5, 0)
    addon._initialize_collections()
    collection = bpy.data.collections["Export"]
    cube = bpy.context.active_object
    collection.objects.link(cube)
    bpy.ops.object.armature_add()
    rig = bpy.context.active_object
    collection.objects.link(rig)
    skin = cube.copy()
    skin.data = cube.data.copy()
    collection.objects.link(skin)
    skin.modifiers.new("Armature", "ARMATURE").object = rig
    skin.parent = rig
    skin.vertex_groups.new(name=rig.data.bones[0].name).add(list(range(len(skin.data.vertices))), 1, "REPLACE")
    bone = rig.pose.bones[0]
    bone.location.z = 0
    bone.keyframe_insert(data_path="location", frame=1)
    bone.location.z = 1
    bone.keyframe_insert(data_path="location", frame=5)
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    transforms = {obj: obj.matrix_world.copy() for obj in (cube, skin, rig)}
    rest = rig.data.bones[0].matrix_local.copy()
    class Client:
        def __init__(self): self.calls = []
        def close(self): pass
        def execute_async(self, node_id, script, expected_host):
            namespace = {}
            exec(script.split("def _s2u_import")[0], namespace)
            request = namespace["_s2u_request"]
            raw = Path(request["source"]).read_bytes()
            length = struct.unpack_from("<I", raw, 12)[0]
            self.calls.append((request, json.loads(raw[20:20 + length])))
            future = Future()
            future.set_result({"success": True, "output": [{"output": 'MODERN_SEND2UE_RESULT:{"ok":true,"assets":["/Game/Test/Imported"]}'}]})
            return future
    client = Client()
    addon._client = client
    settings.cache_root = str(ROOT / "exports")
    settings.animations = "ACTIVE_ACTIONS"
    for kind in ("STATIC", "SKELETAL", "ANIMATION"):
        settings.kind = kind
        for forward in ("X", "Y"):
            settings.axis_forward, settings.axis_up = forward, "Z"
            batch = addon._make_batch(bpy.context, settings, {"address": "127.0.0.1"}, ())
            # UI changes during execution cannot alter the frozen batch request.
            settings.axis_forward = "-X"
            for _ in range(4):
                if not batch.done: batch.tick()
            assert batch.done and not batch.error, batch.error
            request, doc = client.calls[-1]
            assert request["rotation"] == dict(roll=0, pitch=0, yaw=0 if forward == "X" else 90)
            if kind != "STATIC":
                assert doc["skins"] and doc["animations"]
        assert client.calls[-2][1] == client.calls[-1][1], "Orientation must not mutate GLB skin/animation basis"
    assert all(obj.matrix_world == matrix for obj, matrix in transforms.items())
    assert rig.data.bones[0].matrix_local == rest
    assert not list((ROOT / "exports").glob("send_*"))
    print("SEND2UE_ORIENTATION_OK: 24 axis pairs, saved angle migration, .blend persistence, UI, frozen static/skin/animation requests and unchanged GLB/source bones")
finally:
    addon.unregister()
