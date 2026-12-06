# `jester` → `nl1-builder` Transport Performance Tuning — Tasks

- [x] Update `machines/jester/nl1-builder.nix` with `socat -b 65536`, `,nodelay`, and `ControlMaster auto` / `ControlPersist 5m` on `nl1-eval` (keeping `ControlMaster no` on `nl1-builder`) (R1, R2)
- [x] Add BBR, FQ, `tcp_slow_start_after_idle = 0`, `tcp_notsent_lowat = 16384`, and 16 MiB TCP buffer sysctls to `machines/jester/configuration.nix` (R3)
- [x] Update `flake.nix` `jester-nl1-builder-eval` assertions and verify `nix flake check` passes (AC1–AC3)
- [x] Sync `TASKS.md` checkboxes and commit cleanly (leaving pre-existing unstaged `flake.lock` untouched)
