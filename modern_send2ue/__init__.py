# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Modern Send2UE Blender Extension. No legacy add-on metadata."""
import bpy
import ipaddress
from bpy.app.handlers import persistent
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty,
                       CollectionProperty, PointerProperty, StringProperty)
from .remote_execution import Config, RemoteExecution
from .exporter import export_collection
from .ue_scripts import PROBE_SCRIPT, build_import_script
from .planning import plan_exports
from .batch import SendBatch
from .materials import inspect_materials, master_bindings, apply_master_result, material_workflow, external_materials_only
from .ue_materials import (build_master_query, parse_master_result, asset_path,
                          build_instance_query, build_instance_update, build_asset_query, parse_asset_result)
from .material_bridge import (local_snapshot, get_baseline, require_resolved, receive_instance,
                              resolve_conflicts, accept_import_snapshot)
from .material_preview import parameter_changed
from .material_graph import parse_material
from .ue_graph import build_graph_script
from .orientation import AXES, AXIS_ITEMS, axes_for_rotation, import_rotation, label as axis_label
from . import orientation_ui

_client = None
_job = None
_nodes = []


def _ensure_export_collection(scene):
    name = scene.modern_send2ue.collection.strip() or "Export"
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
    if collection not in list(scene.collection.children_recursive):
        scene.collection.children.link(collection)
    return collection


def _initialize_collections():
    # Registration can run in a restricted context; defer data changes to a timer.
    for scene in bpy.data.scenes:
        if scene.library is None:
            _ensure_export_collection(scene)
    return None


@persistent
def _on_load(_dummy):
    global _job, _client
    if _job is not None:
        print("Modern Send2UE: file changed; batch stopped. In-flight source retained; check Unreal before another Push.")
        if _client:
            _client.close()
            _client = None
        _job = None
        if bpy.app.timers.is_registered(_poll):
            bpy.app.timers.unregister(_poll)
    if not bpy.app.timers.is_registered(_initialize_collections):
        bpy.app.timers.register(_initialize_collections, first_interval=0.1)


class S2UE_MasterParameter(bpy.types.PropertyGroup):
    kind: EnumProperty(items=[("scalar", "Scalar", ""), ("vector", "Vector", ""), ("texture", "Texture", "")])
    override: BoolProperty(name="Override", default=False, update=parameter_changed,
        description="Activado envia este valor; desactivado hereda el del maestro en el siguiente Push")
    scalar: FloatProperty(name="Value", update=parameter_changed)
    vector: FloatVectorProperty(name="RGBA / XYZW (linear)", size=4, default=(0, 0, 0, 1), update=parameter_changed)
    texture: StringProperty(name="Unreal texture asset",
        description="Ruta de una textura ya existente en Unreal; no es una ruta de archivo en disco")
    preview_socket: EnumProperty(name="Blender preview input", default="NONE", update=parameter_changed,
        items=[("NONE", "No preview mapping", ""), ("Base Color", "Base Color", "Vector RGBA"),
               ("Metallic", "Metallic", "Scalar"), ("Roughness", "Roughness", "Scalar"),
               ("Emission Color", "Emission Color", "Vector RGBA"),
               ("Emission Strength", "Emission Strength", "Scalar"), ("Alpha", "Alpha", "Scalar")])


def _get_material_workflow(settings):
    # Old .blend files retain the meaning of their existing enabled flag.
    return settings.get("workflow_value", 2 if settings.enabled else 0)


def _set_material_workflow(settings, value):
    settings["workflow_value"] = value
    settings.enabled = value != 0
    settings.status = {0: "Automatic glTF PBR selected", 1: "Select an Unreal asset or verify its path",
                       2: "Load the selected Unreal master's parameters",
                       3: "First Push creates a missing generated material; existing materials are reused"}[value]


def _active_material(context):
    return getattr(context, "material", None) or (context.active_object.active_material if context.active_object else None)


class S2UE_MaterialSettings(bpy.types.PropertyGroup):
    enabled: BoolProperty(name="Use Unreal master material", default=False, options={"HIDDEN"})
    workflow: EnumProperty(name="Material workflow", get=_get_material_workflow, set=_set_material_workflow, items=[
        ("BLENDER", "Automatic Blender PBR (GLB)", "Exporta el perfil PBR de glTF; Unreal elige su material base", 0),
        ("EXISTING", "Use existing Unreal material / instance", "Asigna exactamente el asset elegido, sin crear copias ni editarlo", 1),
        ("MASTER", "New instance of an Unreal master", "Crea MI_<grupo>_<material> con un Material padre elegido", 2),
        ("GRAPH", "Create material from Blender graph", "Crea M_<material> en el primer Push y lo reutiliza; permite instancias por objeto o rig", 3)])
    existing_path: StringProperty(name="Unreal material / instance", description="Ruta o Copy Reference del asset exacto que quieres asignar")
    verified_existing_path: StringProperty()
    existing_project: StringProperty()
    existing_type: StringProperty()
    graph_instances: BoolProperty(name="Create instances per object / rig", default=True,
        description="Activado: un maestro compartido y una instancia por grupo. Desactivado: todos usan directamente el mismo Material generado")
    graph_source: PointerProperty(name="Shared master source", type=bpy.types.Material,
        description="Opcional: otro Material Blender en modo Create material from Blender graph. Su grafo crea el maestro compartido en el primer Push, aunque no este asignado a una malla. Vacio usa el grafo de este material")
    show_preview: BoolProperty(name="Blender preview (approximate)", default=False)
    show_checks: BoolProperty(name="PBR diagnostics", default=False)
    assignment_status: StringProperty(default="Not assigned by this session yet")
    master_path: StringProperty(name="Master Material path", default="",
        description="Ruta o Copy Reference de un Material maestro de Unreal. Se creara una instancia; el maestro no se edita")
    loaded_master_path: StringProperty(default="")
    loaded_master_project: StringProperty(default="")
    parameters: CollectionProperty(type=S2UE_MasterParameter)
    parameter_index: IntProperty(default=0)
    status: StringProperty(default="Load parameters from the selected Unreal Editor")
    instance_path: StringProperty(name="Instance to synchronize", default="",
        description="Ruta de la Material Instance que editas; se rellena tras Push. Read recibe cambios, Send envia solo parametros")
    panel_instance_path: StringProperty(default="")
    sync_cache: StringProperty(default="")
    sync_pending: StringProperty(default="")
    sync_conflicts: StringProperty(default="")
    preview_enabled: BoolProperty(name="Preview parameter values", default=False, update=parameter_changed,
        description="Actualiza Value/RGB expuestos y entradas Principled vinculadas sin conexiones; no copia el grafo de Unreal. Capture recoge cambios hechos en nodos antes de enviarlos")
    preview_suspended: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    preview_backup: StringProperty(default="")
    preview_status: StringProperty(default="PBR preview disabled")
    preview_pending: BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    graph_options: BoolProperty(name="Basic Blender graph translator", default=False)
    graph_path: StringProperty(name="Generated master path", default="",
        description="Vacio: carpeta Content + M_nombreMaterial. Rebuild sustituye el grafo generado, incluidas ediciones hechas en Unreal")
    graph_status: StringProperty(default="Check graph first; only the documented subset is translated")


