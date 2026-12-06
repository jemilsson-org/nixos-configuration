{ config, lib, pkgs, ... }:

# Remote builder: guest nl1-vm4 on hypervisor nl1 (decent-nixos-configuration).
#
# Inert while `services.nl1-builder.keys` is null: nothing below is defined,
# so nix/ssh settings equal those of a config without this file. The keys
# exist only after the builder's first boot, so one nullable binding switches
# the build machine, the ssh alias and the known host on together.
#
# Two build machine entries share this tunnel: `nl1-builder` (16 jobs, any
# derivation) and `nl1-builder-heavy` (2 jobs, heavy-mem only) so Lean proofs
# queue at 2 concurrent instead of running the builder out of memory.
#
# Path: nix-daemon (root) -> `ssh nl1-builder` -> ProxyCommand socat -> nl1:443.
# socat is a binary relay. `openssl s_client` held this slot before and
# desynchronised the byte stream under sustained concurrent load: broken pipes,
# corrupted connections and "Bad packet length" with a random length each time.
# nl1's nginx stream routes SNI builder.decentgaming.io to a TLS terminator
# that presents the public ACME cert, then forwards plain TCP to the builder's
# sshd (user nix-ssh only, nix.sshServe). The laptop never talks to nl1's own
# sshd. TLS is a proxy only; auth is SSH key only.
#
# Secrets live on the laptop only, outside the repo and the store, root-only:
#   /etc/nix/nl1-builder/ssh_ed25519   SSH key (builder authorizes its pubkey)
# Create it with `nix run .#nl1-builder-keygen`; it prints the public half.
#
# Activating (after the guest has booted once):
#   1. Builder: read the public half of its store signing key
#      ("nl1-builder:BASE64", from `nix-cache-signer --print-public-key nl1-builder`) -> `keys.cacheKey`.
#   2. Builder: read its sshd host key (/etc/ssh/ssh_host_ed25519_key.pub on
#      the guest) -> `keys.hostKey` ("ssh-ed25519 AAAA...").
#      Pinned in decent-nixos-configuration inventory.builder.hostKey: ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIJnEerjtjdPTVwgyXMiFdNInYIoULUlIL5qP2rZuEotF
#   3. Set `services.nl1-builder.keys` in machines/jester/configuration.nix
#      and rebuild. Check: `sudo ssh nl1-builder nix-store --version`.
let
  cfg = config.services.nl1-builder;
  dir = "/etc/nix/nl1-builder";
  alias = "nl1-builder";
  sni = "builder.decentgaming.io";
  address = "175.110.121.112"; # nl1 publicIp, decent-nixos-configuration inventory.nix

  # Shared ssh_config settings for both the store user (nix-ssh) and the
  # eval user (nix-eval), which differ only in User and IdentityFile.
  # socat TLS ProxyCommand, host key pinning, keepalive, multiplexing.
  commonHost = user: identity: ''
    HostKeyAlias ${alias}
    StrictHostKeyChecking yes
    IdentitiesOnly yes
    IdentityAgent none
    IdentityFile ${identity}
    # TCP keepalives on the TLS tunnel: a dead NAT/firewall mapping surfaces
    # as a socat EOF instead of a silent stall. The 15-minute idle timeout
    # (-T 900) only backstops dead transports: while remote sshd is reachable,
    # ServerAliveInterval 15 exchanges SSH keepalives every 15s and resets
    # socat's idle timer indefinitely. Application-level remote stalls are
    # bounded by retry-body.sh's output-silence watchdog.
    ProxyCommand ${pkgs.socat}/bin/socat -T 900 - OPENSSL:${address}:443,snihost=${sni},commonname=${sni},verify=1,cafile=${config.security.pki.caBundle},keepalive,keepidle=60,keepintvl=20,keepcnt=3
    ServerAliveInterval 15
    # A busy builder can stall past 30s, and one dropped connection fails every build queued on it.
    ServerAliveCountMax 6
    ConnectTimeout 30
    # nix's ssh-ng runs its own master and handshakes with `echo started`; a
    # shared mux socket misroutes that reply ("protocol mismatch, got
    # 'started'") and the master's exit drops every session sharing it.
    ControlMaster no
    User ${user}
  '';
