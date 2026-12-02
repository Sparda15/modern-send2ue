# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compare translated color/range expressions with a real Blender 5.3 CPU render.

Constant emissive swatches avoid lights/view transforms; a 32-bit linear EXR
provides actual shader results, including linked factors and degenerate ranges.
"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import bpy
import modern_send2ue as addon
from modern_send2ue.material_graph import parse_material, GraphError
from test_material_graph import evaluate

addon.register()
try:
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.world.color = (0, 0, 0)
    scene.world.node_tree.nodes.get("Background").inputs["Strength"].default_value = 0
    cases = []

    def material(name):
        mat = bpy.data.materials.new(name)
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0, 0, 0, 1)
        bsdf.inputs["Emission Strength"].default_value = 1
        return mat, bsdf

    def swatch(mat, bsdf, output):
        mat.node_tree.links.new(output, bsdf.inputs["Emission Color"])
        graph = parse_material(mat)
        expected = evaluate(SimpleNamespace(nodes=graph["nodes"]), graph["properties"]["MP_EMISSIVE_COLOR"])
        with bpy.context.temp_override(scene=scene):
            bpy.ops.mesh.primitive_plane_add(size=2, location=(2*len(cases), 0, 0))
        bpy.context.object.data.materials.append(mat)
        cases.append((mat.name, graph, expected))

    # New Mix and the older MixRGB node; clamps and factor extrapolation.
    for node_id in ("ShaderNodeMix", "ShaderNodeMixRGB"):
        for mode in ("SCREEN", "DIFFERENCE", "DARKEN", "LIGHTEN"):
            mat, bsdf = material(node_id + "_" + mode)
            node = mat.node_tree.nodes.new(node_id)
            if node_id == "ShaderNodeMix":
                node.data_type = "RGBA"
                node.clamp_factor = False
                node.clamp_result = False
            node.blend_type = mode
            active = [s for s in node.inputs if s.enabled]
            active[0].default_value = 0.25
            active[-2].default_value = (0.2, 0.8, 1.5, 1)
            active[-1].default_value = (0.6, 0.1, 0.4, 1)
            swatch(mat, bsdf, next(s for s in node.outputs if s.enabled))
    for factor, clamp_factor, clamp_result in ((1.5, False, False), (1.5, True, False), (1.5, False, True)):
        mat, bsdf = material(f"Screen_factor_{factor}_{clamp_factor}_{clamp_result}")
        mix = mat.node_tree.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "SCREEN"
        mix.clamp_factor, mix.clamp_result = clamp_factor, clamp_result
        active = [s for s in mix.inputs if s.enabled]
        active[-2].default_value, active[-1].default_value = (0.2, 0.8, 1.5, 1), (0.6, 0.1, 0.4, 1)
        value = mat.node_tree.nodes.new("ShaderNodeValue")
        value.outputs[0].default_value = factor
        mat.node_tree.links.new(value.outputs[0], active[0])
        swatch(mat, bsdf, next(s for s in mix.outputs if s.enabled))
    for factor in (0, 0.25, 1, 2):
        mat, bsdf = material("Invert_" + str(factor))
        node = mat.node_tree.nodes.new("ShaderNodeInvert")
        value = mat.node_tree.nodes.new("ShaderNodeValue")
        value.outputs[0].default_value = factor
        node.inputs["Color"].default_value = (0.2, 0.3, 0.4, 1)
        mat.node_tree.links.new(value.outputs[0], node.inputs["Fac"])
        swatch(mat, bsdf, node.outputs[0])
    for mode in ("LINEAR", "SMOOTHSTEP", "SMOOTHERSTEP"):
        for value, low, high, clamp in ((0.25, 0, 1, False), (0.75, 1, 0, False),
                                       (2, 0, 1, False), (1, 1, 1, False), (1, 1, 1, True)):
            mat, bsdf = material(f"Map_{mode}_{value}_{low}_{high}_{clamp}")
            node = mat.node_tree.nodes.new("ShaderNodeMapRange")
            node.clamp = clamp
            node.interpolation_type = mode
            for socket, number in zip(list(node.inputs)[:5], (value, low, high, 2, 4)):
                socket.default_value = number
            swatch(mat, bsdf, node.outputs[0])
    # Switching Color -> Float must not retain the inactive Color Clamp Result flag.
    mat, bsdf = material("Mix_float_ignores_color_clamp")
    node = mat.node_tree.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.clamp_result = True
    node.data_type = "FLOAT"
    for socket, value in zip([s for s in node.inputs if s.enabled], (0.25, 2, 4)):
        socket.default_value = value
    swatch(mat, bsdf, next(s for s in node.outputs if s.enabled))

    # Unsupported Map Range variants still fail before any remote command.
    mat, bsdf = material("Unsupported_range")
    node = mat.node_tree.nodes.new("ShaderNodeMapRange")
    node.interpolation_type = "STEPPED"
    mat.node_tree.links.new(node.outputs[0], bsdf.inputs["Roughness"])
    try:
        parse_material(mat)
        raise AssertionError("Stepped Map Range was silently approximated")
    except GraphError as exc:
        assert "STEPPED" in str(exc)

    bpy.ops.object.camera_add(location=(len(cases)-1, 0, 3))
    scene.camera = bpy.context.object
    scene.camera.data.type = "ORTHO"
    scene.camera.data.ortho_scale = 2*len(cases)
    scene.render.resolution_x = 32*len(cases)
    scene.render.resolution_y = 32
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"
    cache = ROOT / "test_cache"
    cache.mkdir(exist_ok=True)
    scene.render.filepath = str(cache / "graph_extended_linear.exr")
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    pixels = list(image.pixels)
    failures = []
    for index, (name, graph, expected) in enumerate(cases):
        offset = 4*(16*scene.render.resolution_x + 32*index + 16)
        actual = pixels[offset:offset+3]
        if max(abs(a-b) for a, b in zip(actual, expected)) >= 0.0002:
            failures.append((name, actual, expected))
    assert not failures, failures
    (cache / "material_graph_extended.json").write_text(json.dumps([graph for _, graph, _ in cases]))
    print(f"SEND2UE_GRAPH_EXTENDED_OK: {len(cases)} actual CPU shader swatches match the translated expressions")
finally:
    addon.unregister()
