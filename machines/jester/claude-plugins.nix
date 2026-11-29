{ lib, pkgs, ... }:
let
  # Local plugin marketplace, copied into the store as a real directory.
  marketplace = "${./claude-local-marketplace}";

  # The two settings.json keys this module owns. Everything else in the file
  # stays as Claude Code and the user left it.
  declared = {
    extraKnownMarketplaces = {
      astral-sh.source = { source = "github"; repo = "astral-sh/claude-code-plugins"; };
      local.source = { source = "directory"; path = marketplace; };
    };
    enabledPlugins = {
      "astral@astral-sh" = true;
      "ty-lsp@local" = true;
      "rust-analyzer-lsp@claude-plugins-official" = true;
      "typescript-lsp@claude-plugins-official" = true;
      "frontend-design@claude-plugins-official" = true;
      # ty-lsp replaces it; the checker comes from each repo's devShell.
      "pyright-lsp@claude-plugins-official" = false;
    };
  };

  declaredJson = pkgs.writeText "claude-plugins-declared.json" (builtins.toJSON declared);

  # settings.json must stay a writable regular file (Claude Code writes it), so
  # no store symlink: deep-merge the declared keys into it at login instead.
  # ~/.claude-glecom/settings.json is a symlink to ~/.claude/settings.json;
  # resolve links so both dirs update the one real file, once.
  merge = pkgs.writeShellApplication {
    name = "claude-plugins-merge";
    runtimeInputs = [ pkgs.jq pkgs.coreutils ];
    text = ''
      declared=${declaredJson}
      seen=""
      for dir in "$HOME/.claude" "$HOME/.claude-glecom"; do
        [ -d "$dir" ] || continue
        file=$(readlink -f "$dir/settings.json")
        case " $seen " in *" $file "*) continue ;; esac
        seen="$seen $file"
        [ -e "$file" ] || echo '{}' > "$file"
        tmp=$(mktemp "$file.XXXXXX")
        if jq --slurpfile d "$declared" '. * $d[0]' "$file" > "$tmp"; then
          if cmp -s "$tmp" "$file"; then
            rm -f "$tmp"
          else
            [ -e "$file.pre-declarative" ] || cp -p "$file" "$file.pre-declarative"
            chmod --reference="$file" "$tmp"
            mv "$tmp" "$file"
          fi
        else
          rm -f "$tmp"
          echo "claude-plugins-merge: $file is not valid JSON, left untouched" >&2
          exit 1
        fi
      done
    '';
  };
in
{
  # No home-manager in this repo; user-level state is a systemd user oneshot.
  systemd.user.services.claude-plugins-merge = {
    description = "Merge declared Claude Code plugin settings into settings.json";
    wantedBy = [ "default.target" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = lib.getExe merge;
    };
  };
}
