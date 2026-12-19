"""Talk to a Bambu Lab printer on the local network: read its status, upload a file, start a print.

The printer must be in LAN Only mode with Developer Mode on (Settings > Network on
the printer's screen); otherwise it rejects third-party connections. It uses:
  MQTT over TLS, port 8883, user "bblp", password = the printer's access code
  FTPS (implicit TLS), port 990, same login, for uploading files
This follows the protocol as the community documents and uses it (OpenBambuAPI,
the ha-bambulab Home Assistant integration); Bambu Lab doesn't publish it.
"""

from __future__ import annotations

import ftplib
import json
import os
import socket
import ssl
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import paho.mqtt.client as mqtt

from . import printer

MQTT_PORT = 8883
FTPS_PORT = 990
BUSY_STATES = {"RUNNING", "PAUSE", "PREPARE", "SLICING"}


class PrinterError(Exception):
    pass


@dataclass
class Connection:
    ip: str
    serial: str
    access_code: str
    ca_file: Path | None

    @classmethod
    def from_config(cls, ca_file: Path | None) -> "Connection":
        cfg = printer.connection
        code = os.environ.get("BAMBU_ACCESS_CODE") or cfg.get("access_code", "")
        missing = [k for k, v in (("ip", cfg.get("ip")), ("serial", cfg.get("serial")), ("access_code", code)) if not v]
        if missing:
            raise PrinterError(
                f"The printer connection isn't set up yet (missing {', '.join(missing)} in local.toml). "
                "Run `uv run cad setup-printer` in a terminal to enter it."
            )
        return cls(cfg["ip"].strip(), cfg["serial"].strip().upper(), str(code).strip(), ca_file)

    def tls(self) -> ssl.SSLContext:
        if self.ca_file and cfg_bool("verify_tls", True):
            ctx = ssl.create_default_context(cafile=str(self.ca_file))
            ctx.check_hostname = False  # the certificate names the serial, not the IP; checked by hand below
            ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT  # Bambu's CA lacks extensions Python 3.13 insists on
        else:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        return ctx

    def check_identity(self, sock: ssl.SSLSocket) -> None:
        cert = sock.getpeercert()
        if not cert:
            return  # not verifying (no CA file); nothing to compare
        names = [v for rdn in cert.get("subject", ()) for k, v in rdn if k == "commonName"]
        if names and self.serial not in names:
            raise PrinterError(
                f"The printer at {self.ip} has serial {names[0]}, not {self.serial} as local.toml says. "
                "Check the IP address and serial number."
            )


def cfg_bool(key: str, default: bool) -> bool:
    return bool(printer.connection.get(key, default))


# ---------------------------------------------------------------- MQTT


