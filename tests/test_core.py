# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

import importlib.util
import json
from pathlib import Path
import socket
import sys
import threading
import time
import unittest
from unittest.mock import patch
import tempfile
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    package = "_send2ue_tests"
    if package not in sys.modules:
        namespace = ModuleType(package)
        namespace.__path__ = [str(ROOT / "modern_send2ue")]
        sys.modules[package] = namespace
    qualified = package + "." + name
    spec = importlib.util.spec_from_file_location(qualified, ROOT / "modern_send2ue" / (name + ".py"))
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[qualified] = loaded
    spec.loader.exec_module(loaded)
    return loaded


remote = module("remote_execution")
scripts = module("ue_scripts")
exporter = module("exporter")
naming = module("naming")


class NamingTests(unittest.TestCase):
    def test_custom_prefix_and_no_double_prefix(self):
        self.assertEqual(naming.asset_name("Hero", "SK_"), "SK_Hero")
        self.assertEqual(naming.asset_name("Hero", "SKM_"), "SKM_Hero")
        self.assertEqual(naming.asset_name("SM_Box", "SM_"), "SM_Box")
        self.assertEqual(naming.asset_name("Box", ""), "Box")

    def test_unsafe_names_rejected(self):
        for base in ("", "../Box", "Box.001", "A/B", "My Box", "CON"):
            with self.assertRaises(ValueError):
                naming.asset_name(base, "")


class ExportDirectoryTests(unittest.TestCase):
    def test_collision_never_reuses_existing_folder(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            existing = Path(root) / "send_existing"
            existing.mkdir()
            sentinel = existing / "keep.txt"
            sentinel.write_text("keep")
            with patch.object(exporter.uuid, "uuid4", side_effect=[
                    SimpleNamespace(hex="existing"), SimpleNamespace(hex="new")]):
                created = exporter.create_export_directory(root)
            self.assertEqual(created.name, "send_new")
            self.assertEqual(sentinel.read_text(), "keep")
            self.assertTrue(created.is_dir())


class TransportTests(unittest.TestCase):
    def test_fragmented_utf8_and_coalesced_json(self):
        left, right = socket.socketpair()
        payload = json.dumps({"text": "árbol"}, ensure_ascii=False).encode() + b'{"next":true}'
        def sender():
            for byte in payload:
                right.sendall(bytes([byte]))
            right.close()
        worker = threading.Thread(target=sender)
        worker.start()
        stream = remote.JsonStream(4096)
        try:
            self.assertEqual(stream.receive(left, time.monotonic() + 2), {"text": "árbol"})
            self.assertEqual(stream.receive(left, time.monotonic() + 2), {"next": True})
        finally:
            left.close()
            worker.join()

    def test_limits_and_disconnect(self):
        left, right = socket.socketpair()
        try:
            right.sendall(b'x' * 100)
            with self.assertRaises(remote.ProtocolError):
                remote.JsonStream(10).receive(left, time.monotonic() + 1)
            right.close()
            with self.assertRaises(ConnectionError):
                remote.JsonStream(100).receive(left, time.monotonic() + 1)
        finally:
            left.close()
            right.close()

    def test_wrong_destination(self):
        msg = json.loads(remote.encode_message("pong", "engine", "other"))
        with self.assertRaises(remote.ProtocolError):
            remote.validate_message(msg, "client")

    def test_tcp_callback_roundtrip(self):
        errors = []
        workers = []
        class Client(remote.RemoteExecution):
            def _udp(self):
                return self._track(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            def _send_udp(self, sock, kind, dest=None, data=None):
                if kind != "open_connection":
                    return
                def editor():
                    try:
                        with socket.create_connection((data["command_ip"], data["command_port"]), 2) as conn:
                            request = remote.JsonStream(4096).receive(conn, time.monotonic() + 2)
                            assert request["data"]["exec_mode"] == "ExecuteFile"
                            response = remote.encode_message("command_result", dest, self.node_id,
                                                             {"success": True, "output": []})
                            for offset in range(0, len(response), 7):
                                conn.sendall(response[offset:offset + 7])
                    except Exception as exc:
                        errors.append(exc)
                thread = threading.Thread(target=editor)
                workers.append(thread)
                thread.start()
        client = Client()
        try:
            self.assertTrue(client.execute_async("editor", "print('hello')", expected_host="127.0.0.1").result(5)["success"])
        finally:
            client.close()
            for thread in workers:
                thread.join()
        self.assertEqual(errors, [])


class PayloadTests(unittest.TestCase):
    def test_orientation_order_and_validation(self):
        for kind, skeleton in (("STATIC", ""), ("SKELETAL", ""), ("ANIMATION", "/Game/Rig")):
            script = scripts.build_import_script("/tmp/a.glb", kind=kind, skeleton=skeleton,
                                                 rotation=(10, -20, 90))
            namespace = {}
            exec(script.split("def _s2u_import")[0], namespace)
            self.assertEqual(namespace["_s2u_request"]["rotation"],
                             {"roll": 10, "pitch": -20, "yaw": 90})
            compile(script, "payload", "exec")
        for rotation in ((0, 0), (0, 0, float("nan")), (0, 181, 0)):
            with self.assertRaises(ValueError):
                scripts.build_import_script("/tmp/a.glb", rotation=rotation)

    def test_script_compiles_and_escapes_paths(self):
        script = scripts.build_import_script("C:/art/quote'\\mesh.glb")
        compile(script, "payload", "exec")
        namespace = {}
        exec(script.split("def _s2u_import")[0], namespace)
        self.assertEqual(namespace["_s2u_request"]["source"], "C:/art/quote'\\mesh.glb")

    def test_invalid_inputs(self):
        for destination in ("/Engine/X", "/Game/../X", "/Game/My Folder"):
            with self.assertRaises(ValueError):
                scripts.build_import_script("/tmp/a.glb", destination)
        with self.assertRaises(ValueError):
            scripts.build_import_script("/tmp/a.glb", kind="ANIMATION")

    def test_requires_completion_marker(self):
        with self.assertRaises(RuntimeError):
            scripts.parse_import_result({"success": True, "output": []})
        result = scripts.parse_import_result({"success": True, "output": [{"output":
            scripts.MARKER + json.dumps({"ok": True, "assets": ["/Game/Cube"]})}]})
        self.assertEqual(result["assets"], ["/Game/Cube"])


if __name__ == "__main__":
    unittest.main()