class S2UE_NodeSettings(bpy.types.PropertyGroup):
    parameter: StringProperty(name="Expose parameter", default="",
        description="Value -> Scalar; RGB -> Vector/color; Image -> Texture. Vacio crea una constante. Nombre estable, sin espacios")
    texture_path: StringProperty(name="Unreal Texture2D path", default="",
        description="Textura ya importada en Unreal. El traductor basico no envia imagenes; el flujo GLB sigue exportandolas normalmente")
    sampler: EnumProperty(name="Texture sampler", default="COLOR", items=[
        ("COLOR", "Color (sRGB)", "Color de base/emision; textura Unreal con sRGB activado"),
        ("LINEAR_COLOR", "Data (linear)", "Mascaras/datos; textura Unreal con sRGB desactivado")])


class S2UE_UL_master_parameters(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "override", text="")
        layout.label(text=item.name)
        layout.label(text=item.kind)


class S2UE_RigSettings(bpy.types.PropertyGroup):
    skeleton: StringProperty(name="This rig's Skeleton override", default="",
        description="Opcional: ruta al asset Skeleton de Unreal para esta armature. Vacio reutiliza el Skeleton de su Skeletal Mesh o crea uno al importar")


def _saved_axes(settings):
    return axes_for_rotation((settings.roll, settings.pitch, settings.yaw))


def _orientation_mode_get(settings):
    # Existing .blend angles remain exact, including non-cardinal rotations.
    return settings.get("orientation_mode_value", 0 if _saved_axes(settings) else 1)


def _orientation_mode_set(settings, value):
    if value == 1 and _orientation_mode_get(settings) == 0:
        settings.roll, settings.pitch, settings.yaw = import_rotation(settings)
    elif value == 0 and _orientation_mode_get(settings) == 1:
        axes = _saved_axes(settings)
        if axes:
            settings["axis_forward_value"], settings["axis_up_value"] = map(AXES.index, axes)
    settings["orientation_mode_value"] = value


def _axis_get(settings, key, index):
    return settings.get(key, AXES.index((_saved_axes(settings) or ("X", "Z"))[index]))


def _axis_set(settings, value, key, other_key, other_index):
    other = _axis_get(settings, other_key, other_index)
    settings[key] = value
    settings[other_key] = other
    settings["orientation_mode_value"] = 0
    if AXES[value][-1] == AXES[other][-1]:
        choices = ("Z", "Y", "X") if other_index == 1 else ("X", "Y", "Z")
        settings[other_key] = AXES.index(next(axis for axis in choices if axis != AXES[value][-1]))


class S2UE_Settings(bpy.types.PropertyGroup):
    orientation_mode: EnumProperty(name="Orientation mode", get=_orientation_mode_get, set=_orientation_mode_set,
        items=[("AXES", "Axis directions", "Elige hacia donde apuntan los ejes +X y +Z del asset importado", 0),
               ("DEGREES", "Advanced angles", "Conserva y edita los giros exactos de versiones anteriores", 1)])
    axis_forward: EnumProperty(name="Forward (+X) to", items=AXIS_ITEMS,
        get=lambda s: _axis_get(s, "axis_forward_value", 0),
        set=lambda s, v: _axis_set(s, v, "axis_forward_value", "axis_up_value", 1),
        description="Direccion en Unreal del eje +X del asset tras la conversion glTF. +Y equivale a Yaw +90 con Up +Z. No detecta hacia donde mira artisticamente el modelo. Si coincide con Up, este se ajusta a un eje perpendicular")
    axis_up: EnumProperty(name="Up (+Z) to", items=AXIS_ITEMS,
        get=lambda s: _axis_get(s, "axis_up_value", 1),
        set=lambda s, v: _axis_set(s, v, "axis_up_value", "axis_forward_value", 0),
        description="Direccion en Unreal del eje +Z del asset tras la conversion glTF. Gira malla, esqueleto y clips juntos; no cambia el roll ni los ejes locales de cada hueso. Si coincide con Forward, este se ajusta a un eje perpendicular")
    show_connection: BoolProperty(name="Connection", default=False, options={"SKIP_SAVE"})
    show_cache: BoolProperty(name="Source files / cache", default=False, options={"SKIP_SAVE"})
    show_report: BoolProperty(name="Last Push details", default=False, options={"SKIP_SAVE"})
    material_checks: EnumProperty(name="Material checks", default="WARN", items=[
        ("WARN", "Warn and continue", "Muestra problemas de imagenes, UVs y nodos fuera del perfil comprobado; permite el envio"),
        ("STRICT", "Stop on warnings", "Detiene el lote antes de exportar si la revision de materiales encuentra avisos")])
    material_summary: StringProperty(default="Materials have not been checked")
    allow_weight_reduction: BoolProperty(name="Allow reduction to 4 influences", default=False,
        description="Permite descartar pesos por encima de las 4 influencias mayores y normalizar al exportar. Puede cambiar la deformacion; no modifica los grupos de vertices originales")
    naming_mode: EnumProperty(name="Naming", default="AUTO", items=[
        # Keep stored numeric identifiers from 0.1.13 when adding the new default.
        ("AUTO", "Object / Armature names", "Una malla estatica por objeto, o un grupo por armature, con prefijos editables", 2),
        ("PREFIX", "Unreal / Custom prefixes", "Nombre base con prefijo editable; se guarda en este archivo blend", 0),
        ("LEGACY", "Previous names (Export)", "Mantiene Export y Export_Skeletal para actualizar envios anteriores", 1)])
    asset_base: StringProperty(name="Asset base name", default="Export",
        description="Nombre estable del asset principal de este envio. Cambiarlo crea otro destino; no renombra assets anteriores")
    static_prefix: StringProperty(name="Static mesh prefix", default="SM_",
        description="Prefijo de malla estatica. Puede quedar vacio. Ejemplo: SM_Chair")
    skeletal_prefix: StringProperty(name="Skeletal mesh prefix", default="SK_",
        description="Prefijo de Skeletal Mesh, no del asset Skeleton. Ejemplo: SK_Hero; puedes usar SKM_ u otro")
    morphs: BoolProperty(name="Shape Keys / Morph Targets", default=True,
        description="Exporta shape keys de la malla como morph targets; no convierte poses de huesos en shape keys")
    animations: EnumProperty(name="Animations", default="ACTIVE_ACTIONS", items=[
        ("NONE", "Mesh only", "Malla, pose de reposo y shape keys; sin clips de animacion"),
        ("ACTIVE_ACTIONS", "Active actions", "Exporta las acciones activas de los objetos del grupo de exportacion"),
        ("NLA_TRACKS", "NLA tracks", "Exporta las pistas NLA como clips; usa nombres estables para actualizarlos")])
    yaw: FloatProperty(name="Yaw / Z (degrees)", default=0.0, min=-180, max=180,
        description="Giro adicional en Unreal sobre Z (arriba). +90 lleva +X hacia +Y. Unreal: +X frente, +Y derecha, +Z arriba. Se aplica a malla y rig juntos; no detecta el frente del modelo")
    pitch: FloatProperty(name="Pitch / Y (degrees)", default=0.0, min=-180, max=180,
        description="Inclinacion adicional en Unreal sobre Y (derecha). +90 lleva +X hacia +Z. Afecta a malla y esqueleto juntos, no al roll individual de los huesos")
    roll: FloatProperty(name="Roll / X (degrees)", default=0.0, min=-180, max=180,
        description="Giro adicional en Unreal sobre X (frente). +90 lleva +Y hacia -Z. Mantener la misma orientacion al exportar animaciones para este Skeleton")
    collection: StringProperty(name="Collection", default="Export")
    cache_root: StringProperty(name="Source cache folder", subtype="DIR_PATH", default="",
        description="Blank uses Blender user data for staging exports")
    keep_sources: BoolProperty(name="Keep sources for Unreal reimport", default=False,
        description="Retain each exported GLB; otherwise delete after confirmed import and save")
    last_source: StringProperty(name="Last exported source", subtype="FILE_PATH", default="")
    destination: StringProperty(name="Content folder", default="/Game/ModernSend2UE")
    animation_destination: StringProperty(name="Animation folder", default="/Game/ModernSend2UE/Animations")
    skeleton: StringProperty(name="Skeleton (single rig)", default="",
        description="Opcional para un unico rig. En lotes de varios rigs dejar vacio y usar el override de cada armature si hace falta")
    interface: StringProperty(name="Local IPv4", default="127.0.0.1")
    node_id: StringProperty(name="Unreal node ID", default="")
    kind: EnumProperty(name="Asset type", items=[("STATIC", "Static meshes", ""),
        ("SKELETAL", "Skeletal mesh", ""), ("ANIMATION", "Animations only", "")])
    status: StringProperty(default="Discover an Unreal Editor")
    validation_report: StringProperty(default="")
    batch_report: StringProperty(default="")


