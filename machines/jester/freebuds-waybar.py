"""Waybar status module and CLI wrapper for freebuds-app --daemon.

Talks to freebuds-app's local HTTP API (127.0.0.1:19823) so it never contends
for Bluetooth RFCOMM channel 1.

Subcommands:
  status          Print Waybar JSON (default)
  sensors         Print unified JSON of daemon + PipeWire sensors
  cycle-anc       Cycle ANC mode
  toggle-quality  Toggle sound quality preference (LDAC <-> AAC/SBC)
  settings        Raise running daemon UI or launch freebuds-app
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

DEFAULT_BASE_URL = os.environ.get("FREEBUDS_RPC_URL") or os.environ.get("OPENFREEBUDS_RPC_URL") or "http://127.0.0.1:19823"
TIMEOUT_SEC = 1.5
WAYBAR_SIGNAL = 8  # matches "signal": 8 in waybar config

DISCONNECTED_STATUS = {
    "text": "",
    "tooltip": "HUAWEI FreeBuds 6 disconnected",
    "class": "disconnected",
}


def _request(base_url, method, path, timeout=TIMEOUT_SEC):
    data = b"" if method == "POST" else None
    req = urllib.request.Request(f"{base_url}{path}", data=data, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def _request_json(base_url, method, path, timeout=TIMEOUT_SEC):
    _, body = _request(base_url, method, path, timeout=timeout)
    return json.loads(body) if body else None


def signal_waybar():
    # Match exact process name (-x) so `freebuds-waybar` never signals itself.
    for proc_name in (".waybar-wrapped", "waybar"):
        subprocess.run(
            ["pkill", f"-RTMIN+{WAYBAR_SIGNAL}", "-x", proc_name],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def cmd_status(base_url=DEFAULT_BASE_URL):
    try:
        data = _request_json(base_url, "GET", "/status")
        if isinstance(data, dict):
            return data
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass
    return dict(DISCONNECTED_STATUS)


def cmd_sensors(base_url=DEFAULT_BASE_URL):
    try:
        data = _request_json(base_url, "GET", "/sensors")
        if isinstance(data, dict):
            return data
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass
    return {"connected": False, "daemon": "unreachable"}


def cmd_cycle_anc(base_url=DEFAULT_BASE_URL):
    _request(base_url, "GET", "/next_mode")
    signal_waybar()


def cmd_toggle_quality(base_url=DEFAULT_BASE_URL):
    data = _request_json(base_url, "POST", "/toggle_quality")
    signal_waybar()
    return data.get("qualityPreference", "") if isinstance(data, dict) else ""


def cmd_settings(base_url=DEFAULT_BASE_URL):
    try:
        status, _ = _request(base_url, "POST", "/show", timeout=TIMEOUT_SEC)
        if status == 200:
            return
    except (urllib.error.URLError, TimeoutError, OSError):
        pass
    subprocess.Popen(
        ["freebuds-app"],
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
        cmd_settings(base_url)
        return 0

    print(f"Usage: {sys.argv[0]} [status|sensors|cycle-anc|toggle-quality|settings]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
