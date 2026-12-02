{ lib, pkgs, ... }:
let
  # FreeBuds 6 (model BTFT0020 / ZAAL) driver + packaging fix on OpenFreebuds
  # 0.18.1 (from unstable: adds per-earbud/case tray battery icons, low-battery
  # notifications, and an unknown-ANC crash fix).
  #
  # Two patches pending upstream:
  # 1. nixpkgs's openfreebuds wrapper omits `packaging`.
  # 2. Dedicated `OfbDriverHuawei6` (./buds_6.py) adding per-component charging,
  #    in-case flags (0108 param 5), 2b25 wear-status notifications, 2b0a device
  #    type mode, 2b42 HD record mode, EQ preset 0 -> default, and extra
  #    long-tap options.
  openfreebudsPkg = pkgs.unstable.openfreebuds.overridePythonAttrs (old: {
    dependencies = (old.dependencies or [ ]) ++ [ pkgs.unstable.python3Packages.packaging ];
    postPatch = (old.postPatch or "") + ''
      cp ${./buds_6.py} openfreebuds/driver/huawei/driver/per_model/buds_6.py
      substituteInPlace openfreebuds/driver/huawei/driver/per_model/__init__.py \
        --replace-fail 'from .buds_6i import OfbDriverHuawei6I' \
          'from .buds_6 import OfbDriverHuawei6
from .buds_6i import OfbDriverHuawei6I'
      substituteInPlace openfreebuds/driver/constants.py \
        --replace-fail '"HUAWEI FreeBuds 6i": OfbDriverHuawei6I,' \
          '"HUAWEI FreeBuds 6i": OfbDriverHuawei6I,
    "HUAWEI FreeBuds 6": OfbDriverHuawei6,'
    '';
  });

  freebudsWaybar = pkgs.writers.writePython3Bin "freebuds-waybar" {
    flakeIgnore = [ "E501" ];
  } (builtins.readFile ./freebuds-waybar.py);

  # Seed defaults into ~/.config/openfreebuds/openfreebuds_qt.json without
  # clobbering user GUI changes ($defaults * .), then wait up to 5s for Waybar's
  # StatusNotifierWatcher so openfreebuds_qt detects the tray at startup instead
  # of popping up the main window and exiting on close.
  defaultConfig = pkgs.writeText "openfreebuds-defaults.json" (builtins.toJSON {
    device = {
      name = "HUAWEI FreeBuds 6";
      address = "C0:DA:5E:08:D4:4C";
      auto_setup = true;
    };
    mpris = {
      enabled = true;
    };
    ui = {
      background = true;
      first_run_finished = true;
      low_battery_overlay = true;
    };
  });

  openfreebudsPrep = pkgs.writeShellApplication {
    name = "openfreebuds-prep";
    runtimeInputs = [ pkgs.jq pkgs.coreutils pkgs.systemd ];
    text = ''
      cfg_dir="''${XDG_CONFIG_HOME:-$HOME/.config}/openfreebuds"
      cfg_file="$cfg_dir/openfreebuds_qt.json"
      mkdir -p "$cfg_dir"
      [ -e "$cfg_file" ] || echo '{}' > "$cfg_file"
      tmp=$(mktemp "$cfg_file.XXXXXX")
      if jq --slurpfile d ${defaultConfig} '$d[0] * .' "$cfg_file" > "$tmp"; then
        mv "$tmp" "$cfg_file"
      else
        rm -f "$tmp"
      fi

      # Wait briefly for Waybar's SNI tray host on Wayland sessions.
      for _ in $(seq 1 25); do
        if busctl --user status org.kde.StatusNotifierWatcher >/dev/null 2>&1; then
          break
        fi
        sleep 0.2
      done
    '';
  };
in
{
  environment.systemPackages = [
    openfreebudsPkg
    freebudsWaybar
  ];

  # Single persistent RFCOMM SPP daemon + Qt tray + MPRIS auto-pause + local
  # StupidRPC server (127.0.0.1:19823) powering both the GUI and freebuds-waybar.
  # Replaces the standalone freebuds-autopause service (which contended for
  # RFCOMM channel 1 and misread battery.right as wear flags).
  systemd.user.services.openfreebuds = {
    description = "OpenFreebuds tray, MPRIS auto-pause, and RPC daemon";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" "waybar.service" ];
    serviceConfig = {
      ExecStartPre = lib.getExe openfreebudsPrep;
      ExecStart = "${openfreebudsPkg}/bin/openfreebuds_qt";
      Restart = "on-failure";
      RestartSec = 5;
    };
  };
}
