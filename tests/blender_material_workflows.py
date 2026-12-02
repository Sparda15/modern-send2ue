# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Real RNA choice migration, per-slot settings, asynchronous pick and GLB binding."""
from concurrent.futures import Future
import json
from pathlib import Path
import sys
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon
from modern_send2ue.materials import master_bindings, external_materials_only

class Layout:
    def __init__(self):
        self.ops, self.props = [], []
    def box(self): return self
    def row(self, **kw): return self
    def column(self, **kw): return self
    def label(self, **kw): pass
    def prop(self, owner, name, **kw):
        assert hasattr(owner, name), name
        self.props.append(name)
    def template_list(self, *args, **kw): pass
    def operator(self, identifier, **kw):
        result = SimpleNamespace(action="")
        self.ops.append(result)
        return result

addon.register()
try:
    addon._initialize_collections()
    cube = bpy.context.active_object
    bpy.data.collections["Export"].objects.link(cube)
    first, second = (bpy.data.materials.new(name) for name in ("Artist_Material", "Generated_Material"))
    cube.data.materials.clear()
    cube.data.materials.append(first)
    cube.data.materials.append(second)
    cube.data.polygons[0].material_index = 1
    a, b = first.modern_send2ue, second.modern_send2ue
    assert a.workflow == "BLENDER"
    a.enabled = True  # migrate saved 0.1.17 state, without rewriting the .blend
    assert a.workflow == "MASTER"
    a.workflow = "EXISTING"
    assert a.enabled and b.workflow == "BLENDER"
    assert not external_materials_only([cube])
    response = dict(path="/Game/MI_Artist.MI_Artist", type="MaterialInstanceConstant", project="Test.uproject")
    future = Future()
    future.set_result({"success": True, "output": [{"output": "MODERN_SEND2UE_ASSET:" + json.dumps(response)}]})
    addon._job = (future, bpy.context.scene.modern_send2ue, "PICK_EXISTING", (first, "", "EXISTING"))
    addon._poll()
    assert a.existing_path == response["path"] and a.verified_existing_path == a.existing_path
    assert not a.parameters and not a.instance_path
    b.workflow = "GRAPH"
    b.graph_instances = False
    bindings = master_bindings([cube], "SM_Cube", "/Game/Test")
    assert {x["mode"] for x in bindings} == {"EXISTING", "GRAPH_MATERIAL"}
    assert external_materials_only([cube])
    direct = next(x for x in bindings if x["mode"] == "GRAPH_MATERIAL")
    assert direct["asset"] == "/Game/Test/M_Generated_Material"
    assert "instance" not in direct
    b.graph_instances = True
    binding = next(x for x in master_bindings([cube], "SM_Cube", "/Game/Test") if x["source"] == second.name)
    assert binding["mode"] == "GRAPH_INSTANCE" and binding["master"] == direct["asset"]
    assert binding["instance"] == "MI_SM_Cube_Generated_Material"
    # Distinct Blender materials can request the same new master before it exists
    # in UE. Its source need not be assigned to any exported object.
    source = bpy.data.materials.new("Shared_Master_Source")
    b.graph_source = source
    try:
        master_bindings([cube], "SM_Cube", "/Game/Test")
        raise AssertionError("Non-generated shared source accepted")
    except ValueError as exc:
        assert "must use" in str(exc)
    source.modern_send2ue.workflow = "GRAPH"
    source.modern_send2ue.graph_path = "/Game/Materials/M_Shared"
    a.workflow = "GRAPH"
    a.graph_source = source
    cache = {}
    shared = master_bindings([cube], "SM_Cube", "/Game/Test", graph_cache=cache)
    assert len(cache) == 1 and len(shared) == 2
    assert {x["master"] for x in shared} == {"/Game/Materials/M_Shared"}
    assert {x["graph_owner"] for x in shared} == {source.name}
    assert len({x["instance"] for x in shared}) == 2
    assert shared[0]["graph"] is shared[1]["graph"]
    source.modern_send2ue.graph_source = second
    try:
        master_bindings([cube], "SM_Cube", "/Game/Test")
        raise AssertionError("Cyclic master references accepted")
    except ValueError as exc:
        assert "original master" in str(exc)
    source.modern_send2ue.graph_source = None
    a.workflow = "EXISTING"
    # Existing choices never show master generation or instance parameter editing.
    cube.active_material_index = 0
    layout = Layout()
    addon._draw_material_workflow(layout, bpy.context, slots=True)
    assert "existing_path" in layout.props and "master_path" not in layout.props
    assert {op.action for op in layout.ops} == {"PICK_EXISTING", "VERIFY_EXISTING"}
    cube.active_material_index = 1
    layout = Layout()
    addon._draw_material_workflow(layout, bpy.context)
    assert "graph_instances" in layout.props and "graph_source" in layout.props and "existing_path" not in layout.props
    assert "graph_path" not in layout.props  # only the source material owns the shared graph path
    assert hasattr(bpy.types, "S2UE_PT_material")
    # Real GLB retains both material slot names; submission disables fallback imports.
    settings = bpy.context.scene.modern_send2ue
    settings.destination = "/Game/Test"
    settings.cache_root = str(Path(__file__).resolve().parents[1] / "test_cache" / "workflows")
    class FakeClient:
        requests = []
        def execute_async(self, node_id, script, expected_host):
            line = next(line for line in script.splitlines() if line.startswith("_s2u_request ="))
            namespace = {"json": json}
            exec(line, namespace)
            request = namespace["_s2u_request"]
            self.requests.append(request)
            assert request["external_materials"]
            assert set(request["source_material_names"]) == {first.name, second.name}
            assert len(request["material_bindings"]) == 2
            child = next(x for x in request["material_bindings"] if x["source"] == second.name)
            assert child["graph_owner"] == source.name and child["master"] == "/Game/Materials/M_Shared"
            future = Future()
            future.set_result({"success": True, "output": [{"output": 'MODERN_SEND2UE_RESULT:{"ok":true,"assets":["/Game/Test/SM_Cube"]}'}]})
            return future
        def close(self): pass
    addon._client = FakeClient()
    batch = addon._make_batch(bpy.context, settings, {"address": "127.0.0.1"}, ())
    batch.tick()
    batch.tick()
    assert batch.done and not batch.error and len(addon._client.requests) == 1
    # Editing a verified path must never silently reuse the old selected asset.
    a.existing_path = "/Game/Other"
    try:
        master_bindings([cube], "SM_Cube", "/Game/Test")
        raise AssertionError("Unverified replacement accepted")
    except ValueError as exc:
        assert "verify" in str(exc)
    print("SEND2UE_MATERIAL_WORKFLOWS_OK: per-slot choices, legacy migration, exact asset pick, shared first-Push master, cycle rejection, actual GLB slot names")
finally:
    addon.unregister()
