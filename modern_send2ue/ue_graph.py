# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Compile the restricted material IR using public MaterialEditingLibrary APIs."""
import json
from .ue_materials import asset_path, MASTER_QUERY


def build_graph_script(graph, path, owner):
    path = asset_path(path).split(".")[0]
    if not path.startswith("/Game/"):
        raise ValueError("Generated materials must be under /Game")
    request = json.dumps(dict(graph=graph, path=path, owner=owner), allow_nan=False)
    return ("import json\n_s2u_graph_request = json.loads(" + repr(request) + ")\n" + GRAPH_SCRIPT
            + "\n_s2u_generated_material = _s2u_compile_graph(_s2u_graph_request)\n"
            + "\n_s2u_master_path = _s2u_graph_request['path']\n" + MASTER_QUERY)


GRAPH_SCRIPT = r'''
import unreal

def _s2u_compile_graph(request):
    lib, assets = unreal.MaterialEditingLibrary, unreal.EditorAssetLibrary
    graph, path, owner = request["graph"], request["path"], request["owner"]
    if not path.startswith("/Game/"):
        raise RuntimeError("Generated materials must be under /Game")
    target = unreal.load_asset(path)
    if target is not None:
        if not isinstance(target, unreal.Material) or assets.get_metadata_tag(target, "ModernSend2UE.GraphOwner") != owner:
            raise RuntimeError("Refusing to rebuild a material not generated for this Blender material: " + path)

    # Resolve classes, enums, assets and property names before touching a saved graph.
    classes, values = [], []
    for entry in graph["nodes"]:
        cls = getattr(unreal, "MaterialExpression" + entry["class"], None)
        if cls is None:
            raise RuntimeError("This Unreal version lacks MaterialExpression" + entry["class"])
        classes.append(cls)
        props = {}
        for key, value in entry["props"].items():
            if isinstance(value, dict):
                if "color" in value:
                    value = unreal.LinearColor(*value["color"])
                elif "asset" in value:
                    texture = unreal.load_asset(value["asset"])
                    if not isinstance(texture, unreal.Texture2D):
                        raise RuntimeError("Graph texture must be an existing Texture2D: " + value["asset"])
                    value = texture
                elif "enum" in value:
                    value = getattr(getattr(unreal, value["enum"]), value["name"])
                else:
                    raise RuntimeError("Invalid graph property")
            props[key] = value
        values.append(props)
    outputs = {name: getattr(unreal.MaterialProperty, name) for name in graph["properties"]}
    blend = unreal.BlendMode.BLEND_TRANSLUCENT if graph["translucent"] else unreal.BlendMode.BLEND_OPAQUE

    def input_pin(expression, wanted):
        if wanted == "":
            return ""
        names = [str(n) for n in lib.get_material_expression_input_names(expression)]
        aliases = {"Exp": ("Exp", "Exponent"), "UVs": ("UVs", "Coordinates"),
                   "A > B": ("A > B", "AGreaterThanB"), "A == B": ("A == B", "AEqualsB"),
                   "A < B": ("A < B", "ALessThanB")}
        for candidate in aliases.get(wanted, (wanted,)):
            if candidate in names:
                return candidate
        raise RuntimeError("Unsupported input '" + wanted + "' on " + expression.get_class().get_name() + ": " + str(names))

    def populate(material):
        material.set_editor_property("blend_mode", blend)
        nodes = []
        for index, entry in enumerate(graph["nodes"]):
            expression = lib.create_material_expression(material, classes[index], -240 * (1 + index % 6), 160 * (index // 6))
            if expression is None:
                raise RuntimeError("Could not create " + entry["class"])
            nodes.append(expression)
            for key, value in values[index].items():
                expression.set_editor_property(key, value)
            for pin, ref in entry["inputs"].items():
                if ref[0] >= index:
                    raise RuntimeError("Material IR is not topologically sorted")
                if not lib.connect_material_expressions(nodes[ref[0]], ref[1], expression, input_pin(expression, pin)):
                    raise RuntimeError("Cannot connect " + entry["class"] + "." + pin)
        for name, ref in graph["properties"].items():
            if not lib.connect_material_property(nodes[ref[0]], ref[1], outputs[name]):
                raise RuntimeError("Cannot connect material property: " + name)
        return nodes

    # Transient preflight catches unavailable properties/pins without erasing an asset.
    scratch = unreal.Material()
    try:
        scratch_nodes = populate(scratch)
    finally:
        lib.delete_all_material_expressions(scratch)
    if target is None:
        folder, name = path.rsplit("/", 1)
        if not assets.does_directory_exist(folder) and not assets.make_directory(folder):
            raise RuntimeError("Cannot create destination: " + folder)
        target = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
        if target is None:
            raise RuntimeError("Cannot create generated master: " + path)
    # Explicit rebuild, or creation of a missing master during the first mesh Push.
    with unreal.ScopedEditorTransaction("Modern Send2UE: rebuild generated material"):
        lib.delete_all_material_expressions(target)
        target_nodes = populate(target)
        assets.set_metadata_tag(target, "ModernSend2UE.GraphOwner", owner)
        lib.layout_material_expressions(target)
        lib.recompile_material(target)
    if not assets.save_loaded_asset(target, only_if_is_dirty=False):
        raise RuntimeError("Graph rebuilt but material save failed: " + path)
    for warning in graph.get("warnings", []):
        unreal.log_warning("Modern Send2UE graph: " + warning)
    return target

'''
