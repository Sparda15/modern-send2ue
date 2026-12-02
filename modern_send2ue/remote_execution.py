# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

"""Independent UE Python Remote Execution client, protocol v1.

UE connects back to our TCP listener. TCP carries unframed UTF-8 JSON,
not newline-delimited JSON or a length-prefixed protocol. No bpy dependency.
Only use on trusted networks: this protocol has no authentication or TLS.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import codecs
import json
import socket
import threading
import time
import uuid


class ProtocolError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    multicast_group: str = "239.0.0.1"
    multicast_port: int = 6766
    interface: str = "127.0.0.1"
    command_host: str = "127.0.0.1"
    command_port: int = 0
    connect_timeout: float = 10.0
    command_timeout: float = 300.0
    max_response_bytes: int = 16 * 1024 * 1024


def encode_message(kind, source, dest=None, data=None):
    message = dict(version=1, magic="ue_py", type=kind, source=source)
    if dest is not None:
        message["dest"] = dest
    if data is not None:
        message["data"] = data
    return json.dumps(message, ensure_ascii=True).encode("utf-8")


def validate_message(message, destination):
    if not isinstance(message, dict):
        raise ProtocolError("Expected JSON object")
    if message.get("version") != 1 or message.get("magic") != "ue_py":
        raise ProtocolError("Unsupported Unreal remote execution protocol")
    if message.get("dest") not in (None, destination):
        raise ProtocolError("Message addressed to another client")
    if not isinstance(message.get("source"), str):
        raise ProtocolError("Missing remote node ID")
    return message


class JsonStream:
    """Handles fragmented UTF-8, fragmented JSON and coalesced messages."""
    def __init__(self, limit):
        self.limit = limit
        self.size = 0
        self.buffer = ""
        self.decoder = codecs.getincrementaldecoder("utf-8")()

    def receive(self, connection, deadline):
        while True:
            stripped = self.buffer.lstrip()
            if stripped:
                try:
                    value, end = json.JSONDecoder().raw_decode(stripped)
                except json.JSONDecodeError:
                    pass
                else:
                    self.buffer = stripped[end:]
                    self.size = len(self.buffer.encode("utf-8"))
                    return value
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Unreal command timed out; execution may still be running")
            connection.settimeout(remaining)
            chunk = connection.recv(65536)
            if not chunk:
                raise ConnectionError("Unreal closed the command connection")
            self.size += len(chunk)
            if self.size > self.limit:
                raise ProtocolError("Unreal response exceeds configured size limit")
            self.buffer += self.decoder.decode(chunk)


class RemoteExecution:
    """Single worker serializes commands; Futures never call Blender APIs."""
    def __init__(self, config=None):
        self.config = config or Config()
        self.node_id = str(uuid.uuid4())
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Send2UE")
        self._lock = threading.Lock()
        self._sockets = set()
        self._closed = False

    def _track(self, sock):
        with self._lock:
            if self._closed:
                sock.close()
                raise RuntimeError("Client closed")
            self._sockets.add(sock)
        return sock

    def _release(self, sock):
        with self._lock:
            self._sockets.discard(sock)
        sock.close()

    def _udp(self):
        c = self.config
        sock = self._track(socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP))
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", c.multicast_port))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                            socket.inet_aton(c.multicast_group) + socket.inet_aton(c.interface))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(c.interface))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
            return sock
        except Exception:
            self._release(sock)
            raise

    def _send_udp(self, sock, kind, dest=None, data=None):
        sock.sendto(encode_message(kind, self.node_id, dest, data),
                    (self.config.multicast_group, self.config.multicast_port))

    def discover_async(self, duration=2.0):
        return self._executor.submit(self.discover, duration)

    def discover(self, duration=2.0):
        sock = self._udp()
        nodes = {}
        deadline = time.monotonic() + duration
        next_ping = 0
        try:
            while time.monotonic() < deadline:
                if time.monotonic() >= next_ping:
                    self._send_udp(sock, "ping")
                    next_ping = time.monotonic() + 0.5
                sock.settimeout(min(0.2, max(0.001, deadline - time.monotonic())))
                try:
                    raw, address = sock.recvfrom(65535)
                    msg = validate_message(json.loads(raw), self.node_id)
                except (socket.timeout, ValueError, ProtocolError, UnicodeError):
                    continue
                if msg.get("type") == "pong" and msg["source"] != self.node_id:
                    nodes[msg["source"]] = dict(node_id=msg["source"], address=address[0],
                                                data=msg.get("data", {}))
            return sorted(nodes.values(), key=lambda node: node["node_id"])
        finally:
            self._release(sock)

    def execute_async(self, node_id, command, *, expected_host=None):
        return self._executor.submit(self.execute, node_id, command, expected_host=expected_host)

    def execute(self, node_id, command, *, expected_host=None):
        udp = self._udp()
        listener = self._track(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
        connection = None
        try:
            listener.bind((self.config.command_host, self.config.command_port))
            listener.listen(1)
            deadline = time.monotonic() + self.config.connect_timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Unreal did not connect to the TCP callback listener")
                self._send_udp(udp, "open_connection", node_id,
                               dict(command_ip=self.config.command_host,
                                    command_port=listener.getsockname()[1]))
                listener.settimeout(min(1.0, remaining))
                try:
                    candidate, address = listener.accept()
                except socket.timeout:
                    continue
                if expected_host and address[0] != expected_host:
                    candidate.close()
                    continue
                connection = self._track(candidate)
                break
            connection.settimeout(self.config.command_timeout)
            connection.sendall(encode_message("command", self.node_id, node_id,
                               dict(command=command, unattended=True, exec_mode="ExecuteFile")))
            result = JsonStream(self.config.max_response_bytes).receive(
                connection, time.monotonic() + self.config.command_timeout)
            validate_message(result, self.node_id)
            if result.get("source") != node_id or result.get("type") != "command_result":
                raise ProtocolError("Unexpected Unreal command response")
            data = result.get("data")
            if not isinstance(data, dict) or not isinstance(data.get("success"), bool):
                raise ProtocolError("Missing command success status")
            return data
        finally:
            try:
                self._send_udp(udp, "close_connection", node_id)
            except OSError:
                pass
            if connection is not None:
                self._release(connection)
            self._release(listener)
            self._release(udp)

    def close(self):
        with self._lock:
            self._closed = True
            sockets = list(self._sockets)
            self._sockets.clear()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        self._executor.shutdown(wait=False, cancel_futures=True)
