#!/usr/bin/env bash
# Run every simulation-based check from anywhere. Full output: run_all.log
cd "$(dirname "$0")/.."
LOG="$PWD/run_all.log"; : > "$LOG"
TMP=$(mktemp -d)
fail=0
step() {    # step "name" command...
    local name=$1; shift
    printf '%-28s' "$name"
    echo "===== $name" >> "$LOG"
    if ( "$@" ) >> "$LOG" 2>&1; then echo PASS; else echo FAIL; fail=1; fi
}
cocotb_ok() { python3 -m cocotb_tools.check_results "$1"; }
smoke()  { cd test && rm -rf sim_build results.xml && make && cocotb_ok results.xml; }
bench()  { make -C "$1" SIM_BUILD="$TMP/$2" COCOTB_RESULTS_FILE="$TMP/$2.xml" && cocotb_ok "$TMP/$2.xml"; }

step "flow files"           python3 scripts/check_flow.py
step "source list"          make -C test/system sources
step "smoke test"           smoke
step "PDN geometry"         python3 test/physical/test_geometry.py
step "system: integration"  make -C test/system integration
step "system: data"         make -C test/system data
step "system: FIFO"         make -C test/system fifo
step "system: speed"        make -C test/system speed
step "IRQ/LA sim"           bench test/irq_la/sim irq
step "IRQ/LA old FIFO sim"  bench test/irq_la/sim/fifo oldfifo
step "IRQ/LA static s0"     bash -c 'cd test/irq_la && python3 s0_validate.py'
pico() {
    cd tools/pioload && OUT="$TMP/vb" sim/build.sh && python3 - "$TMP/vb/virtual_board" <<'PY'
import sys
from pioload import bist
from pioload.chip import Chip
from pioload.link import Link
for quad in (True, False):
    rep = bist.run(Chip(Link(sim=sys.argv[1]), quad), 1)
    print('quad' if quad else '4-wire', rep['status'], [t for t in rep['tests'] if t['verdict'] != 'PASS'])
    if rep['status'] != 'PASS':
        sys.exit(1)
PY
}
if command -v verilator >/dev/null; then step "Pico host self-test" pico
else printf '%-28sSKIP (install verilator)\n' "Pico host self-test"; fi

echo; echo "Read/write timing:"
sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -E "write\+read|push one" | sed 's/.*tb_system *//'
rm -rf "$TMP"
[ $fail = 0 ] && echo "ALL PASSED" || echo "SOMETHING FAILED: see run_all.log"
exit $fail
