{ config, inputs, lib, pkgs, modulesPath, ... }:

let
  # Recompile only the IPA module with a smaller AGC step size (3.3% vs 10%)
  # to eliminate the gain oscillation loop on the OV2740 sensor.
  # WirePlumber's libcamera.so accepts this IPA: both are signed with the
  # same static nixpkgs private key, so signature verification passes.
  #
  # TODO(camera color): the OV2740 runs on libcamera's UNCALIBRATED soft-ISP
  # tuning (no ov2740.yaml -> uncalibrated.yaml, which has NO CCM). AWB is
  # grey-world and neutralises the white point correctly, but with no colour
  # correction matrix the raw sensor primaries are never mapped to sRGB, so
  # non-neutral regions carry a green/desaturated cast ("washed out"). The
  # contrast-default patch mitigates the flatness; the green cast needs a
  # tuned CCM (enable the `Ccm:` block in a proper ov2740 tuning yaml). That
  # requires colour-target calibration for this sensor; not a code guess.
  # Root cause verified against src/ipa/simple/algorithms/{awb,adjust,blc}.cpp.
  libcamera-patched = pkgs.libcamera.overrideAttrs (old: {
    patches = (old.patches or []) ++ [
      # Note: libcamera 0.8.0 replaced the old fixed-10% simple AGC with
      # AgcMeanLuminance (using CameraSensorHelperOv2740) for OV2740 and
      # proportional AgcMSV for OV9234, superseding libcamera-agc-step-size.patch.
      ./libcamera-contrast-default.patch
      # 10-bit mono (Y10 / Y10P) input for the soft ISP: the OV9234 IR
      # sensor only produces Y10_1X10, which debayer_cpu rejected
      # ("Unsupported input format R10"). Adds an R10/R10_CSI2P -> R8
      # line copy and reuses the existing bayer stats path so AGC works.
      ./libcamera-mono-r10.patch
    ];
    # Sensor tuning file: enables the Ccm block (generic saturation-boost
    # matrix, see ov2740-tuning.yaml) instead of the CCM-less uncalibrated
    # fallback. Note: the soft-ISP Ccm costs extra CPU per frame.
    postInstall = (old.postInstall or "") + ''
      cp ${./ov2740-tuning.yaml} $out/share/libcamera/ipa/softisp/ov2740.yaml
    '';
  });

  # Refits the Ccm block above from a photographed ColorChecker; see
  # webcam-calibrate.py for the method.
  webcamCalibrate = pkgs.callPackage ./webcam-calibrate.nix { };
