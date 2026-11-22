# Chiptune: ABC tunes on the Realtek ALC287 PC-beep generator

`chiptune` parses ABC and pipes `FREQ_HZ DURATION_MS` events to `pcbeep`, a
small setuid-less capability wrapper that drives the beep generator on
`/dev/snd/hwC0D0` via HDA verbs. One square voice; chords fake arpeggios.

- `chiptune play FILE.abc [--bpm N] [--chords] [--events]`
- `chiptune sfx NAME` -- bundled effects: coin, victory, fanfare, song-to-sing,
  powerup, gameover, jump, error
- `chiptune list`

While playing, a silent WAV streams through `pw-play` to keep the codec awake.
`--events` prints the event lines instead of playing (used by the tests).

## Files

- `pcbeep.c` -- stdin event player. Opens the device, drops all capabilities
  immediately (the wrapper only needs CAP_SYS_RAWIO for the open), opens the
  beep passthrough (COEF 0x36 -> 0x3717) and restores the original value on
  normal exit, error and SIGINT/SIGTERM. `--dry-run` prints the verb words as
  hex instead of touching the device.
- `chiptune` -- Python 3 (stdlib only) ABC parser and event expander.
- `share/chiptune/sfx/` -- bundled `.abc` effects.
- `tests/` -- golden verb/event traces, invalid inputs, `chiptune-test.sh`
  driver (also run from `checks.x86_64-linux.chiptune` in the flake).

## NixOS module

`config/chiptune.nix` installs the package and a `security.wrappers.pcbeep`
entry (`cap_sys_rawio+ep`) so unprivileged users can open the hwdep device.
