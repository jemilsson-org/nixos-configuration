#!/usr/bin/env python3
"""Hermetic integration tests for freebuds-waybar.py and patched OpenFreebuds.

Runs entirely in-process on loopback (127.0.0.1 ephemeral port):
1. freebuds-waybar status when connected (battery L/R/Case + per-bud charging,
   in-case/wear sensors, ANC, PipeWire LDAC codec, EQ, dual-connect)
2. freebuds-waybar status with imbalanced L/R battery (>= 5% diff) and low battery
3. freebuds-waybar sensors unified JSON snapshot (SPP + PipeWire pw-dump parsing)
4. freebuds-waybar status when disconnected (state != 3) and unreachable RPC
5. freebuds-waybar cycle-anc (GET /next_mode) and toggle-quality (set_property)
6. Patched OpenFreebuds OfbDriverHuawei6:
   - registry lookup for "HUAWEI FreeBuds 6"
   - OfbHuaweiBattery6Handler (0108/0127: L/R/Case, per-bud charging, thresholds, in_box)
   - OfbHuaweiStateInEar6Handler (2b25 wear status + 2b03 legacy fallback)
   - OfbHuaweiDeviceType6Handler (2b0a -> T0020/T0020C)
   - OfbHuaweiHdRecord6Handler (2b42 -> hd_record_mode)
   - OfbHuaweiEqualizerPresetHandler (preset 0 -> equalizer_preset_default)
"""
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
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


class FakeOfbState:
    def __init__(self):
        self.state = 3
        self.props = {
            "info": {
                "device_model": "BTFT0020",
                "device_type_mode": "T0020/T0020C",
                "software_ver": "HarmonyOS 6.1.0.358(F003H003C90)",
            },
            "battery": {
                "global": 88,
                "left": 89,
                "right": 88,
                "case": 97,
                "is_charging": "false",
                "left_charging": "false",
                "right_charging": "false",
                "case_charging": "true",
                "low_threshold_critical": 10,
                "low_threshold_warn": 20,
            },
            "state": {
                "in_ear": "true",
                "wear_left": "true",
                "wear_right": "true",
                "in_box_left": "false",
                "in_box_right": "false",
            },
            "anc": {"mode": "cancellation", "level": "dynamic"},
            "sound": {
                "quality_preference": "sqp_quality",
                "equalizer_preset": "equalizer_preset_default",
                "hd_record_mode": "false",
            },
            "config": {"low_latency": "false", "auto_pause": "true"},
            "dual_connect": {
                "enabled": "true",
                "devices": json.dumps({
                    "03fda8ff20f0": {"name": "jester", "connected": True, "playing": False},
                    "7a353b604594": {"name": "Pixel 8 Pro", "connected": True, "playing": True},
                }),
            },
        }
        self.shortcuts_called = []
        self.set_props = []


FAKE_PW_DUMP = [
    {
        "id": 99,
        "type": "PipeWire:Interface:Device",
        "info": {
            "props": {
                "device.api": "bluez5",
                "device.name": "bluez_card.C0_DA_5E_08_D4_4C",
            },
            "params": {
                "Profile": [{"name": "a2dp-sink", "description": "High Fidelity Playback (A2DP Sink, codec LDAC)"}],
                "EnumProfile": [
                    {"name": "off"},
                    {"name": "a2dp-sink"},
                    {"name": "a2dp-sink-aac"},
                    {"name": "headset-head-unit"},
                ],
            },
        },
    }
]


