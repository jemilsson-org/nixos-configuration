{ config, lib, pkgs, ... }:

let
  # Custom WhiteSur packages from nixpkgs-jemilsson
  whitesur-wallpapers = pkgs.jemilsson.whitesur-wallpapers;
  whitesur-firefox-theme = pkgs.jemilsson.whitesur-firefox-theme;
in
{
  # Unified appearance configuration for consistent theming across all applications
  # Including GTK, Qt, fonts, icons, and browser theming

  # Font packages
  fonts.packages = with pkgs; [
    vegur
    ibm-plex
    lmodern
    lmmath
    th-sarabun-new
    noto-fonts
    noto-fonts-color-emoji
    font-awesome
  ];

  # Font configuration
  fonts = {
    enableDefaultPackages = true;
    
    fontconfig = {
      enable = true;
      
      # Set IBM Plex as default fonts (Vegur reserved for headings)
      defaultFonts = {
        serif = [ "IBM Plex Serif" "Noto Serif" ];
        sansSerif = [ "IBM Plex Sans" "Noto Sans" ];
        monospace = [ "IBM Plex Mono" "JetBrains Mono" ];
        emoji = [ "Noto Color Emoji" ];
      };

      # Font rendering settings for better consistency
      antialias = true;
      hinting = {
        enable = true;
        style = "slight";
      };
      
      subpixel = {
        rgba = "rgb";
        lcdfilter = "default";
      };
    };
  };

  # Enhanced font configuration with priority enforcement and rejection rules
  fonts.fontconfig.confPackages = [ (pkgs.writeTextDir "etc/fonts/conf.d/00-force-ibm-plex.conf" ''
    <?xml version="1.0"?>
    <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
    <fontconfig>
      <!-- Strong binding for IBM Plex Sans as primary sans-serif font -->
      <alias binding="strong">
        <family>sans-serif</family>
        <prefer><family>IBM Plex Sans</family></prefer>
      </alias>
      
      <alias binding="strong">
        <family>serif</family>
        <prefer><family>IBM Plex Serif</family></prefer>
      </alias>
      
      <alias binding="strong">
        <family>monospace</family>
        <prefer><family>IBM Plex Mono</family></prefer>
      </alias>
    </fontconfig>
    '')

    (pkgs.writeTextDir "etc/fonts/conf.d/01-reject-problematic-fonts.conf" ''
    <?xml version="1.0"?>
    <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
    <fontconfig>
      <!-- Reject fonts that commonly interfere with IBM Plex -->
      <selectfont>
        <rejectfont>
          <pattern><patelt name="family"><string>DejaVu Sans</string></patelt></pattern>
        </rejectfont>
        <rejectfont>
          <pattern><patelt name="family"><string>Ubuntu</string></patelt></pattern>
        </rejectfont>
        <rejectfont>
          <pattern><patelt name="family"><string>Liberation Sans</string></patelt></pattern>
        </rejectfont>
        <!-- wine-fonts system.ttf: family "System", empty charset. Web font
             stacks starting with "system" match it and render no glyphs. -->
        <rejectfont>
          <pattern><patelt name="family"><string>System</string></patelt></pattern>
        </rejectfont>
      </selectfont>
    </fontconfig>
    '')

    (pkgs.writeTextDir "etc/fonts/conf.d/02-vegur-headings.conf" ''
    <?xml version="1.0"?>
    <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
    <fontconfig>
      <!-- Vegur for headings and display text -->
      <alias binding="strong">
        <family>display</family>
        <prefer><family>Vegur</family></prefer>
      </alias>
      
      <alias binding="strong">
        <family>heading</family>
        <prefer><family>Vegur</family></prefer>
      </alias>
    </fontconfig>
    '')

    (pkgs.writeTextDir "etc/fonts/conf.d/10-ibm-plex-mapping.conf" ''
    <?xml version="1.0"?>
    <!DOCTYPE fontconfig SYSTEM "fonts.dtd">
    <fontconfig>
      <!-- Comprehensive font mapping to IBM Plex -->
      <match target="pattern">
        <test qual="any" name="family"><string>Helvetica</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Sans</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Arial</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Sans</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Verdana</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Sans</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Tahoma</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Sans</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Times New Roman</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Serif</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Times</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Serif</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Georgia</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Serif</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Courier New</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Mono</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Courier</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Mono</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Monaco</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Mono</string></edit>
      </match>
      
      <match target="pattern">
        <test qual="any" name="family"><string>Consolas</string></test>
        <edit name="family" mode="assign" binding="strong"><string>IBM Plex Mono</string></edit>
      </match>
    </fontconfig>
    '')
  ];

  # GTK theming configuration
  programs.dconf.enable = true;

  # Accessibility: enable AT-SPI2 bus for window content access
  services.gnome.at-spi2-core.enable = true;

  # WhiteSur Dark theme with Nord color palette
  environment.etc."gtk-3.0/settings.ini" = {
    text = ''
      [Settings]
      gtk-theme-name=WhiteSur-Dark
      gtk-icon-theme-name=Nordzy
      gtk-font-name=IBM Plex Sans 10
      gtk-cursor-theme-name=WhiteSur-cursors
      gtk-cursor-theme-size=24
      gtk-toolbar-style=GTK_TOOLBAR_ICONS
      gtk-toolbar-icon-size=GTK_ICON_SIZE_LARGE_TOOLBAR
      gtk-button-images=1
      gtk-menu-images=1
      gtk-enable-event-sounds=1
      gtk-enable-input-feedback-sounds=1
      gtk-xft-antialias=1
      gtk-xft-hinting=1
      gtk-xft-hintstyle=hintslight
      gtk-xft-rgba=rgb
      gtk-application-prefer-dark-theme=1
    '';
    mode = "444";
  };

  # GTK2 WhiteSur Dark theme configuration
  environment.etc."gtk-2.0/gtkrc" = {
    text = ''
      gtk-theme-name="WhiteSur-Dark"
      gtk-icon-theme-name="Nordzy"
      gtk-font-name="IBM Plex Sans 10"
      gtk-cursor-theme-name="WhiteSur-cursors"
      gtk-cursor-theme-size=24
      gtk-toolbar-style=GTK_TOOLBAR_ICONS
      gtk-toolbar-icon-size=GTK_ICON_SIZE_LARGE_TOOLBAR
      gtk-button-images=1
      gtk-menu-images=1
      gtk-enable-event-sounds=1
      gtk-enable-input-feedback-sounds=1
      gtk-xft-antialias=1
      gtk-xft-hinting=1
      gtk-xft-hintstyle="hintslight"
      gtk-xft-rgba="rgb"
    '';
    mode = "444";
  };

  # Qt theming to match WhiteSur Dark (qt5ct configures both Qt5 and Qt6 on Wayland)
  qt = {
    enable = true;
    platformTheme = "qt5ct";
    style = lib.mkForce "adwaita-dark";
  };

  # Environment variables for WhiteSur Dark with Nord colors
  environment.sessionVariables = {
    # WhiteSur Dark GTK theme
    GTK_THEME = "WhiteSur-Dark";
    
    # CHROMIUM_FLAGS removed 2026-06: dead since the bwrap rewrap - the inner
    # nixpkgs chromium wrapper never reads $CHROMIUM_FLAGS, so none of the
    # flags set here were applied. The load-bearing ones now live where they
    # take effect: WebRtcPipeWireCamera (PipeWire camera portal for mic+camera,
    # see the bwrap comment in desktop_base.nix), --font-render-hinting=none
    # and --force-dark-mode are in chromiumBase.commandLineArgs in
    # desktop_base.nix; Wayland comes from NIXOS_OZONE_WL=1 there.
    
    # WhiteSur cursor theme
    XCURSOR_THEME = "WhiteSur-cursors";
    XCURSOR_SIZE = "24";
    
    # Java applications with WhiteSur theming
    _JAVA_OPTIONS = "-Dawt.useSystemAAFontSettings=on -Dswing.aatext=true -Dfile.encoding=UTF-8 -Dswt.gtk.theme=WhiteSur-Dark";
    JAVA_FONTS = "/etc/java-fonts.properties";
    
    # Wine with IBM Plex fonts
    WINEDLLOVERRIDES = "winemenubuilder.exe=d";
  };

  # System packages for theming
  environment.systemPackages = with pkgs; [
    # Theme packages
    gnome-themes-extra
    adwaita-icon-theme
    papirus-icon-theme
    paper-icon-theme
    hicolor-icon-theme
    pantheon.elementary-icon-theme
    
    # WhiteSur theme packages
    whitesur-gtk-theme
    whitesur-icon-theme
    whitesur-cursors
    nordzy-icon-theme
    
    # Theme configuration tools
    lxappearance  # For manual GTK theme configuration
    libsForQt5.qt5ct  # For manual Qt5 configuration
    libsForQt5.qtstyleplugins  # Additional Qt style plugins
    
    # Cursor themes
    vanilla-dmz  # Additional cursor theme option
    
    # Custom WhiteSur theme assets
    whitesur-wallpapers
    whitesur-firefox-theme
  ];

  # XDG desktop portal for better theming integration
  xdg.portal = {
    extraPortals = with pkgs; [
      xdg-desktop-portal-gtk
    ];
    # gtk handles most interfaces (file chooser, settings, etc.), but it does
    # NOT implement ScreenCast/Screenshot. Route those to the hyprland backend
    # explicitly so screen sharing doesn't rely on the deprecated UseIn fallback
    # (which xdg-desktop-portal warns about and will eventually drop).
    config = {
      common = {
        default = [ "gtk" ];
        "org.freedesktop.impl.portal.ScreenCast" = [ "hyprland" ];
        "org.freedesktop.impl.portal.Screenshot" = [ "hyprland" ];
      };
    };
  };

  # Services for theme consistency
  services = {
    dbus.packages = with pkgs; [ gnome-themes-extra ];
    
    # GNOME keyring for theme consistency
    gnome.gnome-keyring.enable = true;
  };

  # Icon cache for better performance
  gtk.iconCache.enable = true;

  # Java applications font configuration
  environment.etc."java-fonts.properties".text = ''
    # IBM Plex font mapping for Java applications
    serif.plain.latin-1=IBM Plex Serif
    serif.bold.latin-1=IBM Plex Serif Bold
    serif.italic.latin-1=IBM Plex Serif Italic
    serif.bolditalic.latin-1=IBM Plex Serif Bold Italic
    
    sansserif.plain.latin-1=IBM Plex Sans
    sansserif.bold.latin-1=IBM Plex Sans Bold
    sansserif.italic.latin-1=IBM Plex Sans Italic
    sansserif.bolditalic.latin-1=IBM Plex Sans Bold Italic
    
    monospaced.plain.latin-1=IBM Plex Mono
    monospaced.bold.latin-1=IBM Plex Mono Bold
    monospaced.italic.latin-1=IBM Plex Mono Italic
    monospaced.bolditalic.latin-1=IBM Plex Mono Bold Italic
  '';
}