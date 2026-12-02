# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Blender operations are deliberately restricted to the main thread."""
from dataclasses import dataclass
from pathlib import Path
import shutil
import uuid
import threading
import json
import struct


@dataclass
class Export:
    directory: Path
    path: Path
    keep_source: bool = False
    warnings: tuple = ()
    material_names: tuple = ()

    def cleanup(self):
        shutil.rmtree(self.directory)


def create_export_directory(cache_root):
    """Inherit Windows parent ACLs instead of mkdtemp's protected 0700 ACL.

    mkdir is exclusive: never reuse or modify an existing export directory.
    The user's cache directory controls access; no ACLs are broadened here.
    """
    root = Path(cache_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for _ in range(10):
        directory = root / ("send_" + uuid.uuid4().hex)
        try:
            directory.mkdir()
        except FileExistsError:
            continue
        return directory
    raise FileExistsError("Cannot allocate a unique export directory")


def export_collection(context, collection_name="Export", kind="STATIC", cache_root=None,
                      *, morphs=True, animations="ACTIVE_ACTIONS", output_name=None,
                      allow_weight_reduction=False, group_objects=None, animation_prefix=None,
                      check_materials=True):
    import bpy
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("bpy export must run on the main thread")
    if context.mode != "OBJECT":
        raise RuntimeError("Switch to Object Mode before exporting")
    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        raise ValueError("Create an Export collection and add your meshes")
    if group_objects is not None:
        # Dependencies were resolved by planning; do not pull other rigs into this GLB.
        objects = set(group_objects)
    else:
        objects = set(obj for obj in collection.all_objects if obj.type in {"MESH", "ARMATURE", "EMPTY"})
        for obj in tuple(objects):
            if obj.type == "MESH":
                rig = obj.find_armature()
                if rig:
                    objects.add(rig)
            parent = obj.parent
            while parent:
                objects.add(parent)
                parent = parent.parent
    if not any(obj.type == "MESH" for obj in objects):
        raise ValueError("Export collection must contain a mesh (also for animation export)")
    bound_meshes = [obj for obj in objects if obj.type == "MESH" and obj.find_armature()]
    if kind == "STATIC" and bound_meshes:
        raise ValueError("Rigged mesh detected: choose Skeletal + animations in Asset type")
    if kind != "STATIC" and not bound_meshes:
        raise ValueError("No mesh bound to an armature: check Armature modifier and vertex weights")
    warnings = []
    if kind != "STATIC":
        from .validation import validate_rigs
        warnings = validate_rigs(bound_meshes, allow_weight_reduction=allow_weight_reduction)
    if check_materials:
        from .materials import inspect_materials
        warnings.extend(inspect_materials(objects).warnings)
    if kind != "STATIC" and not any(obj.type == "ARMATURE" for obj in objects):
        raise ValueError("Skeletal/animation export requires an armature")
    if any(obj.name not in context.view_layer.objects or not obj.visible_get() for obj in objects):
        raise ValueError("All export objects and dependencies must be visible in the active view layer")
    if animations not in {"NONE", "ACTIVE_ACTIONS", "NLA_TRACKS"}:
        raise ValueError("Unknown animation export mode")
    if kind == "ANIMATION" and animations == "NONE":
        raise ValueError("Choose active actions or NLA tracks for animation-only export")
    kwargs = dict(export_format="GLB", use_selection=True, export_animations=kind != "STATIC" and animations != "NONE",
                  export_skins=kind != "STATIC", export_materials="EXPORT",
                  export_image_format="AUTO", export_keep_originals=False,
                  export_yup=True, export_force_sampling=True, export_apply=False,
                  use_active_scene=True,
                  export_morph=morphs and kind != "STATIC", export_morph_animation=morphs,
                  export_rest_position_armature=True, export_current_frame=False)
    if kind != "STATIC":
        kwargs.update(export_influence_nb=4, export_all_influences=False)
    if kind != "STATIC" and animations != "NONE":
        kwargs["export_animation_mode"] = animations
    properties = bpy.ops.export_scene.gltf.get_rna_type().properties
    missing = set(kwargs) - set(properties.keys())
    if missing:
        raise RuntimeError("Incompatible glTF exporter; missing RNA properties: " + str(sorted(missing)))
    if cache_root is None:
        cache_root = bpy.utils.user_resource("DATAFILES", path="modern_send2ue/exports", create=True)
    if not cache_root:
        raise RuntimeError("Cannot locate export cache; set Source cache folder in Settings")
    filename = {"STATIC": "Export.glb", "SKELETAL": "Export_Skeletal.glb",
                "ANIMATION": "Export_Animation.glb"}[kind]
    if output_name is not None:
        from .naming import asset_name
        filename = asset_name(output_name, "") + ".glb"
    directory = create_export_directory(cache_root)
    export = Export(directory, directory / filename)
    export.warnings = tuple(warnings)
    selected = list(context.selected_objects)
    active = context.view_layer.objects.active
    try:
        for obj in selected:
            obj.select_set(False)
        for obj in objects:
            obj.select_set(True)
        context.view_layer.objects.active = next(obj for obj in objects if obj.type == "MESH")
        with context.temp_override(selected_objects=list(objects), selected_editable_objects=list(objects),
                                   active_object=context.view_layer.objects.active,
                                   object=context.view_layer.objects.active):
            result = bpy.ops.export_scene.gltf(filepath=str(export.path), check_existing=False, **kwargs)
        if "FINISHED" not in result or not export.path.is_file():
            raise RuntimeError("GLB export did not finish")
        with export.path.open("rb") as stream:
            if stream.read(4) != b"glTF":
                raise RuntimeError("Export did not produce a valid GLB header")
            stream.seek(12)
            length, chunk_type = struct.unpack("<II", stream.read(8))
            if chunk_type != 0x4E4F534A:
                raise RuntimeError("Missing GLB JSON chunk")
            document = json.loads(stream.read(length))
        export.material_names = tuple(mat.get("name", "") for mat in document.get("materials", []))
        if kind != "STATIC":
            if not document.get("skins") or not any("skin" in n for n in document.get("nodes", [])):
                raise RuntimeError("GLB contains no skin: check Armature modifier, deform bones and weights")
            if kind == "ANIMATION" and not document.get("animations"):
                raise RuntimeError("GLB contains no animation: assign a keyed action to the armature")
        if animation_prefix and document.get("animations"):
            _namespace_animations(export.path, document, length, animation_prefix)
        print(f"Modern Send2UE source ready: {export.path} ({export.path.stat().st_size} bytes)")
        return export
    except Exception:
        export.cleanup()
        raise
    finally:
        for obj in objects:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = active


def _namespace_animations(path, document, old_json_length, prefix):
    """Rename exported clips only; stream the untouched BIN chunk without duplicating it in RAM."""
    from .naming import asset_name, source_name
    names = set()
    for index, clip in enumerate(document["animations"]):
        base = source_name(clip.get("name", f"Animation_{index + 1}"))
        name = asset_name(base, prefix + "_")
        if name.casefold() in names:
            raise ValueError(f"Animation name collision after normalization: {name}")
        names.add(name.casefold())
        clip["name"] = name
    encoded = json.dumps(document, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    encoded += b" " * (-len(encoded) % 4)
    size = path.stat().st_size - old_json_length + len(encoded)
    temporary = path.with_suffix(".rewrite")
    with path.open("rb") as source, temporary.open("wb") as target:
        target.write(struct.pack("<4sII", b"glTF", 2, size))
        target.write(struct.pack("<II", len(encoded), 0x4E4F534A))
        target.write(encoded)
        source.seek(20 + old_json_length)
        shutil.copyfileobj(source, target, length=1024 * 1024)
    temporary.replace(path)