class Mqtt:
    def __init__(self, conn: Connection):
        self.conn = conn
        self.state: dict = {}
        self.updated = threading.Event()
        self._connected = threading.Event()
        self._rc = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"cadkit-{uuid.uuid4().hex[:8]}",
                                  protocol=mqtt.MQTTv311)
        self.client.username_pw_set("bblp", conn.access_code)
        self.client.tls_set_context(conn.tls())
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def __enter__(self) -> "Mqtt":
        try:
            self.client.connect(self.conn.ip, int(printer.connection.get("mqtt_port", MQTT_PORT)), keepalive=30)
        except (OSError, ssl.SSLError) as exc:
            raise PrinterError(_network_hint(self.conn.ip, exc)) from None
        self.client.loop_start()
        if not self._connected.wait(15):
            self.client.loop_stop()
            raise PrinterError(f"The printer at {self.conn.ip} didn't answer. Is it on and on the same network?")
        if isinstance(self._rc, str):  # connected to the wrong printer
            self.client.loop_stop()
            raise PrinterError(self._rc)
        if self._rc != 0:
            self.client.loop_stop()
            raise PrinterError(
                f"The printer refused the connection ({self._rc}). Check the access code, and that "
                "LAN Only mode and Developer Mode are both on in the printer's network settings."
            )
        self.client.subscribe(f"device/{self.conn.serial}/report")
        self.request({"pushing": {"sequence_id": "0", "command": "pushall"}})
        return self

    def __exit__(self, *exc):
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        self._rc = reason_code.value if hasattr(reason_code, "value") else reason_code
        sock = client.socket()
        if self._rc == 0 and isinstance(sock, ssl.SSLSocket):
            try:
                self.conn.check_identity(sock)
            except PrinterError as exc:
                self._rc = str(exc)
        self._connected.set()

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except ValueError:
            return
        if isinstance(data.get("print"), dict):
            self.state.update(data["print"])  # A1 and P1 printers send partial updates
            self.updated.set()

    def request(self, payload: dict) -> None:
        self.client.publish(f"device/{self.conn.serial}/request", json.dumps(payload), qos=1)

    def wait_for(self, predicate, timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if predicate(self.state):
                return True
            self.updated.wait(min(1.0, max(0.0, end - time.time())))
            self.updated.clear()
        return predicate(self.state)


def _network_hint(ip: str, exc: Exception) -> str:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return (f"The printer at {ip} presented a certificate Bambu Lab's CA didn't sign ({exc.verify_message}). "
                "If you're sure it's your printer, set verify_tls = false under [printer] in local.toml.")
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f"Timed out reaching the printer at {ip}. Is it on and on the same network?"
    return f"Couldn't reach the printer at {ip}: {exc}"


# ---------------------------------------------------------------- status


def describe(state: dict) -> str:
    if not state:
        return "connected, but the printer hasn't reported its status yet"
    gstate = state.get("gcode_state", "?")
    parts = [f"state {gstate}"]
    if gstate in BUSY_STATES:
        if state.get("mc_remaining_time"):
            parts.append(f"{state.get('mc_percent', 0)}% done, {state['mc_remaining_time']} min left")
        if state.get("subtask_name"):
            parts.append(f"printing {state['subtask_name']}")
    if "nozzle_temper" in state:
        parts.append(f"nozzle {state['nozzle_temper']:.0f}°C, bed {state.get('bed_temper', 0):.0f}°C")
    if state.get("print_error"):
        parts.append(f"error code {state['print_error']}")
    if state.get("hms"):
        parts.append(f"{len(state['hms'])} printer alert(s) on its screen")
    return ", ".join(parts)


def status(conn: Connection) -> dict:
    with Mqtt(conn) as m:
        m.wait_for(lambda s: "gcode_state" in s, 10)
        return dict(m.state)


# ---------------------------------------------------------------- upload and start


class _ImplicitFTPS(ftplib.FTP_TLS):
    """FTPS with TLS from the first byte, reusing the control connection's TLS session for data
    (the printer requires both; Python's ftplib does neither on its own)."""

    def __init__(self, conn: Connection):
        super().__init__(context=conn.tls(), timeout=30)
        self._sock = None

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def upload(conn: Connection, local: Path, remote_name: str) -> str:
    """Upload a file to the printer's storage; returns its path there."""
    remote_dir = printer.connection.get("upload_dir") or printer.PROFILE.get("lan", {}).get("upload_dir", "/")
    remote = remote_dir.rstrip("/") + "/" + remote_name
    ftp = _ImplicitFTPS(conn)
    try:
        ftp.connect(conn.ip, int(printer.connection.get("ftps_port", FTPS_PORT)))
        conn.check_identity(ftp.sock)
        ftp.login("bblp", conn.access_code)
        ftp.prot_p()
        ftp.voidcmd("TYPE I")
        with local.open("rb") as f, ftp.transfercmd(f"STOR {remote}") as data:
            while chunk := f.read(1 << 16):
                data.sendall(chunk)
            # No TLS unwrap here: the printer never answers it and the upload would hang.
        ftp.voidresp()
    except ftplib.error_perm as exc:
        raise PrinterError(f"The printer refused the upload: {exc}. Is there an SD card in it?") from None
    except (OSError, ssl.SSLError) as exc:
        raise PrinterError(_network_hint(conn.ip, exc)) from None
    finally:
        try:
            ftp.close()
        except Exception:  # noqa: BLE001
            pass
    return remote


def start(conn: Connection, remote_name: str, title: str, plate: int = 1) -> dict:
    """Start printing an uploaded .gcode.3mf. Returns the printer's state once it reacts."""
    lan = {**printer.PROFILE.get("lan", {}), **printer.connection}
    url = lan.get("start_url", "ftp:///{file}").format(file=remote_name.lstrip("/"))
    use_ams = bool(lan.get("use_ams", False))
    bed_leveling = bool(lan.get("bed_leveling", True))
    flow_cali = bool(lan.get("flow_cali", False))
    payload = {
        "print": {
            "sequence_id": "0",
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "url": url,
            "subtask_name": title,
            "project_id": "0",
            "profile_id": "0",
            "task_id": "0",
            "subtask_id": "0",
            "bed_type": "auto",
            "timelapse": bool(lan.get("timelapse", False)),
            "bed_leveling": bed_leveling,
            "auto_bed_leveling": 1 if bed_leveling else 0,  # newer printers read these integer flags
            "flow_cali": flow_cali,
            "extrude_cali_flag": 1 if flow_cali else 0,
            "vibration_cali": bool(lan.get("vibration_cali", True)),
            "layer_inspect": bool(lan.get("layer_inspect", False)),
            "use_ams": use_ams,
            "ams_mapping": list(lan.get("ams_mapping", [0])),
        }
    }
    with Mqtt(conn) as m:
        m.wait_for(lambda s: "gcode_state" in s, 10)
        if m.state.get("gcode_state") in BUSY_STATES:
            raise PrinterError(f"The printer is busy ({describe(m.state)}). Nothing was started.")
        before_error = m.state.get("print_error", 0)
        m.request(payload)
        started = m.wait_for(
            lambda s: s.get("gcode_state") in {"PREPARE", "RUNNING"} or s.get("print_error", 0) not in (0, before_error)
            or s.get("gcode_state") == "FAILED",
            90,
        )
        state = dict(m.state)
    if not started:
        raise PrinterError(
            "Sent the print, but the printer didn't start within 90 seconds. Look at its screen. "
            "If it shows nothing, the start URL may be wrong for this model: older models (X1, P1, A1) take "
            "start_url = \"file:///sdcard/{file}\", newer ones \"ftp:///{file}\" (under [printer] in local.toml)."
        )
    if state.get("gcode_state") == "FAILED" or state.get("print_error"):
        raise PrinterError(f"The printer reported a problem: {describe(state)}. Check its screen.")
    return state


def check_reachable(ip: str, timeout: float = 3) -> bool:
    try:
        with socket.create_connection((ip, MQTT_PORT), timeout=timeout):
            return True
    except OSError:
        return False
