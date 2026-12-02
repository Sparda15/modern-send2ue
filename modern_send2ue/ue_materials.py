# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Master parameters and guarded bidirectional synchronization of owned instances."""
import json
import math
import re
import inspect
from . import material_sync

MARKER = "MODERN_SEND2UE_MATERIAL:"


def asset_path(value):
    value = value.strip()
    # Accept Unreal's Copy Reference form as well as a package/object path.
    if "'" in value and value.endswith("'"):
        value = value.split("'", 1)[1][:-1]
    if not re.fullmatch(r"/[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)+(?:\.[A-Za-z0-9_]+)?", value):
        raise ValueError("Use an Unreal asset path, for example /Game/Materials/M_Master.M_Master")
    return value


def build_master_query(path):
    return "import json\n_s2u_master_path = " + repr(asset_path(path)) + "\n" + MASTER_QUERY


def build_asset_query(path=None, *, master=False):
    """Read the exact selected asset, or verify a typed reference; never mutate it."""
    source = ("_picked = unreal.EditorUtilityLibrary.get_selected_assets()\n"
              "if len(_picked) != 1:\n    raise RuntimeError('Select exactly one material in the Unreal Content Browser')\n"
              "_asset = _picked[0]\n") if path is None else "_asset = unreal.load_asset(" + repr(asset_path(path)) + ")\n"
    script = ("import json\nimport unreal\n" + source
              + "if not isinstance(_asset, (unreal.Material, unreal.MaterialInstanceConstant)):\n"
              + "    raise RuntimeError('Choose a Material or Material Instance asset in Unreal')\n")
    if master:
        return script + "_s2u_master_path = _asset.get_path_name()\n" + MASTER_QUERY
    return script + """
_result = {"path": _asset.get_path_name(), "type": "Material" if isinstance(_asset, unreal.Material) else "MaterialInstanceConstant",
           "project": unreal.Paths.get_project_file_path()}
print('MODERN_SEND2UE_ASSET:' + json.dumps(_result))
"""


def parse_asset_result(response):
    if not response.get("success"):
        raise RuntimeError("Unreal material selection failed: " + str(response))
    for entry in reversed(response.get("output", [])):
        for line in entry.get("output", "").splitlines():
            if line.startswith("MODERN_SEND2UE_ASSET:"):
                result = json.loads(line.split(":", 1)[1])
                asset_path(result["path"])
                if result.get("type") not in {"Material", "MaterialInstanceConstant"} or not isinstance(result.get("project"), str):
                    raise ValueError("Invalid selected material identity")
                return result
    raise RuntimeError("Unreal did not return a selected material")


def build_instance_query(path):
    return ("import json\n" + _sync_helpers() + "\n_s2u_instance = _s2u_load_instance(" + repr(asset_path(path))
            + ")\nprint('" + MARKER + "' + json.dumps(_s2u_instance_snapshot(_s2u_instance), allow_nan=False))")


def build_instance_update(path, baseline, local):
    if not baseline:
        raise ValueError("Read the instance from Unreal before sending material changes")
    request = json.dumps(dict(path=asset_path(path), baseline=baseline, local=local), allow_nan=False)
    return ("import json\n" + _sync_helpers() + "\n_s2u_sync_request = json.loads(" + repr(request) + ")\n"
            + "print('" + MARKER + "' + json.dumps(_s2u_update_only(_s2u_sync_request), allow_nan=False))")


def _sync_helpers():
    # Embed our pure merge implementation so both editors follow identical rules.
    return inspect.getsource(material_sync) + INSTANCE_HELPERS


def parse_master_result(response):
    if not response.get("success"):
        raise RuntimeError("Unreal material operation failed: " + str(response))
    for entry in reversed(response.get("output", [])):
        for line in entry.get("output", "").splitlines():
            if line.startswith(MARKER):
                result = json.loads(line[len(MARKER):])
                asset_path(result["path"])
                if not isinstance(result.get("project"), str):
                    raise ValueError("Material response is missing its Unreal project; reload parameters")
                for kind in ("scalar", "vector", "texture"):
                    values = result[kind]
                    if not isinstance(values, dict) or len(values) > 1024:
                        raise ValueError("Invalid material parameter list")
                    for name, value in values.items():
                        validate_parameter(kind, name, value, allow_empty=True)
                if "overrides" in result:
                    for key in ("parent", "project", "owner"):
                        if not isinstance(result.get(key), str):
                            raise ValueError("Invalid instance identity: " + key)
                    asset_path(result["parent"])
                    for kind in ("scalar", "vector", "texture"):
                        names = result["overrides"].get(kind)
                        if (not isinstance(names, list) or any(not isinstance(n, str) or n not in result[kind] for n in names)
                                or len(names) != len(set(names))):
                            raise ValueError("Invalid instance override list: " + kind)
                return result
    raise RuntimeError("Unreal did not return master material parameters")


