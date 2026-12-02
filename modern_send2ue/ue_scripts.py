# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Payload construction is pure Python; unreal is imported only in the editor."""
import json
import re
import math

MARKER = "MODERN_SEND2UE_RESULT:"


def validate_request(source, destination, kind, skeleton, skeleton_mesh=""):
    if not source or not source.lower().endswith((".glb", ".gltf", ".fbx")):
        raise ValueError("Expected an absolute GLB, glTF or FBX source path")
    if not (source.startswith(("/", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", source)):
        raise ValueError("Source must be an absolute path visible to Unreal")
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)*", destination):
        raise ValueError("Destination must be /Game or /Game/Folder (letters, digits, underscores)")
    if kind not in {"STATIC", "SKELETAL", "ANIMATION"}:
        raise ValueError("Unknown asset kind")
    if skeleton_mesh and not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", skeleton_mesh):
        raise ValueError("Skeleton mesh must be a /Game asset path")
    if kind == "ANIMATION" and not (skeleton or skeleton_mesh):
        raise ValueError("Animation-only import requires an existing Skeleton or SkeletalMesh path")


def build_import_script(source, destination="/Game/ModernSend2UE", kind="STATIC", skeleton="", *, rotation=(0, 0, 0),
                        morphs=True, animations="ACTIVE_ACTIONS", skeleton_mesh="", single_group=False,
                        material_bindings=(), external_materials=False, source_material_names=()):
    validate_request(source, destination, kind, skeleton, skeleton_mesh)
    if animations not in {"NONE", "ACTIVE_ACTIONS", "NLA_TRACKS"} or (kind == "ANIMATION" and animations == "NONE"):
        raise ValueError("Select active actions or NLA tracks for animation export")
    if len(rotation) != 3 or any(not math.isfinite(value) or abs(value) > 180 for value in rotation):
        raise ValueError("Rotation must contain roll, pitch, yaw in degrees between -180 and 180")
    request = json.dumps(dict(source=source, destination=destination, kind=kind, skeleton=skeleton,
                             material_bindings=list(material_bindings), external_materials=bool(external_materials),
                             source_material_names=list(source_material_names),
                             skeleton_mesh=skeleton_mesh, single_group=bool(single_group),
                             rotation=dict(zip(("roll", "pitch", "yaw"), rotation)),
                             morphs=bool(morphs), animations=animations))
    helpers = ""
    if material_bindings:
        if kind == "ANIMATION":
            raise ValueError("Master materials apply to mesh imports, not animation-only imports")
        from .ue_materials import APPLY_MASTERS
        helpers = APPLY_MASTERS
        if any(binding.get("mode") in {"GRAPH_MATERIAL", "GRAPH_INSTANCE"} for binding in material_bindings):
            from .ue_graph import GRAPH_SCRIPT
            helpers = GRAPH_SCRIPT + helpers
    return "import json\n_s2u_request = json.loads(" + repr(request) + ")\n" + helpers + _IMPORT_SCRIPT


def parse_import_result(response):
    if not response.get("success"):
        raise RuntimeError("Unreal Python failed: " + str(response))
    for entry in reversed(response.get("output", [])):
        text = entry.get("output", "")
        for line in text.splitlines():
            if line.startswith(MARKER):
                result = json.loads(line[len(MARKER):])
                if result.get("ok") and result.get("assets"):
                    return result
    raise RuntimeError("Unreal did not confirm completed asset import; retain source files")


PROBE_SCRIPT = "import unreal\nprint('Modern Send2UE connected: ' + unreal.SystemLibrary.get_engine_version())"

_IMPORT_SCRIPT = r'''
def _s2u_import(request):
    import os
    import unreal
    source_path = request["source"]
    try:
        with open(source_path, "rb") as source_file:
            header = source_file.read(4)
        if source_path.lower().endswith(".glb") and header != b"glTF":
            raise RuntimeError("Source has an invalid GLB header: " + source_path)
    except OSError as exc:
        import socket
        raise RuntimeError(
            "Cannot read source from Unreal. "
            + "host=" + socket.gethostname() + "; path=" + repr(source_path)
            + "; parent_exists=" + str(os.path.isdir(os.path.dirname(source_path)))
            + "; error=" + str(exc)
            + ". Check Settings > Paths > Source files / cache > Last exported source. "
            + "Both editors must have access to this same path."
        ) from exc
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    source = manager.create_source_data(source_path)
    if not isinstance(source, unreal.InterchangeSourceData):
        raise RuntimeError("Cannot create InterchangeSourceData")
    if not manager.get_translator_for_source_data(source):
        raise RuntimeError("No Interchange translator for this source; check enabled plugins")
    # A missing/unreadable export must not create an otherwise unused master.
    prepared_materials = (_s2u_prepare_masters(request["material_bindings"], request["destination"],
                          () if request["external_materials"] else request["source_material_names"])
                          if request["material_bindings"] else [])
    pipeline = unreal.InterchangeGenericAssetsPipeline()
    if request["external_materials"]:
        if not prepared_materials:
            raise RuntimeError("All materials marked external but no verified bindings were provided")
        material_pipeline = pipeline.get_editor_property("material_pipeline")
        material_pipeline.set_editor_property("import_materials", False)
        material_pipeline.get_editor_property("texture_pipeline").set_editor_property("import_textures", False)
    pipeline.set_editor_property("import_offset_rotation", unreal.Rotator(**request["rotation"]))
    shared = pipeline.get_editor_property("common_skeletal_meshes_and_animations_properties")
    skeleton = None
    existing_mesh = None
    if request["kind"] == "SKELETAL" or (request["kind"] == "ANIMATION" and not request["skeleton"]):
        mesh_path = (request["skeleton_mesh"] or
                     request["destination"] + "/" + os.path.splitext(os.path.basename(source_path))[0])
        if unreal.EditorAssetLibrary.does_asset_exist(mesh_path):
            existing_mesh = unreal.load_asset(mesh_path)
            if not isinstance(existing_mesh, unreal.SkeletalMesh):
                raise RuntimeError("Destination exists but is not a SkeletalMesh: " + mesh_path)
            skeleton = existing_mesh.get_editor_property("skeleton")
        if request["kind"] == "ANIMATION" and not skeleton:
            raise RuntimeError("Push this rig's Skeletal Mesh first, or set its Skeleton override: " + mesh_path)
    if request["skeleton"]:
        skeleton = unreal.load_asset(request["skeleton"])
        if not isinstance(skeleton, unreal.Skeleton):
            raise RuntimeError("Skeleton path does not resolve to a Skeleton asset")
    shared.set_editor_property("skeleton", skeleton)
    shared.set_editor_property("import_only_animations", request["kind"] == "ANIMATION")
    meshes = pipeline.get_editor_property("mesh_pipeline")
    meshes.set_editor_property("import_static_meshes", request["kind"] == "STATIC")
    meshes.set_editor_property("import_skeletal_meshes", request["kind"] == "SKELETAL")
    meshes.set_editor_property("import_morph_targets", request["morphs"] and request["kind"] != "STATIC")
    meshes.set_editor_property("update_skeleton_reference_pose", request["kind"] == "SKELETAL")
    if request["kind"] == "SKELETAL" and request["single_group"]:
        # UE 5.8 replaces the previous boolean with an explicit enum.
        behavior = getattr(unreal, "InterchangeCombineSkeletalMeshesBehavior", None)
        if behavior is not None:
            meshes.set_editor_property("combine_skeletal_meshes_behavior", behavior.BY_SKELETON)
        else:
            meshes.set_editor_property("combine_skeletal_meshes", True)
    pipeline.get_editor_property("animation_pipeline").set_editor_property(
        "import_animations", request["kind"] != "STATIC" and request["animations"] != "NONE")
    pipeline.set_editor_property("use_source_name_for_asset", True)
    # add_pipeline converts live pipeline objects into the required SoftObjectPaths.
    # Hold strong Python references until the synchronous import has completed.
    overrides = unreal.InterchangePipelineStackOverride()
    overrides.add_pipeline(pipeline)
    gltf_pipeline = None
    if source_path.lower().endswith((".glb", ".gltf")):
        gltf_pipeline = unreal.InterchangeGLTFPipeline()
        overrides.add_pipeline(gltf_pipeline)
    params = unreal.ImportAssetParameters()
    params.set_editor_property("is_automated", True)
    params.set_editor_property("force_show_dialog", False)
    params.set_editor_property("replace_existing", True)
    params.set_editor_property("override_pipelines", overrides.get_editor_property("override_pipelines"))
    validator = None
    if request["kind"] != "STATIC":
        validator = unreal.get_editor_subsystem(unreal.EditorValidatorSubsystem)
        if not validator:
            raise RuntimeError("Enable Data Validation to verify skeletal imports")
    destination = request["destination"]
    if not unreal.EditorAssetLibrary.does_directory_exist(destination):
        if not unreal.EditorAssetLibrary.make_directory(destination):
            raise RuntimeError("Cannot create Content folder: " + destination)
    assets = manager.import_asset(destination, source, params)
    if not assets:
        raise RuntimeError("Interchange returned no assets; inspect Unreal Output Log")
    expected = {"STATIC": unreal.StaticMesh, "SKELETAL": unreal.SkeletalMesh,
                "ANIMATION": unreal.AnimSequence}[request["kind"]]
    if not any(isinstance(asset, expected) for asset in assets):
        raise RuntimeError("Interchange produced no asset of the requested type")
    if request["single_group"] and request["kind"] != "ANIMATION":
        principal = [asset for asset in assets if isinstance(asset, expected)]
        expected_path = destination + "/" + os.path.splitext(os.path.basename(source_path))[0]
        if len(principal) != 1 or principal[0].get_path_name().split(".")[0] != expected_path:
            raise RuntimeError("Expected one mesh at " + expected_path + "; got "
                               + str([asset.get_path_name() for asset in principal])
                               + ". Import may have modified assets; source retained.")
    if request["kind"] != "STATIC":
        group_skeleton = skeleton
        for asset in list(assets):
            if isinstance(asset, unreal.SkeletalMesh):
                assigned = asset.get_editor_property("skeleton")
                if not assigned or (skeleton and assigned.get_path_name() != skeleton.get_path_name()):
                    raise RuntimeError("Imported mesh did not retain the expected Skeleton")
                if assigned not in assets:
                    assets = list(assets) + [assigned]
                if request["single_group"]:
                    group_skeleton = assigned
        # Imported arrays need not list the mesh before its animations.
        for asset in assets:
            if isinstance(asset, (unreal.SkeletalMesh, unreal.AnimSequence)):
                if isinstance(asset, unreal.AnimSequence) and group_skeleton:
                    assigned = asset.get_editor_property("skeleton")
                    if not assigned or assigned.get_path_name() != group_skeleton.get_path_name():
                        raise RuntimeError("Animation assigned to another Skeleton: " + asset.get_path_name())
                validation, errors, warnings = validator.is_object_valid(asset, unreal.DataValidationUsecase.MANUAL)
                if validation != unreal.DataValidationResult.VALID:
                    raise RuntimeError("Unreal did not validate " + asset.get_path_name() + ": "
                                       + str(list(errors)) + ". Import may have modified assets; source retained.")
    assignment_report = []
    if prepared_materials:
        owned_materials, assignment_report = _s2u_apply_masters(prepared_materials, assets, destination)
        assets = list(assets) + owned_materials
    for asset in assets:
        if not unreal.EditorAssetLibrary.save_loaded_asset(asset, only_if_is_dirty=False):
            raise RuntimeError("Failed saving " + asset.get_path_name())
    material_states = []
    for binding, _master, _values, _old in prepared_materials:
        if binding.get("mode") in {"EXISTING", "GRAPH_MATERIAL"}:
            continue
        instance = _s2u_load_instance(destination + "/" + binding["instance"])
        material_states.append({"source": binding["source"], "snapshot": _s2u_instance_snapshot(instance)})
    return {"ok": True, "assets": [asset.get_path_name() for asset in assets], "materials": material_states,
            "material_assignments": assignment_report}

print("MODERN_SEND2UE_RESULT:" + json.dumps(_s2u_import(_s2u_request)))
'''
