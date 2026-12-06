{
  inputs = {
    nixpkgs = {
      url = "github:NixOS/nixpkgs/nixos-26.11";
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
    openssh-mldsa87-p384 = {
      url = "github:jemilsson/openssh-mldsa87-p384";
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
    # Upstream Hyprland. Deliberately NOT following nixpkgs so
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
    # (jester only, pending a remote). Follows stable nixpkgs to share one closure.
    niri-agent = {
      url = "git+file:///home/jonas/workspace/niri?ref=feat/agent-seats&shallow=1";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Local FreeBuds 6 companion app & Linux daemon (jester only, pending a remote).
    # Follows stable nixpkgs to share one toolchain and closure.
    freebuds-app = {
      url = "git+file:///home/jonas/workspace/freebuds-app?ref=master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Local clean-room pure-Rust L2HC 1.0/2.0 encoder (jester PipeWire SPA plugin).
    libl2hc-rs = {
      url = "git+file:///home/jonas/workspace/libl2hc-rs?ref=master";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # Local hamn agent CLI, ACP node, and Tauri desktop app (jester only, pending a remote).
    # Follows stable nixpkgs to share one toolchain, onnxruntime, and closure.
    hamn = {
      url = "git+file:///home/jonas/workspace/hamn?ref=master";
      inputs.nixpkgs.follows = "nixpkgs";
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

  outputs = { self, nixpkgs, nixpkgs-unstable, nixpkgs-jemilsson, fafnir, openssh-mldsa87-p384, syna, claude-code, hyprland, papper, niri-agent, freebuds-app, libl2hc-rs, hamn, nixos-wsl }: # , agenix, agenix-rekey }: # bambu-studio,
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
          subs = c: c.nix.settings.substituters ++ (c.nix.settings.extra-substituters or [ ]);
          visible = c: {
            inherit (c.nix) distributedBuilds buildMachines extraOptions;
            settings = c.nix.settings;
            sshExtraConfig = c.programs.ssh.extraConfig;
            knownHosts = builtins.attrNames c.programs.ssh.knownHosts;
          };
          m = (builtins.head (nl1 on));
          sshParts = lib.splitString "Host nl1-eval" on.programs.ssh.extraConfig;
          builderSsh = builtins.head sshParts;
          evalSsh = builtins.elemAt sshParts 1;
          sysctl = jester.config.boot.kernel.sysctl;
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
        assert hosts jester.config == [ "nl1-builder" ];
        assert m.protocol == "ssh-ng";
        assert m.systems == [ "x86_64-linux" ];
        assert m.maxJobs == 16 && m.speedFactor == 20;
        assert m.supportedFeatures == [ "big-parallel" "benchmark" "ca-derivations" "heavy-mem" ];
        assert sort (hosts on) == sort (hosts off ++ [ "nl1-builder" ]);
        assert !(builtins.elem "ssh-ng://nl1-builder" (subs on));
        assert builtins.elem "https://nix-cache.supertype.io?priority=45" (subs on);
        assert !(builtins.elem "https://nix-cache.supertype.io?priority=45" (subs off));
        assert builtins.elem dummyCache on.nix.settings.extra-trusted-public-keys;
        assert lib.hasInfix "/bin/socat -b 65536 -T 900 - OPENSSL:" on.programs.ssh.extraConfig;
        assert lib.hasInfix ",nodelay" on.programs.ssh.extraConfig;
        assert lib.hasInfix "snihost=builder.decentgaming.io" on.programs.ssh.extraConfig;
        assert lib.hasInfix "commonname=builder.decentgaming.io" on.programs.ssh.extraConfig;
        assert lib.hasInfix "OPENSSL:175.110.121.112:443" on.programs.ssh.extraConfig;
        assert lib.hasInfix "User nix-ssh" on.programs.ssh.extraConfig;
        assert lib.hasInfix "IdentitiesOnly yes" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ServerAliveInterval 15" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ServerAliveCountMax 6" on.programs.ssh.extraConfig;
        assert lib.hasInfix "ConnectTimeout 30" on.programs.ssh.extraConfig;
        assert builtins.length sshParts == 2;
        assert lib.hasInfix "ControlMaster no" builderSsh;
        assert !(lib.hasInfix "ControlMaster auto" builderSsh);
        assert lib.hasInfix "ControlMaster auto" evalSsh;
        assert lib.hasInfix "ControlPersist 5m" evalSsh;
        assert lib.hasInfix "ControlPath ~/.ssh/cm-%C" evalSsh;
        assert !(lib.hasInfix "ControlMaster no" evalSsh);
        assert !lib.hasInfix "-cert" on.programs.ssh.extraConfig;
        assert !lib.hasInfix "-key" on.programs.ssh.extraConfig;
        assert on.programs.ssh.knownHosts.nl1-builder.publicKey == dummyHost;
        assert builtins.elem "tcp_bbr" jester.config.boot.kernelModules;
        assert sysctl."net.ipv4.tcp_congestion_control" == "bbr";
        assert sysctl."net.core.default_qdisc" == "fq";
        assert sysctl."net.ipv4.tcp_slow_start_after_idle" == 0;
        assert sysctl."net.ipv4.tcp_notsent_lowat" == 16384;
        assert sysctl."net.core.rmem_max" == 16777216;
        assert sysctl."net.core.wmem_max" == 16777216;
        assert sysctl."net.ipv4.tcp_rmem" == "4096 131072 16777216";
        assert sysctl."net.ipv4.tcp_wmem" == "4096 65536 16777216";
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
          specialArgs = { inherit hyprland papper niri-agent freebuds-app libl2hc-rs hamn openssh-mldsa87-p384; };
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

      # Hermetic check for hamn on jester (machines/jester/hamn.nix):
      # verifies systemPackages wiring, desktop entry, shellcheck, and wrapper
      # config/store/HAMN_NODE resolution without network or real credentials.
      # Run: nix build .#checks.x86_64-linux.jester-hamn-wrapper
      checks.x86_64-linux.jester-hamn-wrapper =
        let
          cfg = self.nixosConfigurations.jester.config;
          findPkg = name: builtins.head (builtins.filter (p: (p.name or "") == name) cfg.environment.systemPackages);
          hamnNode = findPkg "hamn-node";
          hamnNodeAcp = findPkg "hamn-node-acp";
          hamnCli = findPkg "hamn-cli";
          hamnDesktopBin = findPkg "hamn-desktop";
          hamnDesktop = builtins.head (builtins.filter (p: (p.name or "") == "hamn.desktop") cfg.environment.systemPackages);
        in
        assert hamnNode == hamn.packages.${system}.hamn-node;
        pkgs.runCommand "jester-hamn-wrapper-test"
          { nativeBuildInputs = [ pkgs.bash pkgs.shellcheck ]; } ''
          set -euo pipefail
          shellcheck -s bash ${hamnNodeAcp}/bin/hamn-node-acp
          shellcheck -s bash ${hamnCli}/bin/hamn-cli
          shellcheck -s bash ${hamnDesktopBin}/bin/hamn-desktop

          [ -L ${hamnCli}/bin/hamn ]
          grep -q '^Exec=hamn-desktop$' ${hamnDesktop}/share/applications/hamn.desktop

          tmp=$(mktemp -d)
          cat >"$tmp/fake-node" <<'EOF'
          #!${pkgs.bash}/bin/bash
          printf '%s\n' "$@"
          EOF
          cat >"$tmp/fake-client" <<'EOF'
          #!${pkgs.bash}/bin/bash
          printf 'HAMN_NODE=%s\n' "$HAMN_NODE"
          printf 'ARG=%s\n' "$@"
          EOF
          chmod +x "$tmp/fake-node" "$tmp/fake-client"

          # 1. Default XDG config + sessions dir creation (with spaces in paths)
          mkdir -p "$tmp/empty-cwd"
          got=$(cd "$tmp/empty-cwd" && HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/cfg dir" XDG_DATA_HOME="$tmp/data dir" \
            HAMN_NODE_BIN="$tmp/fake-node" ${hamnNodeAcp}/bin/hamn-node-acp --extra)
          expected=$(printf 'acp\n--config\n%s\n--store\n%s\n--extra\n' "$tmp/cfg dir/hamn/hamn.toml" "$tmp/data dir/hamn/sessions")
          [ "$got" = "$expected" ] || { echo "FAIL default XDG: got $got"; exit 1; }
          [ -d "$tmp/data dir/hamn/sessions" ] || { echo "FAIL sessions dir not created"; exit 1; }

          # 2. Local ./hamn.toml wins over XDG config
          mkdir -p "$tmp/local-cwd"
          touch "$tmp/local-cwd/hamn.toml"
          got=$(cd "$tmp/local-cwd" && HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/cfg" XDG_DATA_HOME="$tmp/data" \
            HAMN_NODE_BIN="$tmp/fake-node" ${hamnNodeAcp}/bin/hamn-node-acp)
          expected=$(printf 'acp\n--config\n./hamn.toml\n--store\n%s\n' "$tmp/data/hamn/sessions")
          [ "$got" = "$expected" ] || { echo "FAIL local hamn.toml: got $got"; exit 1; }

          # 3. HAMN_CONFIG / HAMN_STORE overrides win over local ./hamn.toml
          got=$(cd "$tmp/local-cwd" && HAMN_CONFIG="$tmp/custom.toml" HAMN_STORE="$tmp/custom-store" \
            HAMN_NODE_BIN="$tmp/fake-node" ${hamnNodeAcp}/bin/hamn-node-acp)
          expected=$(printf 'acp\n--config\n%s\n--store\n%s\n' "$tmp/custom.toml" "$tmp/custom-store")
          [ "$got" = "$expected" ] || { echo "FAIL explicit overrides: got $got"; exit 1; }

          # 4. hamn-cli (and hamn alias) and hamn-desktop inject HAMN_NODE by default and preserve overrides
          for bin in "${hamnCli}/bin/hamn-cli" "${hamnCli}/bin/hamn" "${hamnDesktopBin}/bin/hamn-desktop"; do
            got=$(HAMN_TUI_BIN="$tmp/fake-client" HAMN_TAURI_BIN="$tmp/fake-client" "$bin" --model auto)
            printf '%s\n' "$got" | grep -Fx "HAMN_NODE=${hamnNodeAcp}/bin/hamn-node-acp"
            printf '%s\n' "$got" | grep -Fx "ARG=--model"
            got=$(HAMN_NODE="custom-node acp" HAMN_TUI_BIN="$tmp/fake-client" HAMN_TAURI_BIN="$tmp/fake-client" "$bin")
            printf '%s\n' "$got" | grep -Fx "HAMN_NODE=custom-node acp"
          done

          touch "$out"
        '';

      # Hermetic check for Niri alongside Hyprland on jester (machines/jester/niri.nix):
      # verifies NixOS module invariants (portals, dual-session fafnir binding,
      # waybar drop-in) plus shellcheck and behavioral tests for session-dpms,
      # waybar-session-wrapper, niri-monitor-setup, and niri-monitor-events.
      # Run: nix build .#checks.x86_64-linux.jester-niri-session
      checks.x86_64-linux.jester-niri-session =
        let
          lib = nixpkgs.lib;
          cfg = self.nixosConfigurations.jester.config;
          findPkg = name: builtins.head (builtins.filter (p: (p.name or "") == name) cfg.environment.systemPackages);
          sessionDpms = findPkg "session-dpms";
          waybarWrapper = findPkg "waybar-session-wrapper";
          niriMonitorSetup = findPkg "niri-monitor-setup";
          niriMonitorEvents = findPkg "niri-monitor-events";
          niriMinimap = findPkg "niri-minimap";
          niriEarthLiveUpdate = findPkg "niri-earth-live-update";
          hyprMonitorSetup = findPkg "hypr-monitor-setup";
          niriPkg = cfg.programs.niri.package;
          earthDay = cfg.environment.etc."wallpapers/earth-day.png".source;
          earthNight = cfg.environment.etc."wallpapers/earth-night.png".source;
          earthNormal = cfg.environment.etc."wallpapers/earth-normal.png".source;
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
        assert builtins.elem "graphical-session.target" cfg.systemd.user.services.pasystray.after;
        assert lib.hasInfix "Hidden=true" cfg.environment.etc."xdg/autostart/pasystray.desktop".text;
        pkgs.runCommand "jester-niri-session-test"
          { nativeBuildInputs = [ pkgs.bash pkgs.shellcheck (pkgs.python3.withPackages (ps: [ ps.pycairo ])) ]; } ''
          set -euo pipefail
          shellcheck -s bash ${sessionDpms}/bin/session-dpms
          shellcheck -s bash ${waybarWrapper}/bin/waybar-session-wrapper
          shellcheck -s bash ${niriMonitorSetup}/bin/niri-monitor-setup
          shellcheck -s bash ${niriMonitorEvents}/bin/niri-monitor-events
          shellcheck -s bash ${niriMinimap}/bin/niri-minimap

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

          # niri-monitor-setup: test all layouts + idempotency + real `niri validate`
          cat > "$fakebin/mock-niri-outputs" <<'EOF'
#!${pkgs.bash}/bin/bash
if [ "$1" = "msg" ] && [ "$2" = "--json" ] && [ "$3" = "outputs" ]; then
  cat "$MOCK_NIRI_OUTPUTS_JSON"
  exit 0
fi
exit 1
EOF
          chmod +x "$fakebin/mock-niri-outputs"

          python3 - \
            "${niriMonitorSetup}/bin/niri-monitor-setup" \
            "${hyprMonitorSetup}/bin/hypr-monitor-setup" \
            "${niriPkg}/bin/niri" \
            "$fakebin/mock-niri-outputs" <<'PYEOF'
import json, os, subprocess, sys, tempfile
from pathlib import Path

niri_setup, hypr_setup, real_niri, mock_niri = sys.argv[1:5]

def edp():
    return {
        "name": "eDP-1", "make": "BOE", "model": "0x0A12", "serial": None,
        "modes": [{"width": 1920, "height": 1200, "refresh_rate": 60000, "is_preferred": True}],
        "current_mode": 0,
    }

def run_niri_case(outputs, drm_edids=None):
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        json_path = td_path / "outputs.json"
        json_path.write_text(json.dumps(outputs))
        drm_dir = td_path / "drm"
        drm_dir.mkdir()
        for conn, byte131 in (drm_edids or {}).items():
            cdir = drm_dir / f"card0-{conn}"
            cdir.mkdir()
            edid = bytearray(256)
            edid[131] = byte131
            (cdir / "edid").write_bytes(bytes(edid))

        env = os.environ.copy()
        env.update({
            "HOME": str(td_path),
            "XDG_CONFIG_HOME": str(td_path / "cfg"),
            "NIRI_BIN": mock_niri,
            "MOCK_NIRI_OUTPUTS_JSON": str(json_path),
            "DRM_SYSFS_DIR": str(drm_dir),
        })
        r1 = subprocess.run([niri_setup], env=env, capture_output=True, text=True, check=True)
        kdl_path = td_path / "cfg/niri/outputs.kdl"
        kdl = kdl_path.read_text()

        # Every generated outputs.kdl must pass real `niri validate`
        subprocess.run([real_niri, "validate", "-c", str(kdl_path)], check=True)

        # Second run must be idempotent (no rewrite)
        r2 = subprocess.run([niri_setup], env=env, capture_output=True, text=True, check=True)
        assert "Layout unchanged" in r2.stdout, r2.stdout
        return kdl

# 1. Single laptop
kdl = run_niri_case({"eDP-1": edp()})
assert 'output "eDP-1"' in kdl and 'mode "1920x1200@60.000"' in kdl and "position x=0 y=0" in kdl, kdl

# 2. Dual 4K (exact 59.997 Hz refresh match from modes)
kdl = run_niri_case({
    "eDP-1": edp(),
    "DP-3": {
        "name": "DP-3", "make": "Dell Inc.", "model": "DELL P2723QE", "serial": "ABC123",
        "modes": [{"width": 3840, "height": 2160, "refresh_rate": 59997, "is_preferred": True}],
        "current_mode": 0,
    },
})
assert 'output "DP-3"' in kdl and 'mode "3840x2160@59.997"' in kdl and "position x=-3840 y=0" in kdl, kdl

# 3. Dual generic (preferred mode -> omit mode line)
kdl = run_niri_case({
    "eDP-1": edp(),
    "HDMI-A-1": {
        "name": "HDMI-A-1", "make": "Acme", "model": "FHD", "serial": None,
        "modes": [{"width": 1920, "height": 1080, "refresh_rate": 60000, "is_preferred": True}],
        "current_mode": 0,
    },
})
assert 'output "HDMI-A-1"' in kdl and "position x=-1920 y=0" in kdl and "1920x1080" not in kdl, kdl

# 4. Triple office (M28U far left, PHL 276E8V center, eDP-1 origin)
kdl = run_niri_case({
    "eDP-1": edp(),
    "DP-5": {
        "name": "DP-5", "make": "Philips", "model": "PHL 276E8V", "serial": "P1",
        "modes": [{"width": 3840, "height": 2160, "refresh_rate": 60000, "is_preferred": True}],
        "current_mode": 0,
    },
    "DP-6": {
        "name": "DP-6", "make": "GIGABYTE", "model": "M28U", "serial": "G1",
        "modes": [
            {"width": 3840, "height": 2160, "refresh_rate": 143999, "is_preferred": False},
            {"width": 3840, "height": 2160, "refresh_rate": 60000, "is_preferred": True},
        ],
        "current_mode": 1,
    },
})
assert 'output "DP-6"\n' not in kdl  # formatted with brace
assert 'output "DP-6" {\n    mode "3840x2160@60.000"\n    scale 1\n    position x=-7680 y=0' in kdl, kdl
assert 'output "DP-5" {\n    mode "3840x2160@60.000"\n    scale 1\n    position x=-3840 y=0' in kdl, kdl

# 5a. Triple mobile EHOMEWEI with distinct serials -> matched by make/model/serial
rtk_modes = [{"width": 2560, "height": 1600, "refresh_rate": 59972, "is_preferred": True}]
kdl = run_niri_case({
    "eDP-1": edp(),
    "DP-7": {"name": "DP-7", "make": "RTK", "model": "RTK Monitor", "serial": "0x01010100", "modes": rtk_modes, "current_mode": 0},
    "DP-8": {"name": "DP-8", "make": "RTK", "model": "RTK Monitor", "serial": "0x02010100", "modes": rtk_modes, "current_mode": 0},
})
assert 'output "RTK RTK Monitor 0x02010100" {\n    mode "2560x1600@59.972"\n    scale 1\n    position x=1920 y=0' in kdl, kdl
assert 'output "RTK RTK Monitor 0x01010100" {\n    mode "2560x1600@59.972"\n    scale 1\n    position x=1920 y=1600' in kdl, kdl

# 5b. Triple mobile EHOMEWEI with colliding serials -> CTA-861 audio disambiguates (audio=bottom, non-audio=top)
kdl = run_niri_case(
    {
        "eDP-1": edp(),
        "DP-7": {"name": "DP-7", "make": "RTK", "model": "RTK Monitor", "serial": "0x01010100", "modes": rtk_modes, "current_mode": 0},
        "DP-8": {"name": "DP-8", "make": "RTK", "model": "RTK Monitor", "serial": "0x01010100", "modes": rtk_modes, "current_mode": 0},
    },
    drm_edids={"DP-7": 0xF2, "DP-8": 0xB2},
)
assert 'output "DP-8" {\n    mode "2560x1600@59.972"\n    scale 1\n    position x=1920 y=0' in kdl, kdl
assert 'output "DP-7" {\n    mode "2560x1600@59.972"\n    scale 1\n    position x=1920 y=1600' in kdl, kdl

# 6. Triple generic horizontal
kdl = run_niri_case({
    "eDP-1": edp(),
    "DP-1": {"name": "DP-1", "make": "A", "model": "M1", "serial": None, "modes": [{"width": 1920, "height": 1080, "refresh_rate": 60000, "is_preferred": True}], "current_mode": 0},
    "DP-2": {"name": "DP-2", "make": "B", "model": "M2", "serial": None, "modes": [{"width": 1920, "height": 1080, "refresh_rate": 60000, "is_preferred": True}], "current_mode": 0},
})
assert 'output "eDP-1" {\n    mode "1920x1200@60.000"\n    scale 1\n    position x=3840 y=0' in kdl, kdl

# 7. Hyprland backend regression check
with tempfile.TemporaryDirectory() as td:
    td_path = Path(td)
    (td_path / ".config/hypr").mkdir(parents=True)
    fake_hypr = td_path / "fake-hyprctl"
    reloaded = td_path / "reloaded"
    fake_hypr.write_text(f"""#!/bin/sh
if [ "$1" = "monitors" ]; then
  echo '[{{"name":"eDP-1","description":"BOE","width":1920,"height":1200}}]'
elif [ "$1" = "reload" ]; then
  touch "{reloaded}"
fi
""")
    fake_hypr.chmod(0o755)
    env = os.environ.copy()
    env.pop("NIRI_SOCKET", None)
    env.update({"HOME": str(td_path), "HYPRCTL_BIN": str(fake_hypr)})
    subprocess.run([hypr_setup], env=env, check=True)
    assert reloaded.exists()
    assert "monitor=eDP-1,1920x1200@60,0x0,1" in (td_path / ".config/hypr/monitors.conf").read_text()
    assert 'hl.monitor({ output = "eDP-1"' in (td_path / ".config/hypr/monitors.lua").read_text()
PYEOF

          # niri-monitor-events: verify DRM burst debounce + clean exit on session end
          evdir=$(mktemp -d)
          evlog="$evdir/events.log"
          cat > "$fakebin/mock-setup" <<EOF
#!${pkgs.bash}/bin/bash
echo "setup" >> "$evlog"
EOF
          cat > "$fakebin/mock-udevadm" <<'EOF'
#!${pkgs.bash}/bin/bash
echo "UDEV  [1.0] change   /devices/pci0/drm/card0 (drm)"
echo "UDEV  [1.1] change   /devices/pci0/drm/card0 (drm)"
sleep 0.4
rm -f "$NIRI_SOCKET"
EOF
          cat > "$fakebin/mock-niri-ev" <<'EOF'
#!${pkgs.bash}/bin/bash
sleep 2
EOF
          chmod +x "$fakebin"/mock-*
          python3 - "$evdir/niri.sock" "${niriMonitorEvents}/bin/niri-monitor-events" "$fakebin" "$evlog" <<'PYEOF'
import os, socket, subprocess, sys
sock_path, events_bin, fakebin, evlog = sys.argv[1:5]
srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
srv.bind(sock_path)
srv.listen(1)
try:
    env = os.environ.copy()
    env.update({
        "NIRI_SOCKET": sock_path,
        "NIRI_BIN": f"{fakebin}/mock-niri-ev",
        "UDEVADM_BIN": f"{fakebin}/mock-udevadm",
        "NIRI_MONITOR_SETUP_BIN": f"{fakebin}/mock-setup",
        "DEBOUNCE_SECS": "0.2",
    })
    subprocess.run([events_bin], env=env, timeout=10, check=False)
finally:
    srv.close()
lines = open(evlog).read().splitlines()
assert lines == ["setup"], f"expected single debounced run, got {lines}"
PYEOF

          # niri-minimap: unit-test state machine, scene geometry, viewport math, and Cairo rendering
          python3 - "${./machines/jester/niri-minimap.py}" <<'PYEOF'
import cairo, importlib.util, sys
spec = importlib.util.spec_from_file_location("niri_minimap", sys.argv[1])
mm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mm)

assert mm.short_app_label("chromium-browser") == "chrome"
assert mm.short_app_label(".blueman-manager-wrapped") == "bt"
assert mm.short_app_label("org.example.MyApp") == "myapp"
assert mm.col_letter(1) == "A"
assert mm.col_letter(5) == "E"
assert mm.col_letter(26) == "Z"
assert mm.col_letter(27) == "AA"

st = mm.MinimapState()
st.set_outputs({"eDP-1": {"logical": {"width": 1920, "height": 1200}}})

# Initial seed must not flash HUD
_, show = st.apply_event({"WorkspacesChanged": {"workspaces": [
    {"id": 1, "idx": 1, "name": None, "output": "eDP-1", "is_active": True, "is_focused": True, "is_urgent": False},
    {"id": 2, "idx": 2, "name": None, "output": "eDP-1", "is_active": False, "is_focused": False, "is_urgent": False},
]}})
assert not show
_, show = st.apply_event({"WindowsChanged": {"windows": [
    {"id": 10, "title": "Tab", "app_id": "chromium-browser", "workspace_id": 1, "is_focused": False, "is_floating": False, "is_urgent": False,
     "layout": {"pos_in_scrolling_layout": [1, 1], "tile_size": [1920.0, 1166.0], "tile_pos_in_workspace_view": [-961.0, 34.0]}},
    {"id": 11, "title": "term", "app_id": "kitty", "workspace_id": 1, "is_focused": True, "is_floating": False, "is_urgent": False,
     "layout": {"pos_in_scrolling_layout": [2, 1], "tile_size": [957.0, 580.0], "tile_pos_in_workspace_view": [961.0, 36.0]}},
    {"id": 12, "title": "logs", "app_id": "kitty", "workspace_id": 1, "is_focused": False, "is_floating": False, "is_urgent": False,
     "layout": {"pos_in_scrolling_layout": [2, 2], "tile_size": [957.0, 580.0], "tile_pos_in_workspace_view": [961.0, 618.0]}},
    {"id": 13, "title": "run", "app_id": "synapse", "workspace_id": 1, "is_focused": False, "is_floating": True, "is_urgent": False,
     "layout": {"pos_in_scrolling_layout": None, "tile_size": [600.0, 200.0], "tile_pos_in_workspace_view": [660.0, 500.0]}},
]}})
assert not show

# Pure title update must NOT flash HUD
_, show = st.apply_event({"WindowOpenedOrChanged": {"window": {
    "id": 10, "title": "New Title", "app_id": "chromium-browser", "workspace_id": 1, "is_focused": False, "is_floating": False, "is_urgent": False,
    "layout": {"pos_in_scrolling_layout": [1, 1], "tile_size": [1920.0, 1166.0], "tile_pos_in_workspace_view": [-961.0, 34.0]},
}}})
assert not show

# Focus change MUST trigger HUD
_, show = st.apply_event({"WindowFocusChanged": {"id": 10}})
assert show and st.focused_window_id == 10

scene = mm.compute_scene(st)
assert scene is not None and scene.output_name == "eDP-1"
# Empty inactive workspace 2 should be trimmed
assert len(scene.rows) == 1
row = scene.rows[0]
assert row.active and row.viewport is not None
assert row.strip_letter == "A", row.strip_letter
assert row.screen_count == 2, row.screen_count
assert row.active_screen == 1, row.active_screen
assert row.badge == "A1", row.badge
# 3 tiled + 1 floating tile
assert len(row.tiles) == 4
assert sum(1 for t in row.tiles if t.floating) == 1
assert [t.coord for t in row.tiles if not t.floating] == ["1", "2", "2"]
# Focus column 2 (screen 2) -> badge becomes A2 and Waybar emits strip letter A before screens 1 2
_, show2 = st.apply_event({"WindowFocusChanged": {"id": 11}})
assert show2
wb = mm.format_waybar(st)
assert ">A<" in wb["text"] and "> 1 <" in wb["text"] and "> 2 <" in wb["text"], wb
assert wb["text"].index(">A<") < wb["text"].index("> 1 <") < wb["text"].index("> 2 <"), wb
assert "[2:kitty]" in wb["tooltip"], wb
# Viewport bracket should start ~halfway across column 1 (since tile_pos_in_workspace_view x=-961)
col1 = row.tiles[0]
vp_x, _, vp_w, _ = row.viewport
assert vp_x > col1.x + col1.w * 0.4 and vp_x < col1.x + col1.w * 0.6, (col1, row.viewport)

# Render to real Cairo surface and verify non-empty output
surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, scene.width, scene.height)
cr = cairo.Context(surf)
mm.draw_scene(cr, scene)
assert any(b != 0 for b in surf.get_data()), "minimap rendered empty pixels"
PYEOF

          # Verify niri-minimap wrapper resolves GTK4 + Gtk4LayerShell typelibs
          ${niriMinimap}/bin/niri-minimap --help >/dev/null

          # Verify photorealistic live 3D globe base textures, pure-data weather/Kp/ISS-TLE engine, and Niri KDL parsing
          python3 - \
            "${earthDay}" "${earthNight}" "${earthNormal}" \
            "${niriEarthLiveUpdate}/bin/niri-earth-live-update" <<'PYEOF'
import http.server, json, struct, subprocess, sys, tempfile, threading, urllib.parse
from pathlib import Path

def png_dims(path):
    data = open(path, "rb").read(24)
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"invalid PNG signature: {path}"
    return struct.unpack(">II", data[16:24])

assert png_dims(sys.argv[1]) == (16384, 8192), f"unexpected earth-day dims: {png_dims(sys.argv[1])}"
assert png_dims(sys.argv[2]) == (8192, 4096), f"unexpected earth-night dims: {png_dims(sys.argv[2])}"
assert png_dims(sys.argv[3]) == (8192, 4096), f"unexpected earth-normal dims: {png_dims(sys.argv[3])}"

updater = sys.argv[4]
t0 = 1796342400.0  # 2026-12-04T00:00:00Z
times = [int(t0 + i * 3600) for i in range(72)]
sample_kp = json.dumps([{"time_tag": "2026-12-04T06:00:00", "Kp": 4.67}]).encode("utf-8")
sample_tle = json.dumps({
    "header": "ISS (ZARYA)",
    "line1": "1 25544U 98067A   26337.90866171  .00006438  00000+0  12190-3 0  9995",
    "line2": "2 25544  51.6310 180.1497 0007372  92.8449 267.3383 15.49704486598061",
}).encode("utf-8")

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/forecast":
            qs = urllib.parse.parse_qs(parsed.query)
            lats = qs.get("latitude", ["0"])[0].split(",")
            resp = [
                {
                    "hourly": {
                        "time": times,
                        "cloud_cover_low": [60] * len(times),
                        "cloud_cover_mid": [30] * len(times),
                        "cloud_cover_high": [45] * len(times),
                        "wind_speed_100m": [14.0] * len(times),
                        "wind_direction_100m": [270.0] * len(times),
                        "snow_depth": [0.25] * len(times),
                        "temperature_2m": [-4.5] * len(times),
                    }
                }
                for _ in lats
            ]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(resp).encode("utf-8"))
        elif parsed.path == "/kp.json":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(sample_kp)
        elif parsed.path == "/iss-tle":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(sample_tle)
        else:
            self.send_response(404)
            self.end_headers()
    def log_message(self, *args):
        pass

srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
port = srv.server_address[1]
t = threading.Thread(target=srv.serve_forever, daemon=True)
t.start()
try:
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td)
        # 1. Online pure-data fetch (72h forecast corpus + live snow_depth + NOAA Kp + live ISS TLE)
        subprocess.run([
            updater,
            "--cache-dir", str(cache),
            "--weather-api", f"http://127.0.0.1:{port}/forecast",
            "--kp-url", f"http://127.0.0.1:{port}/kp.json",
            "--iss-tle-url", f"http://127.0.0.1:{port}/iss-tle",
            "--now", str(t0 + 1800),
            "--timeout", "5",
        ], check=True)
        assert png_dims(str(cache / "earth-weather.png")) == (180, 180)
        assert (cache / "weather-corpus.npz").is_file()
        assert (cache / "aurora-kp").read_text().strip() == "4.67"
        tle_text = (cache / "iss.tle").read_text()
        assert "1 25544U" in tle_text and "2 25544 " in tle_text
        online_bytes = (cache / "earth-weather.png").read_bytes()

        # 2. Offline semi-Lagrangian walk-forward 5 days later (beyond 72h forecast; keeps cached TLE)
        subprocess.run([
            updater,
            "--cache-dir", str(cache),
            "--offline",
            "--now", str(t0 + 5 * 86400),
        ], check=True)
        assert png_dims(str(cache / "earth-weather.png")) == (180, 180)
        assert (cache / "earth-weather.png").read_bytes() != online_bytes
        assert (cache / "iss.tle").read_text() == tle_text
        kp_relaxed = float((cache / "aurora-kp").read_text().strip())
        assert 2.0 <= kp_relaxed < 4.67, f"expected offline Kp relaxation, got {kp_relaxed}"

    # 3. Cold-start offline (no network, empty cache -> built-in seasonal climatology)
    with tempfile.TemporaryDirectory() as td:
        cache = Path(td)
        subprocess.run([
            updater,
            "--cache-dir", str(cache),
            "--offline",
            "--now", str(t0),
        ], check=True)
        assert png_dims(str(cache / "earth-weather.png")) == (180, 180)
        assert (cache / "aurora-kp").read_text().strip() == "2.20"
finally:
    srv.shutdown()
PYEOF
          kdl_check=$(mktemp --suffix=.kdl)
          cat > "$kdl_check" <<'EOF'
minimap {
    on
    hide-after-ms 1200
    scale 0.09
}
overview {
    hold-to-navigate true
}
vector-backdrop {
    on
    image "/etc/wallpapers/earth-day.png"
    night-image "/etc/wallpapers/earth-night.png"
    cloud-image "~/.cache/niri/earth-weather.png"
    normal-image "/etc/wallpapers/earth-normal.png"
    aurora-kp-file "~/.cache/niri/aurora-kp"
    iss-tle-file "~/.cache/niri/iss.tle"
    projection "globe"
    center-lon 58.0
    center-lat 42.0
    scale 1.0
    parallax 0.35
    live-sun true
    aurora true
    animate-overview true
    lock-orbit true
    lock-orbit-speed 1.0
}
EOF
          ${niriPkg}/bin/niri validate -c "$kdl_check"

          # Verify hypridle uses transparent swaylock under Niri (opaque on Hyprland)
          # and keeps DPMS awake on AC past the 5min battery cutoff for the ISS lock screen.
          grep -q 'NIRI_SOCKET.*color=00000000' ${./machines/jester/hypr/hypridle.conf}
          grep -q '/sys/class/power_supply/\*' ${./machines/jester/hypr/hypridle.conf}
          grep -q 'timeout = 2700' ${./machines/jester/hypr/hypridle.conf}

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

      # Hermetic check for machines/jester/jail.nix: verifies POSIX shell symlinks,
      # SHELL env wiring, Landlock /bin grants, and every registered extra tool binary.
      # Run: nix build .#checks.x86_64-linux.jester-jail
      checks.x86_64-linux.jester-jail =
        let
          jesterPkgs = self.nixosConfigurations.jester.config.environment.systemPackages;
          jailPkg = nixpkgs.lib.findFirst (p: (p.name or "") == "jail")
            (throw "jester-jail: jail package not in systemPackages")
            jesterPkgs;
        in
        pkgs.runCommand "jester-jail-test"
          { nativeBuildInputs = [ pkgs.jq pkgs.gnugrep ]; } ''
          set -euo pipefail

          jail_bin="${jailPkg}/bin/jail"
          test -x "$jail_bin"

          # Verify POSIX shell symlinks, Landlock read-only /bin grants, and SHELL env.
          toolset=$(grep -oE '/nix/store/[a-z0-9]+-jail-toolset' "$jail_bin" | head -n 1)
          test -n "$toolset"
          for bin in bash sh env; do
            test -x "$toolset/bin/$bin"
          done
          grep -qF -- "--symlink \"$toolset/bin/bash\" /bin/bash" "$jail_bin"
          grep -qF -- "--symlink \"$toolset/bin/sh\" /bin/sh" "$jail_bin"
          grep -qF -- "--symlink \"$toolset/bin/env\" /usr/bin/env" "$jail_bin"
          grep -qF -- "--ro /bin --ro /usr/bin" "$jail_bin"
          grep -qF -- "--setenv SHELL /bin/bash" "$jail_bin"
          grep -qF -- "--env SHELL" "$jail_bin"

          # Verify every registered extra tool resolves to a store path containing its binaries.
          extra_json=$(grep -oE '/nix/store/[a-z0-9]+-jail-extra-tools\.json' "$jail_bin" | head -n 1)
          test -f "$extra_json"

          check_tool() {
            local key="$1"
            shift
            local dir
            dir=$(jq -re --arg k "$key" '.[$k]' "$extra_json")
            for exe in "$@"; do
              if [ ! -x "$dir/bin/$exe" ]; then
                echo "jester-jail: extra tool '$key' missing $dir/bin/$exe" >&2
                exit 1
              fi
            done
          }

          check_tool apktool apktool
          check_tool binutils strings readelf objdump nm
          check_tool curl curl
          check_tool fd fd
          check_tool file file
          check_tool ghidra ghidra ghidra-analyzeHeadless ghidra-sleigh
          check_tool jadx jadx
          check_tool jdk17 java javap
          check_tool python3 python3
          check_tool ripgrep rg
          check_tool unzip unzip

          touch "$out"
        '';

    };
}
