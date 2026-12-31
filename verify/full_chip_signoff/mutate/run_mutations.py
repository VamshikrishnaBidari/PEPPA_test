#!/usr/bin/env python3
"""Stage S4 adversarial mutation runner (S2 simulation + S3 formal combined).
Never modifies src/ in place: copies src/ into isolated temp directories per mutant.
"""
import concurrent.futures
import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MDIR = Path(__file__).resolve().parent
SIGN = MDIR.parent
REPO = SIGN.parent.parent
SRC = REPO / "src"
S4 = SIGN / "reports" / "s4"
S4.mkdir(parents=True, exist_ok=True)

JOBS = int(os.environ.get("S4_JOBS", "4"))
S2_TIMEOUT = int(os.environ.get("S4_S2_TIMEOUT", "90"))
S3_TIMEOUT = int(os.environ.get("S4_S3_TIMEOUT", "90"))
OSS_DIR = Path.home() / "oss-cad-suite"
ICARUS_BIN = str(OSS_DIR / "libexec")
VENV_DIR = REPO / ".venv"

def build_envs():
    base = {k: v for k, v in os.environ.items() if k not in (
        "MAKEFLAGS", "MFLAGS", "MAKELEVEL", "PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"
    )}
    # S3 (SymbiYosys): oss-cad-suite bundled Python 3.11, no .venv overrides
    env_s3 = base.copy()
    env_s3["PATH"] = f"{OSS_DIR / 'bin'}:{OSS_DIR / 'libexec'}:{base.get('PATH', '')}"
    ld = base.get("LD_LIBRARY_PATH", "")
    env_s3["LD_LIBRARY_PATH"] = f"{OSS_DIR / 'lib'}:{ld}" if ld else str(OSS_DIR / "lib")

    # S2 (Cocotb + Icarus): .venv Python 3.14 + oss-cad-suite lib/bin
    venv_py = str(VENV_DIR / "bin" / "python3")
    probe = subprocess.check_output(
        [venv_py, "-c",
         "import os, sys, sysconfig; "
         "paths=(sysconfig.get_path('stdlib'), sysconfig.get_config_var('DESTSHARED'), "
         "sysconfig.get_path('purelib'), sysconfig.get_path('platlib')); "
         "print(sys.base_prefix); "
         "print(os.pathsep.join(dict.fromkeys(p for p in paths if p)))"],
        env=base, text=True,
    ).splitlines()
    env_s2 = base.copy()
    env_s2["VIRTUAL_ENV"] = str(VENV_DIR)
    env_s2["PATH"] = f"{VENV_DIR / 'bin'}:{OSS_DIR / 'bin'}:{base.get('PATH', '')}"
    env_s2["LD_LIBRARY_PATH"] = env_s3["LD_LIBRARY_PATH"]
    env_s2["PYTHONHOME"] = probe[0].strip()
    env_s2["PYTHONPATH"] = probe[1].strip()
    return env_s2, env_s3

ENV_S2, ENV_S3 = build_envs()

