{ lib, pkgs, freebuds-app, ... }:
let
  freebudsAppPkg = freebuds-app.packages.${pkgs.stdenv.hostPlatform.system}.desktop;

  freebudsWaybar = pkgs.writers.writePython3Bin "freebuds-waybar" {
    flakeIgnore = [ "E501" ];
  } (builtins.readFile ./freebuds-waybar.py);
in
{
  environment.systemPackages = [
    freebudsAppPkg
    freebudsWaybar
  ];

  systemd.user.services.freebuds-daemon = {
    description = "FreeBuds 6 RFCOMM/BLE daemon, PipeWire HRTF spatial audio, MPRIS auto-pause, and Waybar HTTP API";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" "waybar.service" "pipewire.service" "wireplumber.service" ];
    environment = {
      FREEBUDS_HTTP_ADDR = "127.0.0.1:19823";
      FREEBUDS_MAC = "C0:DA:5E:08:D4:4C";
    };
    serviceConfig = {
      ExecStart = "${freebudsAppPkg}/bin/freebuds-app --daemon";
      Restart = "on-failure";
      RestartSec = 5;
    };
  };
}