def validate_parameter(kind, name, value, *, allow_empty=False):
    if not isinstance(name, str) or not name or len(name) > 1024:
        raise ValueError("Invalid material parameter name")
    if kind == "scalar":
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Scalar parameters must be finite numbers")
    elif kind == "vector":
        if not isinstance(value, (list, tuple)) or len(value) != 4 or any(
                not isinstance(v, (int, float)) or not math.isfinite(v) for v in value):
            raise ValueError("Vector parameters require four finite RGBA/XYZW values")
    elif kind == "texture":
        if not (allow_empty and value == ""):
            asset_path(value)
    else:
        raise ValueError("Unsupported material parameter type")


MASTER_QUERY = r'''
import unreal
_master = unreal.load_asset(_s2u_master_path)
if not isinstance(_master, unreal.Material):
    raise RuntimeError("New instance requires a Material master. To reuse this Material Instance unchanged, choose Existing Unreal asset: " + _s2u_master_path)
_lib = unreal.MaterialEditingLibrary
_result = {"path": _master.get_path_name(), "project": unreal.Paths.get_project_file_path(), "scalar": {}, "vector": {}, "texture": {}}
for _kind in ("scalar", "vector", "texture"):
    _names = getattr(_lib, "get_" + _kind + "_parameter_names")(_master)
    for _name in sorted(set(str(n) for n in _names)):
        _value = getattr(_lib, "get_material_default_" + _kind + "_parameter_value")(_master, _name)
        if _kind == "vector":
            _value = [_value.r, _value.g, _value.b, _value.a]
        elif _kind == "texture":
            _value = _value.get_path_name() if _value else ""
        _result[_kind][_name] = _value
_result["static_switches"] = [str(n) for n in _lib.get_static_switch_parameter_names(_master)]
print("MODERN_SEND2UE_MATERIAL:" + json.dumps(_result, allow_nan=False))
'''


INSTANCE_HELPERS = r'''
def _s2u_load_instance(path):
    import unreal
    instance = unreal.load_asset(path)
    if not isinstance(instance, unreal.MaterialInstanceConstant):
        raise RuntimeError("Material Instance not found: " + path)
    return instance

def _s2u_instance_snapshot(instance):
    import unreal
    parent = instance.get_editor_property("parent")
    if not isinstance(parent, unreal.Material):
        raise RuntimeError("This bridge requires an instance directly parented to a master Material")
    lib = unreal.MaterialEditingLibrary
    result = {"path": instance.get_path_name(), "parent": parent.get_path_name(),
              "project": unreal.Paths.get_project_file_path(),
              "owner": unreal.EditorAssetLibrary.get_metadata_tag(instance, "ModernSend2UE.Owner"),
              "overrides": {}}
    for kind in _S2U_KINDS:
        result[kind] = {}
        for name in sorted(set(str(n) for n in getattr(lib, "get_" + kind + "_parameter_names")(parent))):
            value = getattr(lib, "get_material_instance_" + kind + "_parameter_value")(instance, name)
            if kind == "vector":
                value = [value.r, value.g, value.b, value.a]
            elif kind == "texture":
                value = value.get_path_name() if value else ""
            result[kind][name] = value
        overrides = []
        for entry in instance.get_editor_property(kind + "_parameter_values"):
            info = entry.get_editor_property("parameter_info")
            name = str(info.get_editor_property("name"))
            if (info.get_editor_property("association") == unreal.MaterialParameterAssociation.GLOBAL_PARAMETER
                    and name in result[kind]):
                overrides.append(name)
        result["overrides"][kind] = sorted(set(overrides))
    return result

def _s2u_resolve_value(kind, name, value):
    import unreal
    if kind == "texture":
        value = unreal.load_asset(value) if value else None
        if not isinstance(value, unreal.Texture):
            raise RuntimeError("Texture parameter asset not found: " + name)
    elif kind == "vector":
        value = unreal.LinearColor(*value)
    return value

def _s2u_plan_instance_changes(instance, baseline, local):
    if not baseline:
        raise RuntimeError("Read instance from Unreal first (no synchronization baseline): " + instance.get_path_name())
    remote = _s2u_instance_snapshot(instance)
    if (not remote["owner"] or remote["owner"] != baseline.get("owner")
            or remote["project"] != baseline.get("project")
            or _s2u_package(remote["path"]) != _s2u_package(baseline.get("path", ""))
            or _s2u_package(remote["parent"]) != _s2u_package(baseline.get("parent", ""))):
        raise RuntimeError("Instance project/owner/parent changed or is not owned by Send2UE; read it again")
    merged, conflicts = _s2u_merge(baseline, local, remote)
    if conflicts:
        raise RuntimeError("Material conflicts: " + ", ".join(conflicts)
                           + ". Read instance in Blender and resolve the conflicting values before sending")
    changes = []
    for kind in _S2U_KINDS:
        for name in set(remote[kind]) | set(merged[kind]):
            before, after = _s2u_state(remote, kind, name), _s2u_state(merged, kind, name)
            if _s2u_same(before, after):
                continue
            if name not in remote[kind]:
                raise RuntimeError("Master parameter changed; reload in Blender: " + name)
            enabled = after is not None and after[0]
            value = _s2u_resolve_value(kind, name, after[1]) if enabled else None
            changes.append((kind, name, enabled, value))
    return changes

def _s2u_write_instance_changes(instance, changes):
    import unreal
    lib = unreal.MaterialEditingLibrary
    for kind, name, enabled, value in changes:
        if enabled:
            if not getattr(lib, "set_material_instance_" + kind + "_parameter_value")(instance, name, value):
                raise RuntimeError("Could not set material parameter: " + name)
        else:
            # Remove only this global override. Preserve switches, layers and other parameters.
            property_name = kind + "_parameter_values"
            keep = []
            for entry in instance.get_editor_property(property_name):
                info = entry.get_editor_property("parameter_info")
                if (str(info.get_editor_property("name")) != name
                        or info.get_editor_property("association") != unreal.MaterialParameterAssociation.GLOBAL_PARAMETER):
                    keep.append(entry)
            instance.set_editor_property(property_name, keep)
    if changes:
        lib.update_material_instance(instance)

def _s2u_update_only(request):
    import unreal
    instance = _s2u_load_instance(request["path"])
    changes = _s2u_plan_instance_changes(instance, request["baseline"], request["local"])
    _s2u_write_instance_changes(instance, changes)
    if not unreal.EditorAssetLibrary.save_loaded_asset(instance, only_if_is_dirty=False):
        raise RuntimeError("Could not save Material Instance; read again before retrying")
    return _s2u_instance_snapshot(instance)
'''


