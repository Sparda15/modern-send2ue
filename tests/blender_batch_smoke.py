# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real Blender 5.3 multi-rig exports; mocked UE acknowledgements (no remote writes)."""
import json
from concurrent.futures import Future
from pathlib import Path
import struct
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.planning import plan_exports

ROOT = Path(__file__).resolve().parents[1] / "test_cache" / "batch"


def document(path):
    raw = path.read_bytes()
    assert struct.unpack_from("<I", raw, 8)[0] == len(raw)
    size = struct.unpack_from("<I", raw, 12)[0]
    assert size % 4 == 0
    doc = json.loads(raw[20:20 + size])
    bin_size, bin_type = struct.unpack_from("<II", raw, 20 + size)
    assert bin_type == 0x004E4942 and 28 + size + bin_size == len(raw)
    return doc


addon.register()
try:
    addon._initialize_collections()
    collection = bpy.data.collections["Export"]
    settings = bpy.context.scene.modern_send2ue
    assert settings.naming_mode == "AUTO"
    # Existing .blend files store enum numbers, not the visible labels.
    for value, identifier in ((0, "PREFIX"), (1, "LEGACY"), (2, "AUTO")):
        settings["naming_mode"] = value
        assert settings.naming_mode == identifier
    settings.cache_root = str(ROOT)
    settings.kind = "SKELETAL"
    settings.animations = "NLA_TRACKS"
    static = bpy.context.active_object
    collection.objects.link(static)
    rigs, parts = [], []
    for label, num_parts in (("Rig.A", 2), ("Rig B", 1)):
        bpy.ops.object.armature_add()
        rig = bpy.context.active_object
        rig.name = label
        rig.data.bones[0].name = label + "_Bone"
        collection.objects.link(rig)
        rigs.append(rig)
        group_parts = []
        for index in range(num_parts):
            bpy.ops.mesh.primitive_cube_add(location=(index * 3, 0, 0))
            mesh = bpy.context.active_object
            mesh.name = f"{label}_Part{index}"
            mesh.modifiers.new("Rig", "ARMATURE").object = rig
            mesh.parent = rig
            mesh.vertex_groups.new(name=rig.data.bones[0].name).add(list(range(8)), 1, "REPLACE")
            collection.objects.link(mesh)
            group_parts.append(mesh)
        parts.append(group_parts)
        bone = rig.pose.bones[0]
        bone.location.z = 0
        bone.keyframe_insert(data_path="location", frame=1)
        bone.location.z = 1
        bone.keyframe_insert(data_path="location", frame=5)
        action = rig.animation_data.action
        track = rig.animation_data.nla_tracks.new()
        track.name = "Walk"
        track.strips.new("Walk", 1, action)
        rig.animation_data.action = None
    bpy.context.scene.frame_set(1)
    groups, warnings = plan_exports(bpy.context, settings)
    assert [g.name for g in groups] == ["SK_Rig_B", "SK_Rig_A"]  # alphabetical Blender names
    assert warnings and "Cube" in warnings[0]
    by_rig = {g.rig: g for g in groups}
    assert set(by_rig[rigs[0]].objects) == {rigs[0], *parts[0]}
    assert set(by_rig[rigs[1]].objects) == {rigs[1], *parts[1]}
    rigs[0].modern_send2ue.skeleton = "/Game/Rigs/SkeletonA"
    assert plan_exports(bpy.context, settings)[0][1].skeleton == "/Game/Rigs/SkeletonA"
    rigs[0].modern_send2ue.skeleton = ""
    settings.skeleton = "/Game/SharedSkeleton"
    try:
        plan_exports(bpy.context, settings)
    except ValueError as exc:
        assert "global Skeleton" in str(exc)
    else:
        raise AssertionError("Ambiguous global skeleton accepted for multiple rigs")
    settings.skeleton = ""
    settings.naming_mode = "PREFIX"
    try:
        plan_exports(bpy.context, settings)
    except ValueError as exc:
        assert "Multiple export groups" in str(exc)
    else:
        raise AssertionError("Single manual name accepted for multiple rigs")
    settings.naming_mode = "AUTO"
    old_name = rigs[1].name
    rigs[1].name = "Rig_A"
    try:
        plan_exports(bpy.context, settings)
    except ValueError as exc:
        assert "collision" in str(exc)
    else:
        raise AssertionError("Normalized name collision accepted")
    rigs[1].name = old_name
    # Different active Armature targets cannot silently choose a rig.
    extra = parts[0][0].modifiers.new("ConflictingRig", "ARMATURE")
    extra.object = rigs[1]
    try:
        plan_exports(bpy.context, settings)
    except ValueError as exc:
        assert "multiple Armature" in str(exc)
    else:
        raise AssertionError("Ambiguous rig binding accepted")
    parts[0][0].modifiers.remove(extra)

    class FakeClient:
        calls = []
        def __init__(self, config):
            pass
        def close(self):
            pass
        def execute_async(self, node_id, script, expected_host):
            namespace = {}
            exec(script.split("def _s2u_import")[0], namespace)
            request = namespace["_s2u_request"]
            path = Path(request["source"])
            future = Future()
            self.calls.append((future, path, document(path), request))
            return future

    def acknowledge(call, success=True):
        call[0].set_result({"success": success, "output": [{"output":
            'MODERN_SEND2UE_RESULT:' + json.dumps({"ok": True, "assets": ["/Game/Test/" + call[1].stem]})}]})

    addon.RemoteExecution = FakeClient
    addon._nodes[:] = [{"node_id": "test", "address": "127.0.0.1"}]
    settings.node_id = "test"
    before = set(bpy.context.selected_objects), bpy.context.active_object
    assert bpy.ops.modern_send2ue.action(action="SEND") == {"FINISHED"}
    assert not FakeClient.calls and settings.status == "Queued 2 group(s)"
    addon._poll()
    assert len(FakeClient.calls) == 1
    first = FakeClient.calls[0]
    addon._poll()
    assert len(FakeClient.calls) == 1 and first[1].exists(), "Do not delete/import next before acknowledgement"
    acknowledge(first)
    addon._poll()
    assert not first[1].exists()
    addon._poll()
    assert len(FakeClient.calls) == 2
    second = FakeClient.calls[1]
    for call, group in zip(FakeClient.calls, groups):
        _, path, doc, req = call
        expected_parts = {obj.data.name for obj in group.objects if obj.type == "MESH"}
        assert {m["name"] for m in doc["meshes"]} == expected_parts
        joint_names = {doc["nodes"][j]["name"] for skin in doc["skins"] for j in skin["joints"]}
        assert group.rig.data.bones[0].name in joint_names
        other_rig = next(r for r in rigs if r != group.rig)
        assert other_rig.data.bones[0].name not in joint_names
        assert [a["name"] for a in doc["animations"]] == [group.name + "_Walk"]
        assert req["single_group"] and path.stem == group.name
    acknowledge(second)
    addon._poll()
    assert addon._job is None and "Completed 2/2" in settings.status
    assert before == (set(bpy.context.selected_objects), bpy.context.active_object)
    assert not list(ROOT.glob("send_*"))

    # Animation-only resolves each matching mesh in Content folder, not Animation folder.
    settings.kind = "ANIMATION"
    batch = addon._make_batch(bpy.context, settings, addon._nodes[0], ())
    batch.tick()
    call = FakeClient.calls[-1]
    assert call[3]["skeleton_mesh"] == settings.destination + "/" + groups[0].name
    assert call[3]["destination"] == settings.animation_destination
    assert call[2]["animations"][0]["name"] == groups[0].name + "_Walk"
    acknowledge(call, success=False)
    batch.tick()
    assert batch.done and batch.error and not batch.completed
    assert call[1].exists()
    batch.export.cleanup()

    # Failure in group two retains its file and reports the successful first group.
    settings.kind = "SKELETAL"
    batch = addon._make_batch(bpy.context, settings, addon._nodes[0], ())
    batch.tick()
    acknowledge(FakeClient.calls[-1])
    batch.tick()
    batch.tick()
    call = FakeClient.calls[-1]
    acknowledge(call, success=False)
    batch.tick()
    assert batch.done and len(batch.completed) == 1 and "1/2 completed" in settings.status
    calls = len(FakeClient.calls)
    batch.tick()
    assert len(FakeClient.calls) == calls and call[1].exists()
    batch.export.cleanup()
    assert "OK: " + groups[0].name in settings.batch_report
    assert "failed " + groups[1].name in settings.batch_report

    # Static mode selects only unrigged geometry, and a loaded file clears pending work.
    settings.kind = "STATIC"
    static_groups, _ = plan_exports(bpy.context, settings)
    assert len(static_groups) == 1 and static_groups[0].name == "SM_Cube"
    addon._job = batch
    addon._on_load(None)
    assert addon._job is None
    assert not list(ROOT.glob("send_*"))
    print("SEND2UE_BATCH_OK: isolated rigs, shared-rig parts, clips, collisions, sequential queue, partial failure, cleanup")
finally:
    addon.unregister()