def _make_batch(context, settings, node, review):
    from types import SimpleNamespace
    # Freeze configuration, but export scene data on the main thread, one group at a time.
    options = SimpleNamespace(**{key: getattr(settings, key) for key in (
        "collection", "kind", "cache_root", "keep_sources", "destination", "animation_destination",
        "skeleton", "roll", "pitch", "yaw", "orientation_mode", "axis_forward", "axis_up", "morphs", "animations", "allow_weight_reduction",
        "naming_mode", "asset_base", "static_prefix", "skeletal_prefix", "node_id", "material_checks")})
    groups, warnings = plan_exports(context, options)
    scene, view_layer, window = context.scene, context.view_layer, context.window
    client = _client
    destination = options.animation_destination if options.kind == "ANIMATION" else options.destination
    cache_root = bpy.path.abspath(options.cache_root) if options.cache_root else None
    rotation = import_rotation(options)
    graph_cache = {}
    bindings = {group.name: master_bindings(group.objects, group.name, options.destination, graph_cache=graph_cache) if options.kind != "ANIMATION" else []
                for group in groups}
    external = {group.name: options.kind != "ANIMATION" and external_materials_only(group.objects) for group in groups}
    source_materials = {slot.material.name: slot.material for group in groups for obj in group.objects
                        if obj.type == "MESH" for slot in obj.material_slots if slot.material}
    sent_materials = {name: local_snapshot(mat.modern_send2ue) for name, mat in source_materials.items()
                      if material_workflow(mat.modern_send2ue) in {"MASTER", "GRAPH"}}

    def script_for(group, path, material_names=None):
        group_bindings = bindings[group.name]
        if material_names is not None:
            group_bindings = [binding for binding in group_bindings if binding["source"] in material_names]
            if external[group.name]:
                covered = {b["source"] for b in group_bindings}
                missing = set(material_names) - covered
                if missing or not group_bindings:
                    raise ValueError("Exported material bindings do not match the GLB; no automatic fallback: " + str(sorted(missing)))
        return build_import_script(path, destination, options.kind, group.skeleton,
            rotation=rotation, morphs=options.morphs, animations=options.animations,
            skeleton_mesh=(options.destination + "/" + group.name) if options.kind == "ANIMATION" else "",
            single_group=options.naming_mode != "LEGACY", material_bindings=group_bindings,
            external_materials=external[group.name], source_material_names=material_names or ())

    for group in groups:
        script_for(group, "/validation.glb")
    material_report = inspect_materials({obj for group in groups for obj in group.objects})
    settings.material_summary = material_report.summary
    settings.validation_report = "\n".join(tuple(review) + warnings + material_report.warnings)
    settings.batch_report = ("ORIENTATION: " + (f"+X -> {axis_label(options.axis_forward)}, +Z -> {axis_label(options.axis_up)}"
                             if options.orientation_mode == "AXES" else "Advanced angles")
                             + f"; UE roll/pitch/yaw = {rotation}\n"
                             + "\n".join(f"QUEUED: {group.label} -> {group.name}" for group in groups))
    for warning in warnings + material_report.warnings:
        print("Modern Send2UE:", warning)
    if material_report.warnings and options.material_checks == "STRICT":
        settings.batch_report = "Not started: material checks found warnings. No groups exported or submitted."
        raise ValueError("Material check stopped Push: " + str(len(material_report.warnings))
                         + " warning(s). See Settings > Materials and Copy last Push report")

    def export_group(group):
        if window and (window.scene != scene or window.view_layer != view_layer):
            raise RuntimeError("Active scene/view layer changed; return to the original scene and Push again")
        override = dict(scene=scene, view_layer=view_layer)
        if window:
            override["window"] = window
        with bpy.context.temp_override(**override):
            result = export_collection(bpy.context, options.collection, options.kind, cache_root,
                morphs=options.morphs, animations=options.animations, output_name=group.name,
                allow_weight_reduction=options.allow_weight_reduction, group_objects=group.objects,
                animation_prefix=group.name if options.naming_mode == "AUTO" else None,
                check_materials=False)
        settings.last_source = str(result.path)
        for warning in result.warnings:
            settings.validation_report += ("\n" if settings.validation_report else "") + group.label + ": " + warning
            print("Modern Send2UE validation:", group.label, warning)
        return result

    def submit(group, export):
        return client.execute_async(options.node_id, script_for(group, export.path.as_posix(), export.material_names),
                                    expected_host=node["address"])

    def notify(event, batch, group, detail):
        count, total = len(batch.completed), len(batch.groups)
        if event in {"exporting", "importing"}:
            message = f"{batch.index + 1}/{total} {event.capitalize()}: {group.name}"
        elif event == "completed":
            for assignment in (batch.last_result or {}).get("material_assignments", []):
                settings.batch_report += "\n" + assignment["mesh"] + " slot " + str(assignment["slot"]) + " -> " + assignment["asset"]
                if assignment.get("source") in source_materials:
                    source_materials[assignment["source"]].modern_send2ue.assignment_status = "Assigned: " + assignment["asset"]
            for entry in (batch.last_result or {}).get("materials", []):
                name = entry["source"]
                if name in source_materials:
                    try:
                        accept_import_snapshot(source_materials[name].modern_send2ue, entry["snapshot"], sent_materials[name])
                    except Exception as exc:
                        settings.validation_report += "\nImported successfully; read material instance again: " + str(exc)
            message = f"OK: {group.name} ({count}/{total})"
            if not options.keep_sources and not detail:
                settings.last_source = ""
        elif event == "finished":
            message = f"Completed {count}/{total} groups; saved {len(batch.assets)} asset(s)"
            if settings.validation_report:
                message += f"; {len(settings.validation_report.splitlines())} warning(s) in Settings"
        else:
            message = f"Stopped: {count}/{total} completed; failed {group.name}"
        settings.status = message
        if event in {"completed", "finished", "failed"}:
            settings.batch_report += "\n" + message + ("\n" + detail if detail else "")
        print("Modern Send2UE:", message, detail)
        _redraw()

    return SendBatch(groups, export_group, submit, notify, keep_sources=options.keep_sources)


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {"VIEW_3D", "TOPBAR", "NODE_EDITOR", "PROPERTIES"}:
                area.tag_redraw()


