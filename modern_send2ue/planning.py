# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Plan independent exports without changing objects, weights or selection."""
from dataclasses import dataclass
from .naming import asset_name, source_name


@dataclass(frozen=True)
class ExportGroup:
    label: str
    name: str
    objects: tuple
    rig: object = None
    skeleton: str = ""


def bound_rig(mesh):
    modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE" and m.object]
    rigs = {m.object for m in modifiers}
    if len(rigs) > 1:
        raise ValueError(f"{mesh.name}: multiple Armature targets; export requires one rig per mesh")
    rig = mesh.find_armature()
    if rigs and rig not in rigs:
        raise ValueError(f"{mesh.name}: Armature modifier and parent disagree")
    return rig


def _dependencies(meshes, rig):
    objects = set(meshes)
    if rig:
        objects.add(rig)
    # Include transform parents, but never silently pull another mesh/rig into a group.
    for obj in tuple(objects):
        parent = obj.parent
        while parent:
            if parent not in objects and parent.type != "EMPTY":
                raise ValueError(f"{obj.name}: parent {parent.name} is outside its export group; "
                                 "use an Empty parent or include meshes bound to the same rig")
            objects.add(parent)
            parent = parent.parent
    return tuple(sorted(objects, key=lambda obj: obj.name))


def plan_exports(context, settings):
    """One group per rig, or per unrigged mesh. Reject ambiguous destinations early."""
    import bpy
    if context.mode != "OBJECT":
        raise ValueError("Switch to Object Mode before exporting")
    collection = bpy.data.collections.get(settings.collection)
    if collection is None or collection not in [context.scene.collection, *context.scene.collection.children_recursive]:
        raise ValueError("Export collection must belong to the active scene")
    meshes = sorted((obj for obj in collection.all_objects if obj.type == "MESH"), key=lambda obj: obj.name)
    if not meshes:
        raise ValueError("Export collection must contain meshes (also for animation export)")
    grouped = {}
    skipped = []
    for mesh in meshes:
        rig = bound_rig(mesh)
        if settings.kind == "STATIC":
            if rig:
                skipped.append(mesh.name)
                continue
            grouped[mesh] = [mesh]
        elif rig:
            grouped.setdefault(rig, []).append(mesh)
        else:
            skipped.append(mesh.name)
    if not grouped:
        raise ValueError("No meshes match Asset type; check Armature modifiers and the Export collection")
    if settings.naming_mode == "LEGACY" and settings.kind == "STATIC":
        # Explicit compatibility mode preserves the previous single-file export.
        grouped = {next(iter(grouped)): [obj for parts in grouped.values() for obj in parts]}
    if settings.naming_mode != "AUTO" and len(grouped) > 1:
        raise ValueError("Multiple export groups: choose Naming > Object / Armature names")
    if settings.kind != "STATIC" and len(grouped) > 1 and settings.skeleton.strip():
        raise ValueError("Multiple rigs: clear the global Skeleton path; use each rig's Skeleton override if needed")
    groups, names = [], set()
    warnings = ["Skipped meshes of another asset type: " + ", ".join(skipped)] if skipped else []
    prefix = settings.static_prefix if settings.kind == "STATIC" else settings.skeletal_prefix
    for owner, parts in sorted(grouped.items(), key=lambda item: item[0].name):
        rig = owner if settings.kind != "STATIC" else None
        if settings.naming_mode == "LEGACY":
            name = "Export" if settings.kind == "STATIC" else "Export_Skeletal"
        else:
            base = source_name(owner.name) if settings.naming_mode == "AUTO" else settings.asset_base
            name = asset_name(base, prefix)
        if name.casefold() in names:
            raise ValueError(f"Export name collision: {name}. Rename objects/rigs so their Unreal names are unique")
        names.add(name.casefold())
        objects = _dependencies(parts, rig)
        if any(obj.name not in context.view_layer.objects or not obj.visible_get(view_layer=context.view_layer)
               for obj in objects):
            raise ValueError(f"{owner.name}: all meshes, rig and parents must be visible in the active view layer")
        skeleton = ""
        if rig:
            skeleton = rig.modern_send2ue.skeleton.strip() or settings.skeleton.strip()
        groups.append(ExportGroup(owner.name, name, objects, rig, skeleton))
    return tuple(groups), tuple(warnings)
