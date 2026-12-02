"""HUAWEI FreeBuds 6 (BTFT0020 / ZAAL) OpenFreebuds driver and sensor handlers.

Verified against live SPP captures and Huawei AI Life SmartAudioPlugin 16.0.7.341
AudioLog traces on firmware HarmonyOS 6.1.0.358(F003H003C90):
- 0108 / 0127: battery (global, L/R/case), per-component charging (param 3),
  low-battery thresholds (param 4), and per-bud in-case flags (param 5).
- 2b25: COMMAND_ID_GET_WEARING_STATUS push/query for in-ear wear detection
  (plus legacy 2b03 fallback).
- 2b0a: device type model string (e.g. T0020/T0020C).
- 2b42: HD Record / PickUp mode state.
- 2b4a: EQ presets (FreeBuds 6 uses ID 0 for Default rather than 6i's ID 1).
- 0106 / 2bac: heartbeat & DataReport telemetry negotiation (handled quietly).
"""
import asyncio
import json

from openfreebuds.driver.huawei.constants import CMD_BATTERY_NOTIFY, CMD_BATTERY_READ
from openfreebuds.driver.huawei.driver.generic import (
    OfbDriverHandlerHuawei,
    OfbDriverHuaweiGeneric,
)
from openfreebuds.driver.huawei.handler import *  # noqa: F401,F403
from openfreebuds.driver.huawei.package import HuaweiSppPackage

CMD_HEARTBEAT = b"\x01\x06"
CMD_DEVICE_TYPE_MODE = b"\x2b\x0a"
CMD_WEARING_STATUS = b"\x2b\x25"
CMD_IN_EAR_LEGACY = b"\x2b\x03"
CMD_HD_RECORD = b"\x2b\x42"
CMD_DATAREPORT_CAPS = b"\x2b\xac"


class OfbHuaweiBattery6Handler(OfbDriverHandlerHuawei):
    """Extended battery, per-component charging, thresholds, and in-case flags."""

    handler_id = "battery"
    commands = [CMD_BATTERY_READ, CMD_BATTERY_NOTIFY]

    async def on_init(self):
        resp = await self.driver.send_package(
            HuaweiSppPackage.read_rq(CMD_BATTERY_READ, [1, 2, 3, 4, 5, 6])
        )
        await self.on_package(resp)

    async def on_package(self, package: HuaweiSppPackage):
        bat = {}
        state = {}

        if 1 in package.parameters and len(package.parameters[1]) >= 1:
            bat["global"] = int(package.parameters[1][0])

        if 2 in package.parameters and len(package.parameters[2]) >= 3:
            lvl = package.parameters[2]
            bat["left"] = int(lvl[0])
            bat["right"] = int(lvl[1])
            bat["case"] = int(lvl[2])

        if 3 in package.parameters and len(package.parameters[3]) >= 1:
            chg = package.parameters[3]
            bat["is_charging"] = json.dumps(b"\x01" in chg)
            if len(chg) >= 3:
                bat["left_charging"] = json.dumps(chg[0] == 1)
                bat["right_charging"] = json.dumps(chg[1] == 1)
                bat["case_charging"] = json.dumps(chg[2] == 1)

        if 4 in package.parameters and len(package.parameters[4]) >= 2:
            thr = package.parameters[4]
            bat["low_threshold_critical"] = int(thr[0])
            bat["low_threshold_warn"] = int(thr[1])

        if 5 in package.parameters and len(package.parameters[5]) >= 2:
            in_box = package.parameters[5]
            state["in_box_left"] = json.dumps(in_box[0] == 1)
            state["in_box_right"] = json.dumps(in_box[1] == 1)

        if bat:
            await self.driver.put_property("battery", None, bat)
        if state:
            await self.driver.put_property("state", None, state)


class OfbHuaweiStateInEar6Handler(OfbDriverHandlerHuawei):
    """In-ear wear detection supporting FreeBuds 6 0x2b25 and legacy 0x2b03."""

    handler_id = "tws_in_ear"
    commands = [CMD_IN_EAR_LEGACY, CMD_WEARING_STATUS]

    async def on_init(self):
        await self.driver.put_property("state", "in_ear", "false")
        try:
            resp = await asyncio.wait_for(
                self.driver.send_package(
                    HuaweiSppPackage.read_rq(CMD_WEARING_STATUS, [1, 2, 3, 4])
                ),
                timeout=1.5,
            )
            if resp and resp.parameters and 127 not in resp.parameters:
                await self.on_package(resp)
        except Exception:
            # Buds may only push 2b25 asynchronously on wear changes.
            pass

    async def on_package(self, package: HuaweiSppPackage):
        if package.command_id == CMD_IN_EAR_LEGACY:
            value = package.find_param(8, 9)
            if len(value) == 1:
                await self.driver.put_property("state", "in_ear", json.dumps(value[0] == 1))
            return

        if package.command_id == CMD_WEARING_STATUS:
            if not package.parameters or 127 in package.parameters:
                return
            raw = {str(k): v.hex() for k, v in sorted(package.parameters.items())}
            out = {"wear_raw": json.dumps(raw, sort_keys=True)}

            left_worn = None
            right_worn = None

            p1 = package.parameters.get(1, b"")
            p2 = package.parameters.get(2, b"")
            if len(p1) == 1 and len(p2) == 1:
                left_worn = p1[0] == 1
                right_worn = p2[0] == 1
            elif len(p1) >= 2 and not p2:
                left_worn = p1[0] == 1
                right_worn = p1[1] == 1
            else:
                legacy_val = package.find_param(8, 9)
                if len(legacy_val) == 1:
                    out["in_ear"] = json.dumps(legacy_val[0] == 1)

            if left_worn is not None and right_worn is not None:
                out["wear_left"] = json.dumps(left_worn)
                out["wear_right"] = json.dumps(right_worn)
                out["in_ear"] = json.dumps(left_worn or right_worn)

            await self.driver.put_property("state", None, out)


