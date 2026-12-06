{ config, lib, pkgs, stdenv, papper, libl2hc-rs, openssh-mldsa87-p384, ... }:
let
  #containers = import ./containers/containers.nix { pkgs = pkgs; config = config; stdenv = stdenv; };
  #cardano-node = removed - no longer needed
  #cardano-hw-cli = removed - no longer needed  
  vpp = pkgs.jemilsson.vpp;
  claudia = pkgs.jemilsson.claudia;
  fit-web = pkgs.jemilsson.fit-web;
  fit-entire-website = pkgs.jemilsson.fit-entire-website;
  fit-main = pkgs.jemilsson.fit-main;

  wg2IPv4Prefixes = [
    { prefix = "10.128.12.0/24"; }
    { prefix = "10.0.0.0/8"; }
    { prefix = "100.64.0.0/10"; }
    { prefix = "192.168.0.0/16"; }
    { prefix = "172.16.0.0/12"; }
    { prefix = "160.79.104.0/23"; }  # Claude code
    { prefix = "137.61.9.13/32"; }   # skatteverket.se
    { prefix = "137.61.9.10/32"; }   # www7.skatteverket.se
    { prefix = "172.64.150.27/32"; } # stake.com (Cloudflare; local DNS is blocked, resolve via DoH)
    { prefix = "104.18.37.229/32"; } # stake.com
  ];

  wg2IPv6Prefixes = [
    { prefix = "2a12:5800:0:27::/64"; }
    { prefix = "2a12:5800::/29"; }
    { prefix = "2a05:d016:865:7a00::/56"; }
    { prefix = "2607:6bc0::/48"; }   # Claude code
    { prefix = "2a03:b100:a:9::b/128"; }  # skatteverket.se
    { prefix = "2a03:b100:a:9::a/128"; }  # www7.skatteverket.se
    { prefix = "::/0"; metric = 50000; }
  ];

  parsePrefix = s: let
    parts = lib.splitString "/" s;
  in {
    address = builtins.elemAt parts 0;
    prefixLength = lib.toInt (builtins.elemAt parts 1);
  };

  prefixToRoute = p: let
    parsed = parsePrefix p.prefix;
  in parsed // lib.optionalAttrs (p ? metric) {
    options.metric = toString p.metric;
  };

  wg2AllowedIPs = map (p: p.prefix) (wg2IPv4Prefixes ++ wg2IPv6Prefixes);
  wg2IPv4Routes = map prefixToRoute wg2IPv4Prefixes;
  wg2IPv6Routes = map prefixToRoute wg2IPv6Prefixes;
