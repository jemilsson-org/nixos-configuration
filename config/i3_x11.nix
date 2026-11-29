{ config, lib, pkgs, ... }:
let

in
{
  #sound.mediaKeys.enable = true;


  services = {
    greetd = {
      enable = true;
      restart = true;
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
    regreet = {
      enable = true;
      #settings = ./regreet.toml;
    };
    xwayland.enable = true;

    hyprland = {
      enable = true;
      xwayland = {
        enable = true;
      };
      package = pkgs.unstable.hyprland;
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
          wantedBy = [ "graphical-session.target" ];
          partOf = [ "graphical-session.target" ];
          serviceConfig.ExecStart = "${pkgs.pasystray}/bin/pasystray";
        };
      };
    };
  };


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


  nixpkgs.overlays = [
    (self: super: {
      waybar = super.waybar.overrideAttrs (oldAttrs: {
        # Hyprland 0.56 runs a Lua config and its IPC rejects legacy "dispatch workspace N",
        # so clicking a workspace in hyprland/workspaces did nothing. The patch sends
        # hl.dsp.* Lua dispatches instead. Drop when upstream Waybar supports Lua dispatch.
        patches = (oldAttrs.patches or [ ]) ++ [ ./patches/waybar-hyprland-lua-dispatch.patch ];
        mesonFlags = oldAttrs.mesonFlags ++ [ "-Dexperimental=true" ];
      });
    })
  ];


  environment.sessionVariables = {
  #  NIXOS_OZONE_WL = "1";
  #  MOZ_ENABLE_WAYLAND = "1";
  #  XDG_CURRENT_DESKTOP = "sway";
  #  XDG_SESSION_TYPE = "wayland";
  };
  console.useXkbConfig = true;
}
