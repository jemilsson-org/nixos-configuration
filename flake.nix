{
  inputs = {
    nixpkgs = {
      url = "github:NixOS/nixpkgs/nixos-26.05";
    };
    nixpkgs-unstable = {
      url = "github:NixOS/nixpkgs/nixos-unstable";
    };
    nixpkgs-jemilsson = {
      url = "github:jemilsson-org/nixpkgs-jemilsson";
      inputs.nixpkgs.follows = "nixpkgs";
      inputs.nixpkgs-unstable.follows = "nixpkgs-unstable";
    };
    fafnir = {
      url = "git+ssh://git@github.com/jemilsson/fafnir";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    syna = {
      url = "git+ssh://git@github.com/jemilsson/syna";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    claude-code = {
      url = "github:sadjow/claude-code-nix";
      inputs.nixpkgs.follows = "nixpkgs-unstable";
    };
    nixos-wsl = {
      url = "github:nix-community/NixOS-WSL/main";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Upstream Hyprland (jester only). Deliberately NOT following nixpkgs so
    # hyprland.cachix.org binaries stay usable; overriding nixpkgs would force
    # a local rebuild of hyprland + aquamarine + hyprutils etc.
    hyprland = {
      url = "github:hyprwm/Hyprland";
    };
    # papper (markdown editor, jester only). Local path pending a remote.
    # Follows stable nixpkgs like our other own packages, so it shares one
    # toolchain and closure with the system instead of a second nixpkgs.
    papper = {
      url = "git+file:///home/jonas/workspace/papper?ref=master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Local Niri fork with multi-seat agent IPC, golden-angle cursors, and niri-mcp
    # (jester only, pending a remote). Keeps its own pinned nixpkgs so niri's
    # upstream cargoLock/Smithay toolchain stays aligned with its flake.
    niri-agent = {
      url = "git+file:///home/jonas/workspace/niri?ref=feat/agent-seats&shallow=1";
    };
    # Local FreeBuds 6 companion app & Linux daemon (jester only, pending a remote).
    # Keeps its own pinned nixpkgs so Tauri v2 / Rust / Bun toolchains stay aligned.
    freebuds-app = {
      url = "git+file:///home/jonas/workspace/freebuds-app?ref=master";
    };
    # Local clean-room pure-Rust L2HC 1.0/2.0 encoder (jester PipeWire SPA plugin).
    libl2hc-rs = {
      url = "git+file:///home/jonas/workspace/libl2hc-rs?ref=master";
    };
    # bambu-studio = {
    #   url = "github:zhaofengli/nixpkgs/bambu-studio";
    # };
    #sops-nix = {
    #  url = "github:Mic92/sops-nix";
    #  inputs.nixpkgs.follows = "nixpkgs";
    #};
    /*
    agenix = {
      url = "github:ryantm/agenix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    agenix-rekey = {
      url = "github:oddlama/agenix-rekey";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    */
  };

  outputs = { self, nixpkgs, nixpkgs-unstable, nixpkgs-jemilsson, fafnir, syna, claude-code, hyprland, papper, niri-agent, freebuds-app, libl2hc-rs, nixos-wsl }: # , agenix, agenix-rekey }: # bambu-studio,
    let
      system = "x86_64-linux";
      overlay-unstable = final: prev: {
        unstable = import nixpkgs-unstable {
          inherit system;
          config.allowUnfree = true;
        };
        # bambu-studio = import bambu-studio {
        #   inherit system;
        #   config.allowUnfree = true;
        # };
        th-sarabun-new = prev.callPackage ./packages/th-sarabun-new { };
        nix-tcp-proxy = prev.callPackage ./packages/nix-tcp-proxy { };
        mx-debounce = prev.callPackage ./packages/mx-debounce { };
        fafnir = fafnir.packages.${system}.default;
        syna = syna.packages.${system}.default;
        claude-code = claude-code.packages.${system}.default;
        kimi-code = prev.callPackage ./packages/kimi-code { };
      };

      # Overlay that imports packages from nixpkgs-jemilsson
      overlay-jemilsson = final: prev: {
        jemilsson = nixpkgs-jemilsson.packages.${system};
      };

      pkgs = import nixpkgs {
        config.allowUnfree = true;
        inherit system;
        overlays = [ overlay-unstable ];
      };

      # Creates the laptop-side SSH key for the nl1 build server and prints
      # what the admin needs. Run:
      # nix run .#nl1-builder-keygen
      # See machines/jester/nl1-builder.nix.
      nl1-builder-keygen = pkgs.writeShellApplication {
        name = "nl1-builder-keygen";
        runtimeInputs = [ pkgs.coreutils ];
        text = ''
          dir=/etc/nix/nl1-builder
          sudo install -d -m700 -o root -g root "$dir"
          if ! sudo test -e "$dir/ssh_ed25519"; then
            sudo ${pkgs.openssh}/bin/ssh-keygen -q -t ed25519 -N "" \
              -C "nix-daemon@jester->nl1-builder" -f "$dir/ssh_ed25519"
          fi

          echo "== SSH public key: add to the builder's nix-ssh authorized keys =="
          sudo cat "$dir/ssh_ed25519.pub"
          echo
          echo "Then, after the builder's first boot, set services.nl1-builder.keys
          in machines/jester/configuration.nix and rebuild."
        '';
      };

      # Eval-only check for machines/jester/nl1-builder.nix. With the keys null
      # the module must add nothing: nix/ssh settings equal those of jester with
      # the module disabled (what master produces). With dummy keys the builder,
      # substituter, TLS ProxyCommand and pinned host key appear. Run:
      # nix build .#checks.x86_64-linux.jester-nl1-builder-eval
      nl1Eval =
        let
          lib = nixpkgs.lib;
          dummyCache = "nl1-builder:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
          dummyHost = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDummyDummyDummyDummyDummyDummyDummyDummy";
          jester = self.nixosConfigurations.jester;
          off = (jester.extendModules { modules = [ { services.nl1-builder.keys = lib.mkForce null; } ]; }).config;
          master = (jester.extendModules {
            modules = [ { disabledModules = [ ./machines/jester/nl1-builder.nix ]; } { options.services.nl1-builder = lib.mkOption { type = lib.types.anything; default = { }; }; } ];
          }).config;
          on = (jester.extendModules {
            modules = [ { services.nl1-builder.keys = lib.mkForce { cacheKey = dummyCache; hostKey = dummyHost; }; } ];
          }).config;
          hosts = c: map (m: m.hostName) c.nix.buildMachines;
          sort = builtins.sort builtins.lessThan;
          nl1 = c: builtins.filter (m: m.hostName == "nl1-builder") c.nix.buildMachines;
          heavy = c: builtins.filter (m: m.hostName == "nl1-builder-heavy") c.nix.buildMachines;
          subs = c: c.nix.settings.substituters ++ (c.nix.settings.extra-substituters or [ ]);
          visible = c: {
            inherit (c.nix) distributedBuilds buildMachines extraOptions;
            settings = c.nix.settings;
            sshExtraConfig = c.programs.ssh.extraConfig;
            knownHosts = builtins.attrNames c.programs.ssh.knownHosts;
          };
          m = (builtins.head (nl1 on));
          h = (builtins.head (heavy on));
        in
        assert off.services.nl1-builder.keys == null;
        assert jester.config.services.nl1-builder.keys != null;
        assert visible off == visible master;
        assert !(builtins.elem "nl1-builder" (hosts off));
        assert !(builtins.elem "nl1-builder-heavy" (hosts off));
        assert on.nix.distributedBuilds;
        assert on.nix.settings.builders-use-substitutes;
        assert on.nix.settings.fallback;
        assert builtins.length (nl1 on) == 1;
        assert builtins.length (heavy on) == 1;
        assert hosts jester.config == [ "nl1-builder" "nl1-builder-heavy" ];
        assert m.protocol == "ssh-ng";
        assert m.systems == [ "x86_64-linux" ];
        assert m.maxJobs == 16 && m.speedFactor == 20;
        assert m.supportedFeatures == [ "big-parallel" "benchmark" "ca-derivations" ];
        assert !(builtins.elem "heavy-mem" m.supportedFeatures);
        # Heavy lane: 2 jobs, heavy-mem only. The mandatory feature keeps
        # untagged derivations off these slots.
        assert h.protocol == "ssh-ng";
        assert h.systems == [ "x86_64-linux" ];
        assert h.maxJobs == 2 && h.speedFactor == 20;
        assert h.supportedFeatures == [ "heavy-mem" "ca-derivations" ];
        assert h.mandatoryFeatures == [ "heavy-mem" ];
        assert sort (hosts on) == sort (hosts off ++ [ "nl1-builder" "nl1-builder-heavy" ]);
        assert !(builtins.elem "ssh-ng://nl1-builder" (subs on));
        assert builtins.elem dummyCache on.nix.settings.extra-trusted-public-keys;
        assert lib.hasInfix "/bin/socat -T 900 - OPENSSL:" on.programs.ssh.extraConfig;
        assert lib.hasInfix "snihost=builder.decentgaming.io" on.programs.ssh.extraConfig;
        assert lib.hasInfix "commonname=builder.decentgaming.io" on.programs.ssh.extraConfig;
        assert lib.hasInfix "OPENSSL:175.110.121.112:443" on.programs.ssh.extraConfig;
        assert lib.hasInfix "User nix-ssh" on.programs.ssh.extraConfig;
        assert lib.hasInfix "IdentitiesOnly yes" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ServerAliveInterval 15" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ServerAliveCountMax 6" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ConnectTimeout 30" on.programs.ssh.extraConfig;
        assert !lib.hasInfix "-cert" on.programs.ssh.extraConfig;
        assert !lib.hasInfix "-key" on.programs.ssh.extraConfig;
        assert on.programs.ssh.knownHosts.nl1-builder.publicKey == dummyHost;
        pkgs.writeText "jester-nl1-builder-eval" (builtins.toJSON {
          off = hosts off;
          on = hosts on;
          proxyCommand = lib.filter (l: lib.hasInfix "ProxyCommand" l) (lib.splitString "\n" on.programs.ssh.extraConfig);
        });

      # Guards the jester cgroup slice design (machines/jester/configuration.nix
      # "cap, don't kill"): ai-jobs.slice stays strictly below its parent
      # ai.slice on memory and CPU weight, both bound swap, and oomd pressure
      # killing stays off for both. systemd-oomd killed 107 claude sessions in
      # 7 days to 2026-10-20 before the drop-ins turned it off, so the numbers
      # here are load-bearing. Pure eval of the built config plus a read of the
      # two generated drop-ins; no VM, no network, no root.
      # nix build .#checks.x86_64-linux.jester-slice-invariants
      sliceEval =
        let
          lib = nixpkgs.lib;
          cfg = self.nixosConfigurations.jester.config;
          ai = cfg.systemd.user.slices.ai.sliceConfig;
          jobs = cfg.systemd.user.slices.ai-jobs.sliceConfig;
          # systemd sizes: a byte count with an optional K/M/G/T suffix, which
          # may carry a trailing i and/or B. Anything else throws, so an
          # unparsable value fails the check instead of comparing as 0.
          suffixes = { "" = 1; K = 1024; M = 1048576; G = 1073741824; T = 1099511627776; };
          bytes = slice: attr: v:
            let m = builtins.match "([0-9]+)([KMGT]?)i?B?" (toString v);
            in if m == null then
              throw "jester-slice-invariants: ${slice}.slice ${attr} = ${toString v} is not a parsable systemd size"
            else lib.toInt (builtins.elemAt m 0) * suffixes.${builtins.elemAt m 1};
          below = attr:
            lib.assertMsg (bytes "ai-jobs" attr jobs.${attr} < bytes "ai" attr ai.${attr})
              "jester-slice-invariants: ai-jobs.slice ${attr} (${toString jobs.${attr}}) must be strictly below ai.slice ${attr} (${toString ai.${attr}})";
          swapBounded = slice: s:
            lib.assertMsg ((s.MemorySwapMax or null) != null && toString s.MemorySwapMax != "")
              "jester-slice-invariants: ${slice}.slice must set MemorySwapMax, got ${toString (s.MemorySwapMax or "<unset>")}";
          # oomd off is not in sliceConfig: systemd.oomd.enableUserSlices ships
          # slice.d/overrides.conf with ManagedOOMMemoryPressure=kill, and the
          # jester config overrides it with its own zz-oomd.conf drop-in
          # packages (writeTextDir, so .name is the file name).
          dropins = lib.filter (p: p.name == "zz-oomd.conf") cfg.systemd.packages;
        in
        assert below "MemoryHigh";
        assert below "MemoryMax";
        assert swapBounded "ai" ai;
        assert swapBounded "ai-jobs" jobs;
        assert lib.assertMsg (jobs.CPUWeight < ai.CPUWeight)
          "jester-slice-invariants: ai-jobs.slice CPUWeight (${toString jobs.CPUWeight}) must be strictly below ai.slice CPUWeight (${toString ai.CPUWeight})";
        assert lib.assertMsg cfg.systemd.oomd.enableUserSlices
          "jester-slice-invariants: systemd.oomd.enableUserSlices is off, so the zz-oomd.conf drop-ins no longer override anything";
        assert lib.assertMsg (builtins.length dropins == 3)
          "jester-slice-invariants: expected 3 zz-oomd.conf drop-in packages, found ${toString (builtins.length dropins)}";
        pkgs.runCommand "jester-slice-invariants" { } ''
          for s in ai ai-jobs ai-jobs-; do
            f=
            for p in ${lib.escapeShellArgs (map toString dropins)}; do
              c="$p/lib/systemd/user/$s.slice.d/zz-oomd.conf"
              [ -e "$c" ] && f="$c"
            done
            if [ -z "$f" ]; then
              echo "jester-slice-invariants: no zz-oomd.conf drop-in for $s.slice" >&2
              exit 1
            fi
            if ! grep -qx 'ManagedOOMMemoryPressure=auto' "$f"; then
              echo "jester-slice-invariants: $s.slice drop-in does not set ManagedOOMMemoryPressure=auto, oomd pressure killing is back on:" >&2
              cat "$f" >&2
              exit 1
            fi
          done
          touch $out
        '';
    in
    {
      overlays.default = overlay-jemilsson;

      packages.${system} = {
        mx-debounce = pkgs.callPackage ./packages/mx-debounce { };
        webcam-calibrate = pkgs.callPackage ./machines/jester/webcam-calibrate.nix { };
        kimi-code = pkgs.kimi-code;
        inherit nl1-builder-keygen;
      };

      nixosModules = {
        serverBase = import ./config/server_base.nix;
        desktopBase = import ./config/desktop_base.nix;
        laptopBase = import ./config/laptop_base.nix;
        bareMetal = import ./config/bare_metal.nix;
        wslBase = import ./config/wsl_base.nix;
        #pkgs = pkgs;
      };
      nixosConfigurations = {
        wsl = nixpkgs.lib.nixosSystem {
          modules = [
            ({ config, pkgs, ... }: { nixpkgs.hostPlatform = system; nixpkgs.overlays = [ overlay-unstable overlay-jemilsson ]; })
            nixos-wsl.nixosModules.default
            ./machines/wsl/configuration.nix
          ];
        };

        jester = nixpkgs.lib.nixosSystem {
          specialArgs = { inherit hyprland papper niri-agent freebuds-app libl2hc-rs; };
          modules = [
            ({ config, pkgs, ... }: { nixpkgs.hostPlatform = system; nixpkgs.overlays = [ overlay-unstable overlay-jemilsson ]; })
            fafnir.nixosModules.default
            fafnir.nixosModules.fafnir-keepassxc-bridge
            fafnir.nixosModules.fafnir-wallet
            fafnir.nixosModules.fafnir-openpgp
            fafnir.nixosModules.fafnir-pkcs11-aggregator
            syna.nixosModules.default
            ./machines/jester/configuration.nix
          ];

        };


        #lazarus = nixpkgs.lib.nixosSystem {
        #  system = "x86_64-linux";
        #  modules = [ ./machines/lazarus/configuration.nix ];
        #};
        #thor = nixpkgs.lib.nixosSystem {
        #  system = "x86_64-linux";
        #  modules = [ ./machines/thor/configuration.nix ];
        #};
      };


      apps = {
        "x86_64-linux".nl1-builder-keygen = {
          type = "app";
          program = nixpkgs.lib.getExe nl1-builder-keygen;
        };
        #"x86_64-linux" = agenix-rekey.defineApps self pkgs self.nixosConfigurations;
      };

      # Hermetic test of the shared retry body behind the `nix` / `nixos-rebuild`
      # retry wrappers (machines/jester/nix-retry.nix). shellcheck + a fake-binary
      # driver, no network/builder. Run: nix build .#checks.x86_64-linux.jester-retry-body
      checks.x86_64-linux.jester-retry-body =
        pkgs.runCommand "jester-retry-body-test"
          { nativeBuildInputs = [ pkgs.bash pkgs.shellcheck ]; } ''
          cp ${./machines/jester/retry-body.sh} retry-body.sh
          cp ${./machines/jester/retry-body.test.sh} retry-body.test.sh
          shellcheck -s bash retry-body.sh
          shellcheck -s bash -x retry-body.test.sh
          bash retry-body.test.sh
          touch $out
        '';

      # Hermetic self-test for the webcam CCM fit math (synthetic raw
      # frame, no camera/network). Run: nix build .#checks.x86_64-linux.webcam-calibrate-test
      checks.x86_64-linux.webcam-calibrate-test =
        pkgs.callPackage ./machines/jester/webcam-calibrate-test.nix { };

      # Hermetic self-test for presence-lock.py (fakes gst-launch/loginctl, no
      # real camera or session). Run: nix build .#checks.x86_64-linux.presence-lock-test
      checks.x86_64-linux.presence-lock-test =
        pkgs.callPackage ./machines/jester/presence-lock-test.nix { };

      # Hermetic self-test for on-home-wifi (fake nmcli). Run: nix build .#checks.x86_64-linux.on-home-wifi-test
      checks.x86_64-linux.on-home-wifi-test =
        pkgs.callPackage ./machines/jester/on-home-wifi-test.nix { };

      # Hermetic self-test for FreeBuds 6 integration (freebuds-waybar loopback
      # mock daemon HTTP server + PipeWire HFP mSBC + freebuds-daemon invariants).
      # Run: nix build .#checks.x86_64-linux.freebuds-test
      checks.x86_64-linux.freebuds-test =
        let
          cfg = self.nixosConfigurations.jester.config;
        in
        assert cfg.hardware.bluetooth.package.version == "5.88";
        assert cfg.services.pipewire.wireplumber.extraConfig."51-bluez"."monitor.bluez.properties"."bluez5.enable-msbc" == true;
        assert cfg.systemd.user.services ? freebuds-daemon;
        assert !(cfg.systemd.user.services ? openfreebuds);
        assert !(cfg.systemd.user.services ? freebuds-autopause);
        pkgs.callPackage ./machines/jester/freebuds-test.nix { };

      checks.x86_64-linux.jester-nl1-builder-eval = nl1Eval;

      checks.x86_64-linux.jester-slice-invariants = sliceEval;

      # Hermetic check for Niri alongside Hyprland on jester (machines/jester/niri.nix):
      # verifies NixOS module invariants (portals, dual-session fafnir binding,
      # waybar drop-in) plus shellcheck and behavioral tests for session-dpms and
      # waybar-session-wrapper. Run: nix build .#checks.x86_64-linux.jester-niri-session
      checks.x86_64-linux.jester-niri-session =
        let
          lib = nixpkgs.lib;
          cfg = self.nixosConfigurations.jester.config;
          findPkg = name: builtins.head (builtins.filter (p: (p.name or "") == name) cfg.environment.systemPackages);
          sessionDpms = findPkg "session-dpms";
          waybarWrapper = findPkg "waybar-session-wrapper";
        in
        assert cfg.programs.niri.enable;
        assert cfg.programs.niri.package == niri-agent.packages.${system}.niri;
        assert builtins.elem niri-agent.packages.${system}.niri-mcp cfg.environment.systemPackages;
        assert cfg.programs.hyprland.enable;
        assert cfg.xdg.portal.config.niri."org.freedesktop.impl.portal.ScreenCast" == "gnome";
        assert cfg.xdg.portal.config.niri."org.freedesktop.impl.portal.Screenshot" == "gnome";
        assert cfg.xdg.portal.config.common."org.freedesktop.impl.portal.ScreenCast" == "hyprland";
        assert builtins.elem "hyprland-session.target" cfg.systemd.user.services.fafnir.wantedBy;
        assert builtins.elem "niri.service" cfg.systemd.user.services.fafnir.wantedBy;
        assert builtins.elem "hyprland-session.target" cfg.systemd.user.services.fafnir-passkey.wantedBy;
        assert builtins.elem "niri.service" cfg.systemd.user.services.fafnir-passkey.wantedBy;
        pkgs.runCommand "jester-niri-session-test"
          { nativeBuildInputs = [ pkgs.bash pkgs.shellcheck ]; } ''
          set -euo pipefail
          shellcheck -s bash ${sessionDpms}/bin/session-dpms
          shellcheck -s bash ${waybarWrapper}/bin/waybar-session-wrapper

          fakebin=$(mktemp -d)
          cat > "$fakebin/fake-niri" <<'EOF'
#!${pkgs.bash}/bin/bash
printf 'niri:%s\n' "$*"
EOF
          cat > "$fakebin/fake-hyprctl" <<'EOF'
#!${pkgs.bash}/bin/bash
printf 'hyprctl:%s\n' "$*"
EOF
          cat > "$fakebin/fake-waybar" <<'EOF'
#!${pkgs.bash}/bin/bash
printf 'waybar:%s\n' "$*"
EOF
          chmod +x "$fakebin"/fake-*

          # session-dpms under Niri vs Hyprland
          got=$(NIRI_SOCKET=/tmp/niri.sock NIRI_BIN="$fakebin/fake-niri" HYPRCTL_BIN="$fakebin/fake-hyprctl" ${sessionDpms}/bin/session-dpms off)
          [ "$got" = "niri:msg action power-off-monitors" ]
          got=$(NIRI_SOCKET=/tmp/niri.sock NIRI_BIN="$fakebin/fake-niri" HYPRCTL_BIN="$fakebin/fake-hyprctl" ${sessionDpms}/bin/session-dpms on)
          [ "$got" = "niri:msg action power-on-monitors" ]
          got=$(NIRI_SOCKET= NIRI_BIN="$fakebin/fake-niri" HYPRCTL_BIN="$fakebin/fake-hyprctl" ${sessionDpms}/bin/session-dpms off)
          [ "$got" = "hyprctl:dispatch dpms off" ]
          got=$(NIRI_SOCKET= NIRI_BIN="$fakebin/fake-niri" HYPRCTL_BIN="$fakebin/fake-hyprctl" ${sessionDpms}/bin/session-dpms on)
          [ "$got" = "hyprctl:dispatch dpms on" ]
          if NIRI_BIN="$fakebin/fake-niri" HYPRCTL_BIN="$fakebin/fake-hyprctl" ${sessionDpms}/bin/session-dpms bogus 2>/dev/null; then
            echo "expected non-zero exit on invalid arg" >&2
            exit 1
          fi

          # waybar-session-wrapper under Niri (with and without config-niri.jsonc) vs Hyprland
          cfgdir=$(mktemp -d)
          got=$(NIRI_SOCKET=/tmp/niri.sock XDG_CONFIG_HOME="$cfgdir" WAYBAR_BIN="$fakebin/fake-waybar" ${waybarWrapper}/bin/waybar-session-wrapper --bar main)
          [ "$got" = "waybar:--bar main" ]
          mkdir -p "$cfgdir/waybar"
          touch "$cfgdir/waybar/config-niri.jsonc"
          got=$(NIRI_SOCKET=/tmp/niri.sock XDG_CONFIG_HOME="$cfgdir" WAYBAR_BIN="$fakebin/fake-waybar" ${waybarWrapper}/bin/waybar-session-wrapper --bar main)
          [ "$got" = "waybar:-c $cfgdir/waybar/config-niri.jsonc --bar main" ]
          got=$(NIRI_SOCKET= XDG_CONFIG_HOME="$cfgdir" WAYBAR_BIN="$fakebin/fake-waybar" ${waybarWrapper}/bin/waybar-session-wrapper --bar main)
          [ "$got" = "waybar:--bar main" ]

          touch "$out"
        '';

      # Hermetic check for post-quantum OpenSSH hardening (config/base.nix):
      # verifies jester's rendered sshd_config/ssh_config, validates sshd -T and
      # ssh -G, and runs an in-process loopback sshd + ssh -vv handshake probe.
      # Run: nix build .#checks.x86_64-linux.pq-openssh
      checks.x86_64-linux.pq-openssh =
        let
          jesterCfg = self.nixosConfigurations.jester.config;
          sshdConfig = jesterCfg.environment.etc."ssh/sshd_config".source;
          sshConfig = jesterCfg.environment.etc."ssh/ssh_config".source;
        in
        pkgs.runCommand "pq-openssh-test"
          { nativeBuildInputs = [ pkgs.openssh ]; } ''
          set -euo pipefail

          sshd_raw=${sshdConfig}
          ssh_raw=${sshConfig}

          # 1. Raw sshd_config invariants
          for line in \
            "HostKey /etc/ssh/ssh_host_mldsa44_ed25519_key" \
            "HostKey /etc/ssh/ssh_host_ed25519_key" \
            "KexAlgorithms sntrup761x25519-sha512,mlkem768x25519-sha256,sntrup761x25519-sha512@openssh.com" \
            "KbdInteractiveAuthentication no" \
            "PasswordAuthentication no" \
            "PermitRootLogin no"; do
            if ! grep -qxF "$line" "$sshd_raw"; then
              echo "pq-openssh: missing expected line in sshd_config: $line" >&2
              cat "$sshd_raw" >&2
              exit 1
            fi
          done

          # 2. Generate throwaway host keys, rewrite HostKey paths, validate sshd -T
          work="$TMPDIR/pq-openssh"
          mkdir -p "$work"
          export HOME="$work/home"
          mkdir -p "$HOME/.ssh"

          ssh-keygen -q -t mldsa44-ed25519 -N "" -f "$work/ssh_host_mldsa44_ed25519_key"
          ssh-keygen -q -t ed25519 -N "" -f "$work/ssh_host_ed25519_key"
          sed \
            -e "s|/etc/ssh/ssh_host_mldsa44_ed25519_key|$work/ssh_host_mldsa44_ed25519_key|g" \
            -e "s|/etc/ssh/ssh_host_ed25519_key|$work/ssh_host_ed25519_key|g" \
            "$sshd_raw" > "$work/sshd_config"

          sshd_t=$(sshd -T -f "$work/sshd_config")
          if ! printf '%s\n' "$sshd_t" | grep -iqE '^kexalgorithms sntrup761x25519-sha512,mlkem768x25519-sha256,sntrup761x25519-sha512@openssh\.com$'; then
            echo "pq-openssh: sshd -T kexalgorithms is not strictly PQ-only:" >&2
            printf '%s\n' "$sshd_t" | grep -i '^kexalgorithms ' >&2 || true
            exit 1
          fi

          # 3. Validate client ssh -G defaults from rendered ssh_config.
          # In the Nix sandbox, /nix/store files map to overflowuid (nobody), so
          # OpenSSH's Include ownership check rejects /nix/store Include targets.
          # Assert the raw ssh_config lines directly, then stage ssh_config and
          # its Included files in $work (owned by the sandbox user, mode 0600).
          for line in \
            "HostKeyAlgorithms ^ssh-mldsa44-ed25519-cert,ssh-mldsa44-ed25519" \
            "KexAlgorithms ^sntrup761x25519-sha512,mlkem768x25519-sha256"; do
            if ! grep -qxF "$line" "$ssh_raw"; then
              echo "pq-openssh: missing expected line in ssh_config: $line" >&2
              cat "$ssh_raw" >&2
              exit 1
            fi
          done

          mkdir -p "$work/includes"
          cp "$ssh_raw" "$work/ssh_config"
          chmod 0600 "$work/ssh_config"
          inc_idx=0
          while IFS= read -r inc_path; do
            inc_idx=$((inc_idx + 1))
            dst="$work/includes/$inc_idx-$(basename "$inc_path")"
            cp "$inc_path" "$dst"
            chmod 0600 "$dst"
            sed -i "s|Include $inc_path|Include $dst|g" "$work/ssh_config"
          done < <(awk '/^Include / { print $2 }' "$ssh_raw")

          if ! ssh_g=$(ssh -F "$work/ssh_config" -G localhost 2>&1); then
            echo "pq-openssh: ssh -G failed:" >&2
            printf '%s\n' "$ssh_g" >&2
            exit 1
          fi
          if ! printf '%s\n' "$ssh_g" | grep -qE '^hostkeyalgorithms ssh-mldsa44-ed25519-cert,ssh-mldsa44-ed25519(,|$)'; then
            echo "pq-openssh: ssh -G hostkeyalgorithms does not start with ssh-mldsa44-ed25519-cert,ssh-mldsa44-ed25519:" >&2
            printf '%s\n' "$ssh_g" | grep '^hostkeyalgorithms ' >&2 || true
            exit 1
          fi
          if ! printf '%s\n' "$ssh_g" | grep -qE '^kexalgorithms sntrup761x25519-sha512,mlkem768x25519-sha256(,|$)'; then
            echo "pq-openssh: ssh -G kexalgorithms does not start with sntrup761x25519-sha512,mlkem768x25519-sha256:" >&2
            printf '%s\n' "$ssh_g" | grep '^kexalgorithms ' >&2 || true
            exit 1
          fi

          # 4. In-process loopback sshd + ssh -vv handshake probe
          mkdir -p "$work/empty"
          chmod 0755 "$work/empty"
          cat > "$work/passwd" <<EOF
root:x:0:0:root:/root:/bin/sh
$(id -un):x:$(id -u):$(id -g)::$HOME:/bin/sh
sshd:x:$(id -u):$(id -g)::$work/empty:/bin/false
EOF

          port=22229
          LD_PRELOAD="${pkgs.libredirect}/lib/libredirect.so" \
          NIX_REDIRECTS="/etc/passwd=$work/passwd:/var/empty=$work/empty" \
          "$(command -v sshd)" -d -f "$work/sshd_config" \
            -o "ListenAddress=127.0.0.1:$port" \
            -o "PidFile=$work/sshd.pid" \
            -o "UsePAM=no" \
            -o "StrictModes=no" >"$work/sshd.log" 2>&1 &
          sshd_pid=$!
          trap 'kill "$sshd_pid" 2>/dev/null || true' EXIT

          ready=0
          for _ in $(seq 1 50); do
            if grep -q "Server listening on 127.0.0.1 port $port" "$work/sshd.log" 2>/dev/null; then
              ready=1
              break
            fi
            if ! kill -0 "$sshd_pid" 2>/dev/null; then
              break
            fi
            sleep 0.05
          done
          if [ "$ready" -ne 1 ]; then
            echo "pq-openssh: sshd failed to listen on 127.0.0.1:$port" >&2
            cat "$work/sshd.log" >&2
            wait "$sshd_pid" || echo "pq-openssh: sshd exited with $?" >&2
            exit 1
          fi

          ssh -F "$work/ssh_config" -vv \
            -p "$port" \
            -o BatchMode=yes \
            -o StrictHostKeyChecking=no \
            -o UserKnownHostsFile=/dev/null \
            -o PreferredAuthentications=none \
            127.0.0.1 >"$work/ssh.log" 2>&1 || true

          if ! grep -q 'kex: algorithm: sntrup761x25519-sha512' "$work/ssh.log"; then
            echo "pq-openssh: missing expected PQ KEX in ssh -vv log" >&2
            cat "$work/ssh.log" >&2
            cat "$work/sshd.log" >&2
            exit 1
          fi
          if ! grep -q 'Server host key: ssh-mldsa44-ed25519' "$work/ssh.log"; then
            echo "pq-openssh: missing expected PQ host key in ssh -vv log" >&2
            cat "$work/ssh.log" >&2
            cat "$work/sshd.log" >&2
            exit 1
          fi

          touch "$out"
        '';

    };
}