in
{
  imports = [
    #<nixos-hardware/lenovo/thinkpad/x1/7th-gen>
    ../../config/laptop_base.nix
    ../../config/services/kvm/kvm.nix
    ../../config/i3_x11.nix
    ../../config/language/english.nix
    #../../config/software/tensorflow.nix
    #../../packages/vpp/vpp.nix
    ./hardware-configuration.nix
    #./graphiti.nix
    #./mcpo.nix
    ./camera.nix
    ./v4l2loopback.nix
    ./room-watch.nix
    ./presence-lock.nix
    ./nl1-builder.nix
    ./netns-claude-glecom.nix
    ./claude-plugins.nix
    ./jail.nix
    ./pi-lens.nix
    ./nix-retry.nix
    ./iwlwifi-watchdog.nix
    ./niri.nix
    ./freebuds.nix
    ./hamn.nix
    ../../config/mx-debounce.nix

  ];

  nixpkgs.config.permittedInsecurePackages = [
                #"electron-24.8.6"
  ];

  # Hardware-attested SSH key enforcement. syna installs and gates
  # authorized_keys for every privileged user from the shared keys file.
  # See ../../config/syna/attestations/README.md for how to refresh the
  # fafnir bundle.
  services.syna = {
    package = pkgs.syna;
    ssh = {
      enable = true;
      level = "fail";
      # Keep existing P-256 hardware keys (YubiKey PIV, s3c49, fafnir) accepted
      # until rotated to P-384 / ssh-mldsa87-p384.
      policy.keyPolicy.classical.minEccBits = 256;
      userKeys = import ../../config/syna/keys.nix;
    };
  };



  #programs.sway.extraOptions = [
  #  "WLR_DRM_DEVICES=/dev/dri/card1:/dev/dri/card0"
  #];

  #programs.sway.extraSessionCommands = ''
  #  WLR_DRM_DEVICES=/dev/dri/card1:/dev/dri/card0
  #'';


  environment.variables = {
    # Interactive cargo only (nix-build sandbox scrubs env, so determinism
    # of nix-built derivations is unaffected). sccache caches rustc output
    # to S3; mold cuts link time on big Rust workspaces.
    RUSTC_WRAPPER = "sccache";
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS = "-C link-arg=-fuse-ld=mold";
    # Cap cargo parallelism at 8 of 12 cores so interactive work stays
    # responsive and 8 concurrent rustc+mold pairs fit in RAM. An env var
    # (not ~/.cargo/config.toml) so it reaches every cargo: the rustup
    # toolchain in ~/.cargo/bin shadows the nice'd wrapper from base.nix,
    # and devenv shells bring their own cargo too. One-off override:
    # cargo build -j12 (CLI beats env).
    CARGO_BUILD_JOBS = "8";
    # Hard resource caps for interactive cargo/rustc, enforced by the base.nix
    # cargo wrapper which launches into a transient systemd --user scope so the
    # whole cargo+rustc+mold tree is one bounded cgroup. -j8 + nice 19 only cap
    # parallelism and priority; these cap actual RAM/CPU so a single fat crate
    # (LTO, codegen-units=1) can't balloon past the session's headroom on this
    # 31 GiB / 12-core box. MemoryHigh throttles via reclaim, MemoryMax is the
    # hard OOM-kill ceiling for the build cgroup; CPUQuota caps at ~8 cores even
    # if a build spawns more than 8 concurrent rustc. Only reaches this wrapper
    # (rustup/devenv cargos shadow it, same caveat as CARGO_BUILD_JOBS above);
    # nix builds are unaffected (no $XDG_RUNTIME_DIR in the sandbox).
    CARGO_MEMORY_HIGH = "16G";
    CARGO_MEMORY_MAX = "20G";
    CARGO_CPU_QUOTA = "800%";
    # Same cgroup-scope treatment for CBMC (base.nix cbmc wrapper): cap at ~8 of
    # 12 cores so interactive work stays responsive while a model check runs.
    CBMC_CPU_QUOTA = "800%";
    SCCACHE_BUCKET = "sccache-shared-723173433317";
    SCCACHE_REGION = "ap-southeast-7";
    SCCACHE_S3_KEY_PREFIX = "v0";
  };

  # Disabled: any kernelPatches entry forces a full from-source kernel rebuild
  # (no binary-cache match), which is slow on jester. Re-enable once the fix is
  # upstream and in a cached nixpkgs kernel, or serve a prebuilt patched kernel
  # from a Nix binary cache.
  # boot.kernelPatches = [
  #   {
  #     name = "intel-mst-reprobe-fix";
  #     patch = ./intel-mst-reprobe-fix.patch;
  #   }
  # ];

  boot.initrd.kernelModules = [ "i915" ];
  boot.blacklistedKernelModules = [ "pn533_usb" "pn533" "xe" ];

  boot.kernel.sysctl."net.ipv4.tcp_mtu_probing" = 1;
  # WAN TCP transport tuning (BBR + FQ + 16 MiB buffers + low-latency pacing)
  # for sustained remote-builder / TLS tunnel throughput over ~25 ms RTT.
  boot.kernel.sysctl."net.core.default_qdisc" = "fq";
  boot.kernel.sysctl."net.ipv4.tcp_congestion_control" = "bbr";
  boot.kernel.sysctl."net.ipv4.tcp_slow_start_after_idle" = 0;
  boot.kernel.sysctl."net.ipv4.tcp_notsent_lowat" = 16384;
  boot.kernel.sysctl."net.core.rmem_max" = 16777216;
  boot.kernel.sysctl."net.core.wmem_max" = 16777216;
  boot.kernel.sysctl."net.ipv4.tcp_rmem" = "4096 131072 16777216";
  boot.kernel.sysctl."net.ipv4.tcp_wmem" = "4096 65536 16777216";

  # Hyprland crashes on this machine are GPU context resets: the GPU driver
  # resets the Iris Xe GPU, glGetGraphicsResetStatus() then returns
  # GL_GUILTY_CONTEXT_RESET, and Hyprland aborts (it has no GL context
  # recovery). The kernel-side reset reason (guilty engine / error code) is
  # what we actually need, but base.nix caps journald at 500M which only
  # retains ~1 day, so the reset message rotates out before it can be read.
  # base.nix sets SystemMaxUse with mkDefault 500M, so jester overrides it here.
  # Bump retention so the next reset's signature is captured.
  services.journald.settings.Journal = {
    SystemMaxUse = "4G";
    MaxRetentionSec = "2week";
  };

  # Disk-full guard (2026-09-30): jester booted with root at 636G/830G used,
  # 77%, after a slow fill outran base.nix's daily GC/optimise schedule and
  # 1 GiB min-free floor. configurationLimit widened from base.nix's 3 to 10:
  # /boot has 963M free of 1022M (6% used), so more generations cost nothing
  # and give more rollback headroom.
  boot.loader.systemd-boot.configurationLimit = lib.mkForce 10;

  # No reactive GC (2026-11-30): min-free above zero made nix-daemon run GC
  # and auto-optimise inline when free space dipped, which stalled builds for
  # hours behind the big-GC lock (2026-11-06: 19 min inside a unit ExecStart,
  # API down for all of it). min-free = 0 disables that path; the scheduled
  # timers below own space reclamation instead. Daily GC with 14d retention
  # keeps enough for active work; root is 96% full with 40G free, so the
  # schedule must run more often than the old weekly one. Dedup runs on the
  # same daily cadence via nix-optimise rather than on every build.
  nix.settings.min-free = lib.mkForce 0;

  nix.gc = {
    options = lib.mkForce "--delete-older-than 14d";
    dates = lib.mkForce "daily";
  };

  nix.optimise = {
    automatic = lib.mkForce true;
    dates = lib.mkForce [ "daily" ];
  };
  systemd.services.nix-gc.unitConfig.ConditionACPower = true;

  # Inode guard (2026-10-19): root (f2fs, fixed inode count) hit 100% of
  # its 10.25M inodes with 88G free, so every write failed with ENOSPC.
  # min-free above only watches bytes. Every 10 min, collect unreferenced
  # store paths when inode use passes 90%; system generations are GC roots
  # and stay.
  systemd.services.nix-inode-guard = {
    description = "Nix GC when root inode use exceeds 90%";
    serviceConfig = {
      Type = "oneshot";
      Nice = 19;
      CPUSchedulingPolicy = "idle";
      IOSchedulingClass = "idle";
    };
    path = [ config.nix.package pkgs.coreutils ];
    script = ''
      read -r total free < <(stat -f -c '%c %d' /)
      used=$(( (total - free) * 100 / total ))
      echo "root inode use: $used%"
      if [ "$used" -ge 90 ]; then nix-store --gc --max-freed 50G; fi
    '';
  };
  systemd.timers.nix-inode-guard = {
    wantedBy = [ "timers.target" ];
    timerConfig = { OnBootSec = "5min"; OnUnitActiveSec = "10min"; };
  };

  # Memory-pressure hardening.
  #
  # jester has 31 GiB RAM and previously ran with ZERO swap. Under load
  # (rustc/nix builds + the local AI-gateway services + chromium/electron)
  # the *kernel* global OOM killer fired (89 oom-kill invocations in the
  # journal, 80 in a single day) and culled the graphical session wholesale
  # (pipewire, dbus-broker, the xdg portals), which is what made the locker
  # "sometimes crash" - it dies as collateral when the stack it renders on is
  # wiped. systemd.oomd (enabled in base.nix) acts on cgroup PSI but the
  # kernel global OOM, with no swap to provide reclaim runway, fired first.
  #
  # Three privilege-correct levers (verified: a user process here CANNOT set a
  # negative oom_score_adj, so "protect the session" via negative OOMScoreAdjust
  # on user units is not an option; instead we add swap headroom and bias the
  # killer toward builds, which are the actual trigger):

  # 1. zram swap: compressed in-RAM swap gives the kernel reclaim headroom so a
  #    transient spike compresses idle anonymous pages instead of hard-OOMing.
  #    Raised 25 -> 50 (2026-06): at 25% the device sat 100% full (7.6G/7.8G,
  #    SwapFree ~0) while measured compression was 4.85:1, so a 15.5G device
  #    costs ~3.2G RAM at this workload for +7.7G reclaim headroom. The
  #    worst-case-incompressible assumption behind "kept conservative" did not
  #    hold in practice; monitor `zramctl` mem_used_total after workload changes.
  zramSwap = {
    enable = true;
    algorithm = "zstd";
    # 50 -> 80 (2026-06): device sat 100% full again (15.2G/15.5G, SwapFree ~0)
    # under concurrent rust-analyzer + solana-test-validator load while measured
    # compression held at ~4.7:1, so the RAM cost per GB of headroom stays cheap.
    # 80% gives ~24.8G compressed-swap headroom for ~5.3G real RAM at this ratio.
    memoryPercent = 80;
    priority = 100;
  };

  # 2. VM tuning for zram: favour compressing anonymous pages over evicting the
  #    page cache, and disable swap readahead (zram is random-access, readahead
  #    just wastes cycles). overcommit is left at the kernel default (0 here;
  #    NixOS does not set strict overcommit).
  boot.kernel.sysctl = {
    "vm.swappiness" = 100;
    "vm.page-cluster" = 0;
    # Default 10 gives kswapd a ~29MB reclaim span on the 29.6G Normal zone,
    # causing wake/sleep churn under constant zram pressure; 100 batches
    # reclaim in ~296MB spans (fewer cycles, helps zstd compression batching).
    "vm.watermark_scale_factor" = 100;
    # Bias reclaim toward dropping reclaimable slab (~2G dentry/inode here)
    # sooner vs page cache; cheap to refill on NVMe. Slab-vs-pagecache only;
    # anon-vs-file balance is governed by swappiness above. Do not exceed 200.
    "vm.vfs_cache_pressure" = 200;
    # iwlmvm allocates TX queues as order-4 blocks, which failed 2026-11-15;
    # compact more eagerly than the default 20.
    "vm.compaction_proactiveness" = 50;
  };

  # 3. Bias the OOM killer toward local nix builds, the real trigger. The user
  #    systemd manager (and thus the whole graphical session) runs at
  #    oom_score_adj=100, while root nix-daemon runs at 0 - i.e. an unconstrained
  #    rustc build was LESS killable than the session it was starving. Raise
  #    nix-daemon so builds are sacrificed first, and add a soft MemoryHigh so
  #    the kernel reclaims/throttles a fat build before any hard kill.
  systemd.services.nix-daemon.serviceConfig = {
    OOMScoreAdjust = 500;
    # Hard ceiling on LOCAL nix builds: the nix-daemon cgroup (where local
    # build jobs run) may never exceed 6 of 12 cores nor 16 GiB RAM, regardless
    # of any --cores/--max-jobs/-j flag a build passes. remote builders do the heavy
    # lifting; this keeps a local fallback (or a flag-forced build that slips
    # the hook) from saturating the box and starving the interactive session.
    # Memory: SOFT throttle only. MemoryHigh applies reclaim pressure around
    # 16 GiB but never kills. A hard MemoryMax here is DELIBERATELY avoided:
    # the daemon, its remote-build SSH coordination, and all local builds
    # share this one cgroup, so a memory.max OOM-kill (memory.oom.group=1)
    # would take out the daemon + every in-flight build atomically and wedge
    # the store. A
    # true per-build hard cap needs nix use-cgroups + auto-allocate-uids
    # (experimental); not enabled here.
    MemoryHigh = "16G";
    # CPU: hard ceiling of 4 of 12 threads (throttle, never kills — safe on
    # the shared cgroup), at LOW priority so local builds yield to the
    # interactive session. CPUWeight is the cgroup-v2 lever (default 100; 10
    # gives builds ~1/10 of contended share); idle IO class keeps disk
    # responsive. The daemon already runs SCHED_IDLE (see base config), so no
    # Nice= is needed. remote builders do the heavy lifting; these only bound a
    # local fallback or a flag-forced build that slips the hook.
    CPUQuota = "400%";
    CPUWeight = 10;
    IOSchedulingClass = "idle";
  };

  # 4. Wire systemd-oomd to actual cgroups. base.nix enables the daemon but
  #    NixOS monitors zero slices by default (oomctl showed both
  #    monitored-cgroup lists empty), so it could never act and the kernel
  #    global OOM kept firing first (27 oom-kill invocations in 7 days).
  #    With slices monitored, oomd kills the highest sustained-pressure
  #    descendant cgroup (chromium/builds) at 80% pressure for 30s, before
  #    the kernel nukes the session. oomd ignores OOMScoreAdjust (kernel-only
  #    knob); ManagedOOMPreference is its protection mechanism, so mark the
  #    credential stack avoid-last.
  systemd.oomd = {
    enableSystemSlice = true;
    enableUserSlices = true;
  };
  systemd.user.services.fafnir.serviceConfig.ManagedOOMPreference = "avoid";
  systemd.user.services.fafnir-openpgp.serviceConfig.ManagedOOMPreference = "avoid";
  services.presence-lock.homeSsids = [ "Happylainen" ];
  # Point hypridle at the Nix-managed config instead of the default
  # ~/.config/hypr/hypridle.conf. A store path can't drift out of sync with
  # the lock_cmd it points at the way the hand-edited
  # file did (it kept calling stale paths and left the Nix-built relock fix
  # inert). mkForce: the upstream module sets ExecStart to a plain
  # "hypridle" invocation with no -c flag.
  # This module override renders as a systemd drop-in
  # (.../hypridle.service.d/overrides.conf), and drop-ins are ADDITIVE for
  # ExecStart: a plain mkForce here still leaves the upstream module's
  # "hypridle" ExecStart= line in place alongside this one, giving the unit
  # two ExecStart= settings, which systemd refuses to load
  # ("Service has more than one ExecStart= setting, which is only allowed
  # for Type=oneshot services. Refusing."). The systemd idiom for replacing
  # ExecStart from a drop-in is a list with an empty string FIRST: the empty
  # entry clears the inherited value, and the following entry becomes the
  # unit's sole ExecStart=.
  systemd.user.services.hypridle.serviceConfig.ExecStart = lib.mkForce [
    ""
    "${config.services.hypridle.package}/bin/hypridle -c ${./hypr/hypridle.conf}"
  ];
  # Keep Claude and the local LLM proxies responsive while terminal jobs crunch.
  # These units live in ~/.config/systemd/user, which shadows any full unit
  # NixOS writes to /etc/systemd/user, so systemd.user.services.<n> settings
  # never load. Plain drop-ins merge across search paths; overrideStrategy
  # "asDropin" would also inject NixOS's default PATH and clobber claude-api's.
  # Desktop first: Hyprland (session.slice) and apps (app.slice) outrank AI work.
  # Inside ai.slice, claude itself (weight 100) outranks the Bash commands it
  # runs, which the claude wrapper moves to ai-jobs.slice (a child of ai.slice).
  # Cap, don't kill: MemoryHigh throttles and swaps; MemoryMax (kernel cgroup
  # OOM, only inside the slice) is the last resort. oomd pressure kill is OFF
  # for these slices: throttling at MemoryHigh is itself reclaim pressure, so
  # a 40% pressure kill fired on the cap working as designed (107 kills of
  # claude sessions in 7 days to 2026-10-20). 2026-10-10 thrash (29 realesrgan
  # workers, 22G shmem) is now bounded by MemoryHigh/MemorySwapMax instead.
  # Caps sized so desktop + nix-daemon stay usable on the 31 GiB box (2026-10-20).
  # The override lives in per-slice drop-ins, not sliceConfig:
  # systemd.oomd.enableUserSlices ships slice.d/overrides.conf with
  # ManagedOOMMemoryPressure=kill on every slice, and the slice.d directory
  # outranks the slice's unit file. zz- sorts after overrides.conf.
  # CPU: no quota on ai.slice. A 400% quota shared by every session, LSP and
  # job held CPU pressure at 85-94% and stalled all claudes while threads sat
  # idle (2026-10-24). Weights alone give the desktop priority under contention.
  # ai-jobs keeps a quota (8 of 12 threads) so jobs never take the whole box.
  systemd.user.slices.ai.sliceConfig = {
    CPUWeight = 50;
    IOWeight = 50;
    MemoryHigh = "20G"; # 16G stalled every claude at 17.2G used (2026-10-24)
    MemoryMax = "22G";
    MemorySwapMax = "6G";
  };
  systemd.user.slices.ai-jobs.sliceConfig = {
    CPUQuota = "800%";
    CPUWeight = 10;
    IOWeight = 10;
    MemoryHigh = "10G";
    MemoryMax = "12G";
    MemorySwapMax = "3G";
  };
  systemd.user.slices.session.sliceConfig = { CPUWeight = 400; MemoryLow = "1G"; };
  systemd.user.slices.app.sliceConfig = { CPUWeight = 200; MemoryLow = "2G"; };
  systemd.user.services.bedrock-access-gateway.serviceConfig.Slice = "ai.slice";
  # Plain drop-ins via systemd.packages; /etc/systemd/user is one store
  # symlink, so environment.etc cannot add files under it.
  systemd.packages =
    map (n: pkgs.writeTextDir "lib/systemd/user/${n}.service.d/ai-slice.conf"
      "[Service]\nSlice=ai.slice\n")
      [ "claude-api" "claude-intercept" "venice-api" "muninn" ]
    ++ map (n: pkgs.writeTextDir "lib/systemd/user/${n}.slice.d/zz-oomd.conf"
      "[Slice]\nManagedOOMMemoryPressure=auto\n")
      [ "ai" "ai-jobs" "ai-jobs-" ]
    ++ [
      # Prefix drop-in: every per-session ai-jobs-p<pid>.slice inherits the
      # same caps and CPU weight as ai-jobs.
      (pkgs.writeTextDir "lib/systemd/user/ai-jobs-.slice.d/session.conf"
        "[Slice]\nCPUWeight=100\nMemoryHigh=5G\nMemoryMax=8G\nMemorySwapMax=1G\n")
      (pkgs.writeTextDir "lib/systemd/user/disk-cleanup.service.d/low-priority.conf"
      "[Service]\nCPUWeight=20\nIOWeight=20\nNice=10\n") ];

  # /tmp lives on the root fs and had accumulated 71G/18k entries: a nightly
  # recursive /tmp scan refreshes atime on every entry (all sampled nix-shell
  # dirs shared an identical atime to the nanosecond), and under relatime that
  # defeats systemd-tmpfiles' age check (max of atime/mtime/ctime vs 10d).
  # noatime freezes atime so age falls back to real mtime/ctime age; f2fs
  # lazytime already deferred atime writes, so there is no I/O cost.
  # cleanOnBoot additionally wipes /tmp wholesale on every boot.
  fileSystems."/".options = [ "noatime" ];
  boot.tmp.cleanOnBoot = true;

  # Boot spent ~60s in NetworkManager-wait-online (network.target at 4s,
  # network-online.target at 64s on slow 2.4GHz association), gating docker,
  # clatd and teamviewerd and thus multi-user/graphical.target. Nothing here
  # actually needs network-online at boot: wg2's endpoint is a bare IP and
  # re-handshakes on first packet, and the rest are happy to start degraded.
  systemd.services.NetworkManager-wait-online.enable = false;

  # A WiFi flap storm restarts nscd once per resolvconf update; the default
  # start limit (5 in 10s) then latches nsncd off permanently, killing all
  # glibc name resolution until a manual restart (happened 2026-07-22).
  systemd.services.nscd.unitConfig.StartLimitIntervalSec = 0;

  # DPTF-aware thermal management (INT3400 zone present, policy was the crude
  # step_wise governor): thermald clamps via RAPL proactively, sustaining
  # turbo longer during compile bursts instead of frequency-cliff throttling.
  # TLP owns governor/EPP/platform_profile; thermald owns RAPL - no conflict.
  services.thermald.enable = true;

  # No WWAN modem in this machine; NetworkManager pulls ModemManager in via
  # mkDefault true. Saves a daemon and a per-boot probe.
  networking.modemmanager.enable = false;

  systemd.tmpfiles.rules = [
    # Seed portal-login's SSID -> pass-entry mapping on first boot only ("C"
    # copies just the once, unlike "L+"): the user is meant to edit this
    # in place afterwards without a rebuild overwriting it.
    "C     /home/jonas/.config/captive-portals.conf   0600   jonas   users   -   ${pkgs.writeText "captive-portals.conf" ''
      # SSID=pass-entry-name, one mapping per line. portal-login looks up
      # the currently connected SSID here, then runs `pass show <entry>`.
      TheUrbanCoWorking=wifi/TheUrbanCoWorking
    ''}"
  ];

  /*
  age.rekey = {
    # Obtain this using `ssh-keyscan` or by looking it up in your ~/.ssh/known_hosts
    hostPubkey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEtJIhxEVsyKN/7fUBN4DYFoU6wgMJZbC8+hZk7Rv4Cx";
    # The path to the master identity used for decryption. See the option's description for more information.
    masterIdentities = [ ../../age/jonas-yubikey-7447013.pub ];
    #masterIdentities = [ "/home/myuser/master-key" ]; # External master key
    #masterIdentities = [ "/home/myuser/master-key.age" ]; # Password protected external master key
  };

  age.secrets.secret1.rekeyFile = ./secrets/secret1.age;
  age.secrets.secret1.generator.script = "alnum";

  environment.etc."secret1" = {
    source = config.age.secrets.secret1.path;
  };
  */

  #users.users.user1.passwordFile = config.age.secrets.secret1.path;

  system.stateVersion = "23.05";

  # Run nixos-upgrade hourly (overrides base.nix's "Mon..Fri 02:00") to track
  # the hourly claude-code input bumps, gated on AC power so battery/travel
  # sessions don't wake the CPU/network for rebuilds. Shrink the randomized
  # delay from base's 1h so runs don't bunch toward the next hour's window.
  system.autoUpgrade.dates = lib.mkForce "hourly";
  system.autoUpgrade.randomizedDelaySec = lib.mkForce "10m";
  systemd.services.nixos-upgrade.unitConfig.ConditionACPower = true;

  boot = {
    extraModulePackages = with config.boot.kernelPackages; [ acpi_call ];
    kernelModules = [ "acpi_call" "uhid" "tcp_bbr" ];
    # The AX211 BT controller autosuspends after ~2s idle; waking it stacks
    # on top of the MX Anywhere 3S's own sleep-reconnect latency and can eat
    # the first click after idle. Keep the controller awake (small idle-power
    # cost). Takes effect on reboot (module load time option).
    extraModprobeConfig = ''
      options btusb enable_autosuspend=0
      # 2026-11-16 09:41 AX211 firmware crash (NMI_INTERRUPT_UMAC_FATAL):
      # disable Wi-Fi power saving, the usual trigger. See iwlwifi-watchdog.nix.
      options iwlwifi power_save=0
      options iwlmvm power_scheme=1
    '';
    kernelParams = [
      "mem_sleep_default=s2idle"  # Only sleep mode available (firmware has no S3)
      # Disable Panel Self-Refresh on the i915 driver. Hyprland crashes here
      # have shown up as GPU context resets after which Hyprland's
      # glGetGraphicsResetStatus() returns GL_GUILTY_CONTEXT_RESET and it
      # aborts. PSR (panel self-refresh) failing to wake the display pipe is a
      # common trigger on mobile Iris Xe. Disabling PSR is the low-risk,
      # reversible first-line mitigation. Only cost is slightly higher idle
      # power. Remove if it does not help.
      "i915.enable_psr=0"
      # The f2fs root has its "needs fsck" checkpoint flag set (crashes Jul
      # 2026), so fsck.f2fs escalates to a full multi-hour scan every boot.
      # Skip it until a full check can run to completion overnight; kernel
      # mount-time crash recovery still runs. Remove after a clean full fsck.
      "fsck.mode=skip"
    ];
    loader = {
      systemd-boot =
        {
          enable = true;
          graceful = true;
        };
      efi.canTouchEfiVariables = true;
    };
    #kernelPackages = pkgs.linuxPackages_6_6;
    #kernelPackages = pkgs.unstable.linuxPackages_latest;

    # mkForce: kvm.nix adds aarch64-linux and list options concatenate.
    binfmt.emulatedSystems = lib.mkForce [ ];
  };

  # Shorter page-scan intervals while connectable: the MX Anywhere 3S sleeps
  # after idle and must reconnect on the next click; FastConnectable narrows
  # that window so the wake-up click is less likely to be lost. Merges into
  # the shared bluetooth settings from desktop_base.nix.
  hardware.bluetooth.settings.General.FastConnectable = true;

  # HUAWEI FreeBuds 6 (LE Audio capable) broke the whole bluetooth audio
  # stack: wireplumber offered BAP/LC3 ("trying to set invalid profile 3,
  # codec 256") but bluez without Experimental cannot create ISO
  # transports (kernel ISO sockets stay unregistered, errno 93), and the
  # failed negotiation tore down the classic bearer too - HFP RFCOMM
  # flapped every 3s (bluetoothd getpeername ENOTCONN) and no bluez card
  # appeared. Enabling bluez experimental D-Bus interfaces plus the
  # kernel ISO-socket feature fixes classic audio and keeps LE Audio
  # ready (LC3 additionally needs the buds re-paired over LE). The AX211
  # supports cis-central/cis-peripheral. OpenFreebuds daemon + Waybar
  # integration live in ./freebuds.nix.
  hardware.bluetooth.settings.General.Experimental = true;
  # ISO sockets only. "true" also enables the kernel codec-offload
  # feature (a6695ace-...), which on the AX211 corrupts every SCO packet
  # ("Bluetooth: hci0: corrupted SCO packet") and kills the HFP mic.
  hardware.bluetooth.settings.General.KernelExperimental = "6fbaf188-05e0-496a-9885-d6ddfdb4e03e";
  # bluez 5.88: fixes 5.87 A2DP SEP regressions (load_remote_sep),
  # graduates Bearer interfaces to stable, and keeps PreferredBearer for
  # dual-mode LE Audio readiness. Drop once nixpkgs ships >= 5.88.
  hardware.bluetooth.package = pkgs.bluez.overrideAttrs (old: {
    version = "5.88";
    src = pkgs.fetchurl {
      url = "https://www.kernel.org/pub/linux/bluetooth/bluez-5.88.tar.xz";
      sha256 = "18rvcnhxjja81xjcm5yx2321ggh3zyyb62n55iqyxc7qnngc6lk9";
    };
    # btctl-noninteractive: merged upstream in 5.87.
    # fix-uuid-discovery-segfault: backported to 5.87 in nixpkgs 26.11, merged in 5.88.
    # lreadline: hunks fail on >= 5.87's Makefile.tools; NIX_LDFLAGS below
    # replaces it (with --as-needed the extra linkage is free).
    patches = builtins.filter (
      p:
      !(pkgs.lib.hasInfix "btctl-noninteractive" (baseNameOf p))
      && !(pkgs.lib.hasInfix "fix-uuid-discovery-segfault" (baseNameOf p))
      && !(pkgs.lib.hasInfix "lreadline" (baseNameOf p))
    ) (old.patches or [ ]);
    NIX_LDFLAGS = (old.NIX_LDFLAGS or "") + " -lreadline";
    # bluez 5.88 removed deprecated attrib/gatttool.
    postInstall = builtins.replaceStrings
      [ "install -Dm755 attrib/gatttool $out/bin/gatttool" ]
      [ "" ]
      (old.postInstall or "");
    # test-textfile's delete assertion fails on the remote builder's
    # overlayfs; upstream tests, not our code - skip for this override.
    doCheck = false;
  });
  # PipeWire HFP mSBC wideband mic fix + clean-room L2HC A2DP codec for HUAWEI FreeBuds 6:
  # 1. Defer unsolicited "+BCS: 2" at AT+CMER (SLC completion) via new
  #    hfp-initial-codec-setup quirk; negotiate mSBC on demand when
  #    headset-head-unit is activated.
  # 2. Cherry-pick upstream commit 710136cc rejecting AT+BCC during active
  #    SCO setup or codec switch.
  # 3. Build libspa-codec-bluez5-l2hc.so linked against pure-Rust libl2hc-rs.
  # Override only services.pipewire + wireplumber so unrelated packages do not rebuild.
  services.pipewire.package = pkgs.pipewire.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [
      ./pipewire-freebuds-hfp-msbc.patch
      ./pipewire-a2dp-l2hc.patch
    ];
    buildInputs = (old.buildInputs or [ ]) ++ [
      libl2hc-rs.packages.${pkgs.stdenv.hostPlatform.system}.libl2hc.lib
    ];
    mesonFlags = (old.mesonFlags or [ ]) ++ [
      "-Dbluez5-codec-l2hc=enabled"
    ];
  });
  services.pipewire.wireplumber.package = pkgs.wireplumber.override {
    pipewire = config.services.pipewire.package;
  };
  services.pipewire.wireplumber.extraConfig."51-bluez" = {
    "monitor.bluez.properties" = {
      "bluez5.enable-msbc" = true;
      "bluez5.enable-sbc-xq" = true;
      "bluez5.roles" = [ "a2dp_sink" "a2dp_source" "hfp_ag" ];
    };
  };

  # The EHOMEWEI X1 Pro dual monitor (RTK scaler, EDID mfr/product bytes
  # 4a 8b 60 25) trains DP alt mode at 2 of 4 lanes even though sink and
  # port support 4, halving MST bandwidth so the second panel falls back
  # to 1080p. When its EDID is present, force 4 lanes on the i915 DP base
  # connectors and retrain; restore auto negotiation when another DP sink
  # appears so docks and other monitors keep normal link training. Workaround
  # pending an i915 sink quirk. If the monitor was attached at boot it may
  # need one cable replug: the compositor rejects the full mode until a
  # fresh connect on the already-forced link.
  services.udev.extraRules =
    let
      ehomewei-lanes = pkgs.writeShellScript "ehomewei-lanes" ''
        export PATH=${lib.makeBinPath [ pkgs.coreutils pkgs.gnugrep ]}
        # Disambiguate the X1 Pro's two panels: they ship identical EDID
        # serials (0x01010100), which breaks per-output rules in Hyprland.
        # When both are connected with identical serials, give the non-audio
        # panel (CTA-861 byte 0x83 = 0xb2, matching rtk-dp8.bin) a modified
        # EDID (serial 0x02010100) via debugfs and reprobe. Runtime, not
        # drm.edid_firmware: a boot-time override binds to connector names,
        # so any other monitor on that connector got the panel's EDID too.
        # Overrides are reset on disconnected connectors so they never stick
        # to a name another monitor reuses.
        for conn in /sys/class/drm/card*-DP-*; do
          [ "$(cat "$conn/status")" = disconnected ] || continue
          for f in /sys/kernel/debug/dri/*/"''${conn#*-}"/edid_override; do
            [ -e "$f" ] && printf reset > "$f"
          done
        done
        rtk=0 other=0 panels=() serials=()
        for edid in /sys/class/drm/card*-DP-*/edid; do
          # Sysfs binary attributes report st_size == 0, so `[ -s "$edid" ]`
          # is always false; read the header directly instead.
          id=$(od -A n -t x1 -j 8 -N 4 "$edid" 2>/dev/null | tr -d ' \n')
          [ -n "$id" ] || continue
          if [ "$id" = "4a8b6025" ]; then
            rtk=1
            panels+=("$edid")
            serials+=("$(od -A n -t x1 -j 12 -N 4 "$edid" 2>/dev/null | tr -d ' \n')")
          else
            other=1
          fi
        done
        if [ "''${#panels[@]}" = 2 ] && [ "''${serials[0]}" = "''${serials[1]}" ]; then
          # Pick the non-audio panel (CTA-861 byte 0x83 = 0xb2) so rtk-dp8.bin
          # always lands on the same physical panel and never strips audio from
          # the audio-capable panel (0xf2), regardless of DP port order.
          cta0=$(od -A n -t x1 -j 131 -N 1 "''${panels[0]}" 2>/dev/null | tr -d ' \n')
          cta1=$(od -A n -t x1 -j 131 -N 1 "''${panels[1]}" 2>/dev/null | tr -d ' \n')
          if [ "$cta0" = "b2" ] && [ "$cta1" != "b2" ]; then
            target=''${panels[0]}
          else
            target=''${panels[1]}
          fi
          conn=''${target%/edid}
          for f in /sys/kernel/debug/dri/*/"''${conn#*-}"/edid_override; do
            [ -e "$f" ] && cat ${./edid/rtk-dp8.bin} > "$f"
          done
          printf detect > "$conn/status"
        fi
        # Keep the 4-lane force armed while nothing else is connected, so
        # the X1 Pro's next attach trains 4-lane directly (no retrain
        # cycle, ~1-2 s faster). Restore auto (with retrain) only when a
        # different DP sink appears.
        for dbg in /sys/kernel/debug/dri/*/DP-*; do
          f="$dbg/i915_dp_force_lane_count"
          [ -e "$f" ] || continue
          if [ "$rtk" = 1 ]; then
            if ! grep -q '\[4' "$f"; then
              printf 4 > "$f"
              printf 1 > "$dbg/i915_dp_force_link_retrain" 2>/dev/null || true
            fi
          elif [ "$other" = 1 ] && ! grep -q '\[auto' "$f"; then
            printf auto > "$f"
            printf 1 > "$dbg/i915_dp_force_link_retrain" 2>/dev/null || true
          fi
        done
      '';
    in
    ''
      ACTION=="change", SUBSYSTEM=="drm", KERNEL=="card[0-9]*", RUN+="${ehomewei-lanes}"
      # Synaptics Prometheus 06cb:00fc fingerprint reader: USB autosuspend
      # wedges the sensor (reset storms, "transfer timed out"), so keep it on.
      ACTION=="add|change", SUBSYSTEM=="usb", ATTR{idVendor}=="06cb", ATTR{idProduct}=="00fc", ATTR{power/control}="on"
    '';

  networking = {
    hostName = "jester";
    getaddrinfo.enable = false;

    bridges = {
      br0 = {
        interfaces = [ ];
      };
      br1 = {
        interfaces = [ ];
      };
    };

    wireguard = {
      interfaces = {
        /*
          wg0 = {
          ips = [ "10.50.0.37/32" ];
          peers = [
          {
          publicKey = "IR9lBjFR2qX4UmgML5oBykUgrAzqOzhaNpF+xjD8L3k=";
          allowedIPs = [
          "10.50.0.0/16"
          ];
          endpoint = "13.48.43.75:123";
          }

          ];
          };
        
          wg1 = {
          privateKeyFile = "/var/lib/wireguard/privatekey";
          generatePrivateKeyFile = true;
          ips = [ "10.111.255.253/32" "10.112.255.253/32" ];
          peers = [
          {
          publicKey = "zYgI7WYsKHNh70oZvdHDPKCeqKeEdsQbAIxtlNGSw2c=";
          allowedIPs = [
          "10.111.0.0/16"
          ];
          endpoint = "18.198.12.235:123";
          }

          {
          publicKey = "Uv6JEWpVPBAt44WBRWmyGRYtF0k7mYm2vRKmkOArtUw=";
          allowedIPs = [
          "10.112.0.0/16"
          ];
          endpoint = "54.75.127.255:123";
          }

          ];
          };

        */

        
          
          wg2 = {
          privateKeyFile = "/var/lib/wireguard/privatekey";
          allowedIPsAsRoutes = false;
          metric = 100;
          ips = [ "10.128.12.3/24" "2a12:5800:0:27::3/64" ];
          peers = [
          {
          publicKey = "kCvTCiqn4/mhkbWF9eKaTycAp7yHfkMYu3uEuuneFFc=";
          allowedIPs = wg2AllowedIPs;
          endpoint = "194.26.208.1:51822";
          }
          ];
          };
        
        /*

          
          wg3 = {
          privateKeyFile = "/var/lib/wireguard/privatekey";
          ips = [ "10.128.12.3/24" "2a12:5800:0:27::3/64" ];
          peers = [
          {
          publicKey = "Z712joOcYZDyiJrynswegnIlRsebKrIskvw2rOIBX2Y=";
          allowedIPs = [
                "10.128.12.0/24"
                "2a12:5800:0:27::/64"
                "10.0.0.0/8"
                "172.16.0.0/12"
                "192.168.0.0/16"
                "100.64.0.0/10"
                "192.121.29.0/24"
                "194.26.208.0/24"
                "2a12:5800::/29"
                #"0::/0"
                #"0.0.0.0/0"
                
              ];
          endpoint = "194.26.208.43:53";
          }
          ];
          };

          */
        	



      };
    };

    interfaces = {
      #"enp48s0u2u1.102" = {
      #  useDHCP = true;
      #};
      #"enp48s0u2u1.150" = {
      #  useDHCP = true;
      #};

      wlp0s20f3.ipv4.routes = [
        {
            address = "194.26.208.1";
            prefixLength = 32;

        }
        {
            address = "194.26.208.43";
            prefixLength = 32;

        }
      ];
      wg2.ipv4.routes = wg2IPv4Routes;
      wg2.ipv6.routes = wg2IPv6Routes;
    };

    vlans = {
      #"enp48s0u2u1.102" = {
      #  id = 102;
      #  interface = "enp48s0u2u1u2";
      #};
      #"enp48s0u2u1.150" = {
      #  id = 150;
      #  interface = "enp48s0u2u1u2";
      #};
    };

  # Request DHCPv4 option 108 (RFC 8925 IPv6-only preferred) via
  # NetworkManager instead of running a competing standalone dhcpcd daemon.
  networkmanager.settings.connection."ipv4.dhcp-ipv6-only-preferred" = "yes";

  networkmanager.dispatcherScripts = [
    {
      type = "basic";
      source = pkgs.replaceVars ./prefer-ipv4-fallback.sh {
        coreutils = pkgs.coreutils;
        gnugrep = pkgs.gnugrep;
        iproute2 = pkgs.iproute2;
        iputils = pkgs.iputils;
        gawk = pkgs.gawk;
      };
    }
    {
      type = "basic";
      source = pkgs.writeShellScript "wg2-portal-pause" ''
        [ "''${2:-}" = "connectivity-change" ] || exit 0
        case "''${CONNECTIVITY_STATE:-}" in
          # Units are not PartOf the target, so stop them by glob; the link
          # deletion in wireguard-wg2.service's ExecStop removes the routes.
          PORTAL) ${pkgs.systemd}/bin/systemctl stop 'wireguard-wg2*.service' ;;
          # Restarting the target pulls both services back in via WantedBy.
          # Guard on the link so routine FULL transitions don't churn wg2.
          FULL)
            ${pkgs.iproute2}/bin/ip link show wg2 >/dev/null 2>&1 \
              || ${pkgs.systemd}/bin/systemctl restart wireguard-wg2.target
            ;;
        esac
      '';
    }
    {
      type = "basic";
      # wg2 blanket-routes RFC1918, which swallows the local network's own
      # DHCP DNS servers when they sit outside the on-link subnet (seen at
      # TheUrbanCoWorking: DNS 10.3.1.100 behind gateway 10.3.170.1, so all
      # name resolution died into the tunnel while wg2 was up). Pin /32
      # exception routes for the DHCP DNS servers via the interface gateway.
      source = pkgs.writeShellScript "dns-route-exceptions" ''
        [ "''${1:-}" = "wlp0s20f3" ] || exit 0
        case "''${2:-}" in up|dhcp4-change) ;; *) exit 0 ;; esac
        gw="''${DHCP4_ROUTERS%% *}"
        [ -n "$gw" ] || gw="''${IP4_GATEWAY:-}"
        [ -n "$gw" ] || exit 0
        for ns in ''${IP4_NAMESERVERS:-}; do
          # Skip nameservers already on-link; the kernel route covers them.
          ${pkgs.iproute2}/bin/ip route replace "$ns/32" via "$gw" dev wlp0s20f3 metric 50 2>/dev/null || true
        done
      '';
    }
  ];

  };

  services = {
    tlp.settings = {
      # Preserve ThinkPad battery longevity when docked/plugged in.
      START_CHARGE_THRESH_BAT0 = 75;
      STOP_CHARGE_THRESH_BAT0 = 80;
      # Keep the Synaptics Prometheus fingerprint reader off USB autosuspend
      # across AC/BAT transitions (mirrors the udev rule above).
      USB_DENYLIST = "06cb:00fc";
    };
    undervolt = {
      enable = false;
    };

    fprintd = {
      enable = true;
    };

    # ofono (telephony) and teamviewer removed 2026-06: ofono had no hardware
    # to manage (Wi-Fi-only machine, daemon sat inactive) and teamviewer had
    # zero sessions in the journal while keeping a 37-thread daemon resident.
    # Re-add services.teamviewer.enable = true if remote support is needed.

    clatd = {
      enable = true;
      settings = {
        plat-prefix = "64:ff9b::/96";
      };
    };

  };

  # Pause wg2 while a captive portal is unauthenticated. wg2 blanket-routes
  # RFC1918 (10/8, 172.16/12, 192.168/16) and an IPv6 default into the tunnel,
  # so on a portal network numbered from those ranges the portal's own login
  # servers are routed into a tunnel that cannot handshake yet (confirmed via
  # pcap 2026-07-22: every SYN encapsulated to the wg2 endpoint, zero replies).
  # Stopping the target deletes the wg2 link and with it those routes; FULL
  # restores it (start on an active target is a no-op). Claude-netns traffic
  # via table 200 pauses with it, which is moot while the portal blocks it.
  # Script merged into networking.networkmanager.dispatcherScripts below.

  # Captive-portal login browser: isolated Chromium bound to the Wi-Fi
  # interface, resolving via the portal's own DHCP DNS, so login pages load
  # even when wg2 routes, the prefer-IPv4 script, or the main browser profile
  # would break them. Launched by the dispatcher in laptop_base.nix.
  programs.captive-browser = {
    enable = true;
    interface = "wlp0s20f3";
  };

  networking.firewall.extraCommands = ''
    # Allow IPv6 forwarding for clatd
    ip6tables -I FORWARD -i clat -j ACCEPT
    ip6tables -I FORWARD -o clat -j ACCEPT
  '';

  environment.systemPackages = with pkgs; [
    swaylock
    papper.packages.x86_64-linux.default
    # CLI login for the ANTlabs portal at The Urban Office (blocks its own
    # DNS and login server pre-auth; only the gateway works). Looks up the
    # active SSID in ~/.config/captive-portals.conf (seeded below) to find a
    # pass(1) entry, then reads the username/password from the password
    # store -- see portal-login.py's docstring for the assumed entry format.
    (pkgs.writers.writePython3Bin "portal-login" { flakeIgnore = [ "E501" ]; }
      (builtins.readFile ./portal-login.py))

    # Hyprland monitor hotplug pipeline (repo-managed copies; hyprland.conf
    # exec-once runs these by name). setup regenerates monitors.conf/.lua and
    # reloads only when the layout changed; events debounces hotplug bursts.
    (pkgs.writers.writePython3Bin "hypr-monitor-setup" { flakeIgnore = [ "E501" "W503" "W504" ]; }
      (builtins.readFile ./hypr/monitor-setup.py))
    # bashOptions = []: keep plain `bash` semantics; the loop must survive a
    # failing hypr-monitor-setup. socat is pinned here, not taken from PATH.
    (pkgs.writeShellApplication {
      name = "hypr-monitor-events";
      runtimeInputs = [ pkgs.socat ];
      bashOptions = [ ];
      text = builtins.readFile ./hypr/handle-monitor-events.sh;
    })
    # `libinput debug-events` CLI, for diagnosing post-resume input state:
    # whether key-release events go missing across a suspend/resume cycle
    # (a candidate cause of the post-resume password auth failures).
    libinput
    cargo-sweep
    # Wrapper scopes AWS_PROFILE=sccache-shared to sccache invocations only
    # so it doesn't bleed into other AWS-aware tools in the shell.
    # nice 10: the sccache server persists in the interactive terminal scope
    # at nice 0, competing with keystrokes; 10 yields to interactive work
    # while staying above cargo builds (nice 19 via the base.nix wrapper).
    (writeShellScriptBin "sccache" ''
      export AWS_PROFILE=sccache-shared
      exec ${coreutils}/bin/nice -n 10 ${sccache}/bin/sccache "$@"
    '')
    mold
    docker
    docker-compose
    #python37Packages.imutils
    #python37Packages.scipy
    #python37Packages.shapely
    opencl-headers
    labelImg
    tesseract5  # OCR tool with all language support

    #bambu-studio
    #orca-slicer

    #pkgsCross.armv7l-hf-multiplatform.buildPackages.targetPackages.glibc

    #cardano-node
    #cardano-hw-cli

    #vpp
    
    #claudia
    
    # fit-web  # Needs additional dependencies
    # fit-entire-website  # Needs additional dependencies
    # fit-main  # Main FIT GUI application (needs work)

    # chromium is in desktop_base.nix with --remote-debugging-port=9222

    unstable.telegram-desktop
    whatsapp-electron

    bun
    sox

    # claude in ai.slice (see systemd.user.slices.ai); falls back to direct exec.
    (let
      # Claude passes every hook, MCP server and Bash tool command to this
      # prefix as one string. Only Bash tool commands (they source a bash shell
      # snapshot) get a scope; hooks skip systemd-run's startup cost.
      # Each session's jobs run in ai-jobs-p<pid>.slice, named from claude's
      # own run-p<pid> scope in /proc/self/cgroup, so one session's jobs
      # throttle only that session (2026-10-24). Caps come from the
      # ai-jobs-.slice.d drop-in, not per-command flags.
      # RuntimeMaxSec is per scope, so it must be a flag: a scope outlives the
      # agent that started it, and systemd kills it after 6 hours.
      claudeJobPrefix = pkgs.writeShellScript "claude-job-prefix" ''
        case "$1" in
          *shell-snapshots/snapshot-*)
            cg="''$(head -n1 /proc/self/cgroup)"
            case "$cg" in
              */ai.slice/run-p*)
                pid="''${cg#*run-p}"; pid="''${pid%%-*}"
                slice="ai-jobs-p$pid.slice" ;;
              *)
                slice="ai-jobs.slice" ;;
            esac
            exec ${pkgs.systemd}/bin/systemd-run --user --scope --quiet --collect \
              -p RuntimeMaxSec=6h --slice="''${slice}" -- ${pkgs.bashInteractive}/bin/bash -c "$1" ;;
        esac
        exec /bin/sh -c "$1"
      '';
    in pkgs.symlinkJoin {
      name = "claude-code";
      paths = [ claude-code ];
      postBuild = ''
        rm $out/bin/claude
        cat > $out/bin/claude <<EOF
        #!${pkgs.runtimeShell}
        real=${claude-code}/bin/claude
        # CLDR en-DK formats time as 15.42; en-SE gives ISO dates, 15:42, English names.
        # glibc lacks en_SE, so commands claude runs fall back to C time format.
        # Set it via env, not export: bash warns when assigning a locale glibc lacks.
        # Agents write bash; zsh globbing, word splitting and arrays break it.
        # The job prefix above must run the same shell as this snapshot.
        lc="${pkgs.coreutils}/bin/env LC_TIME=en_SE.UTF-8 CLAUDE_CODE_SHELL=${pkgs.bashInteractive}/bin/bash"
        if ! ${pkgs.gnugrep}/bin/grep -q /ai.slice/ /proc/self/cgroup 2>/dev/null \\
          && ${pkgs.systemd}/bin/systemd-run --user --scope --quiet --collect true 2>/dev/null; then
          exec \$lc CLAUDE_CODE_SHELL_PREFIX=${claudeJobPrefix} ${pkgs.systemd}/bin/systemd-run --user --scope --quiet --collect --slice=ai.slice -- "\$real" "\$@"
        fi
        exec \$lc "\$real" "\$@"
        EOF
        chmod +x $out/bin/claude
      '';
    })

    nix-tcp-proxy

    #devenv


  ];

  programs = {
    direnv = {
      enable = true;
      nix-direnv.enable = true;
    };
  };

  nix.settings = {
    trusted-users = [ "root" "jonas" ];
    extra-substituters = [ "https://devenv.cachix.org" ];
    extra-trusted-public-keys = [
      "devenv.cachix.org-1:w1cLUi8dv3hnoSPGAuibQv+f9TZLr6cv/Hm9XgU50cw="
    ];
    experimental-features = [ "nix-command" "flakes" "ca-derivations" ];
    builders-use-substitutes = true;
  };

  hardware = {

    #firmware = [
    #  pkgs.unstable.ivsc-firmware
    #];

    /*
    pulseaudio.extraConfig = ''
      load-module module-alsa-sink   device=hw:0,0 channels=4
      load-module module-alsa-source device=hw:0,6 channels=4
    '';
    */

    #opengl = {
    #extraPackages = with pkgs; [ intel-ocl ];
    #};

  };






  # swaylock replaces hyprlock on jester: hyprlock (0.9.6 and upstream
  # master) hung in a futex on unlock and locked the user out. swaylock does
  # all auth through PAM. pam_unix first so a typed password unlocks at once;
  # Enter on an empty field falls through to pam_fprintd. Sensor autosuspend
  # is disabled by the udev rule above because it wedged the reader.
  security.pam.services.swaylock = {
    fprintAuth = true;
    rules.auth.fprintd.order = config.security.pam.services.swaylock.rules.auth.unix.order + 10;
  };

  # Recover fprintd after a crash (e.g. a stale sensor claim wedge); without
  # this a wedged daemon stays down until a manual restart.
  systemd.services.fprintd = {
    serviceConfig = {
      Restart = "on-failure";
      RestartSec = 2;
      # fprintd 1.94 G_LOG_DOMAIN is "fprintd" (meson.project_name); this
      # enables exactly fprintd's own g_debug lines (claim sender at
      # src/device.c:1121, "Authorization granted to %s ..." at :2759),
      # not libfprint/gusb driver dumps (would need all=).
      Environment = [ "G_MESSAGES_DEBUG=fprintd" ];
    };
  };

  # Wedge recovery: after a USB "transfer timed out" the 06cb:00fc reader
  # stays claimed and fingerprint unlock is dead until reboot. Follow the
  # fprintd journal (-n 0: no replay of old lines after a watcher restart);
  # on that line stop fprintd, usbreset the reader by vendor:product (no
  # port path), and start fprintd again. At most one reset per 60 s.
  systemd.services.fprint-reset-watch = {
    description = "Reset the fingerprint reader when fprintd reports a USB timeout";
    wantedBy = [ "multi-user.target" ];
    after  = [ "dbus.service" ];
    serviceConfig = {
      ExecStart = lib.getExe (pkgs.writeShellApplication {
        name = "fprint-reset-watch";
        runtimeInputs = [ pkgs.systemd pkgs.usbutils pkgs.util-linux ];
        text = ''
          last=-60
          journalctl -f -n 0 -u fprintd -o cat | while read -r line; do
            case "$line" in
              *"transfer timed out"*) ;;
              *) continue ;;
            esac
            if (( SECONDS - last < 60 )); then continue; fi
            last=$SECONDS
            logger -t fprint-reset "transfer timed out: resetting 06cb:00fc"
            systemctl stop fprintd
            usbreset 06cb:00fc || logger -t fprint-reset "usbreset failed"
            systemctl restart fprintd
            logger -t fprint-reset "reset done, fprintd restarted"
          done
        '';
      });
      Restart = "always";
      RestartSec = 5;
    };
  };

  # config/i3_x11.nix enables hyprlock for every Hyprland host; jester opts out.
  programs.hyprlock.enable = lib.mkForce false;

  # Allow jonas to restart fprintd without a password (needed to clear stale
  # D-Bus claims after a locker exits without releasing the sensor).
  security.polkit.extraConfig = ''
    polkit.addRule(function(action, subject) {
      if (action.id == "org.freedesktop.systemd1.manage-units" &&
          action.lookup("unit") == "fprintd.service" &&
          action.lookup("verb") == "restart" &&
          subject.user == "jonas") {
        return polkit.Result.YES;
      }
    });
  '';

  security.tpm2 = {
    enable = true;
    # abrmd is a userspace TPM resource manager that competes with the
    # kernel's /dev/tpmrm0 for session slots. fafnir uses tpmrm0 by
    # default; running both yields "Esys called in bad sequence"
    # errors when they independently juggle TPM state. Disable abrmd
    # unless a legacy app explicitly needs a dbus/socket TCTI.
    abrmd.enable = false;
  };

  # fafnir: TPM-backed SSH agent + FIDO authenticator + age plugin.
  services.openssh.package = openssh-mldsa87-p384.packages.${pkgs.stdenv.hostPlatform.system}.openssh;
  programs.ssh.package = openssh-mldsa87-p384.packages.${pkgs.stdenv.hostPlatform.system}.openssh;

  services.fafnir = {
    enable       = true;
    approval     = "fprintd";
    enableRsa    = false;
    autoLockIdleSecs = 28800;
    powerledPath = "/sys/class/leds/tpacpi::power";
    # YubiKey OpenPGP keys are now reached via fafnir-openpgp's own
    # ssh-agent socket (scdaemon passthrough). fafnir's main agent
    # forwards to it, so SSH_AUTH_SOCK on the TPM agent gets both
    # the TPM identity and the card auth key.
    agentSockPaths = [ "$XDG_RUNTIME_DIR/fafnir/openpgp-ssh.sock" ];
    # Temporary migration list: keep legacy deterministic TPM ecdsa-p256 and
    # mainline OpenSSH mldsa44-ed25519 fallback active alongside mldsa87-p384
    # and ecdsa-p384 until all hosts and GitHub finish migrating.
    sshIdentities = [ "mldsa87-p384" "mldsa44-ed25519" "ecdsa-p384" "ecdsa-p256" ];
    # TPM-resident sign-only key for the nl1-builder nix-ssh user.
    extraSshIdentities = [ "nix-ssh" ];
    # Unattended only for nix-ssh (remote builds must not prompt).
    unattendedKeys."SHA256:tc440OT0tGUkwvwFqh+u0xxrsenVirzmUZCXsrpn1JE" = "unattended";
    secretService.enable = true;
    # Opt-in LLM auto-approver (Venice.ai). Routine native sign/decrypt
    # requests skip the fingerprint prompt when they match a
    # human-approved precedent and the model concurs. Key lives in a
    # 0600 file outside the nix store.
    llmApprover = {
      enable     = true;
      apiKeyFile = "/home/jonas/.config/fafnir/venice.key";
      storePath  = "/home/jonas/.local/share/fafnir/approver/decisions.redb";
    };
  };

  # Expose fafnir's age identity as $AGE_IDENTITY so `age -d -i "$AGE_IDENTITY"`
  # decrypts via the fafnir age plugin (private key in TPM, served at
  # $XDG_RUNTIME_DIR/fafnir/age.sock). The identity file is a world-readable
  # store path; only the corresponding private key is sensitive (in the TPM).
  environment.sessionVariables.AGE_IDENTITY =
    let identity = pkgs.writeText "fafnir-age-identity" "AGE-PLUGIN-FAFNIR-1GDA39S\n";
    in "${identity}";

  # fafnir-keepassxc-bridge: native-messaging host for KeePassXC-Browser
  # (Chromium/Firefox), serving credentials out of fafnir's vault.
  services.fafnir-keepassxc-bridge = {
    enable = true;
    users  = [ "jonas" ];
  };

  # fafnir-wallet: Ledger-Nano-emulating Solana HD wallet daemon
  # (TPM-protected BIP39 seed, exposed as a UHID Ledger device).
  services.fafnir-wallet = {
    enable = true;
    users  = [ "jonas" ];
  };

  # fafnir-openpgp: gpg-agent replacement, TPM-backed. Mutually exclusive
  # with the upstream gpg-agent user service for the listed users.
  services.fafnir-openpgp = {
    enable          = true;
    users           = [ "jonas" ];
    pinentry        = pkgs.pinentry-qt;
    useSystemPcscd  = true;
  };

  # Expose YubiKey PIV slots through fafnir's PKCS#11 aggregator so the
  # fafnir-openpgp ssh-agent socket advertises PIV identities alongside
  # the OpenPGP card subkeys. OpenPGP is intentionally disabled here:
  # fafnir-openpgp already serves the OpenPGP applet via scdaemon, and
  # routing it through opensc-pkcs11 in parallel would cause PCSC
  # sharing violations on the YubiKey.
  services.fafnir.pkcs11.cards = {
    enable = true;
    openpgp.enable = false;
  };

  # Bind fafnir-openpgp to the XDG runtime gnupg socket path so gpg
  # tools find it at the standard location (gpgconf --list-dirs
  # agent-socket returns %t/gnupg/S.gpg-agent, not ~/.gnupg/S.gpg-agent).
  # Disable the competing gpg-agent sockets so they don't lock the
  # YubiKey first via their own scdaemon.
  systemd.user.services.fafnir-openpgp = {
    serviceConfig.ExecStartPre = lib.mkAfter
      [ "${pkgs.coreutils}/bin/mkdir -p %t/gnupg" ];
    serviceConfig.Environment  = lib.mkAfter [ "GNUPGHOME=%t/gnupg" ];
    unitConfig.Conflicts       = "gpg-agent.service";
  };
  systemd.user.sockets.gpg-agent.enable       = lib.mkForce false;
  systemd.user.sockets.gpg-agent-extra.enable = lib.mkForce false;

  # Raise per-user systemd default LimitNOFILE so transient units (e.g.
  # `systemd-run --user -p LimitNOFILE=...`) can be granted >524288 fds.
  # Required by magicblock-validator (RocksDB) for ER integration tests.
  systemd.user.settings.Manager = {
    DefaultLimitNOFILE = 2097152;
  };

  # The module defaults to graphical-session.target, but WAYLAND_DISPLAY
  # is only imported into systemd's environment by the Hyprland exec-once
  # (hyprland-session.target) or by niri --session (niri.service Type=notify).
  # Binding to both keeps fafnir-prompt working in either session.
  systemd.user.services.fafnir = {
    unitConfig.After  = lib.mkForce [ "fafnir-openpgp.service" "hyprland-session.target" "niri.service" ];
    unitConfig.Wants  = lib.mkForce [ "fafnir-openpgp.service" ];
    unitConfig.PartOf = lib.mkForce [ "hyprland-session.target" "niri.service" ];
    wantedBy          = lib.mkForce [ "hyprland-session.target" "niri.service" ];
  };
  systemd.user.services.fafnir-passkey = {
    unitConfig.After  = lib.mkForce [ "fafnir.service" "hyprland-session.target" "niri.service" ];
    unitConfig.PartOf = lib.mkForce [ "hyprland-session.target" "niri.service" ];
    wantedBy          = lib.mkForce [ "hyprland-session.target" "niri.service" ];
  };

  # fafnir-secret-service owns org.freedesktop.secrets on jester,
  # so disable gnome-keyring's secrets component (default-enabled
  # in config/appearance.nix) to avoid the D-Bus name race.
  services.gnome.gnome-keyring.enable = lib.mkForce false;

  # gpg-agent SSH emulation has been retired — fafnir-openpgp serves
  # the YubiKey auth subkey directly on its own ssh-agent socket via
  # scdaemon passthrough, and fafnir's main agent forwards to it.

  # Prevent nix-daemon crash on boot: Settings static initializer dereferences
  # HOME before nscd is ready. Setting HOME explicitly avoids the race.
  systemd.services.nix-daemon.environment.HOME = "/root";

  nix.distributedBuilds = true;
  nix.settings.max-jobs = 1; # 0 breaks preferLocalBuild=true derivations (e.g. /etc/issue)
  # Cap per-build parallelism for the local fallback path. The default
  # (cores = 0) means "all 12"; SCHED_IDLE keeps the CPU polite but 12-wide
  # compile memory can still push the session into MemoryHigh throttling.
  # Halved from 8 to reduce resource pressure; remote builders do the heavy lifting.
  nix.settings.cores = 4;
  # Matches nl1-builder ssh ConnectTimeout (nl1-builder.nix).
  nix.settings.connect-timeout = 10;
  # Buffer for NAR downloads from remote builder / S3 cache.
  # 256 MiB: large enough to stream the biggest store paths (compiled APK,
  # BoringSSL .a) without hitting "download buffer is full", but small enough
  # to avoid the SIGABRT that 1 GiB caused (4 concurrent jobs × 1 GiB = 4 GiB
  # allocation → nix-daemon abort() on internal assertion with Nix 2.31.4).
  nix.settings.download-buffer-size = 128 * 1024 * 1024; # 128 MiB
  # Substituter parallelism, paired with download-buffer-size above: what
  # aborted the daemon before was the PRODUCT (1 GiB × 4 jobs = 4 GiB), so
  # doubling jobs while halving the buffer holds peak at the same 2 GiB that
  # 256 MiB × 8 has been running safely.
  #
  # Measured 2026-08-03 on this link, downloading real NARs from
  # cache.nixos.org: 6 concurrent → 30 Mbit/s, 24 concurrent → 36 Mbit/s.
  # Parallelism past ~6 buys little; the link itself tops out near 36 Mbit/s.
  # So this is a modest win, not a fix for slow rebuilds — an observed rebuild
  # averaged 11 Mbit/s because it interleaves CPU-bound NAR decompression and
  # actual builds, not because it ran out of download slots.
  nix.settings.max-substitution-jobs = 16;
  # Fall back to local build when a remote builder is unreachable instead of failing.
  nix.settings.fallback = true;
  # Self-heal a remote-builder upload-lock deadlock. A build dispatched to a
  # remote builder holds an exclusive flock on <builder>.upload-lock for its
  # whole upload phase; if that build's hook chain (nix __build-remote -> ssh ->
  # nix-tcp-proxy) wedges mid-upload (client SIGKILL'd by nix-build-retry,
  # cold-start blip, remote-side stdio worker stall), the lock is never
  # released and EVERY later build blocks forever at "waiting for the upload
  # lock to ssh-ng://..." — with max-jobs=0 there is no local escape.
  # max-silent-time bounds that: a build (incl. the stuck lock-holder) emitting
  # no log output for this long is aborted, which unwinds the hook and releases
  # the lock automatically. 1800s is generous enough for a legitimately silent
  # large-NAR upload / heavy compile (BoringSSL .a) yet recovers the deadlock
  # without manual `systemctl restart nix-daemon`. (2026-06-15 incident.)
  nix.settings.max-silent-time = 1800;
  # Larger TCP backoff on remote-build SSH so the link survives a
  # post-build-hook cache-push hiccup that briefly blocks the remote
  # nix-daemon write side.
  nix.settings.stalled-download-timeout = 300;
  # Expose /etc/gai.conf to the build sandbox so fixed-output fetchurl
  # derivations honor the host's prefer-ipv4-fallback dispatcher. Without
  # this, glibc inside the sandbox uses RFC 3484 default precedence (v6
  # preferred), and big VSIX/etc fetches over a slow IPv6 path crawl.
  # Trailing '?' marks it optional so early-boot builds before the first
  # NetworkManager event never fail.
  nix.settings.extra-sandbox-paths = [ "/etc/gai.conf?" ];

  # nl1 build server (nl1-builder.nix): nl1-vm4 behind nl1:443 (TLS SNI routing, SSH key auth).
  services.nl1-builder.keys = {
    cacheKey = "nl1-builder:wD6HQu6PzFbvyKdhW3AkpnBRk1968jNbYVVZm47Ddwc=";
    hostKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJnEerjtjdPTVwgyXMiFdNInYIoULUlIL5qP2rZuEotF";
  };

  # Debounce for MX Anywhere 3S failing switch handled by mx-debounce systemd service.

  # Weekly cleanup of stale Rust build artifacts in ~/workspace.
  # cargo-sweep --time 30 removes artifacts unused for 30 days; entire
  # target/ dirs whose parent Cargo.toml hasn't been built in 30 days are
  # wiped wholesale. Stays out of .git, node_modules, .direnv, result.
  systemd.user.services.cargo-sweep-workspace = {
    description = "Sweep stale Rust build artifacts in ~/workspace";
    unitConfig.ConditionACPower = true;
    serviceConfig = {
      Type = "oneshot";
      Nice = 19;
      IOSchedulingClass = "idle";
    };
    path = [ pkgs.cargo-sweep pkgs.coreutils pkgs.findutils ];
    script = ''
      set -u
      ws="$HOME/workspace"
      [ -d "$ws" ] || exit 0
      # Wipe whole target/ dirs older than 30 days (sibling Cargo.toml).
      find "$ws" \
        \( -name .git -o -name node_modules -o -name .direnv -o -name result \) -prune -o \
        -type d -name target -prune -print0 2>/dev/null \
      | while IFS= read -r -d "" t; do
          [ -f "$(dirname "$t")/Cargo.toml" ] || continue
          if [ -z "$(find "$t" -newermt '30 days ago' -print -quit 2>/dev/null)" ]; then
            rm -rf "$t"
          fi
        done
      # Sweep stale artifacts inside remaining target/ dirs.
      cargo sweep --recursive --time 30 "$ws" || true
    '';
  };
  systemd.user.timers.cargo-sweep-workspace = {
    description = "Weekly cargo-sweep of ~/workspace";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "weekly";
      Persistent = true;
      RandomizedDelaySec = "30m";
    };
  };
}