def _poll():
    global _job
    if _job is None:
        return None
    if isinstance(_job, SendBatch):
        try:
            interval = _job.tick()
        except (ReferenceError, RuntimeError) as exc:
            # A deleted scene/object must not leave the UI permanently locked.
            print("Modern Send2UE: batch context lost; sources retained:", exc)
            _job = None
            return None
        if _job.done:
            _job = None
        _redraw()
        return interval
    future, settings, action, target = _job
    if not future.done():
        return 0.1
    _job = None
    try:
        result = future.result()
        if action in {"PICK_EXISTING", "VERIFY_EXISTING"}:
            material, original_path, mode = target
            master = material.modern_send2ue
            result = parse_asset_result(result)
            if material_workflow(master) != mode or master.existing_path != original_path:
                raise RuntimeError("Material choice changed while waiting; select/verify again")
            master.existing_path = master.verified_existing_path = result["path"]
            master.existing_type, master.existing_project = result["type"], result["project"]
            master.status = "Verified exact asset; Push will assign it without creating an instance"
            settings.status = master.status
        elif action == "PICK_MASTER":
            material, original_path = target
            master = material.modern_send2ue
            if material_workflow(master) != "MASTER" or master.master_path != original_path:
                raise RuntimeError("Master choice changed while waiting; select again")
            result = parse_master_result(result)
            master.master_path = result["path"]
            apply_master_result(master, master.master_path, result)
            settings.status = master.status
        elif action in {"INSTANCE_READ", "INSTANCE_SEND"}:
            material, requested_path, sent = target
            result = parse_master_result(result)
            receive_instance(material.modern_send2ue, requested_path, result, sent=sent)
            settings.status = material.modern_send2ue.status
        elif action == "GRAPH":
            material, requested_path = target
            result = parse_master_result(result)
            master = material.modern_send2ue
            master.workflow = "GRAPH"
            master.master_path = requested_path
            if master.panel_instance_path:
                master.status = "Graph rebuilt; Read instance to refresh inherited defaults"
            else:
                apply_master_result(master, requested_path, result)
            master.graph_status = "Generated master saved: " + result["path"]
            settings.status = master.graph_status
        elif action == "MASTER":
            material, requested_path = target
            result = parse_master_result(result)
            apply_master_result(material.modern_send2ue, requested_path, result)
            settings.status = "Master parameters loaded: " + material.name
        elif action == "DISCOVER":
            _nodes[:] = result
            if len(result) == 1:
                settings.node_id = result[0]["node_id"]
            elif settings.node_id not in {n["node_id"] for n in result}:
                settings.node_id = ""
            settings.status = f"{len(result)} editor(s) discovered"
        elif action == "PROBE":
            if not result.get("success"):
                raise RuntimeError(str(result))
            settings.status = "Connection verified"
    except Exception as exc:
        message = str(exc)
        print("Modern Send2UE:", message)
        try:
            settings.status = message
            if action in {"MASTER", "INSTANCE_READ", "INSTANCE_SEND", "GRAPH", "PICK_MASTER", "PICK_EXISTING", "VERIFY_EXISTING"} and target:
                target[0].modern_send2ue.status = message
        except ReferenceError:
            pass
    _redraw()
    return None


