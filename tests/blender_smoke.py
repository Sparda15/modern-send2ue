# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Run with blender --background --factory-startup --python tests/blender_smoke.py."""
import sys
from pathlib import Path
from concurrent.futures import Future

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bpy
import modern_send2ue as addon

addon.register()
try:
    addon._initialize_collections()
    assert len(bpy.data.collections["Export"].objects) == 0
    cube = bpy.context.active_object
    original_collections = set(cube.users_collection)
    assert bpy.ops.modern_send2ue.prepare_collection() == {"FINISHED"}
    assert cube.name in bpy.data.collections["Export"].objects
    assert original_collections.issubset(set(cube.users_collection))
    assert bpy.ops.modern_send2ue.prepare_collection() == {"FINISHED"}
    assert len(bpy.data.collections["Export"].objects) == 1
    assert hasattr(bpy.types, "S2UE_MT_pipeline")
    assert bpy.context.scene.modern_send2ue.animation_destination.endswith("/Animations")
    # No actual network request; prove offline loopback gets past operator validation.
    class FakeClient:
        def __init__(self, config):
            assert config.interface == "127.0.0.1"
        def discover_async(self):
            future = Future()
            future.set_result([])
            return future
        def close(self):
            pass
    addon.RemoteExecution = FakeClient
    assert not bpy.app.online_access, "Run this smoke test with --offline-mode"
    assert bpy.ops.modern_send2ue.action(action="DISCOVER") == {"FINISHED"}
    addon._poll()
    assert bpy.context.scene.modern_send2ue.status == "0 editor(s) discovered"
    # Exercise the actual completion callback over a long successful push session.
    from modern_send2ue.exporter import Export, create_export_directory
    import json
    root = Path(__file__).resolve().parents[1] / "test_cache" / "completion"
    settings = bpy.context.scene.modern_send2ue
    assert not settings.keep_sources
    def complete(export, success=True):
        from types import SimpleNamespace
        from modern_send2ue.batch import SendBatch
        future = Future()
        future.set_result({"success": success, "output": [{"output":
            'MODERN_SEND2UE_RESULT:' + json.dumps({"ok": True, "assets": ["/Game/Test"]})}]})
        addon._job = SendBatch([SimpleNamespace(name="Test")], lambda group: export,
                              lambda group, source: future, lambda *args: None,
                              keep_sources=export.keep_source)
        addon._poll()
        addon._poll()
    for _ in range(151):
        directory = create_export_directory(root)
        export = Export(directory, directory / "Export.glb")
        export.path.write_bytes(b"glTF")
        complete(export)
        assert not directory.exists()
    for keep, success in ((True, True), (False, False)):
        directory = create_export_directory(root)
        export = Export(directory, directory / "Export.glb", keep_source=keep)
        export.path.write_bytes(b"glTF")
        complete(export, success)
        assert export.path.exists()
        export.cleanup()
    assert not list(root.iterdir())
    print("SEND2UE_CLEANUP_OK: 151 successful pushes cleaned; opt-in and failed sources retained")
    print("SEND2UE_SMOKE_OK: registration, collection, idempotency, offline loopback")
finally:
    addon.unregister()
assert not hasattr(bpy.types.Scene, "modern_send2ue")
