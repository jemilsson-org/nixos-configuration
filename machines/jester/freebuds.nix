{ config, lib, pkgs, freebuds-app, ... }:
let
  freebudsAppPkg = freebuds-app.packages.${pkgs.stdenv.hostPlatform.system}.desktop;

  freebudsWaybar = pkgs.writers.writePython3Bin "freebuds-waybar" {
    flakeIgnore = [ "E501" ];
  } (builtins.readFile ./freebuds-waybar.py);

  # Out-of-tree bluetooth.ko with Huawei Hiecho L2CAP echo responder
  # (installed to updates/ so depmod prefers it over the unpatched kernel/
  # copy without triggering a full kernel rebuild).
  kernel = config.boot.kernelPackages.kernel;
  bluetoothHiecho = pkgs.stdenv.mkDerivation {
    pname = "bluetooth-hiecho";
    version = kernel.version;

    src = kernel.src;

    unpackPhase = ''
      runHook preUnpack
      tar -xf "$src" --strip-components=1 --wildcards 'linux-*/net/bluetooth/*'
      runHook postUnpack
    '';

    patches = [ ./linux-l2cap-hiecho.patch ];

    hardeningDisable = [ "pic" ];
    nativeBuildInputs = kernel.moduleBuildDependencies;

    buildPhase = ''
      runHook preBuild
      sed -i '/rfcomm\|bnep\|cmtp\|hidp\|6lowpan/d' net/bluetooth/Makefile
      make -C ${kernel.dev}/lib/modules/${kernel.modDirVersion}/build \
        M="$PWD/net/bluetooth" modules
      runHook postBuild
    '';

    installPhase = ''
      runHook preInstall
      install -Dm444 net/bluetooth/bluetooth.ko \
        "$out/lib/modules/${kernel.modDirVersion}/updates/net/bluetooth/bluetooth.ko"
      runHook postInstall
    '';

    meta = {
      description = "bluetooth.ko with Huawei Hiecho L2CAP echo responder (shadows in-tree module)";
      license = lib.licenses.gpl2Only;
      platforms = [ "x86_64-linux" ];
    };
  };
in
{
  boot.extraModulePackages = [ bluetoothHiecho ];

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
