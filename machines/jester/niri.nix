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

  # Pack pure physical geophysical 8K atlases for Niri's 2.5D PBR Earth shader
  # (analyzes real NASA satellite & 21.6K SRTM DEM data into physical channels — ZERO baked RGB photo!):
  #   out    : 8192x4096 RGBA geophysical material atlas:
  #              R = vegetation density / NDVI (0..1)
  #              G = soil/rock aridity & iron-oxide warmth (0..1)
  #              B = shallow coastal shelf (over water) / permanent glacier ice sheet (over land)
  #              A = exact Euclidean coastline Signed Distance Field (0.5 = shoreline, >0.5 = land)
  #   night  : 8192x4096 RGBA (RGB = NASA Black Marble VIIRS lights, A = satellite water specular mask)
  #   normal : 8192x4096 RGBA 2.5D SRTM terrain relief atlas (derived from 21600x10800 NASA SRTM):
  #              R = nx, G = ny (Scharr terrain normals), B = non-linear elevation pow(h, 0.68), A = local ruggedness
  earth-globe = pkgs.runCommand "earth-globe-physical-25d"
    {
      outputs = [ "out" "night" "normal" ];
      nativeBuildInputs = [ (pkgs.python3.withPackages (ps: [ ps.pillow ps.numpy ps.scipy ])) ];
    } ''
    python3 - \
      ${earth-daymap-8k} ${earth-nightmap-8k} ${earth-specular-8k} ${earth-normal-8k} ${nasa-srtm-world} \
      "$out" "$night" "$normal" <<'PYEOF'
import sys
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, uniform_filter

Image.MAX_IMAGE_PIXELS = None
day_in, night_in, spec_in, norm_in, dem_in, day_out, night_out, norm_out = sys.argv[1:9]

W, H = 8192, 4096

# Load 8K satellite reflectance & water mask (used strictly as physical sensors to extract biome/shelf/SDF)
day_im = Image.open(day_in).convert("RGB")
if day_im.size != (W, H):
    day_im = day_im.resize((W, H), Image.Resampling.LANCZOS)
day_f = np.asarray(day_im, dtype=np.float32) / 255.0

spec_im = Image.open(spec_in).convert("L")
if spec_im.size != (W, H):
    spec_im = spec_im.resize((W, H), Image.Resampling.LANCZOS)
spec_arr = np.asarray(spec_im, dtype=np.uint8)
is_water = spec_arr >= 128
is_land = ~is_water

# 1. Exact 8K Euclidean Coastline Signed Distance Field (seamless periodic horizontally)
# Pad 32px left/right for antimeridian wrap so SDF has zero seam at +-180 deg!
pad = 32
land_pad = np.concatenate([is_land[:, -pad:], is_land, is_land[:, :pad]], axis=1)
dist_land = distance_transform_edt(land_pad)[:, pad:-pad].astype(np.float32)
dist_water = distance_transform_edt(~land_pad)[:, pad:-pad].astype(np.float32)
signed_px = np.where(is_land, dist_land - 0.5, -(dist_water - 0.5))
coast_sdf = np.clip(0.5 + signed_px / 24.0, 0.0, 1.0)

# Extract pure physical biome & bathymetry channels from real NASA satellite reflectance:
r, g, b = day_f[..., 0], day_f[..., 1], day_f[..., 2]
luma = 0.299 * r + 0.587 * g + 0.114 * b

# Vegetation / NDVI-like canopy density on land (high where green dominates red & not bright snow/sand)
green_excess = np.clip((g - 0.88 * r) * 5.2 + (g - b) * 1.4, 0.0, 1.0)
dark_forest = np.clip((0.46 - luma) / 0.30, 0.0, 1.0) * np.clip((g - b) * 4.5 + 0.15, 0.0, 1.0)
veg = np.clip(np.maximum(green_excess, dark_forest * 0.85), 0.0, 1.0)
# Strip baked polar ice sheets from vegetation
glacier_raw = np.clip((luma - 0.66) / 0.24, 0.0, 1.0) * np.clip(1.0 - np.abs(r - b) * 4.5, 0.0, 1.0)
lats_1d = np.linspace(90.0 - 90.0 / H, -90.0 + 90.0 / H, H, dtype=np.float32)[:, None]
# Permanent ice sheets: Greenland, Antarctica, and high-altitude bright glaciers
permanent_glacier = np.where(
    is_land,
    np.clip(glacier_raw * np.where((lats_1d < -60.0) | (lats_1d > 58.0), 1.0, 0.85), 0.0, 1.0),
    0.0,
)
veg = np.where(is_land, veg * (1.0 - permanent_glacier), 0.0)

# Soil / rock aridity & warm mineral iron-oxide index (0=dark loam/basalt, 0.5=pale gravel, 0.85=Sahara ochre, 1.0=red desert)
warm_red = np.clip((r - b) * 3.4, 0.0, 1.0)
pale_dry = np.clip((luma - 0.26) / 0.42, 0.0, 1.0) * (1.0 - veg) * (1.0 - permanent_glacier)
aridity = np.where(is_land, np.clip(0.55 * pale_dry + 0.65 * warm_red * (1.0 - 0.6 * veg), 0.0, 1.0), 0.0)

