{ config, lib, pkgs, niri-agent, ... }:

let
  session-dpms = pkgs.writeShellScriptBin "session-dpms" ''
    set -euo pipefail
    action="''${1:-}"
    niri_bin="''${NIRI_BIN:-${config.programs.niri.package}/bin/niri}"
    hyprctl_bin="''${HYPRCTL_BIN:-${config.programs.hyprland.package}/bin/hyprctl}"

    case "$action" in
      off)
        if [ -n "''${NIRI_SOCKET:-}" ]; then
          exec "$niri_bin" msg action power-off-monitors
        else
          exec "$hyprctl_bin" dispatch dpms off
        fi
        ;;
      on)
        if [ -n "''${NIRI_SOCKET:-}" ]; then
          exec "$niri_bin" msg action power-on-monitors
        else
          exec "$hyprctl_bin" dispatch dpms on
        fi
        ;;
      *)
        echo "usage: session-dpms {on|off}" >&2
        exit 2
        ;;
    esac
  '';

  waybar-session-wrapper = pkgs.writeShellScriptBin "waybar-session-wrapper" ''
    set -euo pipefail
    waybar_bin="''${WAYBAR_BIN:-${pkgs.waybar}/bin/waybar}"
    niri_cfg="''${XDG_CONFIG_HOME:-$HOME/.config}/waybar/config-niri.jsonc"

    if [ -n "''${NIRI_SOCKET:-}" ] && [ -f "$niri_cfg" ]; then
      exec "$waybar_bin" -c "$niri_cfg" "$@"
    fi
    exec "$waybar_bin" "$@"
  '';

  monitor-setup-py = pkgs.writers.writePython3 "niri-monitor-setup-py"
    { flakeIgnore = [ "E501" "W503" "W504" ]; }
    (builtins.readFile ./hypr/monitor-setup.py);

  niri-monitor-setup = pkgs.writeShellScriptBin "niri-monitor-setup" ''
    set -euo pipefail
    export NIRI_BIN="''${NIRI_BIN:-${config.programs.niri.package}/bin/niri}"
    exec ${monitor-setup-py} --backend niri "$@"
  '';

  niri-monitor-events = pkgs.writeShellApplication {
    name = "niri-monitor-events";
    runtimeInputs = [ pkgs.systemd pkgs.coreutils ];
    bashOptions = [ ];
    text = ''
      # Listen for DRM monitor hotplug events under Niri and reconfigure.
      # Mirrors hypr-monitor-events: debounces MST enumeration bursts and
      # re-runs font-dpi-tuner when connected displays change.
      niri_bin="''${NIRI_BIN:-${config.programs.niri.package}/bin/niri}"
      setup_bin="''${NIRI_MONITOR_SETUP_BIN:-${niri-monitor-setup}/bin/niri-monitor-setup}"
      udevadm_bin="''${UDEVADM_BIN:-udevadm}"
      debounce="''${DEBOUNCE_SECS:-2}"
      tuner="''${FONT_DPI_TUNER_BIN:-$HOME/.config/hypr/font-dpi-tuner.py}"

      for _ in $(seq 1 10); do
        [ -n "''${NIRI_SOCKET:-}" ] && [ -S "$NIRI_SOCKET" ] && break
        sleep 1
      done

      if [ -z "''${NIRI_SOCKET:-}" ] || [ ! -S "$NIRI_SOCKET" ]; then
        echo "Niri socket not found, exiting"
        exit 1
      fi

      # Exit cleanly when the Niri session ends.
      main_pid=$$
      (
        "$niri_bin" msg event-stream >/dev/null 2>&1 || true
        kill "$main_pid" 2>/dev/null || true
      ) &
      watcher_pid=$!
      trap 'kill "$watcher_pid" 2>/dev/null || true' EXIT

      while [ -S "$NIRI_SOCKET" ]; do
        while read -r line; do
          case "$line" in
            UDEV*change*drm*)
              echo "Monitor event: $line"
              sleep "$debounce"
              while read -r -t 0.05 _; do :; done
              "$setup_bin" || true
              [ -x "$tuner" ] && "$tuner" || true
              ;;
          esac
        done < <("$udevadm_bin" monitor --udev --subsystem-match=drm)
        [ -S "$NIRI_SOCKET" ] || break
        sleep 1
      done
    '';
  };

  niri-minimap-py = pkgs.writers.writePython3 "niri-minimap-py"
    {
      libraries = with pkgs.python3Packages; [ pygobject3 pycairo ];
      flakeIgnore = [ "E501" "W503" "W504" ];
    }
    (builtins.readFile ./niri-minimap.py);

  niri-minimap-typelibs = lib.makeSearchPath "lib/girepository-1.0" [
    pkgs.gtk4
    pkgs.gtk4-layer-shell
    pkgs.pango.out
    pkgs.gdk-pixbuf
    pkgs.graphene
    pkgs.harfbuzz
    pkgs.gobject-introspection
  ];

  niri-minimap = pkgs.writeShellScriptBin "niri-minimap" ''
    set -euo pipefail
    export GDK_BACKEND=wayland
    export GI_TYPELIB_PATH="${niri-minimap-typelibs}''${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
    export LD_PRELOAD="${pkgs.gtk4-layer-shell}/lib/libgtk4-layer-shell.so''${LD_PRELOAD:+:$LD_PRELOAD}"
    exec ${niri-minimap-py} "$@"
  '';

  # Public-domain NASA SRTM+RAMP2 21600x10800 global elevation heightmap for seasonal snowline
  nasa-srtm-world = pkgs.fetchurl {
    url = "https://upload.wikimedia.org/wikipedia/commons/1/15/Srtm_ramp2.world.21600x10800.jpg";
    hash = "sha256-OEv65PAe2UO+5aBLJ7lxWu704Hh/dOkddHs4uJVPvR0=";
  };

  # Photorealistic 8K NASA Blue Marble / Black Marble / SRTM Normal / Specular textures
  # (CC-BY 4.0 SolarSystemScope composites from NASA Visible Earth / VIIRS, hosted on Wikimedia Commons)
  earth-daymap-8k = pkgs.fetchurl {
    url = "https://upload.wikimedia.org/wikipedia/commons/0/04/Solarsystemscope_texture_8k_earth_daymap.jpg";
    sha256 = "1g2awiprm6chnm614h4dfdxj9cxjz8lgas8cb7y1q93xdq5hdaw8";
  };

  earth-nightmap-8k = pkgs.fetchurl {
    url = "https://upload.wikimedia.org/wikipedia/commons/b/b3/Solarsystemscope_texture_8k_earth_nightmap.jpg";
    sha256 = "1xym58yaxb6wr79lbvpc12zjb9lvgac4zjp74p2c28jsb0xfi54q";
  };

  earth-specular-8k = pkgs.fetchurl {
    url = "https://upload.wikimedia.org/wikipedia/commons/d/d8/Solarsystemscope_texture_8k_earth_specular_map.tif";
    sha256 = "1yy3ipz1x5cic1rzg5ava4b0x0amxp3zi9m10as51p8lgzpnfkhr";
  };

  earth-normal-8k = pkgs.fetchurl {
    url = "https://upload.wikimedia.org/wikipedia/commons/f/fb/Solarsystemscope_texture_8k_earth_normal_map.tif";
    sha256 = "0nk38shcpx45g3ki95zxvi5xkgm94v01587m6ps57ij0wfyxpmkr";
  };

  # Pack photorealistic satellite Earth textures for Niri's live 3D globe shader:
  #   out    : 8192x4096 RGB NASA Blue Marble satellite day surface (no borders/roads/tracks)
  #   night  : 8192x4096 RGBA (RGB = NASA Black Marble VIIRS lights, A = satellite water specular mask)
  #   normal : 8192x4096 RGB (R = nx, G = ny, B = normalized NASA SRTM elevation for seasonal snowline)
  earth-globe = pkgs.runCommand "earth-globe-realistic"
    {
      outputs = [ "out" "night" "normal" ];
      nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.pillow ps.numpy ])) ];
    } ''
    python3 - \
      ${earth-daymap-8k} ${earth-nightmap-8k} ${earth-specular-8k} ${earth-normal-8k} ${nasa-srtm-world} \
      "$out" "$night" "$normal" <<'PYEOF'