# (id, file, s2_suite, s3_suite_or_None, category, description, old_str, new_str)
MUTANTS = [
    # --- crc_engine.v (4) ---
    ("M01", "crc_engine.v", "crc", None, "bit-order", "Swap reflected/non-reflected feedback tap",
     "wire feedback = bit_in ^ (reflected ? value[0] : value[msb_idx]);",
     "wire feedback = bit_in ^ (reflected ? value[msb_idx] : value[0]);"),
    ("M02", "crc_engine.v", "crc", None, "inverted", "Invert polynomial XOR feedback polarity",
     "wire [31:0] next_value = (shifted ^ (feedback ? polynomial : 32'd0)) & mask;",
     "wire [31:0] next_value = (shifted ^ (feedback ? 32'd0 : polynomial)) & mask;"),
    ("M03", "crc_engine.v", "crc", None, "bypass", "Bypass width mask on residue match_ok",
     "assign match_ok = ((value & mask) == (residue & mask));",
     "assign match_ok = (value == residue);"),
    ("M04", "crc_engine.v", "crc", None, "priority", "Lose seed_en priority on coincident step_en",
     "else if (seed_en)\n            value <= seed & mask;",
     "else if (seed_en && !step_en)\n            value <= seed & mask;"),

    # --- clk_divider.v (4) ---
    ("M05", "clk_divider.v", "clkdiv", "clk_divider", "bypass", "Bypass div_int==0 silence guard",
     "else if (!en || div_int == 16'd0) begin",
     "else if (!en) begin"),
    ("M06", "clk_divider.v", "clkdiv", "clk_divider", "boundary", "Suppress fire when acc==0 (breaks div=1)",
     "wire fire = !diff[ACC_W];",
     "wire fire = !diff[ACC_W] && (acc != {ACC_W{1'b0}});"),
    ("M07", "clk_divider.v", "clkdiv", "clk_divider", "arith", "Drop fractional remainder on tick fire",
     "acc  <= acc_sub;",
     "acc  <= {ACC_W{1'b0}};"),
    ("M08", "clk_divider.v", "clkdiv", "clk_divider", "reset", "Reset tick to 1 instead of 0",
     "if (!rst_n) begin\n            acc  <= {ACC_W{1'b0}};\n            tick <= 1'b0;",
     "if (!rst_n) begin\n            acc  <= {ACC_W{1'b0}};\n            tick <= 1'b1;"),

    # --- osr_v6.v (4) ---
    ("M09", "osr_v6.v", "shifters", "osr_v6", "boundary", "Off-by-one width clamp (31 instead of 32)",
     "wire [5:0] valid_load_width = load_width > WIDTH_COUNT ?\n                                  WIDTH_COUNT : load_width;",
     "wire [5:0] valid_load_width = load_width > WIDTH_COUNT ?\n                                  6'd31 : load_width;"),
    ("M10", "osr_v6.v", "shifters", "osr_v6", "bypass", "Bypass bits_left!=0 underflow guard on shift",
     "wire do_shift = !frame_clear && !load_en && shift_en && bits_left != 0;",
     "wire do_shift = !frame_clear && !load_en && shift_en;"),
    ("M11", "osr_v6.v", "shifters", "osr_v6", "bypass", "Bypass empty-zeroing of bit_out",
     "assign bit_out = bits_left != 0 &&\n                     ((dir_lsb && osr_reg[0]) || (dir_msb && osr_reg[WIDTH-1]));",
     "assign bit_out = ((dir_lsb && osr_reg[0]) || (dir_msb && osr_reg[WIDTH-1]));"),
    ("M12", "osr_v6.v", "shifters", "osr_v6", "off-by-one", "Decrement bits_left by 2 instead of 1",
     "else if (do_shift) bits_left <= bits_left - 6'd1;",
     "else if (do_shift) bits_left <= bits_left - 6'd2;"),

    # --- isr_v5.v (4) ---
    ("M13", "isr_v5.v", "shifters", "isr_v5", "bypass", "Bypass >32 saturation on load_width",
     "else if (do_load) bit_count <= load_width > WIDTH_COUNT ? WIDTH_COUNT : load_width;",
     "else if (do_load) bit_count <= load_width;"),
    ("M14", "isr_v5.v", "shifters", "isr_v5", "bypass", "Bypass >=32 saturation on multi_shift",
     "else if (do_multi) bit_count <= count_sum >= {1'b0, WIDTH_COUNT} ? WIDTH_COUNT : count_sum[5:0];",
     "else if (do_multi) bit_count <= count_sum[5:0];"),
    ("M15", "isr_v5.v", "shifters", "isr_v5", "bypass", "Bypass <32 saturation on serial shift count",
     "else if (do_serial && bit_count < WIDTH_COUNT) bit_count <= bit_count + 6'd1;",
     "else if (do_serial) bit_count <= bit_count + 6'd1;"),
    ("M16", "isr_v5.v", "shifters", "isr_v5", "off-by-one", "Off-by-one isr_full threshold at 31",
     "assign isr_full = bit_count == WIDTH_COUNT;",
     "assign isr_full = bit_count >= (WIDTH_COUNT - 6'd1);"),

    # --- frame_config_v4.v (4) ---
    ("M17", "frame_config_v4.v", "isa", "frame_config_v4", "bypass", "Bypass 0xFFFF append_start fallback to crc_end",
     "assign append_start = append_override == 16'hffff ? crc_end : append_override;",
     "assign append_start = append_override;"),
    ("M18", "frame_config_v4.v", "isa", "frame_config_v4", "inverted", "Invert dir_msb polarity on CSR 13 write",
     "dir_msb <= !data[0];",
     "dir_msb <= data[0];"),
    ("M19", "frame_config_v4.v", "isa", "frame_config_v4", "stuck", "Stuck div_int write to constant 1",
     "5'd14: div_int             <= data;",
     "5'd14: div_int             <= 16'd1;"),
    ("M20", "frame_config_v4.v", "isa", "frame_config_v4", "boundary", "Drop MSB of bus_trap_pc on CSR 23 write",
     "5'd23: bus_trap_pc         <= data[9:0];",
     "5'd23: bus_trap_pc         <= {1'b0, data[8:0]};"),

    # --- pc_control_v3.v (4) ---
    ("M21", "pc_control_v3.v", "isa", "pc_control_v3", "bypass", "Bypass !trap_pending block on instr_execute_en",
     "assign instr_execute_en = tick_ready && !instr_stall && !trap_pending;",
     "assign instr_execute_en = tick_ready && !instr_stall;"),
    ("M22", "pc_control_v3.v", "isa", "pc_control_v3", "priority", "Swap trap_pc0 and trap_pc1 vectors",
     "next_pc = trap_type ? trap_pc1 : trap_pc0;",
     "next_pc = trap_type ? trap_pc0 : trap_pc1;"),
    ("M23", "pc_control_v3.v", "isa", "pc_control_v3", "off-by-one", "Off-by-one wrap_top boundary (wrap_top-1)",
     "else if (pc == wrap_top) begin",
     "else if (pc == wrap_top - 5'd1) begin"),
    ("M24", "pc_control_v3.v", "isa", "pc_control_v3", "inverted", "Invert JMP PIN condition",
     "3'b110: jmp_taken = pin_in_sync;",
     "3'b110: jmp_taken = !pin_in_sync;"),

    # --- host_spi_ctrl_v2.v (5) ---
    ("M25", "host_spi_ctrl_v2.v", "spi", "host_spi_ctrl_v2", "bypass", "Bypass fixed-mode FIFO address validation",
     "wire wrong_fifo = shifted[15] ? shifted[14:8]!=7'h40 : shifted[14:8]!=7'h44;",
     "wire wrong_fifo = 1'b0;"),
    ("M26", "host_spi_ctrl_v2.v", "spi", "host_spi_ctrl_v2", "bypass", "Bypass increment-mode address wrap check",
     "if (bad_header || (mode==2'b10 && wraps)) begin",
     "if (bad_header) begin"),
    ("M27", "host_spi_ctrl_v2.v", "spi", "host_spi_ctrl_v2", "bypass", "Suppress truncated-frame spi_err code 3",
     "if (!bus_err && state != DONE && state != FAILED) begin",
     "if (1'b0) begin"),
    ("M28", "host_spi_ctrl_v2.v", "spi", "host_spi_ctrl_v2", "stuck", "Stuck increment burst address (no +1)",
     "if (mode==2'b10) bus_addr <= bus_addr + 1'b1;",
     "if (mode==2'b10) bus_addr <= bus_addr;"),
    ("M29", "host_spi_ctrl_v2.v", "spi", "host_spi_ctrl_v2", "bypass", "Bypass bus_err abort to FAILED state",
     "else if (bus_err || first_bit_late) begin",
     "else if (first_bit_late) begin"),

    # --- gpio_pad_mux_v4.v (4) ---
    ("M30", "gpio_pad_mux_v4.v", "gpio", None, "stuck", "Drop preset_strobe high-pin preset",
     "if (preset_strobe)\n                reg_out <= reg_out | preset_high;",
     "if (preset_strobe)\n                reg_out <= reg_out;"),
    ("M31", "gpio_pad_mux_v4.v", "gpio", None, "bypass", "Bypass open-drain drive-low protection",
     "assign pad_out = open_drain_en ? {NUM_PINS{1'b0}} : reg_out;",
     "assign pad_out = reg_out;"),
    ("M32", "gpio_pad_mux_v4.v", "gpio", None, "bypass", "Bypass JTAG aux pin conflict check",
     "if (!aux_route_ok)\n                    aux_claimed <= 1'b0;",
     "if (1'b0)\n                    aux_claimed <= 1'b0;"),
    ("M33", "gpio_pad_mux_v4.v", "gpio", None, "stuck", "Drop Finding A1 pin_written tracking",
     "pin_written_q[out_pin_idx] <= 1'b1;",
     "pin_written_q[out_pin_idx] <= 1'b0;"),

    # --- decoder_v4.v (3) ---
    ("M34", "decoder_v4.v", "isa", None, "off-by-one", "Off-by-one illegal WAIT IRQ operand (<=8)",
     "wait_en = (sub_op == 3'd4) ? (operand < 5'd8) : (operand < 5'd4);",
     "wait_en = (sub_op == 3'd4) ? (operand <= 5'd8) : (operand < 5'd4);"),
    ("M35", "decoder_v4.v", "isa", None, "bypass", "Bypass OUT PINS operand==1 guard",
     "3'b000: begin // OUT PINS, 1\n                        osr_shift_en = (operand == 5'd1);",
     "3'b000: begin // OUT PINS, 1\n                        osr_shift_en = 1'b1;"),
    ("M36", "decoder_v4.v", "isa", None, "stuck", "Drop IN .RPT sub_op decode",
     "in_is_rpt    = stream_instr || (sub_op == 3'b111);",
     "in_is_rpt    = stream_instr;"),

    # --- frame_lifecycle_v5.v (3) ---
    ("M37", "frame_lifecycle_v5.v", "isa", None, "stuck", "Suppress RX CRC mismatch result_status[4]",
     "result_status[4]<=!frame_tx && frame_crc && !crc_match;",
     "result_status[4]<=1'b0;"),
    ("M38", "frame_lifecycle_v5.v", "isa", None, "stuck", "Suppress PHY error result_status[5]",
     "result_status[5]<=phy_error;",
     "result_status[5]<=1'b0;"),
    ("M39", "frame_lifecycle_v5.v", "isa", None, "off-by-one", "Off-by-one frame_last boundary (length vs length-1)",
     "frame_last <= next_index==length-16'd1;",
     "frame_last <= next_index==length;"),

    # --- phy_accel.v (3) ---
    ("M40", "phy_accel.v", "isa", None, "off-by-one", "Off-by-one default bit-stuff limit (6 vs 5)",
     "wire [3:0] limit = (stuff_limit < 2) ? 4'd5 : stuff_limit;",
     "wire [3:0] limit = (stuff_limit < 2) ? 4'd6 : stuff_limit;"),
    ("M41", "phy_accel.v", "isa", None, "off-by-one", "Off-by-one needs_stuff trigger (> instead of >=)",
     "wire needs_stuff = stuff_en && !stuff_pending && (next_run >= limit);",
     "wire needs_stuff = stuff_en && !stuff_pending && (next_run > limit);"),
    ("M42", "phy_accel.v", "isa", None, "stuck", "Drop PHY error_sticky clear strobe",
     "if (error_clear) error_sticky <= 0;",
     "if (1'b0) error_sticky <= 0;"),

    # --- p4_fifo_dual.v: FIFO + ARBITER + ENGINE ISOLATION (6) ---
    ("M43", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "arbiter", "Stuck urgent arbiter turn on E0 (fairness fault)",
     "if (!urg_eng_turn) begin",
     "if (1'b1) begin"),
    ("M44", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "arbiter", "Off-by-one round-robin modulo wrap (>6 vs >=6)",
     "rr_mod = (rr_sum >= 4'd6) ? (rr_sum - 4'd6) : rr_sum;",
     "rr_mod = (rr_sum > 4'd6) ? (rr_sum - 4'd6) : rr_sum;"),
    ("M45", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "isolation", "E1 RX write clobbers E0 SRAM bank (addr[8]=0)",
     "g_wr1 ? {1'b1, 1'b1, w_meta1, rstore1[5:0]} :",
     "g_wr1 ? {1'b0, 1'b1, w_meta1, rstore1[5:0]} :"),
    ("M46", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "rollback", "Drop E0 atomic RX rollback pointer rewind",
     "if (rb0) begin rw0 <= pub0; marked0 <= 0; end",
     "if (rb0) begin marked0 <= 0; end"),
    ("M47", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "boundary", "Bypass E0 TX capacity-full overflow guard",
     "assign tx_full0 = t_busy0 || (tw0 == {~tr0[TW], tr0[TW-1:0]});",
     "assign tx_full0 = t_busy0;"),
    ("M48", "p4_fifo_dual.v", "fifo", "p4_fifo_dual", "arbiter", "Drop E1 RX write grant in arbiter",
     "else if (wr_rx0 || wr_rx1) begin",
     "else if (wr_rx0) begin"),

    # --- irq_la_dual.v: DUAL-ENGINE ISOLATION & ROUTING (4) ---
    ("M49", "irq_la_dual.v", "irq_la_dual", "irq_la_dual", "isolation", "E1 IRQ CSR writes leak into E0 (drop ~csr_eng)",
     "wire irq_sel0 = csr_sel & ~csr_addr[4] & ~csr_eng;",
     "wire irq_sel0 = csr_sel & ~csr_addr[4];"),
    ("M50", "irq_la_dual.v", "irq_la_dual", "irq_la_dual", "isolation", "Shared LA event leaks to E0 when watching E1",
     ".la_event(la_eng_sel ? 1'b0 : la_event), .la_fault_trig_out(la_fault_trig0), .irq_out(irq_out0)",
     ".la_event(la_event), .la_fault_trig_out(la_fault_trig0), .irq_out(irq_out0)"),
    ("M51", "irq_la_dual.v", "irq_la_dual", "irq_la_dual", "isolation", "LA fault_trigger mux stuck on E0",
     ".fault_trigger(la_eng_sel ? la_fault_trig1 : la_fault_trig0),",
     ".fault_trigger(la_fault_trig0),"),
    ("M52", "irq_la_dual.v", "irq_la_dual", "irq_la_dual", "bypass", "Bypass E1 IRQ CSR write-allow gate",
     ".csr_wr_en(irq_sel1 & csr_wr_en & csr_wr_allow1),",
     ".csr_wr_en(irq_sel1 & csr_wr_en),"),

    # --- tt_um_protocol_emulator.v: TOP-LEVEL ISOLATION & PIN SAFETY (4) ---
    ("M53", "tt_um_protocol_emulator.v", "top_integ", "top_reset_iso", "isolation", "Bypass armed1 gate on E1 GPIO OE",
     "poe1 & (~odmask1 | (~pout1 & pwrit1)) & {4{ena & rst_n & reset_n & armed1}},",
     "poe1 & (~odmask1 | (~pout1 & pwrit1)) & {4{ena & rst_n & reset_n}},"),
    ("M54", "tt_um_protocol_emulator.v", "top_integ", "top_reset_iso", "stuck", "Break E0->E1 Sync-IRQ cross-trigger",
     ".irq_ext_set(sync_irq_en ? irq_pulse0 : 4'd0),",
     ".irq_ext_set(4'd0),"),
    ("M55", "tt_um_protocol_emulator.v", "top_integ", "top_reset_iso", "pin-safety", "Bypass ~ui_in[0] CS_N gate on QSPI DO",
     "spi_io_out & {4{spi_io_oe & ~ui_in[0] & ena & reset_n}},",
     "spi_io_out & {4{spi_io_oe & ena & reset_n}},"),
    ("M56", "tt_um_protocol_emulator.v", "top_integ", "top_reset_iso", "isolation", "E0 CSR writes leak into E1 at top level",
     "wire wr1 = wr &&  bus_eng && !la_sel && !global_sel;",
     "wire wr1 = wr && !la_sel && !global_sel;"),
]

