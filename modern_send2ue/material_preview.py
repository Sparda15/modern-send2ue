# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Explicit PBR parameter preview; never replaces links or copies Unreal graphs."""
import json
from .material_sync import _s2u_equal


def _value(socket):
    value = socket.default_value
    return list(value) if hasattr(value, "__len__") else value


def parameter_changed(self, context):
    material = self.id_data
    if hasattr(material, "modern_send2ue") and not material.modern_send2ue.preview_suspended:
        update_preview(material)


def _exposed_values(tree, settings):
    """Match named Value/RGB nodes to parameters; never infer names from labels."""
    parameters = {(p.kind, p.name.casefold()): p for p in settings.parameters}
    if tree:
        for node in tree.nodes:
            kind = {"ShaderNodeValue": "scalar", "ShaderNodeRGB": "vector"}.get(node.bl_idname)
            config = getattr(node, "modern_send2ue", None)
            item = parameters.get((kind, config.parameter.strip().casefold())) if config else None
            if item:
                yield node, item


def update_preview(material, *, accept_node_edits=False):
    settings = material.modern_send2ue
    if settings.preview_suspended:
        return
    tree = material.node_tree
    backups = json.loads(settings.preview_backup or "{}")
    wanted, messages = {}, []
    pending = False
    if settings.preview_enabled and tree:
        for value_node, item in _exposed_values(tree, settings):
            key = json.dumps([value_node.name, "OUTPUT", value_node.outputs[0].name])
            wanted[key] = (value_node.outputs[0], list(item.vector) if item.kind == "vector" else item.scalar)
        outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
        output = next((n for n in outputs if n.target == "ALL"), outputs[0] if outputs else None)
        link = next(iter(output.inputs["Surface"].links), None) if output else None
        node = link.from_node if link and link.from_node.type == "BSDF_PRINCIPLED" else None
        if node is None:
            messages.append("Preview needs Principled directly connected to the active Material Output")
        else:
            duplicates = set()
            for item in settings.parameters:
                if item.preview_socket == "NONE":
                    continue
                socket = node.inputs.get(item.preview_socket)
                color = item.preview_socket in {"Base Color", "Emission Color"}
                if socket is None or (item.kind != ("vector" if color else "scalar")):
                    messages.append(item.name + ": incompatible preview mapping")
                    continue
                if socket.is_linked:
                    messages.append(item.preview_socket + ": input is linked; left unchanged")
                    continue
                key = json.dumps([node.name, item.preview_socket])
                if key in wanted or key in duplicates:
                    duplicates.add(key)
                    wanted.pop(key, None)
                    messages.append(item.preview_socket + ": several parameters map to this input")
                    continue
                wanted[key] = (socket, list(item.vector) if color else item.scalar)
    # Restore only values still equal to the last preview write; preserve artist edits.
    for key in list(backups):
        if key in wanted:
            continue
        parts = json.loads(key)
        node_name, socket_name = parts[0], parts[-1]
        node = tree.nodes.get(node_name) if tree else None
        socket = (node.outputs if len(parts) == 3 else node.inputs).get(socket_name) if node else None
        backup = backups.pop(key)
        if socket is not None and (socket.is_output or not socket.is_linked) and _s2u_equal(_value(socket), backup["applied"]):
            socket.default_value = backup["before"]
    for key, (socket, value) in wanted.items():
        backup = backups.get(key)
        if backup and not accept_node_edits and not _s2u_equal(_value(socket), backup["applied"]):
            messages.append(socket.node.name + "/" + socket.name + ": node edit preserved; use Capture before Send")
            pending = True
            continue
        if key not in backups:
            backups[key] = {"before": _value(socket)}
        socket.default_value = value
        backups[key]["applied"] = _value(socket)
    settings.preview_backup = json.dumps(backups)
    settings.preview_pending = pending
    settings.preview_status = "; ".join(dict.fromkeys(messages)) or (
        f"PBR preview: {len(wanted)} mapped input(s)" if settings.preview_enabled else "PBR preview disabled")


def capture_preview(material):
    settings = material.modern_send2ue
    tree = material.node_tree
    if tree is None:
        raise ValueError("Material has no node tree")
    outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
    output = next((n for n in outputs if n.target == "ALL"), outputs[0] if outputs else None)
    link = next(iter(output.inputs["Surface"].links), None) if output else None
    node = link.from_node if link and link.from_node.type == "BSDF_PRINCIPLED" else None
    if node is None:
        raise ValueError("Capture needs Principled directly connected to the active output")
    backups = json.loads(settings.preview_backup or "{}")
    changes = [(item, value_node.outputs[0]) for value_node, item in _exposed_values(tree, settings)]
    mapped = set()
    for item in settings.parameters:
        if item.preview_socket == "NONE":
            continue
        socket = node.inputs.get(item.preview_socket)
        color = item.preview_socket in {"Base Color", "Emission Color"}
        if socket is not None and not socket.is_linked and item.kind == ("vector" if color else "scalar"):
            if item.preview_socket in mapped:
                raise ValueError("Several parameters map to the same preview input: " + item.preview_socket)
            mapped.add(item.preview_socket)
            changes.append((item, socket))
    unique = {}
    for item, socket in changes:
        value = _value(socket)
        key = (item.kind, item.name.casefold())
        if key in unique and not _s2u_equal(unique[key][1], value):
            raise ValueError("Several preview sources disagree for parameter: " + item.name)
        unique[key] = (item, value)
    edited = set()
    for item, socket in changes:
        key = json.dumps([socket.node.name, "OUTPUT", socket.name] if socket.is_output else [socket.node.name, socket.name])
        previous = backups[key]["applied"] if key in backups else getattr(item, item.kind)
        if not _s2u_equal(_value(socket), previous):
            edited.add((item.kind, item.name.casefold()))
    changes = [pair for key, pair in unique.items() if key in edited]
    settings.preview_suspended = True
    try:
        for item, value in changes:
            setattr(item, item.kind, value)
            item.override = True
    finally:
        settings.preview_suspended = False
    update_preview(material, accept_node_edits=True)
    return len(changes)
