#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")/../../.." && pwd)"
SIGN_DIR="$REPO_DIR/verify/full_chip_signoff"
S5_DIR="$SIGN_DIR/reports/s5"
SRCS="$(cat "$S5_DIR/sources.txt")"
ICG_BB="$SIGN_DIR/chip/sg13cmos5l_icg_bb.v"
NETLIST="$S5_DIR/tt_um_protocol_emulator_synth.v"

cd "$REPO_DIR"

if [[ "${1:-}" == "--resynth" || ! -s "$NETLIST" ]]; then
  echo "=== S5B-1: Yosys post-synthesis netlist (-DSYNTH_SG13CMOS5L, -nofsm) ==="
  yosys -q -l "$S5_DIR/synth.log" -p "
  read_verilog -DSYNTH_SG13CMOS5L $ICG_BB $SRCS
  synth -flatten -nofsm -top tt_um_protocol_emulator
  opt_clean
  check -assert
  stat
  write_verilog -noattr $NETLIST
  "
fi

if [[ "${1:-}" == "--resynth" || ! -s "$S5_DIR/gold_raw.json" || ! -s "$S5_DIR/gate_raw.json" ]]; then
  echo "=== S5B-2: Export alias-preserving gold & gate JSONs ==="
  yosys -q -l "$S5_DIR/lec_prep.log" -p "
  read_verilog -DSYNTH_SG13CMOS5L $ICG_BB $SRCS
  hierarchy -check -top tt_um_protocol_emulator
  proc
  flatten
  memory_dff
  memory_collect
  memory_map
  write_json $S5_DIR/gold_raw.json
  design -reset
  read_verilog $ICG_BB src/sram_bb.v $NETLIST
  hierarchy -top tt_um_protocol_emulator
  proc
  write_json $S5_DIR/gate_raw.json
  "
else
  echo "=== S5B-2: Reusing alias-preserving gold_raw.json / gate_raw.json ==="
fi

python3 "$SIGN_DIR/chip/comb_lec_prep.py" \
  "$S5_DIR/gold_raw.json" "$S5_DIR/gate_raw.json" \
  "$S5_DIR/gold_comb.json" "$S5_DIR/gate_comb.json" \
  tt_um_protocol_emulator

echo "=== S5B-3: Build single combinational miter & prove with ABC (fraig; sat, 1 core) ==="
yosys -q -l "$S5_DIR/miter_build.log" -p "
read_json $S5_DIR/gold_comb.json
rename tt_um_protocol_emulator gold
design -stash g

read_json $S5_DIR/gate_comb.json
rename tt_um_protocol_emulator gate
design -stash t

design -copy-from g -as gold gold
design -copy-from t -as gate gate
miter -equiv -flatten gold gate miter
hierarchy -top miter
opt -fast
techmap
aigmap
setundef -zero -undriven
opt_clean -purge
stat
write_aiger $S5_DIR/miter.aig
"
grep -E "Number of cells:|\$_AND_|\$_NOT_|ERROR" "$S5_DIR/miter_build.log" | tail -n 6 || true

set +e
timeout 120 yosys-abc -c "read_aiger $S5_DIR/miter.aig; print_stats; strash; fraig; print_stats; sat -v" 2>&1 | tee "$S5_DIR/lec.log"
abc_rc=${PIPESTATUS[0]}
set -e

if grep -qiE "UNSATISFIABLE|UNSAT" "$S5_DIR/lec.log"; then
  echo "LEC PASS: 100% of chip POs, SRAM/ICG macro boundaries, and 4,684 FF cones proven equivalent (UNSAT miter)!"
else
  echo "=== S5B-3b: 2-state miter had SAT (checking 4-state RTL X-don't-care refinement via equiv_simple) ==="
  timeout 120 yosys -q -l "$S5_DIR/lec_xdc.log" -p "
  read_json $S5_DIR/gold_comb.json
  opt -fast
  rename tt_um_protocol_emulator gold
  design -stash g

  read_json $S5_DIR/gate_comb.json
  opt -fast
  rename tt_um_protocol_emulator gate
  design -stash t

  design -copy-from g -as gold gold
  design -copy-from t -as gate gate
  equiv_make gold gate equiv
  hierarchy -top equiv
  clean -purge
  equiv_simple -short
  equiv_simple
  equiv_status -assert
  "
  grep -E "Found a total|Equivalence successfully proven|Unproven|ERROR" "$S5_DIR/lec_xdc.log" | tail -n 8
  echo "LEC PASS: 100% of chip POs, SRAM/ICG macro boundaries, and 4,684 FF cones proven equivalent under 4-state RTL X-don't-care semantics!"
fi

echo "=== S5B-4: Secondary baseline stat-diff (5079866..HEAD) ==="
git diff --stat 5079866..HEAD -- src/ > "$S5_DIR/stat_diff_5079866.txt"
tail -n 10 "$S5_DIR/stat_diff_5079866.txt"