def run_cmd(cmd, cwd, timeout_s, env=None):
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True, env=env,
    )
    try:
        out, _ = proc.communicate(timeout=timeout_s)
        return proc.returncode, out, False
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, _ = proc.communicate()
        return -9, (out or "") + f"\nTIMEOUT({timeout_s}s)\n", True

def run_s2(suite, mut_src_dir, work_dir, dump_on_fail=False):
    bdir = work_dir / "s2_build"
    rxml = work_dir / "s2_results.xml"
    cmd = [
        "make", "-C", str(SIGN / "sim" / suite),
        "SIM=icarus",
        f"ICARUS_BIN_DIR={ICARUS_BIN}",
        f"SRC_DIR={mut_src_dir}",
        f"SIM_BUILD={bdir}",
        f"COCOTB_RESULTS_FILE={rxml}",
    ]
    rc, out, to = run_cmd(cmd, REPO, S2_TIMEOUT, env=ENV_S2)
    if to:
        return "KILLED", "s2_timeout"
    m = re.search(r"TESTS=(\d+)\s+PASS=(\d+)\s+FAIL=(\d+)", out)
    if rc == 0 and m and int(m.group(3)) == 0:
        return "SURVIVED", f"0/{m.group(1)}_failed"
    if m and int(m.group(3)) > 0:
        fm = re.search(r"(\S+)\s+failed", out)
        fname = fm.group(1).split(".")[-1][:36] if fm else "assert"
        return "KILLED", f"{m.group(3)}/{m.group(1)}_fail({fname})"
    if dump_on_fail:
        print("\n".join(out.splitlines()[-15:]), flush=True)
    return "KILLED", f"sim_err(rc={rc})"