class OfbHuaweiDeviceType6Handler(OfbDriverHandlerHuawei):
    """Queries 0x2b0a for the device type model string (e.g. T0020/T0020C)."""

    handler_id = "device_type_mode"
    commands = [CMD_DEVICE_TYPE_MODE]

    async def on_init(self):
        try:
            resp = await asyncio.wait_for(
                self.driver.send_package(
                    HuaweiSppPackage.read_rq(CMD_DEVICE_TYPE_MODE, [1, 2, 5])
                ),
                timeout=1.5,
            )
            if resp:
                await self.on_package(resp)
        except Exception:
            pass

    async def on_package(self, package: HuaweiSppPackage):
        # FreeBuds 6 2b0a tags: 1=serial, 2=DeviceTypeMode (T0020/T0020C), 5=productId (ZAAL).
        out = {}
        for key, prop in ((2, "device_type_mode"), (5, "product_id")):
            val = package.parameters.get(key)
            if val:
                text = val.decode("utf-8", errors="ignore").strip("\x00 ")
                if text:
                    out[prop] = text
        if "device_type_mode" not in out and 1 in package.parameters:
            text = package.parameters[1].decode("utf-8", errors="ignore").strip("\x00 ")
            if text:
                out["device_type_mode"] = text
        if out:
            await self.driver.put_property("info", None, out)


class OfbHuaweiHdRecord6Handler(OfbDriverHandlerHuawei):
    """Queries 0x2b42 for HD Record / PickUp mode state."""

    handler_id = "hd_record"
    commands = [CMD_HD_RECORD]

    async def on_init(self):
        try:
            resp = await asyncio.wait_for(
                self.driver.send_package(
                    HuaweiSppPackage.read_rq(CMD_HD_RECORD, [1])
                ),
                timeout=1.5,
            )
            if resp:
                await self.on_package(resp)
        except Exception:
            pass

    async def on_package(self, package: HuaweiSppPackage):
        val = package.find_param(1)
        if len(val) == 1:
            await self.driver.put_property(
                "sound", "hd_record_mode", json.dumps(val[0] == 1)
            )


class OfbHuaweiIgnore6Handler(OfbDriverHandlerHuawei):
    """Quietly absorbs unsolicited FreeBuds 6 telemetry/heartbeat packets."""

    handler_id = "freebuds6_ignore"
    ignore_commands = [CMD_HEARTBEAT, CMD_DATAREPORT_CAPS]


class OfbDriverHuawei6(OfbDriverHuaweiGeneric):
    """HUAWEI FreeBuds 6 (BTFT0020 / ZAAL)."""

    def __init__(self, address):
        super().__init__(address)
        self._spp_service_port = 1
        self.handlers = [
            OfbHuaweiInfoHandler(),
            OfbHuaweiDeviceType6Handler(),
            OfbHuaweiStateInEar6Handler(),
            OfbHuaweiBattery6Handler(),
            OfbHuaweiAncHandler(w_cancel_lvl=True, w_cancel_dynamic=True),
            OfbHuaweiActionDoubleTapHandler(w_in_call=True),
            OfbHuaweiActionTripleTapHandler(),
            OfbHuaweiActionLongTapSplitHandler(w_right=True, w_extra_options=True),
            OfbHuaweiActionSwipeGestureHandler(),
            OfbHuaweiConfigAutoPauseHandler(),
            OfnHuaweiSoundQualityPreferenceHandler(),
            OfbHuaweiLowLatencyPreferenceHandler(),
            OfbHuaweiHdRecord6Handler(),
            OfbHuaweiEqualizerPresetHandler(
                w_presets={
                    0: "default",
                    1: "hardbass",
                    2: "treble",
                    9: "voices",
                },
                w_fake_built_in=True,
                w_custom=True,
            ),
            OfbHuaweiVoiceLanguageHandler(),
            OfbHuaweiDualConnectHandler(w_auto_connect=False),
            OfbHuaweiIgnore6Handler(),
        ]
