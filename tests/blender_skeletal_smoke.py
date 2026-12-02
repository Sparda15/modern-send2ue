# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real Blender skeletal GLB regression (no Unreal dependency)."""
import json
from pathlib import Path
import struct
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
from modern_send2ue.exporter import export_collection
from modern_send2ue.validation import validate_rigs, transform_warnings

cube = bpy.context.active_object
bpy.ops.object.armature_add()
rig = bpy.context.active_object
modifier = cube.modifiers.new("Rig", "ARMATURE")
modifier.object = rig
assert not transform_warnings([cube])
cube.location.x = 3
bpy.context.view_layer.update()
assert not transform_warnings([cube]), "Different origins must not trigger a warning"
cube.rotation_euler.z = 0.5
bpy.context.view_layer.update()
assert any("differs" in warning for warning in transform_warnings([cube]))
cube.rotation_euler.z = 0
cube.scale.x = -1
bpy.context.view_layer.update()
assert transform_warnings([cube]), "Mirrored scale needs review"
cube.scale.x = 1
cube.location.x = 0
bpy.context.view_layer.update()
assert not transform_warnings([cube])
group = cube.vertex_groups.new(name=rig.data.bones[0].name)
group.add(list(range(len(cube.data.vertices))), 1.0, "REPLACE")
assert not validate_rigs([cube])
group.remove([0])
assert any("1 source vertices" in warning for warning in validate_rigs([cube]))
group.remove(list(range(len(cube.data.vertices))))
try:
    validate_rigs([cube])
except ValueError as exc:
    assert "no positive vertex weights" in str(exc)
else:
    raise AssertionError("Empty skin was accepted")
group.add(list(range(len(cube.data.vertices))), 1.0, "REPLACE")
bpy.ops.object.mode_set(mode="EDIT")
extra = rig.data.edit_bones.new("ExtraRoot")
extra.head = (2, 0, 0)
extra.tail = (2, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")
assert any("2 root bones" in warning for warning in validate_rigs([cube]))
collection = bpy.data.collections.new("Export")
bpy.context.scene.collection.children.link(collection)
collection.objects.link(cube)
collection.objects.link(rig)
root = Path(__file__).resolve().parents[1] / "test_cache"
try:
    export_collection(bpy.context, kind="STATIC", cache_root=root)
except ValueError as exc:
    assert "Rigged mesh" in str(exc)
else:
    raise AssertionError("Rigged mesh silently exported as static")
result = export_collection(bpy.context, kind="SKELETAL", cache_root=root, output_name="SK_TestHero")
try:
    data = result.path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(data[20:20 + size])
    assert document["skins"][0]["joints"]
    attributes = document["meshes"][0]["primitives"][0]["attributes"]
    assert "JOINTS_0" in attributes and "WEIGHTS_0" in attributes
    assert result.path.name == "SK_TestHero.glb"
    print("SEND2UE_SKELETAL_OK: skin, joints, weights and static-mode rejection")
finally:
    result.cleanup()

# Morph target and bone animation survive together, with independent export toggles.
cube.shape_key_add(name="Basis")
smile = cube.shape_key_add(name="Smile")
smile.data[0].co.x += 0.5
bone = rig.pose.bones[0]
bone.location = (0, 0, 0)
bone.keyframe_insert(data_path="location", frame=1)
bone.location = (0, 0, 1)
bone.keyframe_insert(data_path="location", frame=10)
smile.value = 0
smile.keyframe_insert(data_path="value", frame=1)
smile.value = 1
smile.keyframe_insert(data_path="value", frame=10)
for mode, morphs in (("NONE", True), ("ACTIVE_ACTIONS", True), ("ACTIVE_ACTIONS", False)):
    exported = export_collection(bpy.context, kind="SKELETAL", cache_root=root,
                                 morphs=morphs, animations=mode)
    try:
        raw = exported.path.read_bytes()
        size = struct.unpack_from("<I", raw, 12)[0]
        doc = json.loads(raw[20:20 + size])
        targets = doc["meshes"][0]["primitives"][0].get("targets", [])
        assert bool(targets) == morphs
        assert bool(doc.get("animations")) == (mode != "NONE")
        if mode != "NONE":
            paths = {c["target"]["path"] for a in doc["animations"] for c in a["channels"]}
            assert "translation" in paths
            if morphs:
                assert "weights" in paths
    finally:
        exported.cleanup()
print("SEND2UE_MORPH_ANIMATION_OK: shape keys, animated weights, active actions, mesh-only")
action = rig.animation_data.action
track = rig.animation_data.nla_tracks.new()
track.name = "WalkTest"
track.strips.new("WalkTest", 1, action)
rig.animation_data.action = None
exported = export_collection(bpy.context, kind="ANIMATION", cache_root=root, animations="NLA_TRACKS")
try:
    raw = exported.path.read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
    assert any(a["name"] == "WalkTest" for a in doc["animations"])
    print("SEND2UE_NLA_OK: named NLA track exported")
finally:
    exported.cleanup()

# Five influences must never be silently reduced without explicit permission.
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for index in range(4):
    bone = rig.data.edit_bones.new(f"WeightTest{index}")
    bone.head = (index + 3, 0, 0)
    bone.tail = (index + 3, 0, 1)
bpy.ops.object.mode_set(mode="OBJECT")
for index in range(4):
    extra_group = cube.vertex_groups.new(name=f"WeightTest{index}")
    extra_group.add([0], 0.25, "REPLACE")
original_weights = [(g.group, g.weight) for g in cube.data.vertices[0].groups]
try:
    validate_rigs([cube])
except ValueError as exc:
    assert "exceed 4 influences" in str(exc)
else:
    raise AssertionError("Five influences were silently accepted")
assert any("discarded weight share" in w for w in validate_rigs([cube], allow_weight_reduction=True))
exported = export_collection(bpy.context, kind="SKELETAL", cache_root=root,
                             animations="NONE", allow_weight_reduction=True)
try:
    raw = exported.path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + size])
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    assert "WEIGHTS_1" not in attrs
    accessor = doc["accessors"][attrs["WEIGHTS_0"]]
    assert accessor["componentType"] == 5126
    view = doc["bufferViews"][accessor["bufferView"]]
    offset = 20 + size + 8 + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    stride = view.get("byteStride", 16)
    for index in range(accessor["count"]):
        row = struct.unpack_from("<4f", raw, offset + index * stride)
        assert abs(sum(row) - 1) < 0.0001
    assert original_weights == [(g.group, g.weight) for g in cube.data.vertices[0].groups]
    print("SEND2UE_WEIGHTS_OK: strict gate, four normalized exported influences, source unchanged")
finally:
    exported.cleanup()