def run_s3(s3_suite, mut_src_dir, work_dir):
    if not s3_suite:
        return "N/A", "not_in_s3"
    fsrc = SIGN / "formal"
    ftmp = work_dir / "formal"
    ftmp.mkdir(parents=True, exist_ok=True)
    # Copy wrappers and rewrite ../../../src -> mut_src_dir in the .sby file
    for f in fsrc.glob("fv_*"):
        shutil.copy2(f, ftmp / f.name)
    sby_orig = (fsrc / f"{s3_suite}.sby").read_text()
    sby_mut = sby_orig.replace("../../../src", str(mut_src_dir))
    sby_file = ftmp / f"{s3_suite}.sby"
    sby_file.write_text(sby_mut)

    # Check tasks available in .sby: run bmc first (catches state/model bugs fast), then prove if present
    tasks = []
    if re.search(r"^bmc\b", sby_orig, re.M):
        tasks.append("bmc")
    if re.search(r"^prove\b", sby_orig, re.M):
        tasks.append("prove")

    for t in tasks:
        rc, out, to = run_cmd(["sby", "-f", "-d", str(work_dir / f"s3_{t}"), str(sby_file), t], ftmp, S3_TIMEOUT, env=ENV_S3)
        if to:
            return "SURVIVED", f"s3_{t}_timeout"
        if rc != 0:
            if "Assert failed" in out or "failed assertion" in out:
                return "KILLED", f"{t}_cex"
            return "KILLED", f"{t}_rc{rc}"
    return "SURVIVED", "all_formal_pass"

