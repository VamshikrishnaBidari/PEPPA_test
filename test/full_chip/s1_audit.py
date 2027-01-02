#!/usr/bin/env python3
import re, subprocess, sys, tempfile
from collections import Counter, defaultdict
from pathlib import Path

SIGN_DIR = Path(__file__).resolve().parent
REPO = SIGN_DIR.parent.parent
SRC = REPO / "src"
S1_DIR = SIGN_DIR / "reports" / "s1"
YOSYS_DIR = S1_DIR / "yosys"
S1_DIR.mkdir(parents=True, exist_ok=True)
YOSYS_DIR.mkdir(parents=True, exist_ok=True)

FROZEN_FILES = [
    "cg_cell.v", "clk_divider.v", "crc_engine.v", "decoder_v4.v",
    "frame_config_v4.v", "frame_lifecycle_v5.v", "frame_stream_v5.v",
    "gpio_pad_mux_v4.v", "host_spi_ctrl_v2.v", "instr_mem_v4.v",
    "irq_controller.v", "irq_event_capture.v", "irq_la_dual.v",
    "irq_recovery_fsm.v", "irq_regs.v", "irq_watchdog.v",
    "isa_extension_v4.v", "isr_v5.v", "la_capture.v", "la_regs.v",
    "la_top.v", "la_trigger.v", "osr_field_v5.v", "osr_v6.v",
    "p4_fifo_dual.v", "pc_control_v3.v", "phy_accel.v", "scratch_xy.v",
    "sequencer_phase3_12.v", "sram_bb.v", "tt_um_protocol_emulator.v",
]

TOPS = [
    "cg_cell", "clk_divider", "crc_engine", "decoder_v4",
    "frame_config_v4", "frame_lifecycle_v5", "frame_stream_v5",
    "gpio_pad_mux_v4", "host_spi_ctrl_v2", "instr_mem_v4",
    "irq_controller", "irq_event_capture", "irq_la_dual",
    "irq_recovery_fsm", "irq_regs", "irq_watchdog",
    "isa_extension_v4", "isr_v5", "la_capture", "la_regs",
    "la_top", "la_trigger", "osr_field_v5", "osr_v6",
    "p4_fifo_dual", "pc_control_v3", "phy_accel", "scratch_xy",
    "sequencer_phase3_12", "tt_um_protocol_emulator",
]

ALL_SRCS = [str(SRC / f) for f in FROZEN_FILES]

def scan_pragmas():
    print("=== 1. INLINE VERILATOR PRAGMAS IN FROZEN RTL ===")
    hits = []
    for fn in FROZEN_FILES:
        for i, line in enumerate((SRC / fn).read_text().splitlines(), 1):
            if "verilator" in line.lower() or "lint_off" in line.lower():
                hits.append(f"  src/{fn}:{i}: {line.strip()}")
    print("\n".join(hits) if hits else "  (none)")

