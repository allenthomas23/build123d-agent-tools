"""Opt-in local TLS printer. No access to a real printer or keychain."""

import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from cadkit import bambu_lan as lan, printer


def listen():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    server.settimeout(15)
    return server


def packet(stream):
    kind = stream.read(1)
    if not kind:
        return 0, b""
    size = 0
    for i in range(4):
        b = stream.read(1)[0]
        size += (b & 127) << (7 * i)
        if b < 128:
            return kind[0] >> 4, stream.read(size)
    raise ValueError("invalid MQTT packet")


@unittest.skipUnless(os.getenv("CAD_LOOPBACK") == "1" and shutil.which("openssl"), "optional TLS simulation")
class TestLoopback(unittest.TestCase):
    def broker(self, client):
        with client.makefile("rb") as stream:
            kind, data = packet(stream)
            self.assertEqual(kind, 1)
            self.assertIn(b"dummy", data)
            client.sendall(b"\x20\x02\x00\x00")
            while True:
                kind, data = packet(stream)
                if kind in (0, 14):
                    return
                if kind == 8:
                    client.sendall(b"\x90\x03" + data[:2] + b"\0")
                if kind == 3:
                    pos = 2 + int.from_bytes(data[:2], "big")
                    client.sendall(b"\x40\x02" + data[pos : pos + 2])
                    msg = json.loads(data[pos + 2 :])
                    state = "IDLE"
                    if "print" in msg:
                        self.payload = msg["print"]
                        state = "PREPARE"
                    topic = b"device/TESTSERIAL/report"
                    body = (
                        len(topic).to_bytes(2, "big")
                        + topic
                        + json.dumps({"print": {"gcode_state": state}}).encode()
                    )
                    client.sendall(bytes([48, len(body)]) + body)

    def ftps(self, client):
        with listen() as passive, client.makefile("rb") as stream:
            a, b = divmod(passive.getsockname()[1], 256)
            client.sendall(b"220 ready\r\n")
            for line in stream:
                cmd = line.split()[0]
                if cmd == b"STOR":
                    client.sendall(b"150 ready\r\n")
                    with self.context.wrap_socket(passive.accept()[0], server_side=True) as data:
                        self.reused = data.session_reused
                        self.received = data.makefile("rb").read()
                    client.sendall(b"226 done\r\n")
                else:
                    answer = {
                        b"USER": "331 password",
                        b"PASS": "230 ok",
                        b"PASV": f"227 passive (127,0,0,1,{a},{b})",
                    }.get(cmd, "200 ok")
                    client.sendall((answer + "\r\n").encode())

    def run_server(self, server, handler, count):
        try:
            for _ in range(count):
                sock, _ = server.accept()
                sock.settimeout(12)
                with self.context.wrap_socket(sock, server_side=True) as client:
                    handler(client)
        except Exception as exc:
            self.errors.append(exc)

    def test_network(self):
        with tempfile.TemporaryDirectory() as tmp, listen() as mqtt, listen() as ftp:
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-days",
                    "1",
                    "-keyout",
                    "key.pem",
                    "-out",
                    "cert.pem",
                    "-subj",
                    "/CN=TESTSERIAL",
                ],
                cwd=tmp,
                check=True,
                capture_output=True,
            )
            cert = Path(tmp) / "cert.pem"
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.context.load_cert_chain(cert, Path(tmp) / "key.pem")
            self.errors = []
            threads = []
            for server, handler, count in [(mqtt, self.broker, 2), (ftp, self.ftps, 1)]:
                t = threading.Thread(target=self.run_server, args=(server, handler, count), daemon=True)
                t.start()
                threads.append(t)
            config = dict(mqtt_port=mqtt.getsockname()[1], ftps_port=ftp.getsockname()[1])
            conn = lan.Connection("127.0.0.1", "TESTSERIAL", "dummy", cert)
            data = bytes(range(256)) * 600
            with (
                patch.object(printer, "connection", config),
                patch.object(printer, "PROFILE", {"lan": {"start_url": "file:///sdcard/{file}"}}),
            ):
                lan.ready(lan.status(conn))
                path = lan.upload(conn, data, "test.gcode.3mf")
                state = lan.start(conn, path, "test", plate=2)
            for t in threads:
                t.join(2)
            self.assertFalse(self.errors)
            self.assertEqual(data, self.received)
            self.assertTrue(self.reused)
            self.assertEqual(self.payload["param"], "Metadata/plate_2.gcode")
            self.assertEqual(self.payload["url"], "file:///sdcard/test.gcode.3mf")
            self.assertEqual(state["gcode_state"], "PREPARE")
