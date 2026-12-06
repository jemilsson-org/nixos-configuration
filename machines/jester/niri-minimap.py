"""
Niri auto-hiding HUD minimap overlay.

Connects directly to $NIRI_SOCKET (EventStream + Outputs) and displays a
compact, click-through Wayland layer-shell minimap whenever you focus, move,
or switch workspaces/windows. Auto-hides after inactivity so idle CPU is zero.
"""

import argparse
import json
import math
import os
import signal
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# Visual layout constants (pixels)
SCREEN_UNIT_W = 92.0       # Width of one full monitor screen in the minimap
ROW_H = 38.0               # Height of each workspace row
ROW_GAP = 8.0              # Vertical gap between workspace rows
COL_GAP = 3.0              # Horizontal gap between columns
TILE_GAP = 2.0             # Vertical gap between stacked windows in a column
BADGE_W = 32.0             # Left workspace index badge width (fits e.g. 1E, 10B)
BADGE_GAP = 8.0            # Gap between workspace badge and strip
PAD_X = 14.0               # Outer horizontal padding
PAD_Y = 12.0               # Outer vertical padding
MAX_STRIP_W = 680.0        # Cap strip width on very wide strips
FLOAT_W = 28.0             # Width of a floating window chip
FLOAT_GAP = 4.0


def strip_letter(strip_idx: int) -> str:
    """Convert 1-based Niri strip/workspace index to spreadsheet-style letters (1->A, 26->Z, 27->AA)."""
    if strip_idx < 1:
        return ""
    chars = []
    n = strip_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("A") + rem))
    return "".join(reversed(chars))


col_letter = strip_letter


APP_ALIASES = {
    "chromium-browser": "chrome",
    "google-chrome": "chrome",
    "firefox": "firefox",
    "kitty": "kitty",
    "org.weissschuh.kitty": "kitty",
    "spotify": "spotify",
    "org.pulseaudio.pavucontrol": "audio",
    "pavucontrol": "audio",
    "org.kde.dolphin": "dolphin",
    "dolphin": "dolphin",
    "signal": "signal",
    "code": "code",
    "synapse": "synapse",
    ".blueman-manager-wrapped": "bt",
    "blueman-manager": "bt",
}


def short_app_label(app_id: Optional[str], title: Optional[str] = None) -> str:
    """Return a concise readable label for a minimap tile."""
    raw = (app_id or "").strip()
    if raw:
        low = raw.lower()
        if low in APP_ALIASES:
            return APP_ALIASES[low]
        # Strip Nix wrapper prefix/suffix (e.g. .foo-wrapped) and reverse-DNS
        if low.startswith(".") and low.endswith("-wrapped"):
            low = low[1:-8]
        if "." in low:
            low = low.rsplit(".", 1)[-1]
        return low[:9]
    if title:
        return title.strip()[:9]
    return ""


@dataclass
class TileRect:
    x: float
    y: float
    w: float
    h: float
    label: str
    focused: bool
    urgent: bool
    coord: str = ""
    floating: bool = False


@dataclass
class RowScene:
    ws_id: int
    ws_idx: int
    ws_name: Optional[str]
    badge: str
    active: bool
    urgent: bool
    y: float
    h: float
    strip_x: float
    strip_letter: str = "A"
    screen_count: int = 1
    active_screen: int = 1
    tiles: List[TileRect] = field(default_factory=list)
    viewport: Optional[Tuple[float, float, float, float]] = None


@dataclass
class MinimapScene:
    output_name: Optional[str]
    width: int
    height: int
    rows: List[RowScene] = field(default_factory=list)