def run_verilator_raw(use_vlt: bool):
    vlt = SIGN_DIR / "lint.vlt"
    mode = "WAIVED (lint.vlt)" if use_vlt else "UNWAIVED (-Wall, ZERO waivers)"
    print(f"\n=== 2. VERILATOR --lint-only -Wall [{mode}] ===")
    raw_log = []
    unique_warns = []
    seen = set()
    warn_counts = Counter()
    rc_summary = {}

    for top in TOPS:
        cmd = ["verilator", "--lint-only", "-Wall", "--top-module", top]
        if use_vlt and vlt.exists():
            cmd.append(str(vlt))
        cmd.extend(ALL_SRCS)
        r = subprocess.run(cmd, capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        raw_log.append(f"=== Verilator -Wall: {top} (rc={r.returncode}) ===\n{out}\n")
        wlines = [l for l in out.splitlines() if l.startswith("%Warning-") or l.startswith("%Error")]
        rc_summary[top] = (r.returncode, len(wlines))
        for wl in wlines:
            m = re.match(r'%(Warning-[A-Z0-9_]+|Error(?:-[A-Z0-9_]+)?):\s*(.+)', wl)
            tag = m.group(1) if m else "OTHER"
            warn_counts[tag] += 1
            key = (tag, re.sub(r'.*/src/', 'src/', wl))
            if key not in seen:
                seen.add(key)
                unique_warns.append((top, key[1]))

    log_name = "lint.log" if use_vlt else "lint_unwaived.log"
    (S1_DIR / log_name).write_text("\n".join(raw_log))

    clean = [t for t, (rc, nw) in rc_summary.items() if rc == 0 and nw == 0]
    dirty = [(t, rc, nw) for t, (rc, nw) in rc_summary.items() if rc != 0 or nw != 0]
    print(f"Tops clean: {len(clean)}/{len(TOPS)} | Tops with diagnostics: {len(dirty)}")
    for t, rc, nw in dirty:
        print(f"  {t:28s}: rc={rc} diagnostics={nw}")
    print("\nUnique warning/error lines (deduplicated across module runs):")
    for top, line in unique_warns:
        print(f"  [{top}] {line}")
    return len(dirty)

def run_yosys_synth():
    print("\n=== 3. YOSYS synth -flatten; check -assert (-DSYNTH_SG13CMOS5L + lgcp_1 blackbox) ===")
    lgcp_stub = "(* blackbox *) module sg13cmos5l_lgcp_1 (input wire CLK, input wire GATE, output wire GCLK); endmodule\n"
    failures = 0
    with tempfile.NamedTemporaryFile("w", suffix=".v", delete=False) as tf:
        tf.write(lgcp_stub)
        stub_path = tf.name

    try:
        for top in TOPS:
            ys = (
                f"read_verilog -DSYNTH_SG13CMOS5L {stub_path} {' '.join(ALL_SRCS)}; "
                f"synth -top {top} -flatten; "
                f"check -assert; "
                f"stat"
            )
            r = subprocess.run(["yosys", "-Q", "-p", ys], capture_output=True, text=True)
            full = r.stdout + "\n" + r.stderr
            (YOSYS_DIR / f"{top}.log").write_text(full)

            prob_m = re.search(r'Found and reported (\d+) problems\.', full)
            probs = prob_m.group(0) if prob_m else "NO_CHECK_LINE"

            # Extract cell counts from final stat block
            stat_blk = full.split("Printing statistics.")[-1]
            latches = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+\$_(?:DLATCH|LD)\S*', stat_blk, re.M))
            adffs = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+\$_DFF_[NP][NP][01]_', stat_blk, re.M))
            sdffs = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+\$_DFF_[NP]_', stat_blk, re.M))
            other_ff = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+\$_(?:SDFF|DFFE)\S*', stat_blk, re.M))
            icgs = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+sg13cmos5l_lgcp_1\b', stat_blk, re.M))
            srams = sum(int(m.group(1)) for m in re.finditer(r'^\s+(\d+)\s+RM_IHPSG13_1P_512x32_c2_bm_bist\b', stat_blk, re.M))

            ok = (r.returncode == 0) and (probs == "Found and reported 0 problems.") and (latches == 0)
            if not ok:
                failures += 1
            status = "PASS" if ok else "FAIL"
            print(f"  {top:26s} | {status} | {probs:30s} | asyncFF={adffs:4d} noRstFF={sdffs:4d} othFF={other_ff:3d} | latch={latches} | icg={icgs:2d} sram={srams}")
    finally:
        Path(stub_path).unlink(missing_ok=True)
    return failures

def audit_icg_reset_cdc_pins():
    print("\n=== 4. CLOCK-GATING (cg_cell) ENABLE AUDIT ===")
    for fn in FROZEN_FILES:
        lines = (SRC / fn).read_text().splitlines()
        for i, l in enumerate(lines, 1):
            if "cg_cell" in l and not l.lstrip().startswith("//") and "module cg_cell" not in l:
                snippet = " ".join(x.strip() for x in lines[i-1:min(i+2, len(lines))])
                print(f"  src/{fn}:{i}: {snippet}")

    print("\n=== 5. RESET & UN-RESET ALWAYS BLOCK AUDIT ===")
    for fn in FROZEN_FILES:
        lines = (SRC / fn).read_text().splitlines()
        for i, l in enumerate(lines, 1):
            if re.search(r'\balways\s*@\s*\(\s*posedge\b', l) and not l.lstrip().startswith("//"):
                has_async = ("negedge" in l) or ("posedge rst" in l)
                # Check next 5 lines for synchronous reset check
                body = " ".join(x.strip() for x in lines[i-1:min(i+4, len(lines))])
                has_sync = bool(re.search(r'!\s*(?:rst_n|reset_n|local_rst_n)', body))
                kind = "ASYNC_RST" if has_async else ("SYNC_RST" if has_sync else "NO_RESET")
                if kind != "ASYNC_RST" or "local_rst_n" in l or "reset_req_n" in l or "gclk" in l or "gc_" in l:
                    print(f"  [{kind:9s}] src/{fn}:{i}: {body[:120]}")

    print("\n=== 6. CDC & ASYNC_REG AUDIT ===")
    for fn in FROZEN_FILES:
        lines = (SRC / fn).read_text().splitlines()
        for i, l in enumerate(lines, 1):
            if any(k in l for k in ("ASYNC_REG", "sync", "local_rst_n", "reset_req_n")):
                if not l.lstrip().startswith("//") and re.search(r'(ASYNC_REG|reg\b|wire\b|assign\b)', l):
                    print(f"  src/{fn}:{i}: {l.strip()}")

    print("\n=== 7. TOP-LEVEL PIN AUDIT (src/tt_um_protocol_emulator.v) ===")
    lines = (SRC / "tt_um_protocol_emulator.v").read_text().splitlines()
    for i, l in enumerate(lines, 1):
        if re.search(r'\b(ui_in|uo_out|uio_in|uio_out|uio_oe|ena|rst_n|reset_n|reset_req_n)\b', l):
            if not l.lstrip().startswith("//"):
                print(f"  top:{i:3d}: {l.strip()}")

if __name__ == "__main__":
    use_vlt = "--waived" in sys.argv
    scan_pragmas()
    v_fail = run_verilator_raw(use_vlt)
    y_fail = run_yosys_synth()
    audit_icg_reset_cdc_pins()
    if use_vlt and (v_fail or y_fail):
        sys.exit(1)
