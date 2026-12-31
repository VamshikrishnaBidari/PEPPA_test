#!/usr/bin/env python3
"""Merge Verilator 5.055 --coverage across all 10 S2 cocotb suites (source-point deduplicated)."""
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

SIGN_DIR = Path(__file__).resolve().parent
REPO = SIGN_DIR.parent.parent
SRC = REPO / "src"
S2_REP = SIGN_DIR / "reports" / "s2"
COV_DIR = S2_REP / "cov_build"
COV_DIR.mkdir(parents=True, exist_ok=True)

SUITES = [
    "crc", "spi", "fifo", "clkdiv", "shifters",
    "gpio", "irq_la_dual", "csr_bridge", "proto", "isa", "top_integ",
]

# Active 30 synthesizable modules in tt_um_protocol_emulator (excludes sram_bb.v & legacy unused files)
ACTIVE_SRC = [
    "cg_cell.v", "clk_divider.v", "crc_engine.v", "decoder_v4.v",
    "frame_config_v4.v", "frame_lifecycle_v5.v", "frame_stream_v5.v",
    "gpio_pad_mux_v4.v", "host_spi_ctrl_v2.v", "instr_mem_v4.v",
    "irq_controller.v", "irq_event_capture.v", "irq_la_dual.v",
    "irq_recovery_fsm.v", "irq_regs.v", "irq_watchdog.v",
    "isa_extension_v4.v", "isr_v5.v", "la_capture.v", "la_regs.v",
    "la_top.v", "la_trigger.v", "osr_field_v5.v", "osr_v6.v",
    "p4_fifo_dual.v", "pc_control_v3.v", "phy_accel.v", "scratch_xy.v",
    "sequencer_phase3_12.v", "tt_um_protocol_emulator.v",
]
ACTIVE_SET = set(ACTIVE_SRC)

COV_FLAGS = (
    "--coverage -Wno-fatal -Wno-TIMESCALEMOD -Wno-WIDTHEXPAND "
    "-Wno-WIDTHTRUNC -Wno-CASEINCOMPLETE -Wno-LATCH -Wno-UNOPTFLAT -Wno-PINCONNECTEMPTY"
)