# Included only when a group requests custom masters. All lookups happen before
# editing an instance. Existing unrelated assets are never adopted by name.
APPLY_MASTERS = r'''
def _s2u_prepare_masters(bindings, destination, automatic_source_names=()):
    import unreal
    lib = unreal.MaterialEditingLibrary
    prepared = []
    # In mixed groups, Interchange still imports automatic materials. Do not let
    # their destination overwrite an explicitly chosen master or existing asset.
    import re
    automatic_paths = {_s2u_package(destination + "/" + re.sub(r"[^A-Za-z0-9_]", "_", n)) for n in automatic_source_names}
    for binding in bindings:
        if binding.get("mode", "MASTER") in {"MASTER", "EXISTING"} and binding.get("project") != unreal.Paths.get_project_file_path():
            raise RuntimeError("Unreal project changed; reload or verify the selected material before Push")
        target = binding.get("asset") or binding["master"]
        if _s2u_package(target) in automatic_paths:
            raise RuntimeError("Automatic GLB material destination conflicts with chosen Unreal asset: " + target
                               + ". Use explicit Unreal materials for all slots or change Content folder.")
    for binding in bindings:
        mode = binding.get("mode", "MASTER")
        if mode in {"GRAPH_MATERIAL", "GRAPH_INSTANCE"}:
            path = binding.get("asset") or binding["master"]
            generated = unreal.load_asset(path)
            if generated is None:
                generated = _s2u_compile_graph({"graph": binding["graph"], "path": path.split(".")[0], "owner": binding["graph_owner"]})
            if (not isinstance(generated, unreal.Material)
                    or unreal.EditorAssetLibrary.get_metadata_tag(generated, "ModernSend2UE.GraphOwner") != binding["graph_owner"]):
                raise RuntimeError("Generated material destination belongs to another asset: " + path)
        if mode in {"EXISTING", "GRAPH_MATERIAL"}:
            material = unreal.load_asset(binding["asset"])
            if not isinstance(material, (unreal.Material, unreal.MaterialInstanceConstant)):
                raise RuntimeError("Existing Unreal material not found (no generic fallback): " + binding["asset"])
            prepared.append((binding, material, [], material))
            continue
        master = unreal.load_asset(binding["master"])
        if not isinstance(master, unreal.Material):
            raise RuntimeError("Master Material not found: " + binding["master"])
        path = destination + "/" + binding["instance"]
        instance = unreal.load_asset(path) if unreal.EditorAssetLibrary.does_asset_exist(path) else None
        if instance is not None:
            if not isinstance(instance, unreal.MaterialInstanceConstant) or (
                unreal.EditorAssetLibrary.get_metadata_tag(instance, "ModernSend2UE.Owner") != binding["owner"]):
                raise RuntimeError("Instance destination belongs to another asset: " + path)
            parent = instance.get_editor_property("parent")
            if not parent or _s2u_package(parent.get_path_name()) != _s2u_package(master.get_path_name()):
                raise RuntimeError("Instance parent changed; read the instance before Push: " + path)
            values = _s2u_plan_instance_changes(instance, binding.get("baseline"), binding.get("local", {}))
        else:
            values = []
            for kind in ("scalar", "vector", "texture"):
                available = {str(n) for n in getattr(lib, "get_" + kind + "_parameter_names")(master)}
                for name, value in binding[kind].items():
                    if name not in available:
                        raise RuntimeError("Master parameter changed; reload in Blender: " + name)
                    values.append((kind, name, True, _s2u_resolve_value(kind, name, value)))
        prepared.append((binding, master, values, instance))
    return prepared

def _s2u_apply_masters(prepared, assets, destination):
    import unreal
    lib = unreal.MaterialEditingLibrary
    # Match imported slot labels before modifying any instance or mesh.
    assignments = [[] for _ in prepared]
    mesh_slots = []
    for mesh in assets:
        if isinstance(mesh, unreal.StaticMesh):
            prop = "static_materials"
        elif isinstance(mesh, unreal.SkeletalMesh):
            prop = "materials"
        else:
            continue
        slots = list(mesh.get_editor_property(prop))
        mesh_slots.append((mesh, prop, slots))
        for slot in slots:
            names = {str(slot.get_editor_property("imported_material_slot_name")),
                     str(slot.get_editor_property("material_slot_name"))}
            matches = [i for i, (binding, _, _, _) in enumerate(prepared)
                       if names.intersection(binding["slot_names"])]
            if len(matches) > 1:
                raise RuntimeError("Ambiguous imported material slot: " + str(names))
            if matches:
                assignments[matches[0]].append(slot)
    for index, matches in enumerate(assignments):
        if not matches:
            raise RuntimeError("Cannot match imported material slot for " + prepared[index][0]["source"])
    created = []
    expected_slots = []
    for index, (binding, master, values, instance) in enumerate(prepared):
        direct = binding.get("mode") in {"EXISTING", "GRAPH_MATERIAL"}
        if instance is None:
            instance = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
                binding["instance"], destination, unreal.MaterialInstanceConstant,
                unreal.MaterialInstanceConstantFactoryNew())
            if not instance:
                raise RuntimeError("Cannot create Material Instance: " + binding["instance"])
            unreal.EditorAssetLibrary.set_metadata_tag(instance, "ModernSend2UE.Owner", binding["owner"])
            lib.set_material_instance_parent(instance, master)
        if not direct:
            _s2u_write_instance_changes(instance, values)
        for slot in assignments[index]:
            slot.set_editor_property("material_interface", instance)
        if not direct:
            created.append(instance)
    for mesh, prop, slots in mesh_slots:
        expected = [slot.get_editor_property("material_interface") for slot in slots]
        mesh.set_editor_property(prop, slots)
        actual = list(mesh.get_editor_property(prop))
        if len(actual) != len(expected):
            raise RuntimeError("Material slot count changed while assigning: " + mesh.get_path_name())
        for index, (slot, target) in enumerate(zip(actual, expected)):
            assigned = slot.get_editor_property("material_interface")
            if (assigned.get_path_name() if assigned else None) != (target.get_path_name() if target else None):
                raise RuntimeError("Material assignment was not retained: " + mesh.get_path_name() + " slot " + str(index))
            if assigned:
                labels = {str(slot.get_editor_property("imported_material_slot_name")), str(slot.get_editor_property("material_slot_name"))}
                source_names = [b["source"] for b, _, _, _ in prepared if labels.intersection(b["slot_names"])]
                expected_slots.append({"mesh": mesh.get_path_name(), "slot": index, "asset": assigned.get_path_name(),
                                       "source": source_names[0] if source_names else ""})
    return created, expected_slots
'''

APPLY_MASTERS = _sync_helpers() + APPLY_MASTERS