def start_mock_server(fake_state):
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
            if self.path == "/next_mode":
                fake_state.shortcuts_called.append("next_mode")
                self._send_json({"result": True})
            else:
                self._send_json({"error": "not found"}, 404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            args = data.get("args", [])
            if self.path == "/__rpc__/get_state":
                self._send_json(fake_state.state)
            elif self.path == "/__rpc__/get_property":
                if not args:
                    self._send_json(fake_state.props)
                else:
                    grp = args[0]
                    prop = args[1] if len(args) > 1 else None
                    fallback = args[2] if len(args) > 2 else None
                    g = fake_state.props.get(grp, {})
                    self._send_json(g.get(prop, fallback) if prop else g)
            elif self.path == "/__rpc__/set_property":
                fake_state.set_props.append(tuple(args))
                grp, prop, val = args[0], args[1], args[2]
                fake_state.props.setdefault(grp, {})[prop] = val
                self._send_json(None)
            else:
                self._send_json({"error": "unknown rpc"}, 404)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_waybar():
    mod = load_waybar_module()
    signals = []
    mod.signal_waybar = lambda: signals.append("RTMIN+8")

    audio = mod.parse_pipewire_audio(FAKE_PW_DUMP)
    assert audio["codec"] == "LDAC", audio
    assert audio["profile"] == "a2dp-sink", audio

    fake = FakeOfbState()
    srv, url = start_mock_server(fake)
    try:
        # 1. Connected with full sensor tooltip + PipeWire LDAC codec
        out = mod.cmd_status(url, audio=audio)
        assert "88%" in out["text"] and "ANC" in out["text"], out
        assert "connected" in out["class"] and "anc-cancellation" in out["class"], out
        assert "low-battery" not in out["class"], out
        assert "HarmonyOS 6.1.0.358" in out["tooltip"], out
        assert "L 89% | R 88% | Case 97%⚡" in out["tooltip"], out
        assert "Sensors: L in ear | R in ear" in out["tooltip"], out
        assert "Active Codec: LDAC (a2dp-sink)" in out["tooltip"], out
        assert "DSP: EQ default | Low-Lat Off | HD-Rec Off" in out["tooltip"], out
        assert "Pixel 8 Pro (playing)" in out["tooltip"], out

        # 2. Unified sensors JSON snapshot
        snap = mod.cmd_sensors(url, audio=audio)
        assert snap["connected"] is True
        assert snap["battery"]["case_charging"] is True
        assert snap["wear"]["in_ear"] is True
        assert snap["wear"]["in_box_left"] is False
        assert snap["audio"]["codec"] == "LDAC"

        # 3. Imbalanced L/R battery + low battery + in-case bud + awareness
        fake.props["battery"] = {
            "global": 18,
            "left": 25,
            "right": 18,
            "case": 50,
            "is_charging": "true",
            "left_charging": "true",
            "right_charging": "false",
            "case_charging": "false",
            "low_threshold_warn": 20,
        }
        fake.props["state"] = {
            "in_ear": "false",
            "wear_left": "false",
            "wear_right": "false",
            "in_box_left": "true",
            "in_box_right": "false",
        }
        fake.props["anc"] = {"mode": "awareness"}
        out = mod.cmd_status(url, audio=audio)
        assert "25/18%⚡" in out["text"] and "AWR" in out["text"], out
        assert "low-battery" in out["class"] and "anc-awareness" in out["class"], out
        assert "Sensors: L in case | R out" in out["tooltip"], out

        # 4. Disconnected state hides pill
        fake.state = 1
        out = mod.cmd_status(url, audio=None)
        assert out["text"] == "" and out["class"] == "disconnected", out

        # 5. cycle-anc and toggle-quality
        fake.state = 3
        mod.cmd_cycle_anc(url)
        assert fake.shortcuts_called == ["next_mode"]
        assert mod.cmd_toggle_quality(url) == "sqp_connectivity"
        assert mod.cmd_toggle_quality(url) == "sqp_quality"
        assert len(signals) == 3
    finally:
        srv.shutdown()
        srv.server_close()

    # 6. Unreachable server degrades cleanly
    out = mod.cmd_status(url, audio=None)
    assert out["text"] == "" and out["class"] == "disconnected", out


def test_openfreebuds_driver():
    from openfreebuds.driver.constants import DEVICE_TO_DRIVER_MAP
    from openfreebuds.driver.huawei.driver.per_model.buds_6 import OfbDriverHuawei6
    from openfreebuds.driver.huawei.package import HuaweiSppPackage

    assert DEVICE_TO_DRIVER_MAP.get("HUAWEI FreeBuds 6") is OfbDriverHuawei6

    drv = OfbDriverHuawei6("C0:DA:5E:08:D4:4C")
    assert drv._spp_service_port == 1

    by_id = {h.handler_id: h for h in drv.handlers}
    for h in drv.handlers:
        h.driver = drv

    async def check_handlers():
        # 1. Battery + per-bud charging + thresholds + in_box flags (live 0108 payload)
        bat_pkg = HuaweiSppPackage(
            b"\x01\x08",
            [
                (1, b"\x59"),
                (2, b"\x5b\x59\x61"),
                (3, b"\x01\x00\x00"),
                (4, b"\x0a\x14"),
                (5, b"\x01\x00"),
                (6, b"\x0a"),
            ],
        )
        await by_id["battery"].on_package(bat_pkg)
        assert await drv.get_property("battery", "global") == 89
        assert await drv.get_property("battery", "left") == 91
        assert await drv.get_property("battery", "right") == 89
        assert await drv.get_property("battery", "case") == 97
        assert await drv.get_property("battery", "is_charging") == "true"
        assert await drv.get_property("battery", "left_charging") == "true"
        assert await drv.get_property("battery", "right_charging") == "false"
        assert await drv.get_property("battery", "low_threshold_critical") == 10
        assert await drv.get_property("battery", "low_threshold_warn") == 20
        assert await drv.get_property("state", "in_box_left") == "true"
        assert await drv.get_property("state", "in_box_right") == "false"

        # 2. Wear status 2b25 (per-bud) + 2b03 legacy fallback
        await by_id["tws_in_ear"].on_package(
            HuaweiSppPackage(b"\x2b\x25", [(1, b"\x01"), (2, b"\x00")])
        )
        assert await drv.get_property("state", "wear_left") == "true"
        assert await drv.get_property("state", "wear_right") == "false"
        assert await drv.get_property("state", "in_ear") == "true"

        await by_id["tws_in_ear"].on_package(
            HuaweiSppPackage(b"\x2b\x25", [(1, b"\x00"), (2, b"\x00")])
        )
        assert await drv.get_property("state", "in_ear") == "false"

        await by_id["tws_in_ear"].on_package(
            HuaweiSppPackage(b"\x2b\x03", [(8, b"\x01")])
        )
        assert await drv.get_property("state", "in_ear") == "true"

        # 3. Device type mode 2b0a (FreeBuds 6 returns 1=serial, 2=T0020/T0020C, 5=ZAAL)
        await by_id["device_type_mode"].on_package(
            HuaweiSppPackage(
                b"\x2b\x0a",
                [(1, b"3EDBB26311101204"), (2, b"T0020/T0020C"), (5, b"ZAAL")],
            )
        )
        assert await drv.get_property("info", "device_type_mode") == "T0020/T0020C"
        assert await drv.get_property("info", "product_id") == "ZAAL"

        # 4. HD record mode 2b42
        await by_id["hd_record"].on_package(
            HuaweiSppPackage(b"\x2b\x42", [(1, b"\x01")])
        )
        assert await drv.get_property("sound", "hd_record_mode") == "true"

        # 5. EQ preset 0 -> equalizer_preset_default
        await by_id["config_eq"].on_package(
            HuaweiSppPackage(b"\x2b\x4a", [(2, b"\x00"), (3, b"\x00\x01\x02\x09")])
        )
        assert await drv.get_property("sound", "equalizer_preset") == "equalizer_preset_default"

    asyncio.run(check_handlers())


def main():
    test_waybar()
    if os.environ.get("TEST_OPENFREEBUDS_DRIVER") == "1":
        test_openfreebuds_driver()
    print("freebuds-test: ok")


if __name__ == "__main__":
    main()