class S2UE_OT_action(bpy.types.Operator):
    bl_idname = "modern_send2ue.action"
    bl_label = "Modern Send2UE"
    action: EnumProperty(items=[("DISCOVER", "Discover", ""), ("PROBE", "Test connection", ""),
                                ("SEND", "Send to Unreal", ""), ("MASTER", "Load master parameters", ""),
                                ("INSTANCE_READ", "Read instance from Unreal", ""),
                                ("INSTANCE_SEND", "Send material changes", ""),
                                ("PICK_EXISTING", "Use selected in Unreal", "Selecciona un unico Material o Material Instance en el Content Browser de Unreal"),
                                ("VERIFY_EXISTING", "Verify asset path", "Comprueba la ruta, tipo y proyecto antes de asignarlo"),
                                ("PICK_MASTER", "Use selected Unreal master", "Selecciona un Material, no una instancia, para crear instancias nuevas"),
                                ("GRAPH", "Build / rebuild generated master", "Reconstruye solo un maestro generado por este material; no se ejecuta en cada Push")])

    @classmethod
    def poll(cls, context):
        return _job is None

    def draw(self, context):
        layout = self.layout
        layout.label(text="Review skeletal transforms before Push", icon="ERROR")
        layout.label(text="These transforms may be intentional; this is not a rig error verdict.")
        for warning in getattr(self, "_transform_review", ())[:12]:
            layout.label(text=warning)
        if len(getattr(self, "_transform_review", ())) > 12:
            layout.label(text="More affected objects: full list in Settings and Blender console")
        layout.label(text="Different origins alone are allowed. No transforms will be applied.")
        layout.label(text="OK: send as-is. Cancel: review the mesh and rig in Blender.")

    def execute(self, context):
        global _client, _job
        settings = context.scene.modern_send2ue
        target = None
        try:
            if self.action == "SEND" and settings.kind != "STATIC":
                from .validation import transform_warnings
                collection = bpy.data.collections.get(settings.collection)
                warnings = tuple(transform_warnings(collection.all_objects)) if collection else ()
                if warnings and getattr(self, "_transform_review", None) != warnings:
                    settings.validation_report = "\n".join(warnings)
                    settings.status = "Review transforms before sending"
                    for warning in warnings:
                        print("Modern Send2UE transform review:", warning)
                    if bpy.app.background:
                        raise RuntimeError("Transform review requires interactive Blender: " + "; ".join(warnings))
                    self._transform_review = warnings
                    return context.window_manager.invoke_props_dialog(self, width=760)
            address = ipaddress.IPv4Address(settings.interface)
            if address.is_unspecified or address.is_multicast:
                raise ValueError("Choose a local interface IPv4, such as 127.0.0.1")
            if not address.is_loopback and not bpy.app.online_access:
                raise RuntimeError("LAN access requires Allow Online Access; use 127.0.0.1 for this computer")
            if _client:
                _client.close()
            _client = RemoteExecution(Config(interface=settings.interface, command_host=settings.interface))
            if self.action == "DISCOVER":
                future = _client.discover_async()
            else:
                node = next((n for n in _nodes if n["node_id"] == settings.node_id), None)
                if node is None:
                    raise RuntimeError("Discover and select an Unreal node first")
                script = PROBE_SCRIPT
                if self.action in {"PICK_EXISTING", "VERIFY_EXISTING", "PICK_MASTER"}:
                    material = _active_material(context)
                    if material is None:
                        raise ValueError("Choose a Blender material slot first")
                    master = material.modern_send2ue
                    if self.action == "PICK_MASTER":
                        if material_workflow(master) != "MASTER" or master.panel_instance_path:
                            raise ValueError("Choose New instance of an Unreal master with no linked instance; use Existing to assign another asset")
                        target = (material, master.master_path)
                        script = build_asset_query(master=True)
                    else:
                        if material_workflow(master) != "EXISTING":
                            raise ValueError("Choose Use existing Unreal material / instance first")
                        target = (material, master.existing_path, "EXISTING")
                        script = build_asset_query(master.existing_path if self.action == "VERIFY_EXISTING" else None)
                if self.action == "GRAPH":
                    from .naming import asset_name, source_name
                    material = _active_material(context)
                    if material is None:
                        raise ValueError("Select an object with an active material")
                    master = material.modern_send2ue
                    if master.graph_instances and master.graph_source:
                        raise ValueError("Select the shared master source material to check or rebuild its graph")
                    require_resolved(master)
                    path = asset_path(master.graph_path or settings.destination + "/" + asset_name(source_name(material.name), "M_"))
                    if master.panel_instance_path and asset_path(master.master_path).split(".")[0].casefold() != path.split(".")[0].casefold():
                        raise ValueError("Linked instance uses another master; use a separate Blender material for this generated graph")
                    graph = parse_material(material)
                    master.graph_status = f"{len(graph['nodes'])} expressions; {len(graph['warnings'])} notices"
                    for warning in graph["warnings"]:
                        print("Modern Send2UE graph:", warning)
                    script = build_graph_script(graph, path, material.name)
                    target = (material, path)
                if self.action in {"INSTANCE_READ", "INSTANCE_SEND"}:
                    material = _active_material(context)
                    if material is None:
                        raise ValueError("Select an object with an active material")
                    master = material.modern_send2ue
                    path = asset_path(master.instance_path)
                    sent = None
                    if self.action == "INSTANCE_READ":
                        script = build_instance_query(path)
                    else:
                        require_resolved(master)
                        if master.panel_instance_path.split(".")[0].casefold() != path.split(".")[0].casefold():
                            raise ValueError("Read the selected instance before sending changes")
                        sent = local_snapshot(master)
                        script = build_instance_update(path, get_baseline(master, path), sent)
                    target = (material, path, sent)
                    master.status = "Synchronizing instance parameters..."
                if self.action == "MASTER":
                    material = _active_material(context)
                    if material is None:
                        raise ValueError("Select an object with an active material")
                    path = asset_path(material.modern_send2ue.master_path)
                    script = build_master_query(path)
                    target = (material, path)
                    material.modern_send2ue.status = "Loading parameters from Unreal..."
                if self.action == "SEND":
                    _job = _make_batch(context, settings, node, getattr(self, "_transform_review", ()))
                    settings.status = f"Queued {len(_job.groups)} group(s)"
                    bpy.app.timers.register(_poll, first_interval=0.1, persistent=True)
                    _redraw()
                    return {"FINISHED"}
                future = _client.execute_async(settings.node_id, script, expected_host=node["address"])
            _job = (future, settings, self.action, target)
            settings.status = "Working..."
            bpy.app.timers.register(_poll, first_interval=0.1, persistent=True)
            return {"FINISHED"}
        except Exception as exc:
            # Retain sources even when submission fails: a remote command may have started.
            settings.status = str(exc)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class S2UE_OT_select(bpy.types.Operator):
    bl_idname = "modern_send2ue.select_node"
    bl_label = "Select editor"
    node_id: StringProperty()

    def execute(self, context):
        context.scene.modern_send2ue.node_id = self.node_id
        return {"FINISHED"}


class S2UE_OT_material_local(bpy.types.Operator):
    bl_idname = "modern_send2ue.material_local"
    bl_label = "Material synchronization"
    action: EnumProperty(items=[("UNREAL", "Use Unreal conflicts", "Descarta solo los valores locales en conflicto"),
                                ("BLENDER", "Keep Blender conflicts", "Conserva los valores locales en conflicto para enviarlos despues"),
                                ("CAPTURE", "Capture preview values", "Recoge solo los valores editados en nodos Value/RGB expuestos y entradas Principled mapeadas; mantiene la herencia de los demas parametros"),
                                ("CHECK_GRAPH", "Check basic graph", "Revisa nodos, operaciones, tipos y parametros; no conecta con Unreal")])

    @classmethod
    def poll(cls, context):
        return _job is None and _active_material(context) is not None

    def execute(self, context):
        material = _active_material(context)
        try:
            if self.action == "CHECK_GRAPH":
                from .materials import generated_source
                graph = parse_material(generated_source(material))
                material.modern_send2ue.graph_status = f"Valid subset: {len(graph['nodes'])} expressions; {len(graph['warnings'])} notices in console"
                for warning in graph["warnings"]:
                    print("Modern Send2UE graph:", warning)
                self.report({"INFO"}, material.modern_send2ue.graph_status)
            elif self.action == "CAPTURE":
                from .material_preview import capture_preview
                require_resolved(material.modern_send2ue)
                count = capture_preview(material)
                self.report({"INFO"}, f"Captured {count} mapped input(s); Send material changes to update Unreal")
            else:
                resolve_conflicts(material.modern_send2ue, self.action == "UNREAL")
            return {"FINISHED"}
        except Exception as exc:
            if self.action == "CHECK_GRAPH":
                material.modern_send2ue.graph_status = str(exc)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class S2UE_OT_copy_report(bpy.types.Operator):
    bl_idname = "modern_send2ue.copy_report"
    bl_label = "Copy last Push report"

    def execute(self, context):
        settings = context.scene.modern_send2ue
        context.window_manager.clipboard = settings.batch_report + "\n" + settings.validation_report
        self.report({"INFO"}, "Push report copied")
        return {"FINISHED"}


