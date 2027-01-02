#!/usr/bin/env bash
# usage: sim/build.sh [chip repo root]      -> sim/obj/virtual_board
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "${1:-$HERE/../../..}" && pwd)"; OUT="${OUT:-$HERE/obj}"
rm -rf "$OUT"; mkdir -p "$OUT"
FILES=$(sed -n 's/^ *- "\(.*\.v\)"/\1/p' "$REPO/info.yaml" | sed "s|^|$REPO/src/|")
gcc -c -O2 -Wall -I"$HERE/../firmware" "$HERE/../firmware/proto.c" -o "$OUT/proto.o"
verilator --cc --exe --build -j 0 -O3 -Wno-fatal -DSIM -DFUNCTIONAL --top-module tt_um_protocol_emulator \
  --Mdir "$OUT" -o virtual_board -CFLAGS "-I$HERE/../firmware -O2" -LDFLAGS "$OUT/proto.o" \
  $FILES "$REPO/test/sram_model.v" "$HERE/hal_sim.cpp" > "$OUT/build.log" 2>&1 || { tail -20 "$OUT/build.log"; exit 1; }
echo "built $OUT/virtual_board"
