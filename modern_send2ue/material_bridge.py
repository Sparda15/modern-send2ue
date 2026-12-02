# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender-side instance snapshots, merge state and conflict resolution."""
import copy
import json
from .material_sync import _S2U_KINDS, _s2u_merge, _s2u_same, _s2u_state, _s2u_package, _s2u_dirty
from .ue_materials import asset_path, validate_parameter


def local_snapshot(settings):
    result = {kind: {} for kind in _S2U_KINDS}
    result["overrides"] = {kind: [] for kind in _S2U_KINDS}
    for item in settings.parameters:
        value = getattr(item, item.kind)
        if item.kind == "vector":
            value = list(value)
        elif item.kind == "texture" and value:
            value = asset_path(value)
        validate_parameter(item.kind, item.name, value, allow_empty=True)
        result[item.kind][item.name] = value
        if item.override:
            result["overrides"][item.kind].append(item.name)
    return result


def get_baseline(settings, path=None):
    path = path or settings.instance_path
    return json.loads(settings.sync_cache or "{}").get(_s2u_package(path)) if path else None


def save_baseline(settings, snapshot):
    cache = json.loads(settings.sync_cache or "{}")
    cache[_s2u_package(snapshot["path"])] = snapshot
    settings.sync_cache = json.dumps(cache, allow_nan=False)


def require_resolved(settings):
    if settings.sync_conflicts:
        raise ValueError("Resolve material conflicts in Settings > Materials before sending")


def target_local(settings, baseline):
    """For shared materials, propagate edits, not another instance's untouched values."""
    require_resolved(settings)
    local = local_snapshot(settings)
    active = get_baseline(settings, settings.panel_instance_path)
    if not baseline or not active:
        return local
    result = copy.deepcopy(baseline)
    for kind in _S2U_KINDS:
        for name in set(active[kind]) | set(local[kind]):
            before, after = _s2u_state(active, kind, name), _s2u_state(local, kind, name)
            if _s2u_same(before, after):
                continue
            if name in result["overrides"][kind]:
                result["overrides"][kind].remove(name)
            if after is None:
                result[kind].pop(name, None)
            else:
                result[kind][name] = after[1]
                if after[0]:
                    result["overrides"][kind].append(name)
    return result


def replace_parameters(settings, snapshot):
    mappings = {(item.kind, item.name): item.preview_socket for item in settings.parameters}
    settings.preview_suspended = True
    try:
        settings.parameters.clear()
        for kind in _S2U_KINDS:
            for name, value in sorted(snapshot[kind].items()):
                item = settings.parameters.add()
                item.name, item.kind = name, kind
                setattr(item, kind, value)
                item.override = name in snapshot.get("overrides", {}).get(kind, [])
                item.preview_socket = mappings.get((kind, name), "NONE")
        settings.parameter_index = min(settings.parameter_index, max(0, len(settings.parameters) - 1))
    finally:
        settings.preview_suspended = False
    from .material_preview import update_preview
    update_preview(settings.id_data)


def _finish_read(settings, remote, merged):
    save_baseline(settings, remote)
    settings.instance_path = remote["path"]
    settings.panel_instance_path = remote["path"]
    settings.master_path = remote["parent"]
    settings.loaded_master_path = remote["parent"]
    settings.loaded_master_project = remote["project"]
    settings.sync_pending = ""
    settings.sync_conflicts = ""
    replace_parameters(settings, merged)
    pending = _s2u_dirty(remote, merged)
    settings.status = "Instance read; local edits pending" if pending else "Instance parameters synchronized"
    if settings.preview_pending:
        settings.status += "; node edits still need Capture"


def receive_instance(settings, requested_path, remote, *, sent=None, replace=False):
    if _s2u_package(asset_path(settings.instance_path)) != _s2u_package(requested_path):
        raise RuntimeError("Instance target changed while waiting; read the selected target again")
    if _s2u_package(remote["path"]) != _s2u_package(requested_path):
        raise RuntimeError("Unreal returned a different instance; check redirectors and read its current path")
    local = local_snapshot(settings)
    identity_base = get_baseline(settings, requested_path)
    base = sent or identity_base
    panel_base = get_baseline(settings, settings.panel_instance_path)
    switching = bool(settings.panel_instance_path and
                     _s2u_package(settings.panel_instance_path) != _s2u_package(requested_path))
    identity_changed = identity_base and any(identity_base.get(key) != remote.get(key) for key in ("project", "parent", "owner"))
    if replace:
        _finish_read(settings, remote, remote)
        return
    if switching or identity_changed:
        if panel_base and _s2u_dirty(panel_base, local):
            settings.sync_pending = json.dumps(remote)
            settings.sync_conflicts = "@target: target/project/parent changed with local edits pending"
            settings.status = "Target changed; choose which values to retain"
            return
        _finish_read(settings, remote, remote)
        return
    if base is None:
        # First read: explicit Blender overrides are considered local edits.
        base = copy.deepcopy(local)
        base["overrides"] = {kind: [] for kind in _S2U_KINDS}
    merged, conflicts = _s2u_merge(base, local, remote)
    if conflicts:
        replace_parameters(settings, merged)
        settings.sync_pending = json.dumps(remote, allow_nan=False)
        settings.sync_conflicts = "\n".join(conflicts)
        settings.status = f"{len(conflicts)} parameter conflict(s); choose Unreal or Blender values"
        return
    _finish_read(settings, remote, merged)


def resolve_conflicts(settings, use_unreal):
    if not settings.sync_pending:
        raise ValueError("No pending material conflicts")
    remote = json.loads(settings.sync_pending)
    if _s2u_package(asset_path(settings.instance_path)) != _s2u_package(remote["path"]):
        raise ValueError("Instance target changed; restore the conflicted path or Read the new target before resolving")
    merged = local_snapshot(settings)
    if settings.sync_conflicts.startswith("@target"):
        if not use_unreal:
            raise ValueError("For a changed project/parent/target, use Unreal values and reapply your edits explicitly")
        merged = remote
    elif use_unreal:
        for key in settings.sync_conflicts.splitlines():
            kind, name = key.split(":", 1)
            if name in merged["overrides"][kind]:
                merged["overrides"][kind].remove(name)
            if name in remote[kind]:
                merged[kind][name] = remote[kind][name]
                if name in remote["overrides"][kind]:
                    merged["overrides"][kind].append(name)
            else:
                merged[kind].pop(name, None)
    _finish_read(settings, remote, merged)


def accept_import_snapshot(settings, remote, sent):
    if not settings.instance_path:
        settings.instance_path = remote["path"]
    if _s2u_package(settings.instance_path) == _s2u_package(remote["path"]):
        receive_instance(settings, remote["path"], remote, sent=sent)
    else:
        save_baseline(settings, remote)