def main():
    dats = []
    suite_status = []
    for s in SUITES:
        sdir = SIGN_DIR / "sim" / s
        bdir = COV_DIR / f"{s}_vbuild"
        res = COV_DIR / f"{s}_vresults.xml"
        log = COV_DIR / f"{s}_vrun.log"
        local_dat = sdir / "coverage.dat"
        if local_dat.exists():
            local_dat.unlink()

        cmd = [
            "make", "-C", str(sdir),
            "SIM=verilator",
            f"SIM_BUILD={bdir}",
            f"COCOTB_RESULTS_FILE={res}",
            f"COV_EXTRA_ARGS={COV_FLAGS}",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        log.write_text(r.stdout + "\n" + r.stderr)
        m = re.findall(r"TESTS=\d+\s+PASS=\d+\s+FAIL=\d+\s+SKIP=\d+", r.stdout + r.stderr)
        summary = m[-1] if m else f"rc={r.returncode}"
        out_dat = COV_DIR / f"{s}.dat"
        if local_dat.exists():
            shutil.move(str(local_dat), str(out_dat))
            dats.append(out_dat)
            suite_status.append((s, r.returncode, summary, "dat=OK"))
        else:
            suite_status.append((s, r.returncode, summary, "dat=MISSING"))
        print(f"COV {s:12s} rc={r.returncode} | {summary} | {suite_status[-1][3]}")

    if not dats:
        sys.exit(1)

    merged = COV_DIR / "merged.dat"
    ann_dir = COV_DIR / "annotated"
    if ann_dir.exists():
        shutil.rmtree(ann_dir)

    subprocess.run(
        ["verilator_coverage", "--write", str(merged), *(str(d) for d in dats)],
        check=True, capture_output=True, text=True,
    )
    r_a = subprocess.run(
        ["verilator_coverage", "--annotate", str(ann_dir), str(merged)],
        capture_output=True, text=True,
    )
    (COV_DIR / "annotate.log").write_text(r_a.stdout + "\n" + r_a.stderr)

    # Deduplicate by source point (file, line, col, type, obj) across module instances
    points = {}  # (fn, line, col, tp, obj) -> max_hits
    for line in merged.read_text().splitlines():
        if not line.startswith("C "):
            continue
        m = re.search(r"'([^']+)'", line)
        parts = line.rsplit(" ", 1)
        if not m or len(parts) != 2:
            continue
        meta, hits = m.group(1), int(parts[1])
        fm = re.search(r"\x01f\x02([^\x01]+)", meta)
        tm = re.search(r"\x01t\x02([^\x01]+)", meta)
        lm = re.search(r"\x01l\x02([^\x01]+)", meta)
        nm = re.search(r"\x01n\x02([^\x01]+)", meta)
        om = re.search(r"\x01o\x02([^\x01]+)", meta)
        if not fm or not tm:
            continue
        fn = Path(fm.group(1)).name
        if fn not in ACTIVE_SET:
            continue
        key = (fn, lm.group(1) if lm else "0", nm.group(1) if nm else "0", tm.group(1), om.group(1) if om else "")
        prev = points.get(key, 0)
        if hits > prev or key not in points:
            points[key] = hits

    per_type = defaultdict(lambda: [0, 0])
    per_file = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    uncov_lines = defaultdict(list)

    for (fn, ln, col, tp, obj), hits in points.items():
        hit = int(hits > 0)
        per_type[tp][0] += hit
        per_type[tp][1] += 1
        per_file[fn][tp][0] += hit
        per_file[fn][tp][1] += 1
        if not hit and tp in ("line", "branch"):
            uncov_lines[fn].append((int(ln), tp, obj))

    def fmt(pair):
        h, tot = pair
        return f"{100.0*h/tot:.1f}% ({h}/{tot})" if tot else "N/A"

    lines = [
        "# Stage S2 Code Coverage Report (`c4e9cda`)",
        "",
        "- **Tool:** Verilator 5.055 `--coverage` merged across all 10 S2 cocotb suites via `verilator_coverage --write` + `--annotate`.",
        "- **Aggregation:** Deduplicated by unique RTL source point `(file, line, col, type, object)` across instances (`30` active modules in `src/`; `sram_bb.v`, `test/sram_model.v`, `tb_*.v`, and unused legacy files excluded).",
        "- **Targets:** Line ≥95%, Branch ≥90%, Toggle ≥90%.",
        "",
        "## Overall Summary",
        "",
        "| Metric | Covered | Total | % | Target | Status |",
        "| --- | ---: | ---: | ---: | :---: | :---: |",
    ]
    targets = {"line": 95.0, "branch": 90.0, "expr": 90.0, "toggle": 90.0}
    for tp in ("line", "branch", "expr", "toggle"):
        h, tot = per_type[tp]
        pct = (100.0 * h / tot) if tot else 0.0
        tgt = targets[tp]
        st = "PASS" if pct >= tgt else "BELOW TARGET"
        lines.append(f"| {tp} | {h} | {tot} | {pct:.1f}% | ≥{tgt:.0f}% | {st} |")

    lines += [
        "",
        "## Per-File Coverage (`30` Active `src/` Modules)",
        "",
        "| File | Line | Branch | Expr | Toggle |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for fn in ACTIVE_SRC:
        d = per_file[fn]
        lines.append(
            f"| `{fn}` | {fmt(d['line'])} | {fmt(d['branch'])} | {fmt(d['expr'])} | {fmt(d['toggle'])} |"
        )

    lines += [
        "",
        "## Suite Run Summary (Verilator `--coverage`)",
        "",
        "| Suite | rc | Result | Coverage File |",
        "| --- | ---: | --- | --- |",
    ]
    for s, rc, summ, dstat in suite_status:
        lines.append(f"| `{s}` | {rc} | {summ} | {dstat} |")

    (S2_REP / "coverage.md").write_text("\n".join(lines) + "\n")

    print("\n=== DEDUPLICATED COVERAGE SUMMARY (30 ACTIVE MODULES) ===")
    for tp in ("line", "branch", "expr", "toggle"):
        h, tot = per_type[tp]
        pct = (100.0 * h / tot) if tot else 0.0
        print(f"  {tp:8s}: {pct:5.1f}% ({h}/{tot})")

    print("\n=== TOP UNCOVERED LINE/BRANCH GAPS BY FILE ===")
    ranked = sorted(uncov_lines.items(), key=lambda kv: -len(kv[1]))
    for fn, items in ranked[:12]:
        uniq_ln = sorted(set(ln for ln, _, _ in items))
        print(f"  {fn:28s} ({len(items):3d} pts): lines {uniq_ln[:18]}{'...' if len(uniq_ln)>18 else ''}")

if __name__ == "__main__":
    main()
