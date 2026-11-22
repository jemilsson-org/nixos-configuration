#!/usr/bin/env bash
# Golden-trace tests for chiptune/pcbeep. Usage: bash chiptune-test.sh <chiptune> <pcbeep>
set -euo pipefail
cd "$(dirname "$0")"
chiptune="$1"
pcbeep="$2"
sfxdir="../share/chiptune/sfx"
fail=0

check() { # name, golden, command...
    local name="$1" golden="$2"
    shift 2
    if diff -u "$golden" <("$@"); then echo "ok $name"; else echo "FAIL $name"; fail=1; fi
}

for s in coin victory fanfare powerup gameover jump error; do
    check "sfx-$s" "golden-sfx-$s.txt" \
        env CHIPTEST_SFX_DIR="$sfxdir" CHIPTEST_PCBEEP="$pcbeep" "$chiptune" sfx "$s" --events
done
check kitchen golden-kitchen.txt \
    env CHIPTEST_SFX_DIR=. CHIPTEST_PCBEEP="$pcbeep" "$chiptune" sfx kitchen --events
check kitchen-chords golden-kitchen-chords.txt \
    env CHIPTEST_SFX_DIR=. CHIPTEST_PCBEEP="$pcbeep" "$chiptune" sfx kitchen --events --chords

check pcbeep-dry-run golden-pcbeep.txt sh -c "'$pcbeep' --dry-run < golden-input.txt"

for bad in pcbeep-bad.txt pcbeep-overflow.txt pcbeep-zero-dur.txt; do
    if sh -c "'$pcbeep' --dry-run < '$bad'" >/dev/null 2>&1; then
        echo "FAIL reject $bad"; fail=1
    else
        echo "ok reject $bad"
    fi
done

exit $fail
