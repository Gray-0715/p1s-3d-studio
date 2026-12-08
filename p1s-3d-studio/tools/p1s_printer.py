"""
Bambu Lab P1S Combo controller:
  - Auto-discovers P1S on local LAN via SSDP (239.255.255.250:1990)
  - Reads saved printer serial & access code from BambuStudio.conf (never prints secrets)
  - Live telemetry & 4-color AMS slot inspection over local TLS MQTT (port 8883)
  - Direct print upload (FTPS port 990) + MQTT start (port 8883) in LAN + Developer Mode
  - Clean fallback to opening the sliced .3mf directly in Bambu Studio when in Cloud Mode
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import time
from pathlib import Path

import paho.mqtt.client as mqtt

def _load_dotenv() -> None:
    """Load key=value pairs from .env if present (without overriding existing env vars)."""
    for candidate in (
        Path(__file__).resolve().parent.parent.parent / ".env",
        Path(__file__).resolve().parent.parent / ".env",
    ):
        if candidate.is_file():
            for raw in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v and k not in os.environ:
                    os.environ[k] = v


_load_dotenv()

STUDIO_ROOT = Path(os.environ.get("P1S_STUDIO_ROOT") or Path(__file__).resolve().parent.parent)
PRINTER_CACHE_FILE = STUDIO_ROOT / "printer_cache.json"
BAMBU_STUDIO_EXE = Path(os.environ.get("BAMBU_STUDIO_EXE") or r"C:\Program Files\Bambu Studio\bambu-studio.exe")
BAMBU_CONF_PATH = Path(os.environ.get("APPDATA", "")) / "BambuStudio" / "BambuStudio.conf"


def load_bambu_conf_credentials() -> tuple[str | None, str | None]:
    """Read (serial, access_code) from local BambuStudio.conf without exposing secrets."""
    if not BAMBU_CONF_PATH.exists():
        return None, None
    txt = BAMBU_CONF_PATH.read_text(encoding="utf-8", errors="ignore").lstrip()
    obj, _ = json.JSONDecoder().raw_decode(txt)
    ac = obj.get("access_code", {})
    if isinstance(ac, dict) and ac:
        # Prefer P1S serials (prefix 01P)
        for serial, code in ac.items():
            if serial.startswith("01P") and code:
                return serial, str(code)
        for serial, code in ac.items():
            if code:
                return serial, str(code)
    return None, None


def discover_printer(timeout_s: float = 6.5, prefer_cache: bool = False) -> dict | None:
    """Listen for Bambu Lab SSDP announcements on multicast 239.255.255.250:1990."""
    if prefer_cache and PRINTER_CACHE_FILE.exists():
        try:
            cached = json.loads(PRINTER_CACHE_FILE.read_text(encoding="utf-8"))
            ip = cached.get("ip")
            if ip:
                sock = socket.create_connection((ip, 8883), timeout=0.8)
                sock.close()
                cached["from_cache"] = True
                return cached
        except Exception:
            pass

    found = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", 1990))
        mreq = struct.pack("4sl", socket.inet_aton("239.255.255.250"), socket.INADDR_ANY)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        s.settimeout(0.4)
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            try:
                data, addr = s.recvfrom(4096)
                msg = data.decode("utf-8", errors="ignore")
                if "bambu" in msg.lower() or "usn:" in msg.lower():
                    kv = {}
                    for line in msg.splitlines():
                        if ":" in line:
                            k, v = line.split(":", 1)
                            kv[k.strip()] = v.strip()
                    found = {
                        "ip": kv.get("Location", addr[0]),
                        "serial": kv.get("USN", ""),
                        "model": kv.get("DevModel.bambu.com", ""),
                        "name": kv.get("DevName.bambu.com", ""),
                        "connect_mode": kv.get("DevConnect.bambu.com", ""),
                        "firmware": kv.get("DevVersion.bambu.com", ""),
                        "discovered_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    break
            except socket.timeout:
                pass
        s.close()
    except Exception:
        pass

    if found:
        PRINTER_CACHE_FILE.write_text(json.dumps(found, indent=2), encoding="utf-8")
        return found

    if PRINTER_CACHE_FILE.exists():
        try:
            cached = json.loads(PRINTER_CACHE_FILE.read_text(encoding="utf-8"))
            cached["from_cache"] = True
            return cached
        except Exception:
            pass
    return None


def resolve_connection(ip_override: str | None = None, fresh_ssdp: bool = False) -> tuple[dict, str]:
    info = discover_printer(prefer_cache=not fresh_ssdp) or {}
    if ip_override:
        info["ip"] = ip_override
    elif not info.get("ip") and os.environ.get("BAMBU_PRINTER_IP"):
        info["ip"] = os.environ["BAMBU_PRINTER_IP"]
    conf_serial, access_code = load_bambu_conf_credentials()
    if not info.get("serial"):
        info["serial"] = os.environ.get("BAMBU_PRINTER_SERIAL") or conf_serial
    access_code = os.environ.get("BAMBU_ACCESS_CODE") or access_code
    if not info.get("ip"):
        raise RuntimeError("P1S printer not discovered on LAN. Ensure printer is powered on and on the same Wi-Fi.")
    if not info.get("serial") or not access_code:
        raise RuntimeError("Missing P1S serial or access code in .env or BambuStudio.conf.")
    return info, access_code


def fetch_mqtt_status(ip: str, serial: str, access_code: str, timeout_s: float = 5.0) -> dict:
    received: dict = {}

    def on_connect(client, userdata, flags, reason_code, properties=None):
        if str(reason_code) in ("Success", "0"):
            client.subscribe(f"device/{serial}/report")
            client.publish(f"device/{serial}/request", json.dumps({"pushing": {"sequence_id": "0", "command": "pushall"}}))

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8", errors="ignore"))
            if "print" in payload:
                received.update(payload["print"])
        except Exception:
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set("bblp", access_code)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    client.tls_set_context(ctx)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(ip, 8883, keepalive=15)
    client.loop_start()
    t0 = time.time()
    while time.time() - t0 < timeout_s and "gcode_state" not in received:
        time.sleep(0.2)
    time.sleep(0.4)
    client.loop_stop()
    client.disconnect()
    return received


def parse_ams_slots(status: dict) -> list[dict]:
    slots = []
    ams_root = status.get("ams", {})
    units = ams_root.get("ams", []) if isinstance(ams_root, dict) else []
    for unit in units:
        uid = int(unit.get("id", 0))
        for tray in unit.get("tray", []):
            tid = int(tray.get("id", 0))
            col = str(tray.get("tray_color", ""))
            hex6 = ("#" + col[:6].upper()) if len(col) >= 6 else ""
            slots.append(
                {
                    "ams_unit": uid,
                    "slot_index": uid * 4 + tid,
                    "slot_number": uid * 4 + tid + 1,
                    "type": tray.get("tray_type") or "EMPTY",
                    "sub_brand": tray.get("tray_sub_brands") or "",
                    "color_hex": hex6,
                    "nozzle_temp_min": tray.get("nozzle_temp_min"),
                    "nozzle_temp_max": tray.get("nozzle_temp_max"),
                }
            )
    return slots


def upload_via_ftps(local_file: Path, ip: str, access_code: str, remote_name: str) -> None:
    """Upload sliced .gcode.3mf to P1S SD card via Implicit FTPS on port 990 using curl stdin config (hides secret)."""
    url = f"ftps://{ip}:990/{remote_name}"
    cfg = f'user = "bblp:{access_code}"\n'
    proc = subprocess.run(
        [
            "curl.exe",
            "--ftp-ssl",
            "--ssl-reqd",
            "-k",
            "--silent",
            "--show-error",
            "--fail",
            "--config",
            "-",
            "-T",
            str(local_file),
            url,
        ],
        input=cfg,
        text=True,
        capture_output=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FTPS upload failed (exit {proc.returncode}): {proc.stderr.strip()}")


def start_print_mqtt(
    ip: str,
    serial: str,
    access_code: str,
    remote_name: str,
    plate: int = 1,
    use_ams: bool = True,
    ams_mapping: list[int] | None = None,
    bed_leveling: bool = True,
    flow_cali: bool = False,
    timelapse: bool = False,
    bed_type: str = "textured_plate",
) -> dict:
    """Send project_file MQTT start command and await immediate acknowledgement/state transition."""
    ack: dict = {"accepted": False, "messages": []}

    payload = {
        "print": {
            "sequence_id": str(int(time.time())),
            "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "file": remote_name,
            "url": f"ftp:///{remote_name}",
            "subtask_name": Path(remote_name).stem.replace(".gcode", ""),
            "project_id": "0",
            "profile_id": "0",
            "task_id": "0",
            "subtask_id": "0",
            "plate_index": plate,
            "bed_type": bed_type,
            "timelapse": bool(timelapse),
            "bed_leveling": bool(bed_leveling),
            "flow_cali": bool(flow_cali),
            "vibration_cali": False,
            "layer_inspect": False,
            "use_ams": bool(use_ams),
        }
    }
    if use_ams and ams_mapping:
        payload["print"]["ams_mapping"] = ams_mapping

    def on_connect(client, userdata, flags, reason_code, properties=None):
        if str(reason_code) in ("Success", "0"):
            client.subscribe(f"device/{serial}/report")
            client.publish(f"device/{serial}/request", json.dumps(payload))

    def on_message(client, userdata, msg):
        try:
            d = json.loads(msg.payload.decode("utf-8", errors="ignore"))
            p = d.get("print", {})
            if p.get("command") == "project_file" or p.get("result") or p.get("gcode_state") in ("PREPARE", "RUNNING"):
                ack["messages"].append({k: p.get(k) for k in ("command", "result", "reason", "gcode_state", "err_code") if k in p})
                if str(p.get("result", "")).lower() == "success" or p.get("gcode_state") in ("PREPARE", "RUNNING"):
                    ack["accepted"] = True
        except Exception:
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.username_pw_set("bblp", access_code)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    client.tls_set_context(ctx)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(ip, 8883, keepalive=15)
    client.loop_start()
    t0 = time.time()
    while time.time() - t0 < 10.0 and not ack["accepted"]:
        if any(str(m.get("result", "")).lower() == "failed" for m in ack["messages"]):
            break
        time.sleep(0.3)
    client.loop_stop()
    client.disconnect()
    return ack


def open_in_bambu_studio(file_path: Path) -> None:
    if not BAMBU_STUDIO_EXE.exists():
        raise FileNotFoundError(f"Bambu Studio not found at {BAMBU_STUDIO_EXE}")
    subprocess.Popen([str(BAMBU_STUDIO_EXE), str(file_path)])


def cmd_discover(args) -> int:
    info = discover_printer()
    if not info:
        print(json.dumps({"found": False}, indent=2))
        return 1
    print(json.dumps({"found": True, **info}, indent=2))
    return 0


def cmd_status(args) -> int:
    info, access_code = resolve_connection(args.ip, fresh_ssdp=True)
    st = fetch_mqtt_status(info["ip"], info["serial"], access_code)
    out = {
        "printer": {
            "name": info.get("name", "P1S"),
            "ip": info["ip"],
            "model": info.get("model", "C12"),
            "firmware": info.get("firmware", ""),
            "connect_mode": info.get("connect_mode", ""),
        },
        "state": st.get("gcode_state", "UNKNOWN"),
        "progress_pct": st.get("mc_percent"),
        "remaining_min": st.get("mc_remaining_time"),
        "layer": f"{st.get('layer_num', 0)}/{st.get('total_layer_num', 0)}",
        "nozzle_temp_c": st.get("nozzle_temper"),
        "nozzle_target_c": st.get("nozzle_target_temper"),
        "bed_temp_c": st.get("bed_temper"),
        "bed_target_c": st.get("bed_target_temper"),
        "nozzle_diameter_mm": st.get("nozzle_diameter"),
        "subtask_name": st.get("subtask_name"),
        "ams_slots": parse_ams_slots(st),
    }
    print(json.dumps(out, indent=2))
    return 0


def cmd_ams(args) -> int:
    info, access_code = resolve_connection(args.ip, fresh_ssdp=True)
    st = fetch_mqtt_status(info["ip"], info["serial"], access_code)
    print(json.dumps(parse_ams_slots(st), indent=2))
    return 0


def cmd_open(args) -> int:
    p = Path(args.file).resolve()
    if not p.exists():
        print(f"ERROR: File not found: {p}", file=sys.stderr)
        return 1
    open_in_bambu_studio(p)
    print(json.dumps({"opened_in_bambu_studio": str(p)}, indent=2))
    return 0


def cmd_print(args) -> int:
    fpath = Path(args.file).resolve()
    if not fpath.exists():
        print(f"ERROR: File not found: {fpath}", file=sys.stderr)
        return 1

    if args.open_studio:
        open_in_bambu_studio(fpath)
        print(json.dumps({"mode": "bambu_studio_gui", "opened": str(fpath)}, indent=2))
        return 0

    info, access_code = resolve_connection(args.ip, fresh_ssdp=True)
    st = fetch_mqtt_status(info["ip"], info["serial"], access_code)
    cur_state = st.get("gcode_state", "UNKNOWN")
    if cur_state in ("RUNNING", "PREPARE") and not args.force:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"Printer is currently busy (state={cur_state}, job={st.get('subtask_name')}). Aborting for safety.",
                },
                indent=2,
            )
        )
        return 2

    connect_mode = str(info.get("connect_mode", "")).lower()
    if connect_mode == "cloud" and not args.try_lan_anyway:
        # Firmware 01.08+ in Cloud mode blocks raw local MQTT project_file unless LAN Only + Developer Mode is enabled
        open_in_bambu_studio(fpath)
        print(
            json.dumps(
                {
                    "ok": True,
                    "method": "bambu_studio_cloud_handoff",
                    "reason": (
                        f"P1S ({info.get('name')}, fw {info.get('firmware')}) is in Cloud mode, which blocks raw local "
                        "MQTT print-start on Bambu firmware 01.08+. Opened the sliced .3mf directly in Bambu Studio "
                        "ready for one-click 'Print plate'. To enable 100% zero-click CLI printing directly from chat, "
                        "enable Settings -> WLAN -> LAN Only Mode + Developer Mode on the P1S screen."
                    ),
                    "file": str(fpath),
                    "printer_state": cur_state,
                },
                indent=2,
            )
        )
        return 0

    # LAN + Developer Mode: direct FTPS upload + MQTT project_file start!
    remote_name = fpath.name
    if not remote_name.endswith(".3mf"):
        raise RuntimeError("Direct LAN printing requires a sliced .gcode.3mf file (run slice_p1s.py first).")

    upload_via_ftps(fpath, info["ip"], access_code, remote_name)
    ams_map = [int(x) for x in args.ams_mapping.split(",")] if args.ams_mapping else None
    ack = start_print_mqtt(
        ip=info["ip"],
        serial=info["serial"],
        access_code=access_code,
        remote_name=remote_name,
        plate=args.plate,
        use_ams=not args.no_ams,
        ams_mapping=ams_map,
        bed_leveling=not args.no_bed_leveling,
        timelapse=args.timelapse,
        bed_type=args.bed_type,
    )
    if not ack["accepted"] and args.open_studio_fallback:
        open_in_bambu_studio(fpath)
        ack["fallback_opened_in_bambu_studio"] = str(fpath)

    print(
        json.dumps(
            {
                "ok": ack["accepted"],
                "method": "direct_lan_ftps_mqtt",
                "remote_file": remote_name,
                "ack": ack,
            },
            indent=2,
        )
    )
    return 0 if ack["accepted"] else 3


def main() -> int:
    parser = argparse.ArgumentParser(description="Bambu Lab P1S Combo LAN controller & Bambu Studio handoff.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("discover", help="Discover P1S on LAN via SSDP")

    p_st = sub.add_parser("status", help="Read live printer status & AMS slots")
    p_st.add_argument("--ip", help="Override printer IP")

    p_ams = sub.add_parser("ams", help="List loaded 4-slot AMS colors and filament types")
    p_ams.add_argument("--ip", help="Override printer IP")

    p_open = sub.add_parser("open", help="Open .3mf or .stl directly in Bambu Studio")
    p_open.add_argument("file", help="Path to .3mf or .stl")

    p_pr = sub.add_parser("print", help="Send a sliced .gcode.3mf to the P1S (LAN FTPS+MQTT or Bambu Studio handoff)")
    p_pr.add_argument("file", help="Path to sliced .gcode.3mf")
    p_pr.add_argument("--ip", help="Override printer IP")
    p_pr.add_argument("--plate", type=int, default=1)
    p_pr.add_argument("--ams-mapping", help="Comma-separated 0-based AMS slot indices, e.g. 0,1,2,3")
    p_pr.add_argument("--no-ams", action="store_true")
    p_pr.add_argument("--no-bed-leveling", action="store_true")
    p_pr.add_argument("--timelapse", action="store_true")
    p_pr.add_argument("--bed-type", default="textured_plate")
    p_pr.add_argument("--force", action="store_true", help="Ignore active print safety check")
    p_pr.add_argument("--try-lan-anyway", action="store_true", help="Attempt FTPS+MQTT even if SSDP reports cloud mode")
    p_pr.add_argument("--open-studio", action="store_true", help="Open directly in Bambu Studio")
    p_pr.add_argument("--open-studio-fallback", action="store_true", default=True)

    args = parser.parse_args()
    dispatch = {
        "discover": cmd_discover,
        "status": cmd_status,
        "ams": cmd_ams,
        "open": cmd_open,
        "print": cmd_print,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