import sys
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
day_in, night_in, spec_in, norm_in, dem_in, day_out, night_out, norm_out = sys.argv[1:9]

# 1. 8K satellite daymap (clean realistic Blue Marble)
day_im = Image.open(day_in).convert("RGB")
if day_im.size != (8192, 4096):
    day_im = day_im.resize((8192, 4096), Image.Resampling.LANCZOS)
day_im.save(day_out, format="PNG", optimize=False)

# 2. Native 8K RGBA night lights (RGB = NASA Black Marble, A = satellite water specular mask)
night_im = Image.open(night_in).convert("RGB")
if night_im.size != (8192, 4096):
    night_im = night_im.resize((8192, 4096), Image.Resampling.LANCZOS)
spec_im = Image.open(spec_in).convert("L")
if spec_im.size != (8192, 4096):
    spec_im = spec_im.resize((8192, 4096), Image.Resampling.LANCZOS)
night_arr = np.asarray(night_im, dtype=np.float32) / 255.0
night_arr = np.power(np.clip(night_arr, 0.0, 1.0), 0.92)
spec_arr = np.asarray(spec_im, dtype=np.uint8)
rgba = np.empty((4096, 8192, 4), dtype=np.uint8)
rgba[..., :3] = np.clip(night_arr * 255.0, 0.0, 255.0).astype(np.uint8)
rgba[..., 3] = spec_arr
Image.fromarray(rgba, mode="RGBA").save(night_out, format="PNG", optimize=False)

