# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Isolated factory-startup UI review; no network or user assets are opened."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bpy
import modern_send2ue as addon

bpy.context.preferences.view.show_splash = False
addon.register()
mode = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "GRAPH"
mat = bpy.data.materials.new("Chair_Fabric")
obj = bpy.context.active_object
obj.name = "Chair"
obj.data.materials.clear()
obj.data.materials.append(mat)
settings = mat.modern_send2ue
settings.workflow = mode if mode in {"BLENDER", "EXISTING", "MASTER", "GRAPH"} else "GRAPH"
settings.graph_instances = True
if mode == "SHARED":
    source = bpy.data.materials.new("Shared_Master")
    source.modern_send2ue.workflow = "GRAPH"
    settings.graph_source = source
if mode == "EXISTING":
    settings.existing_path = "/Game/Materials/MI_Fabric_Blue.MI_Fabric_Blue"
    settings.status = "Select this asset in Unreal, then verify it"
if mode == "ROUNDTRIP":
    from modern_send2ue.material_bridge import receive_instance
    settings.workflow = "MASTER"
    settings.instance_path = "/Game/MI_Fabric.MI_Fabric"
    snapshot = dict(path=settings.instance_path, parent="/Game/M_Fabric.M_Fabric", project="UI fixture",
                    owner="Chair|Chair_Fabric", scalar={"Roughness": 0.5}, vector={}, texture={},
                    overrides={"scalar": [], "vector": [], "texture": []})
    receive_instance(settings, settings.instance_path, snapshot)
    settings.parameters["Roughness"].preview_socket = "Roughness"
    settings.preview_enabled = True
    mat.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = 0.7
    receive_instance(settings, settings.instance_path, snapshot)
    bpy.context.scene.modern_send2ue.status = "UI fixture: no Unreal connection"
if mode in {"ORIENTATION", "ORIENTATION_NEGATIVE", "ORIENTATION_PANEL", "ORIENTATION_SIDEBAR", "ANGLES", "PANEL", "PATHS"}:
    scene_settings = bpy.context.scene.modern_send2ue
    scene_settings.axis_forward, scene_settings.axis_up = "Y", "Z"
    scene_settings.kind = "SKELETAL" if mode in {"ORIENTATION", "ORIENTATION_NEGATIVE", "ORIENTATION_SIDEBAR", "ANGLES"} else "STATIC"
    if mode == "ORIENTATION_NEGATIVE":
        scene_settings.axis_forward, scene_settings.axis_up = "-Z", "-X"
    if mode == "ANGLES":
        scene_settings.orientation_mode = "DEGREES"
        scene_settings.pitch = 12.5
    if mode == "PANEL":
        addon._nodes[:] = [dict(node_id="preview", data={"project_name": "UI preview (no connection)"})]
        scene_settings.node_id = "preview"
        scene_settings.status = "UI preview: no remote session"
    if mode == "ORIENTATION_SIDEBAR":
        for area in bpy.context.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.show_region_ui = True

def capture():
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window):
        bpy.ops.screen.screenshot(filepath=str(ROOT / "test_cache" / ("ui_material_" + mode + ".png")))
        bpy.ops.wm.quit_blender()
    return None

def show():
    window = bpy.context.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == ("UI" if mode == "ORIENTATION_SIDEBAR" else "WINDOW"))
    print("UI preview context region:", region.type, region.width)
    with bpy.context.temp_override(window=window, area=area, region=region):
        if mode in {"PANEL", "ORIENTATION_PANEL"}:
            bpy.ops.wm.call_panel(name="S2UE_PT_orientation" if mode == "ORIENTATION_PANEL" else "S2UE_PT_panel", keep_open=True)
        else:
            tab = "ORIENTATION" if mode in {"ANGLES", "ORIENTATION_NEGATIVE", "ORIENTATION_SIDEBAR"} else mode if mode in {"ORIENTATION", "PATHS"} else "MATERIALS"
            bpy.ops.modern_send2ue.settings("INVOKE_DEFAULT", tab=tab)
    bpy.app.timers.register(capture, first_interval=1)
    return None

bpy.app.timers.register(show, first_interval=1)
