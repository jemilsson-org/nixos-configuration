# `jester` → `nl1-builder` Transport Performance Tuning

## Goal
Eliminate Nagle/delayed-ACK stalls, small 8 KiB userspace `socat` I/O loops, repeated `nl1-eval` SSH handshakes, and suboptimal WAN TCP defaults between `jester` and `nl1-builder`.

## Requirements
- **R1 (`socat` `nodelay` + 64 KiB block size):**
  - Update `machines/jester/nl1-builder.nix` `ProxyCommand` to pass `-b 65536` to `socat` and append `,nodelay` (`TCP_NODELAY`) to the `OPENSSL:` address options.
- **R2 (`nl1-eval` SSH multiplexing while preserving `nl1-builder` `ControlMaster no`):**
  - Keep `ControlMaster no` on `Host nl1-builder nl1-builder-heavy` (required by Nix's `ssh-ng` handshake).
  - Enable `ControlMaster auto`, `ControlPersist 5m`, and `ControlPath ~/.ssh/cm-%C` on `Host nl1-eval` so repeated interactive/eval commands reuse an established TLS+SSH session (~25 ms RTT instead of a fresh handshake).
- **R3 (`jester` WAN TCP sysctls):**
  - In `machines/jester/configuration.nix`, configure BBR + FQ + higher TCP buffers and low-latency pacing:
    - `net.core.default_qdisc = "fq"`
    - `net.ipv4.tcp_congestion_control = "bbr"`
    - `net.ipv4.tcp_slow_start_after_idle = 0`
    - `net.ipv4.tcp_notsent_lowat = 16384`
    - `net.core.rmem_max = 16777216`, `net.core.wmem_max = 16777216`
    - `net.ipv4.tcp_rmem = "4096 131072 16777216"`, `net.ipv4.tcp_wmem = "4096 65536 16777216"`

## Non-Goals
- Changing `flake.lock` (leave any pre-existing unstaged `flake.lock` untouched).
- Changing `nl1-builder` authentication keys, host-key pinning, or `ControlMaster no` on `nl1-builder`.

## Acceptance Criteria
- **AC1 (R1–R2):** `checks.x86_64-linux.jester-nl1-builder-eval` asserts `socat -b 65536 -T 900 - OPENSSL:`, `,nodelay`, `ControlMaster no` on `nl1-builder`, and `ControlMaster auto` / `ControlPersist 5m` on `nl1-eval`.
- **AC2 (R3):** `jester-nl1-builder-eval` (or a dedicated sysctl assertion) verifies `tcp_congestion_control == "bbr"`, `default_qdisc == "fq"`, `tcp_slow_start_after_idle == 0`, `tcp_notsent_lowat == 16384`, and `rmem_max`/`wmem_max` on `jester`.
- **AC3 (All):** `nix flake check` passes cleanly on `nixos-configuration`.
