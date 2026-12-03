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
  ];

  # Auto-hiding HUD minimap overlay (runs only under Niri, zero idle CPU).
  systemd.user.services.niri-minimap = {
    description = "Niri auto-hiding HUD minimap overlay";
    partOf = [ "niri.service" ];
    after = [ "niri.service" ];
    wantedBy = [ "niri.service" ];
    serviceConfig = {
      ExecStart = "${niri-minimap}/bin/niri-minimap";
      Restart = "on-failure";
      RestartSec = 2;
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
