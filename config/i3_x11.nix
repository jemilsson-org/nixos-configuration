{ config, lib, pkgs, hyprland ? null, ... }:
let

in
{
  #sound.mediaKeys.enable = true;


  nix.settings = lib.mkIf (hyprland != null) {
    substituters = lib.mkAfter [
      "https://hyprland.cachix.org"
    ];
    trusted-public-keys = lib.mkAfter [
      "hyprland.cachix.org-1:a7pgxzMz7+chwVL3/pzj6jIBMioiJM7ypFP8PwtkuGc="
    ];
  };

  services = {
    greetd = {
      enable = true;
      restart = true;
    };

    displayManager.regreet = {
      enable = true;
      #settings = ./regreet.toml;
    };

    hypridle.enable = true;

    system-config-printer.enable = true;

    # Kept disabled (Wayland via greetd/Hyprland); xkb is read by console.useXkbConfig.
    xserver = {
      enable = false;
      xkb = {
        options = "eurosign:e";
        layout = "se";
      };
    };

    blueman.enable = true;

  };

  programs = {
    xwayland.enable = true;

    hyprland = {
      enable = true;
      xwayland = {
        enable = true;
      };
    } // lib.optionalAttrs (hyprland != null) {
      package = hyprland.packages.${pkgs.stdenv.hostPlatform.system}.hyprland;
      portalPackage = hyprland.packages.${pkgs.stdenv.hostPlatform.system}.xdg-desktop-portal-hyprland;
    };

    nm-applet = {
      enable = true;
      indicator = true;
    };


    hyprlock = {
      enable = true;
      # The hyprlock module adds this package to environment.systemPackages
      # itself, so this is the one place to override it per-host (jester does,
      # in its own configuration.nix) without a binary collision.
      package = pkgs.unstable.hyprlock;
    };
    waybar.enable = true;

    system-config-printer.enable = true;

    
  };

  systemd = {
    user = {
      services = {
        "waybar" = {
          overrideStrategy = "asDropin";
          serviceConfig = {
            Restart = "always";
            RestartSec = 1;
          };
        };

        "pasystray" = {
          enable = true;
          description = "Pulse audio systray";
          after = [ "graphical-session.target" ];
          wantedBy = [ "graphical-session.target" ];
          partOf = [ "graphical-session.target" ];
          serviceConfig.ExecStart = "${pkgs.pasystray}/bin/pasystray";
        };
      };
    };
  };

  # pasystray is managed by systemd.user.services.pasystray above; mask its
  # XDG autostart desktop file so compositors that pull in
  # xdg-desktop-autostart.target (like Niri) do not launch a second instance.
  environment.etc."xdg/autostart/pasystray.desktop".text = ''
    [Desktop Entry]
    Hidden=true
  '';


  environment.systemPackages = with pkgs; [
    xev

    pkgs.networkmanagerapplet

    # hyprland and hyprlock come from programs.hyprland.package and
    # programs.hyprlock.package above; listing them here causes collisions
    # when a host overrides either package.
    brightnessctl

    mako

    xdg-desktop-portal
  ];


  environment.sessionVariables = {
  #  NIXOS_OZONE_WL = "1";
  #  MOZ_ENABLE_WAYLAND = "1";
  #  XDG_CURRENT_DESKTOP = "sway";
  #  XDG_SESSION_TYPE = "wayland";
  };
  console.useXkbConfig = true;
}