# 3. Native 8K RGB terrain normal + SRTM elevation (R = nx, G = ny, B = normalized elevation 0..1)
norm_im = Image.open(norm_in).convert("RGB")
if norm_im.size != (8192, 4096):
    norm_im = norm_im.resize((8192, 4096), Image.Resampling.LANCZOS)
dem_im = Image.open(dem_in).convert("L").resize((8192, 4096), Image.Resampling.LANCZOS)
norm_arr = np.asarray(norm_im, dtype=np.uint8).copy()
dem_arr = np.asarray(dem_im, dtype=np.float32)
# SRTM+RAMP2 has sea level at pixel 12, Everest (8848m) at 255
elev_u8 = np.clip((dem_arr - 12.0) / 243.0 * 255.0, 0.0, 255.0).astype(np.uint8)
norm_arr[..., 2] = elev_u8
Image.fromarray(norm_arr, mode="RGB").save(norm_out, format="PNG", optimize=False)
PYEOF
  '';

  niri-earth-live-update-py = pkgs.writers.writePython3 "niri-earth-live-update-py"
    {
      libraries = with pkgs.python3Packages; [ pillow numpy ];
      flakeIgnore = [ "E501" "W503" "W504" "E203" ];
    }
    (builtins.readFile ./niri-earth-live-update.py);

  niri-earth-live-update = pkgs.writeShellScriptBin "niri-earth-live-update" ''
    exec ${niri-earth-live-update-py} "$@"
  '';
in
{
  # Run our multi-seat Niri fork alongside Hyprland so ReGreet offers both sessions at login.
  # useNautilus = false keeps Dolphin + GTK file chooser (matches appearance.nix).
  programs.niri = {
    enable = true;
    package = niri-agent.packages.${pkgs.stdenv.hostPlatform.system}.niri;
    useNautilus = false;
  };

  # Explicit ScreenCast/Screenshot routing for Niri (niri-portals.conf only
  # applies when XDG_CURRENT_DESKTOP=niri; common portals.conf stays on Hyprland).
  xdg.portal.config.niri = {
    "org.freedesktop.impl.portal.ScreenCast" = [ "gnome" ];
    "org.freedesktop.impl.portal.Screenshot" = [ "gnome" ];
  };

  environment.systemPackages = [
    # Native XWayland support for Niri 25.08+ (auto-spawned on demand).
    pkgs.xwayland-satellite
    niri-agent.packages.${pkgs.stdenv.hostPlatform.system}.niri-mcp
    session-dpms
    waybar-session-wrapper
    niri-monitor-setup
    niri-monitor-events
    niri-minimap
    niri-earth-live-update
  ];

  # Photorealistic base planet textures for Niri's live 3D Earth globe shader
  environment.etc."wallpapers/earth-day.png".source = earth-globe.out;
  environment.etc."wallpapers/earth-night.png".source = earth-globe.night;
  environment.etc."wallpapers/earth-normal.png".source = earth-globe.normal;

  # Hourly local forecast/walk-forward step (fetches ~70 KB pure weather JSON + ~5 KB NOAA Kp
  # at most once every 6 hours; runs semi-Lagrangian offline walk-forward when offline).
  systemd.user.services.niri-earth-live-update = {
    description = "Update pure-data global weather grid and NOAA aurora Kp for Niri 3D globe";
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${niri-earth-live-update}/bin/niri-earth-live-update";
    };
  };

  systemd.user.timers.niri-earth-live-update = {
    description = "Hourly weather walk-forward and 6-hourly pure-data refresh for Niri 3D globe";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnStartupSec = "10s";
      OnUnitActiveSec = "1h";
      RandomizedDelaySec = "1m";
      Persistent = true;
    };
  };

  # Select ~/.config/waybar/config-niri.jsonc under Niri and keep the default
  # ~/.config/waybar/config.jsonc untouched under Hyprland. Drop-in ExecStart
  # clearing ("") follows the same pattern as hypridle in configuration.nix.
  systemd.user.services.waybar.serviceConfig.ExecStart = lib.mkForce [
    ""
    "${waybar-session-wrapper}/bin/waybar-session-wrapper"
  ];
}
