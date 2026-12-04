{ pkgs, hamn, ... }:
let
  system = pkgs.stdenv.hostPlatform.system;
  hamnNodePkg = hamn.packages.${system}.hamn-node;
  hamnTuiPkg = hamn.packages.${system}.hamn;
  hamnTauriPkg = hamn.packages.${system}.hamn-ui-tauri;

  # Single-token command for $HAMN_NODE (hamn-acp-client splits $HAMN_NODE on
  # whitespace, so wrapping --config and --store here handles paths with spaces
  # and lets both the CLI/TUI and desktop shell work from any working directory).
  hamnNodeAcp = pkgs.writeShellScriptBin "hamn-node-acp" ''
    set -euo pipefail
    config_home="''${XDG_CONFIG_HOME:-$HOME/.config}"
    data_home="''${XDG_DATA_HOME:-$HOME/.local/share}"
    if [ -n "''${HAMN_CONFIG:-}" ]; then
      cfg="$HAMN_CONFIG"
    elif [ -f "./hamn.toml" ]; then
      cfg="./hamn.toml"
    else
      cfg="$config_home/hamn/hamn.toml"
    fi
    store="''${HAMN_STORE:-$data_home/hamn/sessions}"
    mkdir -p "$store"
    exec "''${HAMN_NODE_BIN:-${hamnNodePkg}/bin/hamn-node}" acp --config "$cfg" --store "$store" "$@"
  '';

  hamnCliBin = pkgs.writeShellScriptBin "hamn-cli" ''
    export HAMN_NODE="''${HAMN_NODE:-${hamnNodeAcp}/bin/hamn-node-acp}"
    exec "''${HAMN_TUI_BIN:-${hamnTuiPkg}/bin/hamn}" "$@"
  '';

  # Expose `hamn-cli` as primary name and `hamn` as short alias.
  hamnCliWrapped = pkgs.symlinkJoin {
    name = "hamn-cli";
    paths = [ hamnCliBin ];
    postBuild = ''
      ln -s hamn-cli "$out/bin/hamn"
    '';
  };

  hamnDesktopWrapped = pkgs.writeShellScriptBin "hamn-desktop" ''
    export HAMN_NODE="''${HAMN_NODE:-${hamnNodeAcp}/bin/hamn-node-acp}"
    exec "''${HAMN_TAURI_BIN:-${hamnTauriPkg}/bin/hamn-ui-tauri}" "$@"
  '';

  hamnDesktopItem = pkgs.makeDesktopItem {
    name = "hamn";
    desktopName = "hamn";
    genericName = "AI Coding Agent";
    comment = "hamn desktop client";
    exec = "hamn-desktop";
    categories = [ "Development" ];
    terminal = false;
  };
in
{
  environment.systemPackages = [
    hamnNodePkg
    hamnNodeAcp
    hamnCliWrapped
    hamnDesktopWrapped
    hamnDesktopItem
  ];
}