class MinimapState:
    """Tracks live Niri workspaces, windows, and outputs from IPC events."""

    def __init__(self) -> None:
        self.outputs: Dict[str, Tuple[float, float]] = {}
        self.workspaces: Dict[int, dict] = {}
        self.windows: Dict[int, dict] = {}
        self.focused_window_id: Optional[int] = None
        self.active_workspace_id: Optional[int] = None
        self.overview_open: bool = False
        self._seeded: bool = False

    def set_outputs(self, outputs_dict: Dict[str, dict]) -> None:
        parsed: Dict[str, Tuple[float, float]] = {}
        for name, out in outputs_dict.items():
            logical = out.get("logical")
            if logical and logical.get("width") and logical.get("height"):
                parsed[name] = (float(logical["width"]), float(logical["height"]))
            else:
                modes = out.get("modes") or []
                idx = out.get("current_mode")
                if idx is not None and 0 <= idx < len(modes):
                    parsed[name] = (float(modes[idx]["width"]), float(modes[idx]["height"]))
        self.outputs = parsed

    def apply_event(self, event: dict) -> Tuple[bool, bool]:
        """Apply one Niri EventStream JSON object.
        Returns (changed, should_show_hud)."""
        if "WorkspacesChanged" in event:
            ws_list = event["WorkspacesChanged"]["workspaces"]
            self.workspaces = {w["id"]: w for w in ws_list}
            focused = next((w["id"] for w in ws_list if w.get("is_focused")), None)
            if focused is not None:
                self.active_workspace_id = focused
            elif self.active_workspace_id not in self.workspaces:
                active = next((w["id"] for w in ws_list if w.get("is_active")), None)
                self.active_workspace_id = active
            show = self._seeded
            return True, show

        if "WorkspaceActivated" in event:
            ev = event["WorkspaceActivated"]
            ws_id = ev["id"]
            if ws_id in self.workspaces:
                out = self.workspaces[ws_id].get("output")
                for w in self.workspaces.values():
                    if w.get("output") == out:
                        w["is_active"] = (w["id"] == ws_id)
                    if ev.get("focused"):
                        w["is_focused"] = (w["id"] == ws_id)
            if ev.get("focused"):
                self.active_workspace_id = ws_id
            return True, self._seeded

        if "WorkspaceUrgencyChanged" in event:
            ev = event["WorkspaceUrgencyChanged"]
            if ev["id"] in self.workspaces:
                self.workspaces[ev["id"]]["is_urgent"] = ev["urgent"]
                return True, False
            return False, False

        if "WorkspaceActiveWindowChanged" in event:
            ev = event["WorkspaceActiveWindowChanged"]
            ws_id = ev["workspace_id"]
            if ws_id in self.workspaces:
                self.workspaces[ws_id]["active_window_id"] = ev.get("active_window_id")
                return True, False
            return False, False

        if "WindowsChanged" in event:
            win_list = event["WindowsChanged"]["windows"]
            self.windows = {w["id"]: w for w in win_list}
            self.focused_window_id = next(
                (w["id"] for w in win_list if w.get("is_focused")), None
            )
            was_seeded = self._seeded
            self._seeded = True
            return True, was_seeded

        if "WindowOpenedOrChanged" in event:
            w = event["WindowOpenedOrChanged"]["window"]
            prev = self.windows.get(w["id"])
            self.windows[w["id"]] = w
            if w.get("is_focused"):
                for other_id, other in self.windows.items():
                    if other_id != w["id"]:
                        other["is_focused"] = False
                self.focused_window_id = w["id"]
            # Avoid popping HUD on pure title updates (e.g. browser tab title / song change)
            layout_changed = (
                prev is None
                or prev.get("workspace_id") != w.get("workspace_id")
                or prev.get("is_floating") != w.get("is_floating")
                or prev.get("layout") != w.get("layout")
                or prev.get("is_focused") != w.get("is_focused")
            )
            return True, (self._seeded and layout_changed)

        if "WindowClosed" in event:
            win_id = event["WindowClosed"]["id"]
            self.windows.pop(win_id, None)
            if self.focused_window_id == win_id:
                self.focused_window_id = None
            return True, self._seeded

        if "WindowFocusChanged" in event:
            new_id = event["WindowFocusChanged"].get("id")
            changed = (new_id != self.focused_window_id)
            self.focused_window_id = new_id
            for wid, w in self.windows.items():
                w["is_focused"] = (wid == new_id)
            return changed, (self._seeded and changed)

        if "WindowLayoutsChanged" in event:
            changes = event["WindowLayoutsChanged"].get("changes") or []
            meaningful = False
            for win_id, new_layout in changes:
                if win_id in self.windows:
                    old = self.windows[win_id].get("layout") or {}
                    if (
                        old.get("pos_in_scrolling_layout") != new_layout.get("pos_in_scrolling_layout")
                        or old.get("tile_size") != new_layout.get("tile_size")
                        or old.get("tile_pos_in_workspace_view") != new_layout.get("tile_pos_in_workspace_view")
                    ):
                        meaningful = True
                    self.windows[win_id]["layout"] = new_layout
            return meaningful, (self._seeded and meaningful)

        if "OverviewOpenedOrClosed" in event:
            self.overview_open = bool(event["OverviewOpenedOrClosed"].get("is_open"))
            return True, False

        return False, False