class S2UE_OT_check_materials(bpy.types.Operator):
    bl_idname = "modern_send2ue.check_materials"
    bl_label = "Check materials"
    bl_description = "Revisa materiales e imagenes de los grupos de Export sin exportar ni conectar a Unreal"

    @classmethod
    def poll(cls, context):
        return _job is None and context.mode == "OBJECT"

    def execute(self, context):
        settings = context.scene.modern_send2ue
        try:
            groups, _ = plan_exports(context, settings)
            report = inspect_materials({obj for group in groups for obj in group.objects})
            settings.material_summary = report.summary
            settings.validation_report = "\n".join(report.warnings)
            settings.batch_report = "Material check only (no export/import): " + report.summary
            settings.status = report.summary
            for warning in report.warnings:
                print("Modern Send2UE material check:", warning)
            self.report({"WARNING"} if report.warnings else {"INFO"}, report.summary)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class S2UE_OT_prepare(bpy.types.Operator):
    bl_idname = "modern_send2ue.prepare_collection"
    bl_label = "Add Selection to Export"
    bl_description = "Create the export collection and link selected objects without moving them"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _job is None and context.mode == "OBJECT"

    def execute(self, context):
        name = context.scene.modern_send2ue.collection.strip()
        if not name:
            self.report({"ERROR"}, "Enter an export collection name in Settings")
            return {"CANCELLED"}
        collection = _ensure_export_collection(context.scene)
        count = 0
        for obj in context.selected_objects:
            if obj.type in {"MESH", "ARMATURE", "EMPTY"} and obj.name not in collection.objects:
                collection.objects.link(obj)
                count += 1
        self.report({"INFO"}, f"{name}: linked {count} selected object(s)")
        return {"FINISHED"}


def _draw_connection(layout, settings):
    layout.prop(settings, "interface")
    layout.label(text="127.0.0.1 connects to Unreal on this computer")
    layout.operator("modern_send2ue.action", text="Discover editors").action = "DISCOVER"
    for node in _nodes:
        label = str(node.get("data", {}).get("project_name", "Unreal"))
        op = layout.operator("modern_send2ue.select_node", text=f"{label} ({node['node_id'][:8]})",
                             depress=settings.node_id == node["node_id"])
        op.node_id = node["node_id"]
    layout.operator("modern_send2ue.action", text="Test connection").action = "PROBE"


def _draw_orientation(layout, settings, context, compact=False):
    layout.use_property_split = True
    layout.use_property_decorate = False
    layout.prop(settings, "orientation_mode", text="Mode")
    if settings.orientation_mode == "AXES":
        layout.prop(settings, "axis_forward", text="Forward" if compact else "Forward (+X) to")
        layout.prop(settings, "axis_up", text="Up" if compact else "Up (+Z) to")
    else:
        for prop in ("yaw", "pitch", "roll"):
            layout.prop(settings, prop)
    # A dialog opened from the sidebar keeps its narrow source context.region;
    # do not use that width to wrap the much wider orientation dialog.
    notes = layout.column(align=True)
    notes.use_property_split = False
    if compact:
        if settings.orientation_mode == "AXES":
            notes.label(text="Imported +X -> " + axis_label(settings.axis_forward)
                        + " | +Z -> " + axis_label(settings.axis_up))
        notes.operator("modern_send2ue.settings", text="Visual axis guide", icon="HELP").tab = "ORIENTATION"
        _material_message(notes, context, "Unreal axes after glTF. Mesh, rig and clips rotate together.")
    else:
        orientation_ui.draw_guide(notes, settings)
        notes.label(text="+X / +Z keeps the original import orientation (no extra rotation).")
        notes.label(text="Mesh, skeleton and clips rotate together; individual bone axes stay unchanged.")
        if settings.kind != "STATIC":
            notes.label(text="Use the same orientation for the skeletal mesh and its animations.")


def _disclosure(layout, settings, key):
    row = layout.row()
    row.use_property_split = False
    row.prop(settings, key, emboss=False, icon="TRIA_DOWN" if getattr(settings, key) else "TRIA_RIGHT")