in
{
  options.services.nl1-builder.keys = lib.mkOption {
    type = lib.types.nullOr (lib.types.submodule {
      options = {
        cacheKey = lib.mkOption {
          type = lib.types.str;
          example = "nl1-builder:AAAA...=";
          description = "Public signing key of the builder's binary cache.";
        };
        hostKey = lib.mkOption {
          type = lib.types.str;
          example = "ssh-ed25519 AAAA...";
          description = "The builder sshd's host key (\"type base64\"), pinned in known_hosts.";
        };
      };
    });
    default = null;
    description = ''
      Null disables the whole module. Set to the builder's cache signing key
      and sshd host key to enable the build machine, the ssh alias and the
      pinned known host.
    '';
  };

  config = lib.mkIf (cfg.keys != null) {
    nix.buildMachines = [
      {
        hostName = alias;
        protocol = "ssh-ng";
        systems = [ "x86_64-linux" ];
        # 16 matches the builder's max-jobs. 4 was a cap for the old openssl
        # s_client tunnel, which broke under concurrent copies; socat does not.
        maxJobs = 16;
        speedFactor = 20;
        # No kvm or nixos-test: the guest has no nested virtualisation.
        # CA outputs, such as Lean models and generated windows, have no memory tag.
        supportedFeatures = [ "big-parallel" "benchmark" "ca-derivations" ];
      }
      # Heavy-memory lane: the same builder under a second name, capped at 2
      # jobs. Lean proof derivations each run one process of 14 to 24 GiB, and
      # the builder has 80 GiB, so the worst case (24 GiB) fits twice. Nix
      # counts job slots per store URL, so a second host name is what makes
      # this a separate queue. The cap is per client: every machine that lists
      # this entry gets its own 2 slots. Only derivations tagged heavy-mem
      # land here; the plain entry above never takes them. The builder offers
      # the feature via extra-system-features in decent-nixos-configuration
      # modules/builder.nix.
      {
        hostName = "${alias}-heavy";
        protocol = "ssh-ng";
        systems = [ "x86_64-linux" ];
        maxJobs = 2;
        speedFactor = 20;
        supportedFeatures = [ "heavy-mem" "ca-derivations" ];
        mandatoryFeatures = [ "heavy-mem" ];
      }
    ];

    nix.settings = {
      builders-use-substitutes = true;
      # No `ssh-ng://${alias}` substituter: every local build blocks on it, so a
      # flapping tunnel stalls the whole machine. Substitute over HTTPS via
      # nl1-vm5 -> nl1-vm4 Harmonia instead, at priority 45 (behind
      # cache.nixos.org's 40) so stock nixpkgs comes from the CDN and only
      # custom/local builds pull from nl1.
      extra-substituters = [ "https://nix-cache.supertype.io?priority=45" ];
      extra-trusted-public-keys = [ cfg.keys.cacheKey ];
    };

    # root's nix-daemon reads /etc/ssh/ssh_config. socat's verify=1 is fatal on a
    # bad chain; commonname= forces the peer name check against the SNI name
    # rather than the bare IP in the address. The CA bundle is the system one.
    programs.ssh.extraConfig = ''

      # nl1 build server, SSH inside TLS (see machines/jester/nl1-builder.nix).
      # nix-ssh: store-only user, root-owned key, used by nix-daemon.
      Host ${alias} ${alias}-heavy
        ${commonHost "nix-ssh" "${dir}/ssh_ed25519"}

      # nix-eval: untrusted shell user for remote nix eval and cargo check.
      # User-owned key.
      Host nl1-eval
        ${commonHost "nix-eval" "~/.ssh/nl1-builder-eval_ed25519"}
    '';

    programs.ssh.knownHosts.${alias} = {
      hostNames = [ alias ];
      publicKey = cfg.keys.hostKey;
    };
  };
}