def compute_scene(state: MinimapState) -> Optional[MinimapScene]:
    """Compute a pure layout scene for the focused output's workspaces."""
    if not state.workspaces:
        return None

    active_ws = state.workspaces.get(state.active_workspace_id or -1)
    if active_ws is None:
        active_ws = next(
            (w for w in state.workspaces.values() if w.get("is_focused") or w.get("is_active")),
            next(iter(state.workspaces.values())),
        )
    output_name = active_ws.get("output")
    out_w, out_h = state.outputs.get(output_name or "", (1920.0, 1200.0))

    # Workspaces on the focused output, sorted by idx
    ws_on_output = sorted(
        [w for w in state.workspaces.values() if w.get("output") == output_name],
        key=lambda w: w.get("idx", 0),
    )

    wins_by_ws: Dict[int, List[dict]] = {}
    for w in state.windows.values():
        ws_id = w.get("workspace_id")
        if ws_id is not None:
            wins_by_ws.setdefault(ws_id, []).append(w)

    # Keep workspaces that have windows OR are currently active (trim idle empty tail)
    visible_ws = [
        w for w in ws_on_output
        if wins_by_ws.get(w["id"]) or w["id"] == active_ws["id"]
    ]
    if not visible_ws:
        visible_ws = [active_ws]

    # Pre-compute unscaled strip widths to fit within MAX_STRIP_W if huge
    raw_rows = []
    max_raw_strip_w = SCREEN_UNIT_W

    for ws in visible_ws:
        ws_wins = wins_by_ws.get(ws["id"], [])
        tiled = [w for w in ws_wins if not w.get("is_floating")]
        floating = [w for w in ws_wins if w.get("is_floating")]

        # Group tiled windows by column index (1-based in Niri)
        cols: Dict[int, List[Tuple[int, dict]]] = {}
        for idx_fallback, w in enumerate(tiled, start=1):
            pos = (w.get("layout") or {}).get("pos_in_scrolling_layout")
            if pos and len(pos) == 2:
                col_i, row_i = int(pos[0]), int(pos[1])
            else:
                col_i, row_i = idx_fallback, 1
            cols.setdefault(col_i, []).append((row_i, w))

        ordered_cols = []
        strip_px = 0.0
        col_origins_px: Dict[int, float] = {}

        for col_i in sorted(cols.keys()):
            col_wins = [w for _, w in sorted(cols[col_i], key=lambda item: item[0])]
            col_w_px = max(
                float((w.get("layout") or {}).get("tile_size", [out_w * 0.5, out_h])[0])
                for w in col_wins
            )
            col_w_px = max(col_w_px, out_w * 0.15)
            col_origins_px[col_i] = strip_px
            ordered_cols.append((col_i, col_w_px, col_wins))
            strip_px += col_w_px

        raw_w = (strip_px / out_w) * SCREEN_UNIT_W
        if len(ordered_cols) > 1:
            raw_w += (len(ordered_cols) - 1) * COL_GAP
        if floating:
            raw_w += 8.0 + len(floating) * (FLOAT_W + FLOAT_GAP)
        max_raw_strip_w = max(max_raw_strip_w, raw_w)
        raw_rows.append((ws, ordered_cols, col_origins_px, floating))

    scale_x = min(1.0, MAX_STRIP_W / max_raw_strip_w) if max_raw_strip_w > 0 else 1.0
    unit_w = SCREEN_UNIT_W * scale_x
    col_gap = COL_GAP * scale_x

    strip_x0 = PAD_X + BADGE_W + BADGE_GAP
    rows: List[RowScene] = []
    max_right = strip_x0 + unit_w

    for r_idx, (ws, ordered_cols, col_origins_px, floating) in enumerate(raw_rows):
        row_y = PAD_Y + r_idx * (ROW_H + ROW_GAP)
        is_active = (ws["id"] == active_ws["id"])
        ws_idx = ws.get("idx", r_idx + 1)

        # Designate strips by letter (A, B, C...) and screens along each strip by 1-based page number.
        letter = strip_letter(ws_idx) or str(ws_idx)
        page_w = max(out_w - 2.0, 1.0)
        col_screens: Dict[int, int] = {}
        for col_i, col_w_px, _ in ordered_cols:
            col_center_x = col_origins_px.get(col_i, 0.0) + col_w_px * 0.5
            col_screens[col_i] = int((col_center_x + 1.0) // page_w) + 1
        screen_count = max(col_screens.values(), default=1)

        ws_active_win_id = (
            state.focused_window_id
            if is_active and state.focused_window_id is not None
            else ws.get("active_window_id")
        )
        active_screen = 1
        for col_i, _, col_wins in ordered_cols:
            if any(w["id"] == ws_active_win_id for w in col_wins):
                active_screen = col_screens[col_i]
                break
        badge_str = f"{letter}{active_screen}" if ordered_cols else letter

        row = RowScene(
            ws_id=ws["id"],
            ws_idx=ws_idx,
            ws_name=ws.get("name"),
            badge=badge_str,
            active=is_active,
            urgent=bool(ws.get("is_urgent")),
            y=row_y,
            h=ROW_H,
            strip_x=strip_x0,
            strip_letter=letter,
            screen_count=screen_count,
            active_screen=active_screen,
        )

        # Map each column's minimap x-coordinate so viewport calculation matches gaps
        cur_x = strip_x0
        col_x_map: Dict[int, Tuple[float, float]] = {}  # col_i -> (mm_x, col_w_px)

        for col_i, col_w_px, col_wins in ordered_cols:
            mm_w = max(12.0, (col_w_px / out_w) * unit_w)
            col_x_map[col_i] = (cur_x, col_w_px)
            screen_label = str(col_screens[col_i])

            n_stack = len(col_wins)
            total_tile_h = sum(
                max(100.0, float((w.get("layout") or {}).get("tile_size", [col_w_px, out_h])[1]))
                for w in col_wins
            )
            avail_h = ROW_H - max(0, n_stack - 1) * TILE_GAP
            cur_y = row_y

            for w in col_wins:
                tile_h_px = max(100.0, float((w.get("layout") or {}).get("tile_size", [col_w_px, out_h])[1]))
                mm_h = max(8.0, (tile_h_px / total_tile_h) * avail_h)
                row.tiles.append(TileRect(
                    x=cur_x,
                    y=cur_y,
                    w=mm_w,
                    h=mm_h,
                    label=short_app_label(w.get("app_id"), w.get("title")),
                    focused=(w["id"] == state.focused_window_id),
                    urgent=bool(w.get("is_urgent")),
                    coord=screen_label,
                    floating=False,
                ))
                cur_y += mm_h + TILE_GAP

            cur_x += mm_w + col_gap

        if ordered_cols:
            strip_end_x = cur_x - col_gap
        else:
            strip_end_x = strip_x0 + unit_w

        # Compute visible viewport bracket on the active workspace from any visible tiled window
        if is_active:
            vp_x = None
            for col_i, _, col_wins in ordered_cols:
                for w in col_wins:
                    vpos = (w.get("layout") or {}).get("tile_pos_in_workspace_view")
                    if vpos is not None and len(vpos) == 2:
                        mm_col_x, _ = col_x_map[col_i]
                        # vpos[0] is pixel offset of this tile from left edge of viewport
                        vp_x = mm_col_x - (float(vpos[0]) / out_w) * unit_w
                        break
                if vp_x is not None:
                    break
            if vp_x is None:
                vp_x = strip_x0
            # Clamp slightly so viewport bracket stays inside HUD bounds
            vp_x = max(strip_x0 - 2.0, min(vp_x, max(strip_x0, strip_end_x - 10.0)))
            row.viewport = (vp_x, row_y - 2.0, unit_w, ROW_H + 4.0)
            max_right = max(max_right, vp_x + unit_w)

        # Render floating windows as small distinct chips to the right of the strip
        if floating:
            fx = max(strip_end_x, strip_x0 + unit_w) + 8.0
            for fw in floating:
                row.tiles.append(TileRect(
                    x=fx,
                    y=row_y + 6.0,
                    w=FLOAT_W,
                    h=ROW_H - 12.0,
                    label=short_app_label(fw.get("app_id"), fw.get("title")),
                    focused=(fw["id"] == state.focused_window_id),
                    urgent=bool(fw.get("is_urgent")),
                    floating=True,
                ))
                fx += FLOAT_W + FLOAT_GAP
            max_right = max(max_right, fx - FLOAT_GAP)
        else:
            max_right = max(max_right, strip_end_x)

        rows.append(row)

    total_w = int(math.ceil(max_right + PAD_X))
    total_h = int(math.ceil(PAD_Y * 2 + len(rows) * ROW_H + max(0, len(rows) - 1) * ROW_GAP))
    return MinimapScene(output_name=output_name, width=total_w, height=total_h, rows=rows)


def query_niri_outputs(sock_path: str) -> Dict[str, dict]:
    """Fetch connected outputs from Niri IPC socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(2.0)
        s.connect(sock_path)
        s.sendall(b'"Outputs"\n')
        line = s.makefile("r").readline()
        if not line:
            return {}
        resp = json.loads(line)
        return resp.get("Ok", {}).get("Outputs", {})


def _rounded_rect(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_scene(cr, scene: MinimapScene) -> None:
    """Render MinimapScene onto a Cairo context."""
    # Clear transparent
    cr.set_operator(0)  # CAIRO_OPERATOR_CLEAR
    cr.paint()
    cr.set_operator(2)  # CAIRO_OPERATOR_OVER

    w, h = float(scene.width), float(scene.height)

    # Outer translucent dark card
    _rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, 10.0)
    cr.set_source_rgba(0.09, 0.11, 0.14, 0.86)
    cr.fill_preserve()
    cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
    cr.set_line_width(1.0)
    cr.stroke()

    cr.select_font_face("IBM Plex Sans", 0, 0)

    for row in scene.rows:
        # Workspace number badge
        badge_x = PAD_X
        badge_y = row.y + (row.h - 22.0) / 2.0
        _rounded_rect(cr, badge_x, badge_y, BADGE_W, 22.0, 5.0)
        if row.active:
            cr.set_source_rgba(0.32, 0.47, 0.76, 0.90)  # NixOS blue #5277C3
        else:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.08)
        cr.fill()

        badge_txt = row.badge
        cr.set_font_size(10.5 if len(badge_txt) <= 2 else 9.0)
        ext = cr.text_extents(badge_txt)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98 if row.active else 0.55)
        cr.move_to(
            badge_x + (BADGE_W - ext.width) / 2.0 - ext.x_bearing,
            badge_y + (22.0 - ext.height) / 2.0 - ext.y_bearing,
        )
        cr.show_text(badge_txt)

        # Empty workspace placeholder
        if not row.tiles:
            _rounded_rect(cr, row.strip_x, row.y, SCREEN_UNIT_W * 0.5, row.h, 4.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.05)
            cr.fill_preserve()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.18 if row.active else 0.10)
            cr.set_dash([3.0, 3.0])
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_dash([])

        # Window tiles
        for tile in row.tiles:
            _rounded_rect(cr, tile.x, tile.y, tile.w, tile.h, 4.0)
            if tile.focused:
                cr.set_source_rgba(0.32, 0.47, 0.76, 0.85)  # NixOS blue
            elif tile.urgent:
                cr.set_source_rgba(0.85, 0.35, 0.35, 0.75)
            elif tile.floating:
                cr.set_source_rgba(0.45, 0.55, 0.70, 0.35)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.13 if row.active else 0.08)
            cr.fill_preserve()

            if tile.focused:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                cr.set_line_width(1.5)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.28 if row.active else 0.16)
                cr.set_line_width(1.0)
            if tile.floating:
                cr.set_dash([2.5, 2.0])
            cr.stroke()
            cr.set_dash([])

            # Column letter tag in top-left corner of tiled windows
            has_coord = bool(tile.coord) and not tile.floating and tile.w >= 16.0 and tile.h >= 12.0
            if has_coord:
                cr.set_font_size(8.0)
                cext = cr.text_extents(tile.coord)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.90 if tile.focused else (0.55 if row.active else 0.32))
                if tile.h >= 24.0 and tile.w >= 28.0:
                    cr.move_to(tile.x + 3.5 - cext.x_bearing, tile.y + 3.0 - cext.y_bearing)
                else:
                    cr.move_to(
                        tile.x + (tile.w - cext.width) / 2.0 - cext.x_bearing,
                        tile.y + (tile.h - cext.height) / 2.0 - cext.y_bearing,
                    )
                cr.show_text(tile.coord)

            # Short app label (slightly lower if coord tag is in top-left)
            if tile.label and tile.w >= 28.0 and tile.h >= 22.0:
                cr.set_font_size(9.0 if tile.w >= 42.0 else 8.0)
                lbl = tile.label
                while len(lbl) > 2 and cr.text_extents(lbl).width > tile.w - 6.0:
                    lbl = lbl[:-1]
                ext = cr.text_extents(lbl)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.96 if tile.focused else (0.78 if row.active else 0.45))
                y_bias = 4.0 if has_coord and tile.h >= 28.0 else 0.0
                cr.move_to(
                    tile.x + (tile.w - ext.width) / 2.0 - ext.x_bearing,
                    tile.y + (tile.h - ext.height) / 2.0 + y_bias - ext.y_bearing,
                )
                cr.show_text(lbl)

        # Visible viewport bracket on the active workspace
        if row.viewport is not None:
            vx, vy, vw, vh = row.viewport
            _rounded_rect(cr, vx, vy, vw, vh, 5.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.88)
            cr.set_line_width(1.75)
            cr.stroke()


def run_gui(sock_path: str, timeout_ms: int, always_visible: bool) -> int:
    import cairo
    import gi

    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Gtk4LayerShell  # noqa: E402

    state = MinimapState()
    try:
        state.set_outputs(query_niri_outputs(sock_path))
    except OSError:
        pass

    current_scene: List[Optional[MinimapScene]] = [None]
    hide_timer_id: List[Optional[int]] = [None]
    last_monitor_name: List[Optional[str]] = [None]

    app = Gtk.Application(application_id="local.jester.niri_minimap")

    def apply_click_through(win: Gtk.Window) -> None:
        surface = win.get_surface()
        if surface is not None:
            surface.set_input_region(cairo.Region())

    def set_target_monitor(win: Gtk.Window, output_name: Optional[str]) -> None:
        if not output_name or output_name == last_monitor_name[0]:
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        monitors = display.get_monitors()
        for i in range(monitors.get_n_items()):
            mon = monitors.get_item(i)
            if mon is not None and mon.get_connector() == output_name:
                Gtk4LayerShell.set_monitor(win, mon)
                last_monitor_name[0] = output_name
                return

    def on_activate(gtk_app: Gtk.Application) -> None:
        css = Gtk.CssProvider()
        css.load_from_data(b"window { background-color: transparent; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        win = Gtk.ApplicationWindow(application=gtk_app)
        win.set_decorated(False)
        win.set_resizable(False)

        Gtk4LayerShell.init_for_window(win)
        Gtk4LayerShell.set_layer(win, Gtk4LayerShell.Layer.OVERLAY)
        Gtk4LayerShell.set_namespace(win, "niri-minimap")
        Gtk4LayerShell.set_keyboard_mode(win, Gtk4LayerShell.KeyboardMode.NONE)
        Gtk4LayerShell.set_anchor(win, Gtk4LayerShell.Edge.BOTTOM, True)
        Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.BOTTOM, 28)
        Gtk4LayerShell.set_exclusive_zone(win, -1)

        area = Gtk.DrawingArea()

        def on_draw(_area, cr, _w, _h):
            if current_scene[0] is not None:
                draw_scene(cr, current_scene[0])

        area.set_draw_func(on_draw)
        win.set_child(area)
        win.connect("realize", lambda w: apply_click_through(w))
        win.connect("map", lambda w: apply_click_through(w))

        def hide_overlay() -> bool:
            hide_timer_id[0] = None
            if not always_visible:
                win.set_visible(False)
            return False

        def handle_event(event: dict) -> bool:
            changed, should_show = state.apply_event(event)
            if state.overview_open:
                if hide_timer_id[0] is not None:
                    GLib.source_remove(hide_timer_id[0])
                    hide_timer_id[0] = None
                win.set_visible(False)
                return False

            if not changed:
                return False

            # Refresh outputs lazily if a newly seen output appears
            active_ws = state.workspaces.get(state.active_workspace_id or -1)
            if active_ws and active_ws.get("output") and active_ws["output"] not in state.outputs:
                try:
                    state.set_outputs(query_niri_outputs(sock_path))
                except OSError:
                    pass

            scene = compute_scene(state)
            if scene is None:
                return False

            current_scene[0] = scene
            set_target_monitor(win, scene.output_name)
            area.set_content_width(scene.width)
            area.set_content_height(scene.height)
            win.set_default_size(scene.width, scene.height)
            area.queue_draw()

            if always_visible or should_show:
                if not win.get_visible():
                    win.present()
                    apply_click_through(win)
                if not always_visible:
                    if hide_timer_id[0] is not None:
                        GLib.source_remove(hide_timer_id[0])
                    hide_timer_id[0] = GLib.timeout_add(timeout_ms, hide_overlay)
            return False

        def reader_thread() -> None:
            while os.path.exists(sock_path):
                try:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                        s.connect(sock_path)
                        s.sendall(b'"EventStream"\n')
                        f = s.makefile("r")
                        ack = f.readline()
                        if not ack:
                            break
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                ev = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            GLib.idle_add(handle_event, ev)
                except OSError:
                    break
                time.sleep(0.5)
            GLib.idle_add(gtk_app.quit)

        t = threading.Thread(target=reader_thread, daemon=True)
        t.start()

        # Keep app alive even while the HUD window is hidden
        gtk_app.hold()

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    app.connect("activate", on_activate)
    return app.run(None)


def format_waybar(state: MinimapState) -> dict:
    """Format the active strip letter before all screen numbers on that strip (e.g. 'A  1  2')."""
    scene = compute_scene(state)
    if scene is None or not scene.rows:
        return {"text": "", "tooltip": "", "class": "empty"}

    active_row = next((r for r in scene.rows if r.active), scene.rows[0])
    strip_span = f"<span weight='bold' foreground='#5277C3'>{active_row.strip_letter}</span>"
    screen_spans = []
    for s in range(1, active_row.screen_count + 1):
        if s == active_row.active_screen:
            screen_spans.append(
                f"<span weight='bold' foreground='#ffffff' background='#5277C34D'> {s} </span>"
            )
        else:
            screen_spans.append(f"<span foreground='#ffffff99'> {s} </span>")
    text = f"{strip_span}  {' '.join(screen_spans)}"

    lines = []
    for row in scene.rows:
        marker = "▸" if row.active else " "
        parts = []
        for t in row.tiles:
            if t.floating:
                parts.append(f"({t.label})" if t.label else "(float)")
            elif t.focused:
                parts.append(f"[{t.coord}:{t.label}]" if t.label else f"[{t.coord}]")
            else:
                parts.append(f"{t.coord}:{t.label}" if t.label else t.coord)
        summary = "  ".join(parts) if parts else "empty"
        lines.append(f"{marker} {row.badge}: {summary}")

    return {
        "text": text,
        "tooltip": "\n".join(lines),
        "class": "active" if active_row.tiles else "empty",
    }


def run_waybar(sock_path: str) -> int:
    """Stream Waybar JSON coordinate updates directly from Niri EventStream."""
    state = MinimapState()
    try:
        state.set_outputs(query_niri_outputs(sock_path))
    except OSError:
        pass

    last_payload: Optional[str] = None
    while os.path.exists(sock_path):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(sock_path)
                s.sendall(b'"EventStream"\n')
                f = s.makefile("r")
                if not f.readline():
                    break
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    changed, _ = state.apply_event(ev)
                    if changed and state.workspaces:
                        payload = json.dumps(format_waybar(state), ensure_ascii=False)
                        if payload != last_payload:
                            print(payload, flush=True)
                            last_payload = payload
        except OSError:
            break
        time.sleep(0.5)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-hiding HUD minimap for Niri.")
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=1200,
        help="Milliseconds to stay visible after navigation (default: 1200).",
    )
    parser.add_argument(
        "--always-visible",
        action="store_true",
        help="Keep minimap pinned instead of auto-hiding.",
    )
    parser.add_argument(
        "--waybar",
        action="store_true",
        help="Stream Waybar JSON with active workspace+column coordinate (e.g. 1E).",
    )
    args = parser.parse_args()

    sock_path = os.environ.get("NIRI_SOCKET", "")
    for _ in range(10):
        if sock_path and os.path.exists(sock_path):
            break
        time.sleep(0.5)
        sock_path = os.environ.get("NIRI_SOCKET", "")

    if not sock_path or not os.path.exists(sock_path):
        print("NIRI_SOCKET not set or missing, exiting", file=sys.stderr)
        return 1

    if args.waybar:
        return run_waybar(sock_path)
    return run_gui(sock_path, args.timeout_ms, args.always_visible)


if __name__ == "__main__":
    sys.exit(main())