class S2UE_OT_settings(bpy.types.Operator):
    bl_idname = "modern_send2ue.settings"
    bl_label = "Modern Send2UE Settings"
    bl_description = "Configure export collection, Unreal paths and connection"
    tab: EnumProperty(items=[("PATHS", "Paths", ""), ("EXPORT", "Export", ""),
                             ("NAMING", "Naming", ""),
                             ("ORIENTATION", "Orientation", ""),
                             ("CONNECTION", "Connection", ""),
                             ("MATERIALS", "Materials", "")], default="PATHS")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=760)

    def execute(self, context):
        return {"FINISHED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.modern_send2ue
        layout.prop(self, "tab", expand=True)
        column = layout.column()
        column.enabled = _job is None
        column.use_property_split = True
        column.use_property_decorate = False
        if self.tab == "PATHS":
            column.prop(settings, "destination")
            if settings.kind != "STATIC":
                if settings.kind == "ANIMATION":
                    column.prop(settings, "animation_destination")
                column.prop(settings, "skeleton")
                obj = context.active_object
                rig = obj if obj and obj.type == "ARMATURE" else (obj.find_armature() if obj and obj.type == "MESH" else None)
                if rig:
                    column.label(text="Selected rig: " + rig.name)
                    column.prop(rig.modern_send2ue, "skeleton")
                column.label(text="Blank Skeleton: reuse each rig's existing Skeleton, or create one")
            _disclosure(column, settings, "show_cache")
            if settings.show_cache:
                box = column.box()
                box.prop(settings, "cache_root")
                box.prop(settings, "keep_sources")
                box.label(text="Unchecked: delete sources after successful Push")
                row = box.row()
                row.enabled = False
                row.prop(settings, "last_source")
        elif self.tab == "EXPORT":
            column.prop(settings, "collection")
            column.operator("modern_send2ue.prepare_collection")
            column.prop(settings, "kind")
            column.label(text="Textures: automatic PNG / JPEG embedded in GLB")
            if settings.kind != "STATIC":
                column.prop(settings, "morphs")
                column.prop(settings, "allow_weight_reduction")
                column.prop(settings, "animations")
                column.label(text="Bind pose: armature rest pose (not current viewport pose)")
                column.label(text="Pose clips need keyframes; Pose Assets are not converted")
            column.label(text="Includes collection children and required armatures")
            column.label(text="Materials: choose each material's workflow in the Materials tab")
        elif self.tab == "MATERIALS":
            _draw_material_workflow(column, context, slots=True)
            column.label(text="Also available in Material Properties and Shader Editor > Send2UE")
        elif self.tab == "NAMING":
            column.prop(settings, "naming_mode")
            if settings.naming_mode != "LEGACY":
                if settings.naming_mode == "PREFIX":
                    column.prop(settings, "asset_base")
                for prop in ("static_prefix", "skeletal_prefix"):
                    column.prop(settings, prop)
                try:
                    groups, _ = plan_exports(context, settings)
                    for group in groups[:6]:
                        column.label(text=group.label + " -> " + group.name)
                    if len(groups) > 6:
                        column.label(text=f"... {len(groups)} groups total")
                except ValueError as exc:
                    column.label(text=str(exc), icon="ERROR")
            column.label(text="Automatic: mesh object name / armature object name + prefix")
            column.label(text="Manual and previous names: one group only")
            column.label(text="Automatic clip names include the group name; Skeleton naming: Interchange")
            column.label(text="Changing names creates new assets; it does not rename old assets")
        elif self.tab == "ORIENTATION":
            _draw_orientation(column, settings, context)
        else:
            _draw_connection(column, settings)
        layout.separator()
        layout.label(text="Changes apply immediately")
        _material_message(layout, context, settings.status)
        if settings.validation_report:
            box = layout.box()
            box.label(text="Last check / Push: warnings", icon="ERROR")
            _material_message(box, context, settings.validation_report.splitlines()[0])
        if settings.validation_report or settings.batch_report:
            _disclosure(layout, settings, "show_report")
            if settings.show_report:
                box = layout.box()
                for line in (settings.validation_report.splitlines()[:5] + settings.batch_report.splitlines()[-4:]):
                    _material_message(box, context, line, max_lines=2)
            layout.operator("modern_send2ue.copy_report", icon="COPYDOWN")
        layout.operator("modern_send2ue.action", text="Push Assets", icon="EXPORT").action = "SEND"


def _material_message(layout, context, text, max_lines=6):
    import textwrap
    width = max(26, min(88, int(context.region.width / 8) - 6)) if context.region else 60
    for line in textwrap.wrap(text, width=width)[:max_lines]:
        layout.label(text=line)


def _draw_material_workflow(layout, context, slots=False):
    material = _active_material(context)
    obj = context.active_object
    if slots and obj and len(obj.material_slots):
        layout.label(text="Blender object: " + obj.name)
        layout.template_list("MATERIAL_UL_matslots", "s2ue", obj, "material_slots", obj, "active_material_index", rows=2)
    if material is None:
        layout.label(text="Choose a Blender material slot first", icon="MATERIAL")
        return
    master = material.modern_send2ue
    box = layout.box()
    box.label(text="Blender material: " + material.name, icon="MATERIAL")
    box.prop(master, "workflow", text="On Push")
    mode = material_workflow(master)
    _material_message(box, context, "This choice belongs to this material and applies to all objects using it.")
    if mode == "BLENDER":
        _material_message(box, context, "Automatic glTF PBR. Interchange may create a generic material instance. To choose the UE material yourself, change On Push.")
    elif mode == "EXISTING":
        box.prop(master, "existing_path", text="UE asset")
        box.operator("modern_send2ue.action", text="Use selected in Unreal", icon="EYEDROPPER").action = "PICK_EXISTING"
        row = box.row()
        row.enabled = bool(master.existing_path.strip())
        row.operator("modern_send2ue.action", text="Verify typed / pasted path", icon="CHECKMARK").action = "VERIFY_EXISTING"
        try:
            verified = asset_path(master.existing_path).split(".")[0].casefold() == master.verified_existing_path.split(".")[0].casefold()
        except ValueError:
            verified = False
        box.label(text=("Verified: " + master.existing_type) if verified else "Select or verify before Push", icon="CHECKMARK" if verified else "INFO")
        _material_message(box, context, "Push assigns that exact Material or Material Instance. It creates no copy and does not edit its parameters.")
    elif mode == "GRAPH":
        box.prop(master, "graph_instances")
        if master.graph_instances:
            box.prop(master, "graph_source")
        source = master.graph_source if master.graph_instances else None
        if source:
            _material_message(box, context, "Uses the graph and master path of " + source.name + ". Select that material to edit or rebuild the shared master. Its defaults are inherited; each instance has its own overrides.")
        else:
            box.prop(master, "graph_path", text="New material path")
            _material_message(box, context, "Empty path: Content folder / M_" + material.name)
            if master.graph_instances:
                _material_message(box, context, "Empty shared source uses this material's graph.")
        _material_message(box, context, "First Push creates the missing master; later pushes reuse it. " + (
            "Each export object/rig gets an instance of this shared master." if master.graph_instances else
            "All objects use the same generated Material directly."))
        if not source:
            _draw_graph_options(box, master, context)
    else:
        row = box.column()
        row.enabled = not master.panel_instance_path
        row.prop(master, "master_path", text="Linked master" if master.panel_instance_path else "UE master")
        if master.panel_instance_path:
            _material_message(box, context, "Use Read from Unreal to refresh the linked instance and its inherited defaults.")
        else:
            row.operator("modern_send2ue.action", text="Use selected Unreal master", icon="EYEDROPPER").action = "PICK_MASTER"
            row.operator("modern_send2ue.action", text="Load master parameters", icon="FILE_REFRESH").action = "MASTER"
            _material_message(box, context, "Choose a Material parent. Push creates MI_<object/rig>_<Blender material>. To reuse an existing instance, choose Use existing Unreal material / instance.")
    if mode == "MASTER" or (mode == "GRAPH" and master.graph_instances):
        if master.parameters or master.instance_path:
            edit = layout.box()
            edit.label(text="Instance parameters", icon="MATERIAL")
            edit.prop(master, "instance_path", text="Instance")
            if master.instance_path:
                edit.operator("modern_send2ue.action", text="Read from Unreal", icon="IMPORT").action = "INSTANCE_READ"
                row = edit.row()
                row.enabled = not master.sync_conflicts and bool(get_baseline(master))
                row.operator("modern_send2ue.action", text="Send parameter changes only", icon="EXPORT").action = "INSTANCE_SEND"
            if master.sync_conflicts:
                _material_message(edit, context, master.sync_conflicts)
                edit.operator("modern_send2ue.material_local", text="Use Unreal conflicts").action = "UNREAL"
                edit.operator("modern_send2ue.material_local", text="Keep Blender conflicts").action = "BLENDER"
            edit.template_list("S2UE_UL_master_parameters", "", master, "parameters", master, "parameter_index",
                               rows=min(3, max(1, len(master.parameters))))
            if 0 <= master.parameter_index < len(master.parameters):
                parameter = master.parameters[master.parameter_index]
                edit.prop(parameter, "override", text="Override " + parameter.name)
                row = edit.row()
                row.enabled = parameter.override
                row.prop(parameter, parameter.kind)
            edit.prop(master, "show_preview")
            if master.preview_pending and not master.show_preview:
                _material_message(edit, context, "Node edits are preserved. Capture them before sending parameters.")
                edit.operator("modern_send2ue.material_local", text="Capture pending node edits").action = "CAPTURE"
            if master.show_preview:
                edit.prop(master, "preview_enabled")
                if 0 <= master.parameter_index < len(master.parameters) and master.parameters[master.parameter_index].kind != "texture":
                    edit.prop(master.parameters[master.parameter_index], "preview_socket")
                edit.operator("modern_send2ue.material_local", text="Capture preview values").action = "CAPTURE"
                _material_message(edit, context, master.preview_status)
                _material_message(edit, context, "Preview maps values only. The Unreal shader and textures are not recreated in Blender.")
        elif mode == "GRAPH":
            _material_message(layout, context, "The first Push will fill in the new instance and its parameters.")
    if mode != "BLENDER":
        _material_message(layout, context, master.status)
        _material_message(layout, context, master.assignment_status)
    layout.prop(master, "show_checks")
    if master.show_checks:
        layout.prop(context.scene.modern_send2ue, "material_checks")
        layout.operator("modern_send2ue.check_materials", icon="CHECKMARK")
        _material_message(layout, context, context.scene.modern_send2ue.material_summary)


def _draw_graph_options(layout, settings, context):
    layout.prop(settings, "graph_options", text="Graph check / explicit rebuild", icon="NODETREE")
    if settings.graph_options:
        box = layout.box()
        box.operator("modern_send2ue.material_local", text="Check graph").action = "CHECK_GRAPH"
        box.operator("modern_send2ue.action", text="Rebuild generated master").action = "GRAPH"
        _material_message(box, context, "Rebuild replaces this generated graph, including Unreal graph edits.")
        _material_message(box, context, settings.graph_status)


class S2UE_PT_shader(bpy.types.Panel):
    bl_label = "Modern Send2UE Material"
    bl_idname = "S2UE_PT_shader"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Send2UE"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (context.space_data.tree_type == "ShaderNodeTree" and obj is not None
                and obj.active_material is not None and context.space_data.edit_tree == obj.active_material.node_tree)

    def draw(self, context):
        material = context.active_object.active_material
        layout = self.layout.column()
        layout.enabled = _job is None
        _draw_material_workflow(layout, context, slots=True)
        node = material.node_tree.nodes.active
        settings = material.modern_send2ue
        if (material_workflow(settings) == "GRAPH" and not (settings.graph_instances and settings.graph_source)
                and node and node.bl_idname in {"ShaderNodeValue", "ShaderNodeRGB", "ShaderNodeTexImage"}):
            layout.label(text="Selected node: " + node.name)
            layout.prop(node.modern_send2ue, "parameter")
            layout.label(text="Blank = constant; name = editable instance parameter")
            if node.bl_idname == "ShaderNodeTexImage":
                layout.prop(node.modern_send2ue, "texture_path")
                layout.prop(node.modern_send2ue, "sampler")
        layout.operator("modern_send2ue.action", text="Push Export collection", icon="EXPORT").action = "SEND"


