#!/usr/bin/env python3
"""Hermetic integration tests for freebuds-waybar.py against freebuds-app --daemon.

Runs entirely in-process on loopback (127.0.0.1 ephemeral port):
1. GET /status connected and disconnected responses
2. GET /sensors response
3. GET /next_mode (cycle-anc) and Waybar RTMIN+8 signaling
4. POST /toggle_quality returning qualityPreference and Waybar signaling
5. POST /show (settings): 200 raises running UI without spawning; non-200 and
   unreachable port fall back to launching `freebuds-app` detached
6. Unreachable daemon port handling for status and sensors
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))


def load_waybar_module():
    spec = importlib.util.spec_from_file_location(
        "freebuds_waybar", os.path.join(HERE, "freebuds-waybar.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeDaemonState:
    def __init__(self):
        self.status_code = 200
        self.status_payload = {
            "text": "\U000f02cb 88% ANC",
            "tooltip": "HUAWEI FreeBuds 6\nBattery: L 89% | R 88% | Case 97%⚡\nNoise Control: ANC",
            "class": "connected anc-cancellation",
        }
        self.sensors_payload = {
            "connected": True,
            "battery": {"left": 89, "right": 88, "case": 97},
            "anc": {"mode": "cancellation", "level": "dynamic"},
            "audio": {"codec": "LDAC", "profile": "a2dp-sink"},
        }
        self.quality_preference = "sqp_quality"
        self.show_code = 200
        self.requests = []


def start_mock_server(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj, code=200):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            state.requests.append(("GET", self.path))
            if self.path == "/status":
                self._send_json(state.status_payload, code=state.status_code)
            elif self.path == "/sensors":
                self._send_json(state.sensors_payload)
            elif self.path == "/next_mode":
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "not found"}, code=404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            state.requests.append(("POST", self.path))
            if self.path == "/toggle_quality":
                state.quality_preference = (
                    "sqp_connectivity"
                    if state.quality_preference == "sqp_quality"
                    else "sqp_quality"
                )
                self._send_json({"qualityPreference": state.quality_preference})
            elif self.path == "/show":
                self._send_json({"ok": state.show_code == 200}, code=state.show_code)
            else:
                self._send_json({"error": "not found"}, code=404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_waybar():
    mod = load_waybar_module()
    signals = []
    spawned = []
    mod.signal_waybar = lambda: signals.append("RTMIN+8")
    mod.subprocess.Popen = lambda cmd, **kw: spawned.append((cmd, kw))

    state = FakeDaemonState()
    srv, url = start_mock_server(state)
    try:
        # 1. status connected
        out = mod.cmd_status(url)
        assert out == state.status_payload, out

        # 2. status daemon HTTP error falls back to disconnected
        state.status_code = 500
        out = mod.cmd_status(url)
        assert out == {
            "text": "",
            "tooltip": "HUAWEI FreeBuds 6 disconnected",
            "class": "disconnected",
        }, out
        state.status_code = 200

        # 3. sensors
        snap = mod.cmd_sensors(url)
        assert snap == state.sensors_payload, snap

        # 4. cycle-anc -> GET /next_mode + signal_waybar
        mod.cmd_cycle_anc(url)
        assert ("GET", "/next_mode") in state.requests, state.requests
        assert len(signals) == 1, signals

        # 5. toggle-quality -> POST /toggle_quality + signal_waybar + qualityPreference
        assert mod.cmd_toggle_quality(url) == "sqp_connectivity"
        assert mod.cmd_toggle_quality(url) == "sqp_quality"
        assert len(signals) == 3, signals

        # 6. settings -> POST /show 200 does not spawn freebuds-app
        mod.cmd_settings(url)
        assert ("POST", "/show") in state.requests, state.requests
        assert spawned == [], spawned

        # 7. settings -> POST /show non-200 spawns freebuds-app detached
        state.show_code = 503
        mod.cmd_settings(url)
        assert len(spawned) == 1, spawned
        assert spawned[0][0] == ["freebuds-app"], spawned[0]
        assert spawned[0][1].get("start_new_session") is True, spawned[0]
    finally:
        srv.shutdown()
        srv.server_close()

    # 8. Unreachable port degrades cleanly for status, sensors, and settings fallback
    out = mod.cmd_status(url)
    assert out == {
        "text": "",
        "tooltip": "HUAWEI FreeBuds 6 disconnected",
        "class": "disconnected",
    }, out

    snap = mod.cmd_sensors(url)
    assert snap == {"connected": False, "daemon": "unreachable"}, snap

    mod.cmd_settings(url)
    assert len(spawned) == 2, spawned
    assert spawned[1][0] == ["freebuds-app"], spawned[1]
    assert spawned[1][1].get("start_new_session") is True, spawned[1]


def main():
    test_waybar()
    print("freebuds-test: ok")


if __name__ == "__main__":
    main()