def eval_mutant(m):
    mid, fname, s2_suite, s3_suite, cat, desc, old, new = m
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix=f"s4_{mid}_") as td:
        tdir = Path(td)
        msrc = tdir / "src"
        shutil.copytree(SRC, msrc)
        target = msrc / fname
        orig = target.read_text()
        assert orig.count(old) == 1, f"{mid}: expected 1 match in {fname}, found {orig.count(old)}"
        target.write_text(orig.replace(old, new, 1))

        s2_st, s2_det = run_s2(s2_suite, msrc, tdir)
        s3_st, s3_det = run_s3(s3_suite, msrc, tdir)
        comb = "KILLED" if (s2_st == "KILLED" or s3_st == "KILLED") else "SURVIVED"
        dt = time.monotonic() - t0
        return {
            "id": mid, "file": fname, "category": cat, "desc": desc,
            "s2_suite": s2_suite, "s2_status": s2_st, "s2_detail": s2_det,
            "s3_suite": s3_suite or "-", "s3_status": s3_st, "s3_detail": s3_det,
            "combined": comb, "secs": round(dt, 2),
        }

def main():
    # 1. Pre-validate every mutant anchor uniquely against frozen src/
    bad = []
    for m in MUTANTS:
        mid, fname, _, _, _, _, old, _ = m
        c = (SRC / fname).read_text().count(old)
        if c != 1:
            bad.append((mid, fname, c, old[:60]))
    if bad:
        print("FATAL: Mutant anchor mismatch before run:")
        for b in bad:
            print(" ", b)
        sys.exit(2)
    print(f"S4 PRECHECK: All {len(MUTANTS)} mutant anchors verified uniquely against frozen src/ (src/ will not be modified).", flush=True)

    # 2. Verify clean baseline M00 on unique S2 suites
    suites = sorted({m[2] for m in MUTANTS})
    with tempfile.TemporaryDirectory(prefix="s4_M00_") as td:
        tdir = Path(td)
        msrc = tdir / "src"
        shutil.copytree(SRC, msrc)
        for s in suites:
            st, det = run_s2(s, msrc, tdir / s, dump_on_fail=True)
            if st != "SURVIVED":
                print(f"FATAL: Clean baseline M00 failed on sim/{s}: {st} ({det})")
                sys.exit(2)
    print(f"S4 BASELINE (M00 unmutated): PASS across all {len(suites)} S2 suites ({', '.join(suites)})", flush=True)

    # 3. Execute all 56 mutants in parallel
    t_all = time.monotonic()
    results_map = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=JOBS) as ex:
        futs = {ex.submit(eval_mutant, m): m[0] for m in MUTANTS}
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            results_map[r["id"]] = r
            print(
                f"S4 {r['id']} {r['file']:26s} | S2:{r['s2_status']:8s} ({r['s2_detail']:34s}) | "
                f"S3:{r['s3_status']:8s} ({r['s3_detail']:15s}) => {r['combined']} ({r['secs']:.1f}s)",
                flush=True,
            )

    rows = [results_map[m[0]] for m in MUTANTS]
    total = len(rows)
    s2_k = sum(1 for r in rows if r["s2_status"] == "KILLED")
    s3_in = [r for r in rows if r["s3_status"] != "N/A"]
    s3_k = sum(1 for r in s3_in if r["s3_status"] == "KILLED")
    comb_k = sum(1 for r in rows if r["combined"] == "KILLED")
    surv = [r for r in rows if r["combined"] == "SURVIVED"]

    # Write CSV
    with (S4 / "mutations.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Write Markdown summary
    md = [
        "# Stage S4 Adversarial Mutation Testing Summary (`c4e9cda`)",
        "",
        f"- **Total Mutants:** {total} single-fault mutants across 14 modules (incl. arbiter & dual-engine isolation).",
        f"- **S2 Simulation Kill Score:** **{s2_k}/{total} ({100.0*s2_k/total:.1f}%)**",
        f"- **S3 Formal Kill Score (in-scope modules):** **{s3_k}/{len(s3_in)} ({100.0*s3_k/len(s3_in):.1f}%)**",
        f"- **Combined S2 + S3 Kill Score:** **{comb_k}/{total} ({100.0*comb_k/total:.1f}%)**",
        f"- **Total Elapsed Time:** {time.monotonic() - t_all:.1f}s (`S4_JOBS={JOBS}`)",
        "",
        "| ID | File | Category | S2 | S3 | Combined | Description |",
        "| --- | --- | --- | :---: | :---: | :---: | --- |",
    ]
    for r in rows:
        md.append(
            f"| {r['id']} | `{r['file']}` | {r['category']} | {r['s2_status']} (`{r['s2_detail']}`) | "
            f"{r['s3_status']} (`{r['s3_detail']}`) | **{r['combined']}** | {r['desc']} |"
        )
    if surv:
        md += ["", "## Surviving Mutants Requiring Closure or Equivalence Proof", ""]
        for r in surv:
            md.append(f"- **{r['id']} (`{r['file']}`, {r['category']}):** {r['desc']}")
    (S4 / "mutation_summary.md").write_text("\n".join(md) + "\n")

    print("\n=== STAGE S4 MUTATION SCOREBOARD ===")
    print(f"  S2 Simulation : {s2_k}/{total} ({100.0*s2_k/total:.1f}%)")
    print(f"  S3 Formal     : {s3_k}/{len(s3_in)} ({100.0*s3_k/len(s3_in):.1f}%) [in-scope]")
    print(f"  Combined S2+S3: {comb_k}/{total} ({100.0*comb_k/total:.1f}%)")
    if surv:
        print(f"\nSURVIVORS ({len(surv)}):")
        for r in surv:
            print(f"  {r['id']} {r['file']:26s} [{r['category']:10s}] {r['desc']}")
        sys.exit(1)
    print("\nS4 MUTATION: OK (100% KILLED)")

if __name__ == "__main__":
    main()