# Shallow coastal shelf / coral reef / bathymetry over water (from real shallow-water cyan reflectance + coast proximity)
water_shallow_col = np.clip((g + b - 2.0 * r) * 1.8 + (g - 0.10) * 2.4, 0.0, 1.0)
coast_prox = np.clip(1.0 - dist_water / 22.0, 0.0, 1.0)
shelf = np.where(is_water, np.clip(0.68 * water_shallow_col + 0.38 * (coast_prox ** 1.6), 0.0, 1.0), 0.0)
shelf_or_glacier = np.where(is_water, shelf, permanent_glacier)

geo_rgba = np.empty((H, W, 4), dtype=np.uint8)
geo_rgba[..., 0] = np.round(veg * 255.0).astype(np.uint8)
geo_rgba[..., 1] = np.round(aridity * 255.0).astype(np.uint8)
geo_rgba[..., 2] = np.round(shelf_or_glacier * 255.0).astype(np.uint8)
geo_rgba[..., 3] = np.round(coast_sdf * 255.0).astype(np.uint8)
Image.fromarray(geo_rgba, mode="RGBA").save(day_out, format="PNG", optimize=False)

# 2. Native 8K RGBA night lights (RGB = NASA Black Marble, A = satellite water specular mask)
night_im = Image.open(night_in).convert("RGB")
if night_im.size != (W, H):
    night_im = night_im.resize((W, H), Image.Resampling.LANCZOS)
night_arr = np.power(np.clip(np.asarray(night_im, dtype=np.float32) / 255.0, 0.0, 1.0), 0.92)
night_rgba = np.empty((H, W, 4), dtype=np.uint8)
night_rgba[..., :3] = np.clip(night_arr * 255.0, 0.0, 255.0).astype(np.uint8)
night_rgba[..., 3] = spec_arr
Image.fromarray(night_rgba, mode="RGBA").save(night_out, format="PNG", optimize=False)

# 3. Native 8K RGBA 2.5D Terrain Heightfield, Scharr Normals & Ruggedness from 21600x10800 NASA SRTM DEM
dem_full = Image.open(dem_in).convert("L")
dem_8k = np.asarray(dem_full.resize((W, H), Image.Resampling.LANCZOS), dtype=np.float32)
# SRTM+RAMP2 has sea level at pixel 12, Everest (8848m) at 255
h_lin = np.clip((dem_8k - 12.0) / 243.0, 0.0, 1.0)
h_lin = np.where(is_water, 0.0, h_lin)
# Non-linear height curve preserves 2.3x higher precision in 0..3000m mountains for 2.5D POM
elev_nl = np.power(h_lin, 0.68)

# Compute sub-texel ruggedness (local relief variance) to expose alpine cliffs & canyons
mean_h = uniform_filter(elev_nl, size=5, mode="wrap")
mean_h2 = uniform_filter(elev_nl * elev_nl, size=5, mode="wrap")
rugged = np.clip(np.sqrt(np.maximum(mean_h2 - mean_h * mean_h, 0.0)) * 12.0, 0.0, 1.0)
rugged = np.where(is_water, 0.0, rugged)

# Blend high-res Scharr DEM gradient with NASA 8K normal map for maximum crisp relief
norm_im = Image.open(norm_in).convert("RGB")
if norm_im.size != (W, H):
    norm_im = norm_im.resize((W, H), Image.Resampling.LANCZOS)
norm_ref = np.asarray(norm_im, dtype=np.float32) / 255.0 * 2.0 - 1.0

h_l = np.roll(elev_nl, 1, axis=1)
h_r = np.roll(elev_nl, -1, axis=1)
h_u = np.vstack([elev_nl[:1, :], elev_nl[:-1, :]])
h_d = np.vstack([elev_nl[1:, :], elev_nl[-1:, :]])
cos_lat = np.maximum(np.cos(np.deg2rad(lats_1d)), 0.18)
dx = (h_r - h_l) * (11.0 / cos_lat)
dy = (h_u - h_d) * 11.0
# Combine direct SRTM gradient + reference normal map for crisp slopes without noise
nx = np.clip(0.55 * (-dx) + 0.45 * norm_ref[..., 0], -1.0, 1.0)
ny = np.clip(0.55 * (-dy) + 0.45 * norm_ref[..., 1], -1.0, 1.0)
nx = np.where(is_water, 0.0, nx)
ny = np.where(is_water, 0.0, ny)

norm_rgba = np.empty((H, W, 4), dtype=np.uint8)
norm_rgba[..., 0] = np.round((nx * 0.5 + 0.5) * 255.0).astype(np.uint8)
norm_rgba[..., 1] = np.round((ny * 0.5 + 0.5) * 255.0).astype(np.uint8)
norm_rgba[..., 2] = np.round(elev_nl * 255.0).astype(np.uint8)
norm_rgba[..., 3] = np.round(rugged * 255.0).astype(np.uint8)
Image.fromarray(norm_rgba, mode="RGBA").save(norm_out, format="PNG", optimize=False)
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
