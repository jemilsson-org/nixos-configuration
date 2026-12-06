# `jester` → `nl1-builder` Transport Performance Tuning — Design

## Architecture & Changes
1. **`machines/jester/nl1-builder.nix`:**
   - Update `ProxyCommand` to:
     `${pkgs.socat}/bin/socat -b 65536 -T 900 - OPENSSL:${address}:443,snihost=${sni},commonname=${sni},verify=1,cafile=${config.security.pki.caBundle},keepalive,keepidle=60,keepintvl=20,keepcnt=3,nodelay`
   - Move `ControlMaster no` out of `commonHost` into `Host nl1-builder nl1-builder-heavy` only; give `Host nl1-eval`:
     ```sshconfig
     ControlMaster auto
     ControlPersist 5m
     ControlPath ~/.ssh/cm-%C
     ```
2. **`machines/jester/configuration.nix`:**
   - Alongside `net.ipv4.tcp_mtu_probing = 1;`, add the WAN TCP sysctls (`bbr`, `fq`, `tcp_slow_start_after_idle = 0`, `tcp_notsent_lowat = 16384`, 16 MiB `rmem_max`/`wmem_max`, `tcp_rmem`, `tcp_wmem`) and ensure `tcp_bbr` kernel module is available (`boot.kernelModules = [ "tcp_bbr" ];` or built-in).
3. **`flake.nix` (`jester-nl1-builder-eval`):**
   - Update the `ProxyCommand` assertion to match `/bin/socat -b 65536 -T 900 - OPENSSL:` and `,nodelay`, verify `nl1-builder` keeps `ControlMaster no`, verify `nl1-eval` has `ControlMaster auto` and `ControlPersist 5m`, and verify `jester`'s `boot.kernel.sysctl` values.

## Verification
- Run `nix build .#checks.x86_64-linux.jester-nl1-builder-eval --no-link` and `nix flake check` (keeping unstaged `flake.lock` untouched).
