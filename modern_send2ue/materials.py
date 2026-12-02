# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Read-only diagnostics for a deliberately small Principled/glTF material profile.

Visits assigned material slots and connected nodes, not vertices or pixel buffers.
An unfamiliar graph is a warning, not a claim that Blender cannot export it.
"""
from dataclasses import dataclass
from pathlib import Path


def material_workflow(settings):
    return getattr(settings, "workflow", "MASTER" if settings.enabled else "BLENDER")


def external_materials_only(objects):
    slots = [slot for obj in objects if obj.type == "MESH" for slot in obj.material_slots]
    return bool(slots) and all(slot.material and material_workflow(slot.material.modern_send2ue) != "BLENDER" for slot in slots)


def generated_source(material):
    """Resolve one explicit Blender master; do not infer dependencies from names."""
    settings = material.modern_send2ue
    source = settings.graph_source if settings.graph_instances else None
    if source is None:
        return material
    source_settings = source.modern_send2ue
    if source == material or (source_settings.graph_instances and source_settings.graph_source):
        raise ValueError(material.name + ": choose the original master material, not itself or another instance")
    if material_workflow(source_settings) != "GRAPH":
        raise ValueError(source.name + ": shared master source must use Create material from Blender graph")
    return source


def master_bindings(objects, group_name, destination="", *, graph_cache=None):
    from .naming import asset_name, source_name
    from .ue_materials import asset_path, validate_parameter
    from .material_bridge import get_baseline, target_local, require_resolved
    graph_cache = {} if graph_cache is None else graph_cache
    materials = {slot.material for obj in objects if obj.type == "MESH"
                 for slot in obj.material_slots if slot.material}
    bindings, names = [], set()
    for material in sorted(materials, key=lambda mat: mat.name):
        settings = material.modern_send2ue
        mode = material_workflow(settings)
        if mode == "BLENDER":
            continue
        normalized = source_name(material.name)
        if normalized.casefold() in names:
            raise ValueError("Custom material name collision: " + material.name)
        names.add(normalized.casefold())
        if mode == "EXISTING":
            path = asset_path(settings.existing_path)
            if path.split(".")[0].casefold() != settings.verified_existing_path.split(".")[0].casefold():
                raise ValueError(material.name + ": verify the existing Unreal asset before Push")
            bindings.append(dict(source=material.name, slot_names=[material.name, source_name(material.name)],
                                 mode="EXISTING", asset=path, project=settings.existing_project))
            continue
        require_resolved(settings)
        generated = mode == "GRAPH"
        graph = None
        if generated:
            from .material_graph import parse_material
            source = generated_source(material)
            master = asset_path(source.modern_send2ue.graph_path or destination + "/" + asset_name(source_name(source.name), "M_"))
            if not master.startswith("/Game/"):
                raise ValueError("Generated materials must be under /Game")
            if source not in graph_cache:
                graph_cache[source] = parse_material(source)
            graph = graph_cache[source]
            if not settings.graph_instances:
                bindings.append(dict(source=material.name, slot_names=[material.name, source_name(material.name)],
                                     mode="GRAPH_MATERIAL", asset=master, graph=graph, graph_owner=source.name))
                continue
        else:
            master = asset_path(settings.master_path)
        if not generated and settings.loaded_master_path.split(".")[0].casefold() != master.split(".")[0].casefold():
            raise ValueError(f"{material.name}: load the master's parameters from Unreal before Push")
        binding = dict(source=material.name, slot_names=list({material.name, normalized}), master=master,
                       instance=asset_name(normalized, "MI_" + group_name + "_"),
                       owner=group_name + "|" + material.name, scalar={}, vector={}, texture={})
        if generated:
            binding.update(mode="GRAPH_INSTANCE", graph=graph, graph_owner=source.name)
        else:
            project = settings.loaded_master_project
            previous = get_baseline(settings, settings.panel_instance_path) if settings.panel_instance_path else None
            if not project and previous and previous.get("parent", "").split(".")[0].casefold() == master.split(".")[0].casefold():
                project = previous.get("project", "")
            if not project:
                raise ValueError(material.name + ": Load master parameters or Read instance to verify its Unreal project before Push")
            binding["project"] = project
        for parameter in settings.parameters:
            if not parameter.override:
                continue
            value = getattr(parameter, parameter.kind)
            if parameter.kind == "vector":
                value = list(value)
            elif parameter.kind == "texture":
                value = asset_path(value)
            validate_parameter(parameter.kind, parameter.name, value)
            binding[parameter.kind][parameter.name] = value
        path = destination + "/" + binding["instance"] if destination else ""
        binding["baseline"] = get_baseline(settings, path) if path else None
        binding["local"] = target_local(settings, binding["baseline"])
        bindings.append(binding)
    return bindings


def apply_master_result(settings, requested_path, result):
    """Keep artist overrides when refreshing the same master; inherit new parameters."""
    from .ue_materials import asset_path
    if asset_path(settings.master_path) != requested_path:
        raise RuntimeError("Master path changed while reading Unreal; load parameters again")
    from .material_bridge import get_baseline, require_resolved
    require_resolved(settings)
    if settings.panel_instance_path and get_baseline(settings, settings.panel_instance_path):
        raise RuntimeError("An instance is linked: use Read instance to refresh its values and inherited defaults")
    previous = {}
    if (settings.loaded_master_project and settings.loaded_master_project != result["project"]
            and any(item.override for item in settings.parameters)):
        raise ValueError("Master project changed with local overrides; uncheck overrides or use a separate Blender material")
    if settings.loaded_master_path == requested_path:
        for item in settings.parameters:
            if item.override:
                value = getattr(item, item.kind)
                previous[(item.kind, item.name)] = tuple(value) if item.kind == "vector" else value
    from .material_bridge import replace_parameters
    import copy
    snapshot = copy.deepcopy(result)
    snapshot["overrides"] = {kind: [] for kind in ("scalar", "vector", "texture")}
    for kind, values in ((k, snapshot[k]) for k in snapshot["overrides"]):
        for name in values:
            if (kind, name) in previous:
                snapshot[kind][name] = previous[(kind, name)]
                snapshot["overrides"][kind].append(name)
    replace_parameters(settings, snapshot)
    settings.loaded_master_path = requested_path
    settings.loaded_master_project = result["project"]
    settings.parameter_index = 0
    settings.status = f"{len(settings.parameters)} parameters; {len(result.get('static_switches', []))} static switches inherited"


@dataclass(frozen=True)
class MaterialReport:
    materials: int
    images: int
    warnings: tuple

    @property
    def summary(self):
        return f"Materials: {self.materials}; images: {self.images}; warnings: {len(self.warnings)}"


def inspect_materials(objects):
    """Inspect each assigned material once, with mesh-specific UV checks afterward."""
    assigned = {}
    for obj in objects:
        if obj.type == "MESH":
            for slot in obj.material_slots:
                if slot.material:
                    assigned.setdefault(slot.material, set()).add(obj)
    warnings, images = [], set()
    for material, meshes in sorted(assigned.items(), key=lambda item: item[0].name):
        settings = getattr(material, "modern_send2ue", None)
        if settings and material_workflow(settings) != "BLENDER":
            # The assigned result is an Unreal master, not the glTF fallback graph.
            # Binding validation checks paths/parameters separately before import.
            continue
        scan = _MaterialScan(material, warnings, images)
        scan.inspect()
        for mesh in sorted(meshes, key=lambda obj: obj.name):
            for uv in sorted(scan.uv_maps):
                if not mesh.data.uv_layers or (uv and uv not in mesh.data.uv_layers):
                    scan.warn("UV_MISSING", "UV", f"{mesh.name}: missing UV map {uv or '(active render UV)'}")
    return MaterialReport(len(assigned), len(images), tuple(dict.fromkeys(warnings)))


class _MaterialScan:
    def __init__(self, material, warnings, images):
        self.material = material
        self.warnings = warnings
        self.images = images
        self.uv_maps = set()
        self.checked_images = set()
        self.checked_vectors = set()
        self.links = {}
        if material.node_tree:
            for link in material.node_tree.links:
                if link.is_valid and not getattr(link, "is_muted", False):
                    self.links[link.to_socket.as_pointer()] = link.from_socket

    def warn(self, code, channel, text):
        self.warnings.append(f"[{code}] {self.material.name} / {channel}: {text}")

    def source(self, socket):
        if socket is None:
            return None
        source = self.links.get(socket.as_pointer())
        seen = set()
        while source and source.node.type == "REROUTE":
            if source.as_pointer() in seen:
                return None
            seen.add(source.as_pointer())
            source = self.links.get(source.node.inputs[0].as_pointer())
        return source

    def inspect(self):
        tree = self.material.node_tree
        if tree is None:
            self.warn("GRAPH_PROFILE", "Surface", "no node tree; use a Principled BSDF material for predictable PBR export")
            return
        outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
        outputs.sort(key=lambda node: (node.target != "ALL", node.name))
        if not outputs:
            self.warn("OUTPUT_MISSING", "Surface", "no active Material Output")
            return
        output = outputs[0]
        source = self.source(output.inputs.get("Surface"))
        if not source:
            self.warn("OUTPUT_MISSING", "Surface", "active Material Output has no Surface connection")
            return
        if output.target != "ALL":
            self.warn("GRAPH_PROFILE", "Surface", "engine-specific output; verify the exported material")
        for channel in ("Volume", "Displacement"):
            if self.source(output.inputs.get(channel)):
                self.warn("GRAPH_PROFILE", channel, "outside the checked PBR profile; not baked automatically")
        if source.node.type != "BSDF_PRINCIPLED":
            self.warn("GRAPH_PROFILE", "Surface", "expected a single Principled BSDF; shader mixes/groups are not certified")
            self.channel(output.inputs["Surface"], "Surface", "unknown")
            return
        bsdf = source.node
        if bsdf.mute:
            self.warn("GRAPH_PROFILE", "Surface", "muted Principled node; verify the exported material")
        channels = {"Base Color": "color", "Metallic": "data", "Roughness": "data",
                    "Normal": "normal", "Emission Color": "color", "Emission Strength": "scalar", "Alpha": "alpha"}
        for channel, role in channels.items():
            socket = bsdf.inputs.get(channel)
            if role == "normal" and self.source(socket) and self.source(socket).node.type != "NORMAL_MAP":
                self.warn("NORMAL_CHAIN", channel, "use Image Texture -> Normal Map (Tangent) -> Principled Normal")
            self.channel(socket, channel, role)
        # These lobes may export as extensions, but are outside this tested core.
        for channel in ("Transmission Weight", "Coat Weight", "Sheen Weight", "Subsurface Weight",
                        "Anisotropic", "Thin Film Thickness", "Diffuse Roughness"):
            socket = bsdf.inputs.get(channel)
            if socket and (self.source(socket) or abs(socket.default_value) > 1e-6):
                self.warn("EXTENDED_PBR", channel, "outside the checked core; verify glTF extension support in Unreal")
                self.channel(socket, channel, "unknown")

    def channel(self, socket, channel, role):
        pending = [self.source(socket)]
        visited = set()
        while pending:
            source = pending.pop()
            if source is None:
                continue
            node = source.node
            if node.as_pointer() in visited:
                continue
            visited.add(node.as_pointer())
            if node.mute:
                self.warn("GRAPH_PROFILE", channel, f"muted node '{node.name}'; bypass is not inspected")
                continue
            if node.type == "TEX_IMAGE":
                self.image(node, source.name, channel, role)
                continue
            if node.type in {"RGB", "VALUE"}:
                continue
            if node.type == "NORMAL_MAP" and role == "normal":
                if node.space != "TANGENT":
                    self.warn("NORMAL_SPACE", channel, f"'{node.name}' must use Tangent Space")
                if node.uv_map:
                    self.uv_maps.add(node.uv_map)
                if self.source(node.inputs.get("Strength")):
                    self.warn("GRAPH_PROFILE", channel, "linked Normal Map strength is outside the checked profile")
                pending.append(self.source(node.inputs.get("Color")))
                continue
            if node.type == "SEPARATE_COLOR" and node.mode == "RGB" and role in {"data", "alpha"}:
                pending.append(self.source(node.inputs.get("Color")))
                continue
            operation = getattr(node, "operation", getattr(node, "mode", ""))
            self.warn("GRAPH_PROFILE", channel, f"'{node.name}' ({node.bl_idname} {operation}) is outside the checked profile; simplify/bake or verify the result")
            # Groups need socket mapping into their inner trees; do not inspect unused internals.
            if node.type != "GROUP":
                pending.extend(self.source(input_socket) for input_socket in node.inputs)

    def image(self, node, output, channel, role):
        image = node.image
        if image is None:
            self.warn("IMAGE_MISSING", channel, f"Image Texture '{node.name}' has no image assigned")
            return
        self.images.add(image)
        if image not in self.checked_images:
            self.checked_images.add(image)
            if image.source not in {"FILE", "GENERATED"}:
                self.warn("IMAGE_SOURCE", channel, f"'{image.name}': {image.source} needs a separate workflow (UDIM/movie/sequence)")
            elif image.source == "FILE" and not image.packed_files:
                import bpy
                path = bpy.path.abspath(image.filepath, library=image.library)
                try:
                    readable_path = bool(path) and Path(path).is_file()
                except OSError:
                    readable_path = False
                if not readable_path:
                    suffix = "loaded pixels may still export; pack or restore the source" if image.has_data else "no loaded pixels; restore or pack the image"
                    self.warn("IMAGE_MISSING", channel, f"'{image.name}': source file missing/inaccessible; {suffix}")
            if image.is_float:
                self.warn("IMAGE_RANGE", channel, f"'{image.name}': float/HDR image; PNG/JPEG export does not guarantee its range/precision")
        if output != "Alpha":
            is_data = image.colorspace_settings.is_data
            if role in {"data", "normal"} and not is_data:
                self.warn("COLOR_SPACE", channel, f"'{image.name}': use Non-Color for data/normal maps")
            elif role == "color" and is_data:
                self.warn("COLOR_SPACE", channel, f"'{image.name}': Non-Color is assigned to a color channel; check the intended color space")
        if role == "scalar":
            self.warn("GRAPH_PROFILE", channel, "textured emission strength is outside the checked profile; use a scalar strength")
        if node.projection != "FLAT":
            self.warn("UV_PROFILE", channel, f"'{node.name}': {node.projection} projection needs baking or independent verification")
        if node.extension not in {"REPEAT", "EXTEND", "MIRROR"}:
            self.warn("UV_PROFILE", channel, f"'{node.name}': {node.extension} wrapping is outside the checked profile")
        self.vector(node, channel)

    def vector(self, texture, channel):
        if texture in self.checked_vectors:
            return
        self.checked_vectors.add(texture)
        source = self.source(texture.inputs.get("Vector"))
        if source is None:
            self.uv_maps.add("")  # Unlinked Image Texture uses the render UV map.
            return
        seen = set()
        mappings = 0
        while source and source.node.as_pointer() not in seen:
            node = source.node
            seen.add(node.as_pointer())
            if node.type == "UVMAP":
                self.uv_maps.add(node.uv_map)
                return
            if node.type == "TEX_COORD" and source.name == "UV":
                self.uv_maps.add("")
                return
            if node.type == "MAPPING":
                mappings += 1
                if node.vector_type != "POINT" or mappings > 1:
                    self.warn("UV_PROFILE", channel, "only a single Mapping node in Point mode is checked")
                if any(self.source(node.inputs.get(name)) for name in ("Location", "Rotation", "Scale")):
                    self.warn("UV_PROFILE", channel, "linked Mapping parameters are outside the checked profile")
                rotation = node.inputs["Rotation"].default_value
                if abs(rotation.x) > 1e-6 or abs(rotation.y) > 1e-6:
                    self.warn("UV_PROFILE", channel, "Mapping X/Y rotation is not a simple 2D UV transform")
                source = self.source(node.inputs.get("Vector"))
                continue
            self.warn("UV_PROFILE", channel, f"'{node.name}' output {source.name}: use UV coordinates or bake the mapping")
            return
        self.warn("UV_PROFILE", channel, "Mapping has no connected UV source, or its vector chain is cyclic")
