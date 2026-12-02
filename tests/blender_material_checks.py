# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real PBR GLB and read-only material/master UI checks in Blender 5.3."""
from concurrent.futures import Future
import json
from pathlib import Path
import struct
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.materials import inspect_materials, master_bindings, apply_master_result
from modern_send2ue.exporter import export_collection

ROOT = Path(__file__).resolve().parents[1] / "test_cache" / "material_checks"
ROOT.mkdir(parents=True, exist_ok=True)
addon.register()
try:
    addon._initialize_collections()
    cube = bpy.context.active_object
    bpy.data.collections["Export"].objects.link(cube)
    mat = bpy.data.materials.new("Checked_PBR")
    cube.data.materials.clear()
    cube.data.materials.append(mat)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")

    def texture(name, rgba, data=False):
        image = bpy.data.images.new(name, width=2, height=2, alpha=True)
        if data:
            image.colorspace_settings.name = "Non-Color"
        image.pixels[:] = list(rgba) * 4
        image.pack()
        node = nodes.new("ShaderNodeTexImage")
        node.image = image
        return node

    color = texture("ColorAlpha", (0.8, 0.2, 0.1, 0.5))
    orm = texture("ORM", (0.6, 0.3, 0.8, 1), True)
    normal = texture("Normal", (0.5, 0.5, 1, 1), True)
    emission = texture("Emission", (1, 0.2, 0.1, 1))
    coordinates = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Location"].default_value = (0.2, 0.3, 0)
    mapping.inputs["Scale"].default_value = (2, 0.5, 1)
    mapping.inputs["Rotation"].default_value.z = 0.3
    links.new(coordinates.outputs["UV"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], color.inputs["Vector"])
    links.new(color.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(color.outputs["Alpha"], bsdf.inputs["Alpha"])
    separate = nodes.new("ShaderNodeSeparateColor")
    links.new(orm.outputs["Color"], separate.inputs["Color"])
    links.new(separate.outputs["Green"], bsdf.inputs["Roughness"])
    links.new(separate.outputs["Blue"], bsdf.inputs["Metallic"])
    normal_map = nodes.new("ShaderNodeNormalMap")
    normal_map.inputs["Strength"].default_value = 0.75
    links.new(normal.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(emission.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 3

    # Dead/unused nodes do not warn, including an unassigned Image Texture.
    nodes.new("ShaderNodeTexImage")
    before = (len(nodes), len(links), tuple(color.image.pixels[:]), color.image.colorspace_settings.name)
    report = inspect_materials([cube, cube])
    assert report.materials == 1 and report.images == 4
    assert not report.warnings, report.warnings
    assert before == (len(nodes), len(links), tuple(color.image.pixels[:]), color.image.colorspace_settings.name)
    exported = export_collection(bpy.context, cache_root=ROOT)
    try:
        raw = exported.path.read_bytes()
        size = struct.unpack_from("<I", raw, 12)[0]
        doc = json.loads(raw[20:20 + size])
        pbr_mat = next(item for item in doc["materials"] if item["name"] == mat.name)
        pbr = pbr_mat["pbrMetallicRoughness"]
        assert "metallicRoughnessTexture" in pbr
        assert abs(pbr_mat["normalTexture"]["scale"] - 0.75) < 1e-5
        assert "emissiveTexture" in pbr_mat and "KHR_materials_emissive_strength" in pbr_mat["extensions"]
        assert pbr_mat["alphaMode"] == "BLEND"
        transform = pbr["baseColorTexture"]["extensions"]["KHR_texture_transform"]
        assert abs(transform["scale"][0] - 2) < 1e-5 and abs(transform["scale"][1] - 0.5) < 1e-5
        assert abs(abs(transform["rotation"]) - 0.3) < 1e-5 and "offset" in transform
        assert all("bufferView" in img for img in doc["images"])
        assert exported.material_names == (mat.name,)
        print("SEND2UE_PBR_CHANNELS_OK: ORM, normal strength, emission, alpha, UV translation/scale/rotation")
    finally:
        exported.cleanup()

    orm.image.colorspace_settings.name = "sRGB"
    assert any("COLOR_SPACE" in w and "Metallic" in w for w in inspect_materials([cube]).warnings)
    orm.image.colorspace_settings.name = "Non-Color"
    normal_map.space = "OBJECT"
    assert any("NORMAL_SPACE" in w for w in inspect_materials([cube]).warnings)
    normal_map.space = "TANGENT"
    coordinates.outputs["Generated"]  # Keep an explicit unsupported coordinate case.
    links.new(coordinates.outputs["Generated"], mapping.inputs["Vector"])
    assert any("UV_PROFILE" in w for w in inspect_materials([cube]).warnings)
    links.new(coordinates.outputs["UV"], mapping.inputs["Vector"])
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "MissingUV"
    links.new(uv.outputs["UV"], color.inputs["Vector"])
    assert any("UV_MISSING" in w for w in inspect_materials([cube]).warnings)
    links.new(mapping.outputs["Vector"], color.inputs["Vector"])
    math_node = nodes.new("ShaderNodeMath")
    math_node.operation = "SINE"
    links.new(math_node.outputs[0], bsdf.inputs["Roughness"])
    assert any("SINE" in w for w in inspect_materials([cube]).warnings)
    links.new(separate.outputs["Green"], bsdf.inputs["Roughness"])
    saved_image = color.image
    color.image = None
    assert any("IMAGE_MISSING" in w for w in inspect_materials([cube]).warnings)
    color.image = saved_image
    # Missing external source with no loaded pixels, and an unsupported UDIM source.
    broken = bpy.data.images.new("MissingFile", 1, 1)
    broken.source = "FILE"
    broken.filepath = str(ROOT / "does_not_exist.png")
    color.image = broken
    assert any("IMAGE_MISSING" in w for w in inspect_materials([cube]).warnings)
    tiled = bpy.data.images.new("Tiles", 1, 1, tiled=True)
    color.image = tiled
    assert any("IMAGE_SOURCE" in w for w in inspect_materials([cube]).warnings)
    color.image = saved_image
    assert not inspect_materials([cube]).warnings

    settings = bpy.context.scene.modern_send2ue
    settings.cache_root = str(ROOT)
    settings.material_checks = "STRICT"
    color.image = None
    node = {"node_id": "fake", "address": "127.0.0.1"}
    existing = set(ROOT.iterdir())
    try:
        addon._make_batch(bpy.context, settings, node, ())
    except ValueError as exc:
        assert "Material check stopped" in str(exc)
    else:
        raise AssertionError("Strict material check allowed missing texture")
    assert set(ROOT.iterdir()) == existing
    assert "No groups exported" in settings.batch_report
    assert bpy.ops.modern_send2ue.check_materials() == {"FINISHED"}
    settings.material_checks = "WARN"
    color.image = saved_image

    # Real RNA parameter collections and asynchronous read completion, with UE simulated.
    master = mat.modern_send2ue
    master.enabled = True
    master.master_path = "/Game/M_Master"
    response = dict(path="/Game/M_Master.M_Master", project="Test.uproject", scalar={"Roughness": 0.5},
                    vector={"Tint": [1, 0.5, 0, 1]}, texture={"Albedo": "/Game/T_Color.T_Color"}, static_switches=[])
    future = Future()
    future.set_result({"success": True, "output": [{"output": addon.ue_materials.MARKER + json.dumps(response)}]})
    addon._job = (future, settings, "MASTER", (mat, master.master_path))
    addon._poll()
    assert master.loaded_master_path == master.master_path and len(master.parameters) == 3
    assert master.loaded_master_project == response["project"]
    parameter = next(p for p in master.parameters if p.name == "Roughness")
    parameter.scalar, parameter.override = 0.25, True
    apply_master_result(master, master.master_path, response)
    bindings = master_bindings([cube], "SM_Cube")
    assert bindings[0]["scalar"] == {"Roughness": 0.25}
    assert not bindings[0]["vector"] and not bindings[0]["texture"]
    assert bindings[0]["instance"] == "MI_SM_Cube_Checked_PBR"
    assert bindings[0]["project"] == response["project"]
    master.master_path = "/Game/OtherMaster"
    try:
        master_bindings([cube], "SM_Cube")
    except ValueError as exc:
        assert "load the master's parameters" in str(exc)
    else:
        raise AssertionError("Stale master parameter list accepted")
    master.master_path = "/Game/M_Master"
    class FakeClient:
        request = None
        def execute_async(self, node_id, script, expected_host):
            namespace = {}
            exec(script.split("def _s2u_import")[0], namespace)
            self.request = namespace["_s2u_request"]
            result = Future()
            result.set_result({"success": True, "output": [{"output":
                'MODERN_SEND2UE_RESULT:{"ok":true,"assets":["/Game/Test/SM_Cube"]}'}]})
            return result
        def close(self):
            pass
    addon._client = FakeClient()
    batch = addon._make_batch(bpy.context, settings, node, ())
    batch.tick()
    assert addon._client.request["material_bindings"][0]["scalar"] == {"Roughness": 0.25}
    batch.tick()
    assert batch.done and not batch.error and not list(ROOT.glob("send_*"))
    print("SEND2UE_MATERIAL_CHECKS_OK: read-only graph checks, missing images/UV, strict preflight, master parameters")
finally:
    addon.unregister()