class S2UE_PT_material(bpy.types.Panel):
    bl_label = "Modern Send2UE"
    bl_idname = "S2UE_PT_material"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"

    @classmethod
    def poll(cls, context):
        return _active_material(context) is not None

    def draw(self, context):
        column = self.layout.column()
        column.enabled = _job is None
        _draw_material_workflow(column, context)
        column.operator("modern_send2ue.action", text="Push Export collection", icon="EXPORT").action = "SEND"


class S2UE_MT_pipeline(bpy.types.Menu):
    bl_label = "Pipeline"
    bl_idname = "S2UE_MT_pipeline"

    def draw(self, context):
        layout = self.layout
        layout.operator("modern_send2ue.action", text="Push Assets", icon="EXPORT").action = "SEND"
        layout.operator_context = "INVOKE_DEFAULT"
        layout.operator("modern_send2ue.settings", text="Settings", icon="PREFERENCES")
        layout.separator()
        layout.operator("modern_send2ue.prepare_collection", icon="OUTLINER_COLLECTION")


def _draw_pipeline(self, context):
    self.layout.menu("S2UE_MT_pipeline")


class S2UE_PT_panel(bpy.types.Panel):
    bl_label = "Modern Send2UE"
    bl_idname = "S2UE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Send2UE"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.modern_send2ue
        column = layout.column()
        column.enabled = _job is None
        column.prop(settings, "kind", text="")
        column.operator("modern_send2ue.action", text="Push Assets", icon="EXPORT").action = "SEND"
        column.operator_context = "INVOKE_DEFAULT"
        column.operator("modern_send2ue.settings", text="Settings", icon="PREFERENCES")
        box = column.box()
        selected = next((node for node in _nodes if node["node_id"] == settings.node_id), None)
        if selected:
            box.label(text=str(selected.get("data", {}).get("project_name", "Unreal")), icon="LINKED")
            _disclosure(box, settings, "show_connection")
        if not selected or settings.show_connection:
            _draw_connection(box, settings)
        _material_message(layout, context, settings.status)


class S2UE_PT_orientation(bpy.types.Panel):
    bl_label = "Orientation"
    bl_idname = "S2UE_PT_orientation"
    bl_parent_id = "S2UE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Send2UE"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        column = self.layout.column()
        column.enabled = _job is None
        _draw_orientation(column, context.scene.modern_send2ue, context, compact=True)


_classes = (S2UE_MasterParameter, S2UE_MaterialSettings, S2UE_NodeSettings, S2UE_UL_master_parameters,
            S2UE_RigSettings, S2UE_Settings, S2UE_OT_action, S2UE_OT_select, S2UE_OT_copy_report,
            S2UE_OT_check_materials, S2UE_OT_prepare, S2UE_OT_material_local,
            S2UE_OT_settings, S2UE_MT_pipeline, S2UE_PT_panel, S2UE_PT_orientation, S2UE_PT_shader, S2UE_PT_material)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.modern_send2ue = PointerProperty(type=S2UE_Settings)
    bpy.types.Object.modern_send2ue = PointerProperty(type=S2UE_RigSettings)
    bpy.types.Material.modern_send2ue = PointerProperty(type=S2UE_MaterialSettings)
    bpy.types.Node.modern_send2ue = PointerProperty(type=S2UE_NodeSettings)
    bpy.types.TOPBAR_MT_editor_menus.append(_draw_pipeline)
    bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_initialize_collections, first_interval=0.1)


def unregister():
    global _client, _job
    bpy.types.TOPBAR_MT_editor_menus.remove(_draw_pipeline)
    bpy.app.handlers.load_post.remove(_on_load)
    if bpy.app.timers.is_registered(_initialize_collections):
        bpy.app.timers.unregister(_initialize_collections)
    if bpy.app.timers.is_registered(_poll):
        bpy.app.timers.unregister(_poll)
    if _client:
        _client.close()
        _client = None
    # A disconnected command may still be importing: never delete its source.
    _job = None
    _nodes.clear()
    orientation_ui.clear()
    del bpy.types.Scene.modern_send2ue
    del bpy.types.Object.modern_send2ue
    del bpy.types.Material.modern_send2ue
    del bpy.types.Node.modern_send2ue
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
