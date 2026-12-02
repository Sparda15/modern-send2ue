# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real Blender RNA/Principled preview, with remote snapshots as fixtures."""
import copy
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.material_bridge import (receive_instance, local_snapshot, get_baseline,
                                           resolve_conflicts, target_local, save_baseline)
from modern_send2ue.material_preview import capture_preview

addon.register()
try:
    mat = bpy.data.materials.new("SyncTest")
    bpy.context.active_object.data.materials.clear()
    bpy.context.active_object.data.materials.append(mat)
    settings = mat.modern_send2ue
    settings.enabled = True
    path = "/Game/MI_Test.MI_Test"
    settings.instance_path = path
    base = dict(path=path, parent="/Game/M_Master.M_Master", project="Test.uproject", owner="SM_Cube|SyncTest",
                scalar={"Roughness": 0.5}, vector={"Tint": [1, 0.5, 0.1, 1]}, texture={"Albedo": ""},
                overrides={"scalar": [], "vector": [], "texture": []})
    receive_instance(settings, path, base)
    assert settings.master_path == base["parent"] and not settings.sync_conflicts
    rough = settings.parameters["Roughness"]
    rough.preview_socket = "Roughness"
    tint = settings.parameters["Tint"]
    tint.preview_socket = "Base Color"
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    original = bsdf.inputs["Roughness"].default_value
    settings.preview_enabled = True
    rough.override, rough.scalar = True, 0.2
    assert abs(bsdf.inputs["Roughness"].default_value - 0.2) < 1e-6
    remote = copy.deepcopy(base)
    remote["vector"]["Tint"] = [0, 1, 0, 1]
    remote["overrides"]["vector"] = ["Tint"]
    receive_instance(settings, path, remote)
    assert abs(settings.parameters["Roughness"].scalar - 0.2) < 1e-6
    assert tuple(bsdf.inputs["Base Color"].default_value) == (0, 1, 0, 1)
    assert "local edits pending" in settings.status
    remote2 = copy.deepcopy(remote)
    remote2["scalar"]["Roughness"] = 0.8
    remote2["overrides"]["scalar"] = ["Roughness"]
    receive_instance(settings, path, remote2)
    assert settings.sync_conflicts == "scalar:Roughness"
    resolve_conflicts(settings, use_unreal=False)
    assert not settings.sync_conflicts and abs(settings.parameters["Roughness"].scalar - 0.2) < 1e-6
    assert get_baseline(settings)["scalar"]["Roughness"] == 0.8
    # Send acknowledgement must preserve edits made while waiting on Unreal.
    sent = local_snapshot(settings)
    settings.parameters["Roughness"].scalar = 0.3
    acknowledged = copy.deepcopy(remote2)
    acknowledged["scalar"]["Roughness"] = 0.2
    receive_instance(settings, path, acknowledged, sent=sent)
    assert abs(settings.parameters["Roughness"].scalar - 0.3) < 1e-6
    # A linked input is never disconnected or overridden by the preview.
    value = mat.node_tree.nodes.new("ShaderNodeValue")
    link = mat.node_tree.links.new(value.outputs[0], bsdf.inputs["Roughness"])
    settings.parameters["Roughness"].scalar = 0.4
    assert bsdf.inputs["Roughness"].is_linked and "left unchanged" in settings.preview_status
    mat.node_tree.links.remove(link)
    bsdf.inputs["Roughness"].default_value = 0.6
    capture_preview(mat)
    assert abs(settings.parameters["Roughness"].scalar - 0.6) < 1e-6
    # Distinct instance values are retained when sharing a Blender material.
    other = copy.deepcopy(base)
    other["path"] = "/Game/MI_Other.MI_Other"
    other["scalar"]["Roughness"] = 0.9
    other["overrides"]["scalar"] = ["Roughness"]
    save_baseline(settings, other)
    rebased = target_local(settings, other)
    assert abs(rebased["scalar"]["Roughness"] - 0.6) < 1e-6  # explicit local edit propagates
    assert rebased["vector"]["Tint"] == other["vector"]["Tint"]  # untouched values do not
    # User's manual socket change is preserved when disabling preview.
    bsdf.inputs["Roughness"].default_value = 0.7
    settings.preview_enabled = False
    assert abs(bsdf.inputs["Roughness"].default_value - 0.7) < 1e-6
    # A normal disable restores inputs still owned by preview writes.
    settings.preview_enabled = True
    settings.preview_enabled = False
    assert abs(bsdf.inputs["Roughness"].default_value - 0.7) < 1e-6
    # Choosing Unreal resolves a second conflict and refreshes display values.
    settings.parameters["Roughness"].scalar = 0.4
    receive_instance(settings, path, remote2)
    assert settings.sync_conflicts
    resolve_conflicts(settings, use_unreal=True)
    assert abs(settings.parameters["Roughness"].scalar - 0.8) < 1e-6
    print("SEND2UE_MATERIAL_SYNC_OK: bidirectional snapshots, conflicts, delayed edits, preview, capture, shared instances")
finally:
    addon.unregister()
