"""Waybar status module and unified sensor CLI for HUAWEI FreeBuds 6.

Talks to OpenFreebuds's local StupidRPC/HTTP server (127.0.0.1:19823) so it
never contends for Bluetooth RFCOMM channel 1, and enriches the output with
live PipeWire audio codec/profile telemetry from pw-dump.

Subcommands:
  status          Print Waybar JSON (default)
  sensors         Print unified JSON of all SPP + PipeWire sensors
  cycle-anc       Cycle ANC mode (normal -> cancellation -> awareness)
  toggle-quality  Toggle sound quality preference (LDAC quality <-> connectivity)
  settings        Open/focus the OpenFreebuds Qt settings window
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

DEFAULT_BASE_URL = os.environ.get("OPENFREEBUDS_RPC_URL", "http://127.0.0.1:19823")
DEFAULT_MAC = os.environ.get("FREEBUDS_MAC", "C0:DA:5E:08:D4:4C")
TIMEOUT_SEC = 1.5
WAYBAR_SIGNAL = 8  # matches "signal": 8 in waybar config

STATE_CONNECTED = 3

ANC_LABELS = {
    "cancellation": "ANC",
    "awareness": "Awareness",
    "normal": "Off",
}

ANC_PILL_TAG = {
    "cancellation": " ANC",
    "awareness": " AWR",
    "normal": "",
}

QUALITY_LABELS = {
    "sqp_quality": "LDAC (Quality)",
    "sqp_connectivity": "AAC/SBC (Connectivity)",
}

PROFILE_CODEC_MAP = {
    "a2dp-sink-ldac": "LDAC",
    "a2dp-sink-aac": "AAC",
    "a2dp-sink-sbc_xq": "SBC-XQ",
    "a2dp-sink-sbc": "SBC",
    "a2dp-sink": "A2DP",
    "headset-head-unit-cvsd": "HFP CVSD",
    "headset-head-unit-msbc": "HFP mSBC",
    "headset-head-unit": "HFP",
    "bap-sink": "LE LC3",
    "bap-duplex": "LE LC3 Duplex",
    "off": "Off",
}


def as_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return None


def rpc_call(base_url, method, args=None, kwargs=None, timeout=TIMEOUT_SEC):
    payload = json.dumps({
        "args": args if args is not None else [],
        "kwargs": kwargs if kwargs is not None else {},
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/__rpc__/{method}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_get(base_url, path, timeout=TIMEOUT_SEC):
    req = urllib.request.Request(f"{base_url}{path}", method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def signal_waybar():
    # Match exact process name (-x) so `freebuds-waybar` never signals itself.
    for proc_name in (".waybar-wrapped", "waybar"):
        subprocess.run(
            ["pkill", f"-RTMIN+{WAYBAR_SIGNAL}", "-x", proc_name],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def _codec_from_profile(profile, description):
    if description:
        lower = description.lower()
        marker = "codec "
        idx = lower.find(marker)
        if idx != -1:
            rest = description[idx + len(marker):].strip()
            name = rest.split(")")[0].split(",")[0].strip()
            if name:
                return name
    return PROFILE_CODEC_MAP.get(profile, profile or "Unknown")


def parse_pipewire_audio(pw_objects, mac=DEFAULT_MAC):
    """Extract active Bluetooth audio profile and codec from pw-dump JSON."""
    card_name = "bluez_card." + mac.upper().replace(":", "_")
    for obj in pw_objects or []:
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if props.get("device.name") != card_name:
            continue
        params = info.get("params") or {}
        active_list = params.get("Profile") or []
        enum_list = params.get("EnumProfile") or []
        active_profile = active_list[0].get("name") if active_list else None
        active_desc = active_list[0].get("description") if active_list else None
        profiles = [p.get("name") for p in enum_list if p.get("name")]
        codec = _codec_from_profile(active_profile, active_desc)
        return {
            "card": card_name,
            "profile": active_profile,
            "description": active_desc,
            "codec": codec,
            "available_profiles": profiles,
        }
    return None


def query_pipewire_audio(mac=DEFAULT_MAC):
    try:
        proc = subprocess.run(
            ["pw-dump"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        return parse_pipewire_audio(json.loads(proc.stdout), mac=mac)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None


def parse_dual_connect(dual):
    raw = (dual or {}).get("devices")
    if isinstance(raw, str):
        try:
            devices = json.loads(raw)
        except json.JSONDecodeError:
            devices = {}
    elif isinstance(raw, dict):
        devices = raw
    else:
        devices = {}

    out = []
    for mac_hex, dev in devices.items():
        if isinstance(dev, dict):
            out.append({
                "id": mac_hex,
                "name": dev.get("name") or "Unknown",
                "connected": bool(dev.get("connected")),
                "playing": bool(dev.get("playing")),
                "preferred": bool(dev.get("preferred")),
            })
    return out


def build_sensors_snapshot(state, props, audio=None):
    connected = state == STATE_CONNECTED and isinstance(props, dict)
    if not connected:
        return {
            "connected": False,
            "rpc_state": state,
            "audio": audio,
        }

    battery = props.get("battery") or {}
    st = props.get("state") or {}
    anc = props.get("anc") or {}
    sound = props.get("sound") or {}
    cfg = props.get("config") or {}
    info = props.get("info") or {}
    dual = props.get("dual_connect") or {}

    return {
        "connected": True,
        "rpc_state": state,
        "info": {
            "model": info.get("device_model"),
            "submodel": info.get("device_submodel"),
            "type_mode": info.get("device_type_mode"),
            "firmware": info.get("software_ver"),
            "hardware": info.get("hardware_ver"),
            "serial": info.get("serial_number"),
            "left_serial": info.get("left_serial_number"),
            "right_serial": info.get("right_serial_number"),
        },
        "battery": {
            "global": battery.get("global"),
            "left": battery.get("left"),
            "right": battery.get("right"),
            "case": battery.get("case"),
            "is_charging": as_bool(battery.get("is_charging")),
            "left_charging": as_bool(battery.get("left_charging")),
            "right_charging": as_bool(battery.get("right_charging")),
            "case_charging": as_bool(battery.get("case_charging")),
            "low_threshold_critical": battery.get("low_threshold_critical"),
            "low_threshold_warn": battery.get("low_threshold_warn"),
        },
        "wear": {
            "in_ear": as_bool(st.get("in_ear")),
            "left": as_bool(st.get("wear_left")),
            "right": as_bool(st.get("wear_right")),
            "in_box_left": as_bool(st.get("in_box_left")),
            "in_box_right": as_bool(st.get("in_box_right")),
            "wear_raw": st.get("wear_raw"),
        },
        "anc": {
            "mode": anc.get("mode", "normal"),
            "level": anc.get("level"),
        },
        "sound": {
            "quality_preference": sound.get("quality_preference"),
            "equalizer_preset": sound.get("equalizer_preset"),
            "low_latency": as_bool(cfg.get("low_latency")),
            "hd_record_mode": as_bool(sound.get("hd_record_mode")),
            "auto_pause": as_bool(cfg.get("auto_pause")),
        },
        "dual_connect": {
            "enabled": as_bool(dual.get("enabled")),
            "devices": parse_dual_connect(dual),
        },
        "audio": audio,
    }


def _fmt_bud_state(in_box, worn):
    if in_box is True:
        return "in case"
    if worn is True:
        return "in ear"
    if worn is False:
        return "out"
    if in_box is False:
        return "out of case"
    return None


def format_status(state, props, audio=None):
    snap = build_sensors_snapshot(state, props, audio=audio)
    if not snap["connected"]:
        return {
            "text": "",
            "tooltip": "HUAWEI FreeBuds 6 disconnected",
            "class": "disconnected",
        }

    bat = snap["battery"]
    wear = snap["wear"]
    anc = snap["anc"]
    sound = snap["sound"]
    info = snap["info"]

    left = bat["left"]
    right = bat["right"]
    case = bat["case"]
    overall = bat["global"]
    charging = bat["is_charging"] is True

    if left is not None and right is not None and abs(int(left) - int(right)) >= 5:
        bat_text = f"{left}/{right}%"
    elif overall is not None:
        bat_text = f"{overall}%"
    elif left is not None and right is not None:
        bat_text = f"{min(int(left), int(right))}%"
    else:
        bat_text = "?"

    anc_mode = anc["mode"] or "normal"
    anc_level = anc["level"]
    anc_tag = ANC_PILL_TAG.get(anc_mode, "")
    chg_tag = "⚡" if charging else ""

    icon = "\U000f02cb"  # Nerd Font nf-md-headphones
    text = f"{icon} {bat_text}{chg_tag}{anc_tag}"

    header = "HUAWEI FreeBuds 6"
    if info.get("firmware"):
        fw_short = str(info["firmware"]).split("(")[0].strip()
        header += f" ({fw_short})"
    tooltip_lines = [header]

    bat_parts = []
    if left is not None:
        bat_parts.append(f"L {left}%{'⚡' if bat['left_charging'] else ''}")
    if right is not None:
        bat_parts.append(f"R {right}%{'⚡' if bat['right_charging'] else ''}")
    if case is not None:
        bat_parts.append(f"Case {case}%{'⚡' if bat['case_charging'] else ''}")
    if bat_parts:
        line = "Battery: " + " | ".join(bat_parts)
        if charging and not (bat["left_charging"] or bat["right_charging"] or bat["case_charging"]):
            line += " (Charging)"
        tooltip_lines.append(line)

    l_pos = _fmt_bud_state(wear["in_box_left"], wear["left"])
    r_pos = _fmt_bud_state(wear["in_box_right"], wear["right"])
    if l_pos or r_pos:
        tooltip_lines.append(f"Sensors: L {l_pos or '?'} | R {r_pos or '?'}")

    anc_desc = ANC_LABELS.get(anc_mode, anc_mode)
    if anc_mode == "cancellation" and anc_level:
        anc_desc = f"{anc_desc} ({anc_level})"
    tooltip_lines.append(f"Noise Control: {anc_desc}")

    if audio and audio.get("codec"):
        tooltip_lines.append(f"Active Codec: {audio['codec']} ({audio.get('profile')})")

    qual = sound.get("quality_preference")
    if qual:
        tooltip_lines.append(f"Audio Quality: {QUALITY_LABELS.get(qual, qual)}")

    extras = []
    eq = sound.get("equalizer_preset")
    if eq:
        extras.append("EQ " + str(eq).replace("equalizer_preset_", ""))
    if sound.get("low_latency") is not None:
        extras.append(f"Low-Lat {'On' if sound['low_latency'] else 'Off'}")
    if sound.get("hd_record_mode") is not None:
        extras.append(f"HD-Rec {'On' if sound['hd_record_mode'] else 'Off'}")
    if extras:
        tooltip_lines.append("DSP: " + " | ".join(extras))

    connected_devs = []
    for dev in snap["dual_connect"]["devices"]:
        if dev["connected"]:
            name = dev["name"]
            if dev["playing"]:
                name += " (playing)"
            connected_devs.append(name)
    if connected_devs:
        tooltip_lines.append("Connected: " + ", ".join(connected_devs))

    tooltip_lines.append("Left-click: cycle ANC | Middle-click: toggle LDAC | Right-click: settings")

    classes = ["connected", f"anc-{anc_mode}"]
    low_ref = overall
    if low_ref is None and left is not None and right is not None:
        low_ref = min(int(left), int(right))
    warn_thr = bat["low_threshold_warn"] if bat["low_threshold_warn"] is not None else 20
    if low_ref is not None and int(low_ref) <= int(warn_thr):
        classes.append("low-battery")

    return {
        "text": text,
        "tooltip": "\n".join(tooltip_lines),
        "class": " ".join(classes),
    }


def _fetch_state_and_props(base_url):
    try:
        state = rpc_call(base_url, "get_state")
        props = rpc_call(base_url, "get_property") if state == STATE_CONNECTED else None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        state, props = None, None
    return state, props


def cmd_status(base_url=DEFAULT_BASE_URL, audio=None):
    state, props = _fetch_state_and_props(base_url)
    if audio is None and state == STATE_CONNECTED:
        audio = query_pipewire_audio()
    return format_status(state, props, audio=audio)


def cmd_sensors(base_url=DEFAULT_BASE_URL, audio=None):
    state, props = _fetch_state_and_props(base_url)
    if audio is None:
        audio = query_pipewire_audio()
    return build_sensors_snapshot(state, props, audio=audio)


def cmd_cycle_anc(base_url=DEFAULT_BASE_URL):
    http_get(base_url, "/next_mode")
    signal_waybar()


def cmd_toggle_quality(base_url=DEFAULT_BASE_URL):
    current = rpc_call(base_url, "get_property", ["sound", "quality_preference", "sqp_connectivity"])
    nxt = "sqp_connectivity" if current == "sqp_quality" else "sqp_quality"
    rpc_call(base_url, "set_property", ["sound", "quality_preference", nxt])
    signal_waybar()
    return nxt


def cmd_settings():
    subprocess.Popen(
        ["openfreebuds_qt", "--settings"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    cmd = args[0] if args else "status"
    base_url = DEFAULT_BASE_URL

    if cmd == "status":
        print(json.dumps(cmd_status(base_url), ensure_ascii=False))
        return 0
    if cmd == "sensors":
        print(json.dumps(cmd_sensors(base_url), indent=2, ensure_ascii=False))
        return 0
    if cmd == "cycle-anc":
        cmd_cycle_anc(base_url)
        return 0
    if cmd == "toggle-quality":
        print(cmd_toggle_quality(base_url))
        return 0
    if cmd == "settings":
        cmd_settings()
        return 0

    print(f"Usage: {sys.argv[0]} [status|sensors|cycle-anc|toggle-quality|settings]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
