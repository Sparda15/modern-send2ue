# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real Blender 5.3 sockets, parser, exposed parameters and node preview."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.material_graph import parse_material, GraphError
from modern_send2ue.material_bridge import replace_parameters
from modern_send2ue.material_preview import capture_preview
from modern_send2ue.ue_graph import build_graph_script

addon.register()
try:
    mat = bpy.data.materials.new("GraphTest")
    bpy.context.active_object.data.materials.clear()
    bpy.context.active_object.data.materials.append(mat)
    tree = mat.node_tree
    nodes, links = tree.nodes, tree.links
    bsdf = nodes.get("Principled BSDF")
    scalar = nodes.new("ShaderNodeValue")
    scalar.modern_send2ue.parameter = "Strength"
    scalar.outputs[0].default_value = 0.25
    color = nodes.new("ShaderNodeRGB")
    color.modern_send2ue.parameter = "Tint"
    color.outputs[0].default_value = (0.1, 0.2, 0.3, 1)
    lerp = nodes.new("ShaderNodeMix")
    lerp.data_type = "RGBA"
    active = [s for s in lerp.inputs if s.enabled]
    links.new(scalar.outputs[0], active[0])
    links.new(color.outputs[0], active[-1])
    links.new(next(s for s in lerp.outputs if s.enabled), bsdf.inputs["Base Color"])
    math_node = nodes.new("ShaderNodeMath")
    links.new(scalar.outputs[0], math_node.inputs[0])
    links.new(math_node.outputs[0], bsdf.inputs["Roughness"])
    operations = ("ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "MULTIPLY_ADD", "POWER", "SQRT",
                  "INVERSE_SQRT", "EXPONENT", "MINIMUM", "MAXIMUM", "LESS_THAN", "GREATER_THAN",
                  "COMPARE", "ABSOLUTE", "FLOOR", "CEIL", "FRACT", "SIGN", "TRUNC", "ROUND",
                  "MODULO", "FLOORED_MODULO", "SNAP", "RADIANS", "DEGREES", "SINE", "COSINE", "TANGENT")
    for operation in operations:
        math_node.operation = operation
        math_node.use_clamp = operation == "ADD"
        graph = parse_material(mat)
        assert len([n for n in graph["nodes"] if n["class"] == "ScalarParameter"]) == 1, operation
        for i, node in enumerate(graph["nodes"]):
            assert all(ref[0] < i for ref in node["inputs"].values()), operation
        compile(build_graph_script(graph, "/Game/M_GraphTest", mat.name), "graph", "exec")
    # Vector outputs and scalar-producing vector operations have different sockets.
    vec = nodes.new("ShaderNodeVectorMath")
    for operation in ("ADD", "SUBTRACT", "MULTIPLY", "DIVIDE", "MULTIPLY_ADD", "SCALE", "NORMALIZE",
                      "DOT_PRODUCT", "CROSS_PRODUCT", "LENGTH", "DISTANCE", "ABSOLUTE", "MINIMUM", "MAXIMUM"):
        vec.operation = operation
        output = next(s for s in vec.outputs if s.enabled)
        target = bsdf.inputs["Roughness"] if output.type == "VALUE" else bsdf.inputs["Base Color"]
        link = links.new(output, target)
        parse_material(mat)
        links.remove(link)
    # Mix scalar / vector / color and Combine/Separate use active sockets, not labels.
    for data_type in ("FLOAT", "VECTOR", "RGBA"):
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = data_type
        links.new(next(s for s in mix.outputs if s.enabled), bsdf.inputs["Roughness"] if data_type == "FLOAT" else bsdf.inputs["Base Color"])
        parse_material(mat)
        nodes.remove(mix)
    for combine_id, separate_id in (("ShaderNodeCombineColor", "ShaderNodeSeparateColor"),
                                    ("ShaderNodeCombineXYZ", "ShaderNodeSeparateXYZ")):
        combine, separate = nodes.new(combine_id), nodes.new(separate_id)
        links.new(combine.outputs[0], separate.inputs[0])
        links.new(separate.outputs[0], bsdf.inputs["Roughness"])
        parse_material(mat)
        nodes.remove(combine)
        nodes.remove(separate)
    for node_id in ("ShaderNodeClamp", "ShaderNodeMapRange"):
        node = nodes.new(node_id)
        links.new(node.outputs[0], bsdf.inputs["Roughness"])
        parse_material(mat)
        nodes.remove(node)
    # Image+UV+Mapping: asset path is explicit; no pixel buffer read/import here.
    texture, uv, mapping = nodes.new("ShaderNodeTexImage"), nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeMapping")
    texture.modern_send2ue.texture_path = "/Game/T_Test.T_Test"
    texture.modern_send2ue.parameter = "Albedo"
    mapping.inputs["Rotation"].default_value[2] = 0.5
    links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    links.new(mapping.outputs[0], texture.inputs["Vector"])
    links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(texture.outputs["Alpha"], bsdf.inputs["Alpha"])
    graph = parse_material(mat)
    assert len([n for n in graph["nodes"] if n["class"] == "TextureSampleParameter2D"]) == 1
    # Ambiguous conversion must fail before touching Unreal.
    invalid = links.new(texture.outputs["Color"], bsdf.inputs["Metallic"])
    try:
        parse_material(mat)
        raise AssertionError("Implicit color-to-scalar cast accepted")
    except GraphError as exc:
        assert "Separate" in str(exc)
    links.remove(invalid)
    unsupported = nodes.new("ShaderNodeTexNoise")
    links.new(unsupported.outputs["Fac"], bsdf.inputs["Metallic"])
    try:
        parse_material(mat)
        raise AssertionError("Noise silently ignored")
    except GraphError as exc:
        assert "ShaderNodeTexNoise" in str(exc)
    nodes.remove(unsupported)
    # Unconnected unsupported nodes cost no traversal and cannot block the graph.
    nodes.new("ShaderNodeTexNoise")
    parse_material(mat)
    # Duplicate parameter names with different defaults are not order dependent.
    duplicate = nodes.new("ShaderNodeValue")
    duplicate.modern_send2ue.parameter = "strength"
    duplicate.outputs[0].default_value = 0.75
    links.new(duplicate.outputs[0], bsdf.inputs["Metallic"])
    links.new(scalar.outputs[0], bsdf.inputs["Roughness"])
    try:
        parse_material(mat)
        raise AssertionError("Conflicting parameter accepted")
    except GraphError as exc:
        assert "Conflicting parameter" in str(exc)
    nodes.remove(duplicate)
    settings = mat.modern_send2ue
    snapshot = dict(scalar={"Strength": 0.8}, vector={"Tint": [0.3, 0.7, 0.2, 1]}, texture={},
                    overrides={"scalar": ["Strength"], "vector": [], "texture": []})
    replace_parameters(settings, snapshot)
    settings.preview_enabled = True
    assert abs(scalar.outputs[0].default_value - 0.8) < 1e-6
    assert abs(color.outputs[0].default_value[1] - 0.7) < 1e-6
    preview_graph = parse_material(mat)
    default = next(n["props"]["default_value"] for n in preview_graph["nodes"] if n["class"] == "ScalarParameter")
    assert abs(default - 0.25) < 1e-6, "Preview override leaked into rebuilt master defaults"
    scalar.outputs[0].default_value = 0.9
    capture_preview(mat)
    assert abs(settings.parameters["Strength"].scalar - 0.9) < 1e-6
    settings.preview_enabled = False
    assert abs(scalar.outputs[0].default_value - 0.25) < 1e-6
    # Save the real RNA-generated IR for the strict Unreal double integration test.
    (Path(__file__).resolve().parents[1] / "test_cache" / "material_graph.json").write_text(json.dumps(graph))
    print("SEND2UE_GRAPH_OK: 29 Math operations, vector/mix sockets, typed links, textures, parameters, preview")
finally:
    addon.unregister()
