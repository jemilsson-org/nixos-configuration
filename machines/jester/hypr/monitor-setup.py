"""
Monitor Setup Tool (Hyprland and Niri)
Automatically configures monitor layouts based on connected displays.
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class MonitorType(Enum):
    PHILIPS_4K = "philips_4k"
    GIGABYTE_4K = "gigabyte_4k"
    DELL_4K = "dell_4k"
    PHILIPS_2560X1600 = "philips_2560x1600"
    TRAVEL_RTK = "travel_rtk"
    GENERIC = "generic"


@dataclass
class Monitor:
    name: str
    description: str
    width: int
    height: int
    monitor_type: MonitorType
    make: str = ""
    model: str = ""
    serial: Optional[str] = None
    modes: List[Dict] = field(default_factory=list)

    @property
    def resolution(self) -> str:
        return f"{self.width}x{self.height}"

    def niri_make_model_serial(self) -> str:
        """Format '<make> <model> <serial>' matching Niri OutputName::matches."""
        make = self.make if self.make else "Unknown"
        model = self.model if self.model else "Unknown"
        serial = self.serial if self.serial else "Unknown"
        return f"{make} {model} {serial}"


class HyprlandMonitorSetup:
    LAPTOP_MONITOR = "eDP-1"
    LAPTOP_RESOLUTION = "1920x1200@60"

    def __init__(self, backend: str = "auto"):
        if backend == "auto":
            self.backend = "niri" if os.environ.get("NIRI_SOCKET") else "hyprland"
        else:
            self.backend = backend

        xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
        self.monitors_conf = Path.home() / ".config/hypr/monitors.conf"
        self.monitors_lua = Path.home() / ".config/hypr/monitors.lua"
        self.niri_outputs_kdl = xdg_config / "niri/outputs.kdl"
        self.niri_bin = os.environ.get("NIRI_BIN", "niri")
        self.hyprctl_bin = os.environ.get("HYPRCTL_BIN", "hyprctl")
        self.drm_sysfs_dir = Path(os.environ.get("DRM_SYSFS_DIR", "/sys/class/drm"))

        self.monitors: List[Monitor] = []
        self.externals: List[Monitor] = []
        self._pending_configs: List[str] = []
        self._pending_niri: List[Tuple[str, Optional[str], int, int, str]] = []

    def _get_hyprland_monitors(self) -> List[Monitor]:
        result = subprocess.run(
            [self.hyprctl_bin, "monitors", "-j"],
            capture_output=True,
            text=True,
            check=True,
        )
        monitors_data = json.loads(result.stdout)

        monitors = []
        for monitor_data in monitors_data:
            if monitor_data["name"].startswith("HEADLESS-"):
                continue
            monitor_type = self._detect_monitor_type(monitor_data["description"])
            monitor = Monitor(
                name=monitor_data["name"],
                description=monitor_data["description"],
                width=monitor_data["width"],
                height=monitor_data["height"],
                monitor_type=monitor_type,
            )
            monitors.append(monitor)
        return monitors

    def _get_niri_monitors(self) -> List[Monitor]:
        result = subprocess.run(
            [self.niri_bin, "msg", "--json", "outputs"],
            capture_output=True,
            text=True,
            check=True,
        )
        outputs_data = json.loads(result.stdout)

        monitors = []
        for connector in sorted(outputs_data.keys()):
            if connector.startswith("HEADLESS-"):
                continue
            out = outputs_data[connector]
            modes = out.get("modes") or []
            current_idx = out.get("current_mode")
            if current_idx is not None and 0 <= current_idx < len(modes):
                width = modes[current_idx]["width"]
                height = modes[current_idx]["height"]
            elif modes:
                preferred = next((m for m in modes if m.get("is_preferred")), modes[0])
                width = preferred["width"]
                height = preferred["height"]
            else:
                logical = out.get("logical") or {}
                width = logical.get("width", 0)
                height = logical.get("height", 0)

            make = out.get("make") or ""
            model = out.get("model") or ""
            serial = out.get("serial")
            description = " ".join(p for p in (make, model, serial) if p)
            monitor_type = self._detect_monitor_type(description)
            monitors.append(Monitor(
                name=connector,
                description=description,
                width=width,
                height=height,
                monitor_type=monitor_type,
                make=make,
                model=model,
                serial=serial,
                modes=modes,
            ))
        return monitors

    def get_monitors(self) -> List[Monitor]:
        """Get connected monitors from the active compositor."""
        try:
            if self.backend == "niri":
                return self._get_niri_monitors()
            return self._get_hyprland_monitors()
        except (subprocess.CalledProcessError, json.JSONDecodeError) as e:
            print(f"Error getting monitor information: {e}")
            sys.exit(1)

    def _detect_monitor_type(self, description: str) -> MonitorType:
        """Detect monitor type based on description."""
        if "PHL 276E8V" in description:
            return MonitorType.PHILIPS_4K
        elif "M28U" in description:
            return MonitorType.GIGABYTE_4K
        elif "DELL P2723QE" in description or "Dell" in description:
            return MonitorType.DELL_4K
        elif "PHL 276E1" in description:
            return MonitorType.PHILIPS_2560X1600
        elif "RTK Monitor" in description:
            return MonitorType.TRAVEL_RTK
        else:
            return MonitorType.GENERIC

    def _niri_mode_str(self, target: str, requested_mode: str, monitor: Optional[Monitor] = None) -> Optional[str]:
        """Resolve a Hyprland-style mode ('preferred' or 'WxH@HZ') to an exact
        Niri KDL mode string ('WxH@RR.RRR' matching monitor.modes, or 'WxH')."""
        if requested_mode == "preferred":
            return None
        if monitor is None:
            monitor = next((m for m in self.monitors if m.name == target), None)
        if "@" not in requested_mode:
            return requested_mode
        res, hz_str = requested_mode.split("@", 1)
        try:
            req_w, req_h = (int(v) for v in res.split("x", 1))
            req_hz = float(hz_str)
        except ValueError:
            return requested_mode

        if monitor and monitor.modes:
            matching = [
                m for m in monitor.modes
                if m.get("width") == req_w and m.get("height") == req_h and m.get("refresh_rate")
            ]
            if matching:
                best = min(matching, key=lambda m: abs(m["refresh_rate"] / 1000.0 - req_hz))
                return f"{req_w}x{req_h}@{best['refresh_rate'] / 1000.0:.3f}"
        return f"{req_w}x{req_h}"

    def apply_config(self, config: str, monitor: Optional[Monitor] = None) -> None:
        """Queue a monitor configuration."""
        print(f"  monitor={config}")
        self._pending_configs.append(config)

        if self.backend == "niri":
            clean = config.split(",bitdepth,", 1)[0]
            output, mode, position, scale = clean.rsplit(",", 3)
            pos_x, pos_y = (int(v) for v in position.split("x", 1))
            niri_mode = self._niri_mode_str(output, mode, monitor=monitor)
            self._pending_niri.append((output, niri_mode, pos_x, pos_y, scale))

    @staticmethod
    def _lua_monitor(config: str) -> str:
        """Convert 'output,mode,position,scale[,bitdepth,N]' into an hl.monitor() call."""
        bitdepth = None
        if ",bitdepth," in config:
            config, bitdepth = config.split(",bitdepth,")
        output, mode, position, scale = config.rsplit(",", 3)

        def lit(value: str) -> str:
            try:
                return repr(float(value) if "." in value else int(value))
            except ValueError:
                return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"')

        fields = "output = %s, mode = %s, position = %s, scale = %s" % (
            lit(output), lit(mode), lit(position), lit(scale))
        if bitdepth is not None:
            fields += ", bitdepth = %s" % lit(bitdepth)
        return "hl.monitor({ %s })" % fields

    @staticmethod
    def _kdl_escape(value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')

    def _flush_niri(self) -> bool:
        """Atomically write ~/.config/niri/outputs.kdl when the layout changed.
        Niri watches included files and live-reloads on change."""
        if not self._pending_niri:
            return False

        blocks = ["// AUTOGENERATED by niri-monitor-setup. Do not edit."]
        for output, niri_mode, pos_x, pos_y, scale in self._pending_niri:
            lines = [f'output "{self._kdl_escape(output)}" {{']
            if niri_mode is not None:
                lines.append(f'    mode "{self._kdl_escape(niri_mode)}"')
            lines.append(f"    scale {scale}")
            lines.append(f"    position x={pos_x} y={pos_y}")
            lines.append("}")
            blocks.append("\n".join(lines))

        kdl_text = "\n\n".join(blocks) + "\n"
        self._pending_configs = []
        self._pending_niri = []

        try:
            if self.niri_outputs_kdl.read_text() == kdl_text:
                print("Layout unchanged, skipping write")
                return False
        except OSError:
            pass

        self.niri_outputs_kdl.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.niri_outputs_kdl.with_suffix(".kdl.tmp")
        tmp_path.write_text(kdl_text)
        os.replace(tmp_path, self.niri_outputs_kdl)
        print(f"Wrote {self.niri_outputs_kdl}")
        return True

    def flush_configs(self) -> bool:
        """Write queued configs and reload compositor. Returns True if the
        layout changed; unchanged layouts skip the write and reload so
        hotplug event bursts don't flap waybar and the compositor."""
        if self.backend == "niri":
            return self._flush_niri()

        if not self._pending_configs:
            return False
        configs = self._pending_configs + [",preferred,auto,1"]

        lines = [f"monitor={c}" for c in configs]
        conf_text = "\n".join(lines) + "\n"

        # Hyprland 0.56+ reads hyprland.lua, which cannot source a .conf file,
        # so emit the same layout as hl.monitor() calls.
        lua = ["-- AUTOGENERATED by ~/.config/hypr/monitor-setup.py. Do not edit."]
        lua += [self._lua_monitor(c) for c in configs]
        lua_text = "\n".join(lua) + "\n"

        self._pending_configs = []
        try:
            unchanged = (
                self.monitors_conf.read_text() == conf_text
                and self.monitors_lua.read_text() == lua_text
            )
        except OSError:
            unchanged = False
        if unchanged:
            print("Layout unchanged, skipping reload")
            return False

        self.monitors_conf.write_text(conf_text)
        print(f"Wrote {self.monitors_conf}")
        self.monitors_lua.write_text(lua_text)
        print(f"Wrote {self.monitors_lua}")
        subprocess.run([self.hyprctl_bin, "reload"], check=True)
        return True

    def setup_single_monitor(self) -> None:
        """Configure laptop-only mode."""
        print("Laptop only mode")
        self.apply_config(f"{self.LAPTOP_MONITOR},{self.LAPTOP_RESOLUTION},0x0,1")

    def setup_dual_monitor(self) -> None:
        """Configure dual monitor setup."""
        print("Dual monitor setup")
        external = self.externals[0]

        # Hyprland anchors eDP-1 at 0,0 and ignores position rules for it, so
        # the external goes at a negative offset (left of the laptop).
        if external.monitor_type in [MonitorType.GIGABYTE_4K, MonitorType.DELL_4K] or external.width == 3840:
            # 4K monitor no scaling
            self.apply_config(f"{external.name},3840x2160@60,-3840x0,1", monitor=external)
        else:
            self.apply_config(f"{external.name},preferred,-{external.width}x0,1", monitor=external)
        self.apply_config(f"{self.LAPTOP_MONITOR},{self.LAPTOP_RESOLUTION},0x0,1")

    def _rtk_has_audio(self, connector_name: str) -> bool:
        """Check CTA-861 basic audio bit (byte 0x83, bit 6) in sysfs EDID.
        On the EHOMEWEI X1 Pro, the bottom/base panel has speakers (0xf2) and
        the top/hinged panel does not (0xb2), letting us disambiguate them
        even if both currently share serial 0x01010100."""
        for edid_path in self.drm_sysfs_dir.glob(f"card*-{connector_name}/edid"):
            try:
                data = edid_path.read_bytes()
            except OSError:
                continue
            if len(data) > 131:
                return bool(data[131] & 0x40)
        return False

    def setup_triple_monitor_mobile(self) -> None:
        """Configure mobile setup with two 2560x1600 monitors stacked, right of laptop."""
        print("Mobile setup: Two 2560x1600 monitors - applying stacked layout right of laptop")

        # Match panels by description (which embeds the EDID serial). On the
        # EHOMEWEI X1 Pro, the bottom/base panel (audio, CTA 0xf2) keeps its
        # native EDID (serial 0x01010100) and the top/hinged panel (non-audio,
        # CTA 0xb2) gets rtk-dp8.bin (serial 0x02010100) via the ehomewei-lanes
        # udev rule in configuration.nix. Use desc: (Hyprland) or make/model/serial
        # (Niri) when serials are distinct, and fall back to connector names
        # ordered by CTA-861 audio capability (non-audio top, audio bottom) if
        # both still report identical serials.
        mon1, mon2 = self.externals[0], self.externals[1]
        top_mon: Optional[Monitor] = None
        bottom_mon: Optional[Monitor] = None

        if self.backend == "niri":
            audio1 = self._rtk_has_audio(mon1.name)
            audio2 = self._rtk_has_audio(mon2.name)
            if audio1 and not audio2:
                top_mon, bottom_mon = mon2, mon1
            elif audio2 and not audio1:
                top_mon, bottom_mon = mon1, mon2
            elif (mon2.serial or "").lower().endswith("02010100") and not (mon1.serial or "").lower().endswith("02010100"):
                top_mon, bottom_mon = mon2, mon1
            else:
                top_mon, bottom_mon = mon1, mon2

            if (
                top_mon.serial
                and bottom_mon.serial
                and top_mon.niri_make_model_serial() != bottom_mon.niri_make_model_serial()
            ):
                top_output = top_mon.niri_make_model_serial()
                bottom_output = bottom_mon.niri_make_model_serial()
            else:
                top_output, bottom_output = top_mon.name, bottom_mon.name
        else:
            rtk_orig_desc = "Invalid Vendor Codename - RTK Monitor 0x01010100"
            rtk_mod_desc = "Invalid Vendor Codename - RTK Monitor 0x02010100"
            descriptions = {m.description for m in self.externals}
            if descriptions == {rtk_orig_desc, rtk_mod_desc}:
                top_output = f"desc:{rtk_mod_desc}"
                bottom_output = f"desc:{rtk_orig_desc}"
            else:
                audio1 = self._rtk_has_audio(mon1.name)
                audio2 = self._rtk_has_audio(mon2.name)
                if audio1 and not audio2:
                    top_output, bottom_output = mon2.name, mon1.name
                else:
                    top_output, bottom_output = mon1.name, mon2.name

        external_height = 1600
        laptop_width = 1920
        # Two externals stacked vertically on the right (top at 1920x0,
        # bottom at 1920x1600), laptop to their left at 0,0 (Hyprland anchors
        # eDP-1 there), top-aligned with the top panel.
        self.apply_config(f"{self.LAPTOP_MONITOR},{self.LAPTOP_RESOLUTION},0x0,1")
        # Native @60 on both panels: the panels' scalers reject every
        # non-EDID mode (custom CVT-RB modelines sync as garbage), and the
        # EDID has no 2560x1600 mode below 60 Hz. Two native streams
        # (2x760 PBN at 6bpc) fit a clean 4-lane train; they only overflow
        # if the worn USB-C port trains at 2 lanes (1260 PBN), where
        # Hyprland's ladder drops one panel to 1080p. If that happens,
        # reseat the cable or use the other USB-C port.
        self.apply_config(f"{top_output},2560x1600@60,{laptop_width}x0,1", monitor=top_mon)
        self.apply_config(f"{bottom_output},2560x1600@60,{laptop_width}x{external_height},1", monitor=bottom_mon)

    def setup_triple_monitor_office(self, mon1: Monitor, mon2: Monitor) -> None:
        """Configure office setup with two 4K monitors in horizontal layout."""
        print("Office setup: Two 4K monitors - applying horizontal layout")

        # Determine which is which (Gigabyte left, Philips center)
        if mon1.monitor_type == MonitorType.GIGABYTE_4K:
            left_mon, center_mon = mon1, mon2
        else:
            left_mon, center_mon = mon2, mon1

        # Laptop at origin (Hyprland anchors eDP-1 at 0,0)
        self.apply_config(f"{self.LAPTOP_MONITOR},{self.LAPTOP_RESOLUTION},0x0,1")
        # Left monitor (Gigabyte 4K) - far left
        self.apply_config(f"{left_mon.name},3840x2160@60,-7680x0,1", monitor=left_mon)
        # Center monitor (Philips 4K) - between Gigabyte and laptop
        self.apply_config(f"{center_mon.name},3840x2160@60,-3840x0,1", monitor=center_mon)

    def setup_triple_monitor_generic(self) -> None:
        """Configure generic triple monitor setup with horizontal layout."""
        print("Generic triple monitor setup - applying horizontal layout")

        x_offset = 0
        for monitor in self.externals:
            self.apply_config(f"{monitor.name},{monitor.resolution}@60,{x_offset}x0,1", monitor=monitor)
            x_offset += monitor.width

        self.apply_config(f"{self.LAPTOP_MONITOR},{self.LAPTOP_RESOLUTION},{x_offset}x0,1")

    def setup_triple_monitor(self) -> None:
        """Configure triple monitor setup based on detected monitor types."""
        print("Triple monitor setup detected")

        mon1, mon2 = self.externals[0], self.externals[1]

        # Check for mobile setup: a pair of travel/portable 2560x1600 panels.
        mobile_types = {MonitorType.PHILIPS_2560X1600, MonitorType.TRAVEL_RTK}
        mobile_condition = (
            mon1.monitor_type in mobile_types
            and mon2.monitor_type in mobile_types
            and mon1.monitor_type == mon2.monitor_type
        )

        if mobile_condition:
            self.setup_triple_monitor_mobile()
            return

        # Check for office setup (two 4K monitors)
        office_condition = (
            (mon1.monitor_type == MonitorType.PHILIPS_4K and
             mon2.monitor_type == MonitorType.GIGABYTE_4K) or
            (mon1.monitor_type == MonitorType.GIGABYTE_4K and
             mon2.monitor_type == MonitorType.PHILIPS_4K)
        )

        if office_condition:
            self.setup_triple_monitor_office(mon1, mon2)
            return

        # Default to generic setup
        self.setup_triple_monitor_generic()

    def run(self) -> None:
        """Main entry point for monitor setup."""
        self.monitors = self.get_monitors()
        self.externals = [m for m in self.monitors if m.name != self.LAPTOP_MONITOR]

        monitor_count = len(self.monitors)
        print(f"Detected {monitor_count} monitors ({self.backend})")

        if monitor_count == 1:
            self.setup_single_monitor()
        elif monitor_count == 2:
            self.setup_dual_monitor()
        elif monitor_count == 3:
            self.setup_triple_monitor()
        else:
            print(f"Unsupported monitor count: {monitor_count}")
            sys.exit(1)

        changed = self.flush_configs()
        print("Monitor configuration applied")

        # Restart Waybar only when the layout actually changed
        restart_script = Path.home() / ".config/hypr/restart-waybar.sh"
        if changed and restart_script.is_file():
            subprocess.Popen(
                [str(restart_script)],
                start_new_session=True,
            )


def main():
    """Main function."""
    parser = argparse.ArgumentParser(description="Configure monitor layouts for Hyprland or Niri.")
    parser.add_argument(
        "--backend",
        choices=["auto", "hyprland", "niri"],
        default="auto",
        help="Compositor backend (default: auto-detect from NIRI_SOCKET).",
    )
    args = parser.parse_args()
    try:
        setup = HyprlandMonitorSetup(backend=args.backend)
        setup.run()
    except KeyboardInterrupt:
        print("\nSetup interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