in
{
  # Use the stable nixos-26.11 default kernel (xe is blacklisted in
  # configuration.nix in favour of i915, so unstable.linuxPackages_latest
  # is no longer needed and increases out-of-tree module breakage risk).

  # Intel IPU6 MIPI camera (OV2740 sensor, Raptor Lake).
  # kernel ipu6-isys -> libcamera "simple" pipeline -> wireplumber -> apps.
  boot.extraModulePackages = with config.boot.kernelPackages; [
    ipu6-drivers
    # IR sensor (ACPI OVTI9234, \_SB_.PC00.LNK0): no upstream driver
    # exists; local port of mainline ov9734.c.
    (callPackage ./ov9234 { })
    # ipu-bridge only links sensors from its static HID table; shadow the
    # in-tree module with one carrying the OVTI9234 entry (updates/ wins
    # in depmod order) instead of patching the kernel, since the remote
    # builder cannot fit kernel rebuilds.
    (callPackage ./ipu-bridge-shadow { })
  ];
  # NATIVE-PATH HYPOTHESIS TEST (2026-08-21): the CVFS=2 IVSC-over-LJCA
  # transport route is a proven dead end (ivsc-stack/DIAGNOSIS.md): native
  # SPI1 is firmware-disabled + SMM-locked, and forcing CVFS=2 only moved
  # both sensors behind the un-bring-up-able IVSC. A first-principles look
  # at the media graph shows ov9234 wired DIRECTLY to IPU6 CSI2-0 (no IVSC
  # entity in the data path), exactly like the working RGB sensor, and the
  # only real capture failure was an IPU6 CSI2 pad FORMAT mismatch (EPIPE),
  # not the IVSC. So drop the whole CVFS poke + patched vsc-tp stack and
  # test the stock CVFS=0 native path: sensors on native i2c/GPIO, ov9234
  # streamed directly through IPU6 with a media-ctl format fix. The poke
  # and vsc-tp-patched modules remain in the tree (ivsc-stack/) as the
  # investigation record but are no longer loaded.
  hardware.firmware = with pkgs; [ ipu6-camera-bins ivsc-firmware ];

  environment.systemPackages = with pkgs; [ libcamera ] ++ [ webcamCalibrate ];

  users.users.jonas.extraGroups = [ "video" ];

  # Open IPU6 media pipeline nodes to the video group so wireplumber/libcamera
  # can enumerate them. Numbered 100- to run after 99-local.rules.
  services.udev.packages = [
    (pkgs.writeTextFile {
      name = "ipu6-camera-access-rules";
      destination = "/lib/udev/rules.d/100-ipu6-camera-access.rules";
      text = ''
        SUBSYSTEM=="intel-ipu6-psys", MODE="0660", GROUP="video"
        SUBSYSTEM=="media", DRIVERS=="intel-ipu6", GROUP="video", MODE="0660", TAG+="uaccess"
        SUBSYSTEM=="video4linux", DRIVERS=="intel-ipu6", GROUP="video", MODE="0660", TAG+="uaccess"
      '';
    })
  ];

  # Allow WirePlumber's embedded libcamera to open /dev/media0 (char major 243).
  # DevicePolicy=auto in the service unit denies devices not in the cgroup
  # allow-list; char-media is not included by default.
  systemd.user.services.wireplumber.serviceConfig.DeviceAllow = [
    "char-media rw"
  ];

  # Load the patched IPA (smaller AGC step) instead of the default one.
  # LIBCAMERA_IPA_MODULE_PATH is searched before the built-in path, so our
  # ipa_soft_simple.so wins without rebuilding WirePlumber.
  systemd.user.services.wireplumber.environment = {
    LIBCAMERA_IPA_MODULE_PATH = "${libcamera-patched}/lib/libcamera/ipa";
    # Tuning files are searched in LIBCAMERA_IPA_CONFIG_PATH (or the linked
    # libcamera's own share dir), NOT in the module path above, so point it
    # at the patched package for ov2740.yaml to be found.
    LIBCAMERA_IPA_CONFIG_PATH = "${libcamera-patched}/share/libcamera/ipa";
  };

  # Hide the V4L2 nodes that are not real cameras from PipeWire (and so from
  # Chromium's WebRtcPipeWireCamera). The v4l2loopback nodes used by
  # presence-lock/room-watch advertise wildcard formats (2x1..8192x8192,
  # framerate min 1/4294967295); Chromium's VideoCaptureModulePipeWire::
  # OnStreamParamChanged divides by that and dies with SIGFPE (Chromium 151
  # video_capture utility process, coredump 2026-10-01 13:47), killing every
  # camera in Teams. The 32 raw ipu6 "isys" nodes are unusable without
  # libcamera and only add enumeration noise. The real camera stays exposed
  # through the libcamera monitor ("Built-in Front Camera").
  services.pipewire.wireplumber.extraConfig."52-hide-fake-v4l2" = {
    "monitor.v4l2.rules" = [
      {
        matches = [
          { "api.v4l2.cap.driver" = "v4l2 loopback"; }
          { "api.v4l2.cap.driver" = "isys"; }
        ];
        actions."update-props"."device.disabled" = true;
      }
    ];
  };

  # Thunderbolt: prevent runtime-suspend which drops DP tunnels
  services.udev.extraRules = ''
    ACTION=="add", SUBSYSTEM=="thunderbolt", ATTR{power/control}="on"
  '';
}
