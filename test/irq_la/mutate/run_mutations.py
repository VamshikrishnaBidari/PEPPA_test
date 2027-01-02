#!/usr/bin/env python3
"""S4 Mutation Testing runner for the 10 IRQ/LA RTL modules (S2 sim + S3 formal)."""
import csv
import os
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

SIGN_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SIGN_DIR.parents[1]
SRC_DIR = REPO_ROOT / "src"
SIM_DIR = SIGN_DIR / "sim"
FORMAL_DIR = SIGN_DIR / "formal"
REPORTS_S4 = SIGN_DIR / "reports" / "s4"
REPORTS_S4.mkdir(parents=True, exist_ok=True)

RTL_FILES = [
    "cg_cell.v", "irq_interface.v", "irq_controller.v", "irq_regs.v",
    "irq_event_capture.v", "irq_recovery_fsm.v", "irq_watchdog.v",
    "la_top.v", "la_regs.v", "la_capture.v", "la_trigger.v",
]

FORMAL_DEPTHS = {
    "irq_watchdog": (12, 16),
    "la_trigger": (10, 12),
    "la_capture": (12, 16),
    "irq_event_capture": (12, 16),
    "irq_recovery_fsm": (12, 20),
}

# (id, file, req_id, description, old_code, new_code)
MUTANTS = [
    # irq_interface.v (3)
    ("M01", "irq_interface.v", "REQ-IRQ-001", "Invert IRQ/LA CSR bank decode bit [4]",
     "wire irq_sel = csr_sel & ~csr_addr[4];",
     "wire irq_sel = csr_sel &  csr_addr[4];"),
    ("M02", "irq_interface.v", "REQ-LA-009", "Suppress CSR write-error pulse (stuck 0)",
     "csr_err <= csr_sel & csr_wr_en & (csr_addr[4] ? la_werr : irq_werr);",
     "csr_err <= 1'b0;"),
    ("M03", "irq_interface.v", "REQ-IRQ-001", "Swap IRQ and LA CSR readback mux",
     "if (csr_sel & csr_rd_en) csr_rdata <= csr_addr[4] ? la_rd : irq_rd;",
     "if (csr_sel & csr_rd_en) csr_rdata <= csr_addr[4] ? irq_rd : la_rd;"),

    # irq_controller.v (4)
    ("M04", "irq_controller.v", "REQ-IRQ-005", "Off-by-one TX watermark hysteresis release (> to >=)",
     "else if ({1'b0, tx_fifo_count} > tx_rel)         tx_low <= 1'b0;",
     "else if ({1'b0, tx_fifo_count} >= tx_rel)        tx_low <= 1'b0;"),
    ("M05", "irq_controller.v", "REQ-IRQ-005", "Disable RX threshold==0 disable guard",
     "if (rx_thr[8:0] == 9'd0)                         rx_high <= 1'b0;",
     "if (1'b0)                                        rx_high <= 1'b0;"),
    ("M06", "irq_controller.v", "REQ-IRQ-012", "Bypass disarm gating on seq_en_gated",
     "assign seq_en_gated    = host_seq_en & ~disarm_any;",
     "assign seq_en_gated    = host_seq_en;"),
    ("M07", "irq_controller.v", "REQ-IRQ-002", "Bypass IRQ enable mask (pending = raw)",
     "assign pending = raw & mask;",
     "assign pending = raw;"),

    # irq_regs.v (3)
    ("M08", "irq_regs.v", "REQ-LA-009", "Omit read-only write error for 0x28 (IRQ_FAULT_DETAIL)",
     "assign wr_err = (wr_addr == 4'h0) || (wr_addr == 4'h2) || (wr_addr == 4'h8) || (wr_addr == 4'hB);",
     "assign wr_err = (wr_addr == 4'h0) || (wr_addr == 4'h2) || (wr_addr == 4'hB);"),
    ("M09", "irq_regs.v", "REQ-IRQ-009", "Corrupt watchdog ignore-mask reset default (0xC0 -> 0x00)",
     "wd_enable <= 1'b0; wd_ignore <= 8'hC0; manual_disarm <= 1'b0;",
     "wd_enable <= 1'b0; wd_ignore <= 8'h00; manual_disarm <= 1'b0;"),
    ("M10", "irq_regs.v", "REQ-IRQ-012", "Wrong bit decode for cmd_release (bit 4 -> bit 3)",
     "cmd_release   <= wr_data[4];",
     "cmd_release   <= wr_data[3];"),

    # irq_watchdog.v (4) [formal]
    ("M11", "irq_watchdog.v", "REQ-IRQ-010", "Drop dependent stall-flag normalization on bits [5:4]",
     "(|stall_flags[7:6]) ? 2'b00 : stall_flags[5:4],",
     "stall_flags[5:4],"),
    ("M12", "irq_watchdog.v", "REQ-IRQ-009", "Remove limit==0 watchdog disable check",
     "wire active    = enable && (limit != 12'd0) && running;",
     "wire active    = enable && running;"),
    ("M13", "irq_watchdog.v", "REQ-IRQ-011", "Count wall-clock cycles instead of engine tick",
     "end else if (tick && !tripped) begin",
     "end else if (!tripped) begin"),
    ("M14", "irq_watchdog.v", "REQ-IRQ-011", "Off-by-one watchdog trip comparator (>= to >)",
     "if (cnt + 12'd1 >= limit) begin",
     "if (cnt + 12'd1 > limit) begin"),

    # irq_event_capture.v (4) [formal]
    ("M15", "irq_event_capture.v", "REQ-IRQ-003", "Stop masking CRC bit [4] on aborted frames",
     "wire [5:0]  status_eff = {result_status[5], result_status[4] & ~abort_bits, result_status[3:0]};",
     "wire [5:0]  status_eff = result_status;"),
    ("M16", "irq_event_capture.v", "REQ-IRQ-003", "Disable self-abort suppression during fsm_disarm",
     "wire        self_abort = fsm_disarm && (status_eff == 6'b001000);",
     "wire        self_abort = 1'b0;"),
    ("M17", "irq_event_capture.v", "REQ-IRQ-013", "Disable Tier-1 abort promotion to Tier-2",
     "(policy == 2'd1 && (abort_bits || frame_fault)) ? 2'd2 : policy;",
     "policy;"),
    ("M18", "irq_event_capture.v", "REQ-IRQ-003", "Flip W1C priority on st_ff (clear overrides simultaneous fault)",
     "st_ff   <= (st_ff   & ~clr_pending[9])  | ff_rise | res_fault | wd_timeout;",
     "st_ff   <= (st_ff | ff_rise | res_fault | wd_timeout) & ~clr_pending[9];"),

    # irq_recovery_fsm.v (5) [formal]
    ("M19", "irq_recovery_fsm.v", "REQ-IRQ-020", "Break grant-wins-over-timeout tie-break on timeout edge",
     "wire       fail      = wait_state && (state == state_d) && timed_out && !granted;",
     "wire       fail      = wait_state && (state == state_d) && timed_out;"),
    ("M20", "irq_recovery_fsm.v", "REQ-IRQ-013", "Allow config fault to auto-restart (M_LOCK -> M_RESTART)",
     "mode <= M_LOCK; disarm <= 1'b1; state <= S_DISARM;",
     "mode <= M_RESTART; disarm <= 1'b1; state <= S_DISARM;"),
    ("M21", "irq_recovery_fsm.v", "REQ-IRQ-007", "Ignore retry_exhausted lockout on Tier-2",
     "mode <= retry_exhausted ? M_LOCK : M_RESTART;",
     "mode <= M_RESTART;"),
    ("M22", "irq_recovery_fsm.v", "REQ-IRQ-015", "Skip Tier-1 RX rollback (jump straight to S_T1_ACK)",
     "state <= S_T1_RB;",
     "state <= S_T1_ACK;"),
    ("M23", "irq_recovery_fsm.v", "REQ-IRQ-014", "Auto-exit S_HOLD without waiting for cmd_release",
     "if (cmd_release) begin",
     "if (1'b1) begin"),

    # la_top.v (2)
    ("M24", "la_top.v", "REQ-LA-005", "Bypass aux-source mux in la_top (always vec_n)",
     "else if (arm || armed) vec_q <= use_aux ? aux_in : vec_n;",
     "else if (arm || armed) vec_q <= vec_n;"),
    ("M25", "la_top.v", "REQ-LA-006", "Keep la_trig_out asserted after DONE",
     "if (!rst_n) trig_out_q <= 1'b0; else trig_out_q <= triggered & ~done;",
     "if (!rst_n) trig_out_q <= 1'b0; else trig_out_q <= triggered;"),

    # la_regs.v (2)
    ("M26", "la_regs.v", "REQ-LA-009", "Omit write error on reserved LA offsets (>= 0x38)",
     "assign wr_err = (wr_addr == 4'h1) || (wr_addr == 4'h6) || (wr_addr == 4'h7) || (wr_addr >= 4'h8);",
     "assign wr_err = (wr_addr == 4'h1) || (wr_addr == 4'h6) || (wr_addr == 4'h7);"),
    ("M27", "la_regs.v", "REQ-LA-007", "Disable LA_DATA_HI read auto-increment",
     "end else if (hi_done && auto_inc) begin",
     "end else if (1'b0) begin"),

    # la_trigger.v (3) [formal]
    ("M28", "la_trigger.v", "REQ-LA-002", "Ignore half_sel upper-half compare selection",
     "wire [15:0] sel   = half_sel ? vec[31:16] : vec[15:0];",
     "wire [15:0] sel   = vec[15:0];"),
    ("M29", "la_trigger.v", "REQ-LA-010", "Allow zero trigger mask to match",
     "wire        match = (mask != 16'd0) && (((sel ^ value) & mask) == 16'd0);",
     "wire        match = (((sel ^ value) & mask) == 16'd0);"),
    ("M30", "la_trigger.v", "REQ-LA-002", "Ignore edge_mode (always level-triggered)",
     "wire        cond  = edge_mode ? (match & ~match_d) : match;",
     "wire        cond  = match;"),

    # la_capture.v (3) [formal]
    ("M31", "la_capture.v", "REQ-LA-008", "Remove post_count clamp to DEPTH - 1",
     "wire [7:0]  post_clamped = (post_count > (DEPTH - 1)) ? (DEPTH - 1) : post_count;",
     "wire [7:0]  post_clamped = post_count;"),
    ("M32", "la_capture.v", "REQ-LA-003", "Return raw ring entry instead of 0 when rd_index >= count",
     "assign rd_data = (rd_index < count) ? mem[rd_phys] : 32'd0;",
     "assign rd_data = mem[rd_phys];"),
    ("M33", "la_capture.v", "REQ-LA-008", "Off-by-one post-trigger stop condition (post_left == 1 -> 0)",
     "if (post_left == 8'd1) begin state <= S_DONE; la_event <= 1'b1; end",
     "if (post_left == 8'd0) begin state <= S_DONE; la_event <= 1'b1; end"),
]


def make_envs():
    """Separate envs so Cocotb gets .venv Python vars while SBY keeps native OSS CAD env."""
    base = os.environ.copy()
    s3_env = base.copy()
    s3_env.pop("PYTHONHOME", None)
    s3_env.pop("PYTHONPATH", None)

    sim_env = base.copy()
    oss_lib = os.path.expanduser("~/oss-cad-suite/lib")
    cur_ld = sim_env.get("LD_LIBRARY_PATH", "")
    sim_env["LD_LIBRARY_PATH"] = f"{oss_lib}:{cur_ld}" if cur_ld else oss_lib
    sim_env["PYTHONHOME"] = sys.base_prefix
    paths = (
        sysconfig.get_path("stdlib"),
        sysconfig.get_config_var("DESTSHARED"),
        sysconfig.get_path("purelib"),
        sysconfig.get_path("platlib"),
    )
    sim_env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(p for p in paths if p))
    return sim_env, s3_env


def run_cmd(cmd, cwd=None, env=None, timeout=12):
    """Run cmd in its own session and kill the entire process group on timeout."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out, err, False
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
        proc.wait()
        return -9, "", "", True


def run_s2(rtl_dir: Path, build_dir: Path, xml_path: Path, sim_env: dict):
    """Run the 17-test S2 irq_interface suite against rtl_dir."""
    icarus_bin = os.path.expanduser("~/oss-cad-suite/libexec")
    cmd = [
        "make", "-C", str(SIM_DIR),
        "SIM=icarus",
        f"ICARUS_BIN_DIR={icarus_bin}",
        f"RTL_DIR={rtl_dir}",
        f"SIM_BUILD={build_dir}",
        f"COCOTB_RESULTS_FILE={xml_path}",
    ]
    rc, _, _, timed_out = run_cmd(cmd, env=sim_env, timeout=12)
    if timed_out:
        return "KILLED", "timeout(12s)"

    if not xml_path.is_file():
        return "ERROR", f"no_xml(rc={rc})"

    tree = ET.parse(xml_path)
    failed_tests = []
    total = 0
    for tc in tree.findall(".//testcase"):
        total += 1
        if tc.find("failure") is not None or tc.find("error") is not None:
            failed_tests.append(tc.attrib.get("name", "unknown"))

    if total == 0:
        return "ERROR", "0_tests_run"
    if failed_tests:
        return "KILLED", f"{len(failed_tests)}/{total} failed ({failed_tests[0]})"
    if rc != 0:
        return "ERROR", f"rc={rc}_no_xml_fail"
    return "SURVIVED", f"0/{total} failed"


def run_s3(mod: str, rtl_file: Path, work_root: Path, s3_env: dict):
    """Run S3 bmc first (fast CEX), then prove against mutated rtl_file."""
    pdepth, bdepth = FORMAL_DEPTHS[mod]
    sby_dir = work_root / f"sby_{mod}"
    sby_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(rtl_file, sby_dir / f"{mod}.v")
    shutil.copy2(FORMAL_DIR / f"fv_{mod}.v", sby_dir / f"fv_{mod}.v")
    sby_path = sby_dir / f"{mod}.sby"
    sby_path.write_text(
        f"[tasks]\nbmc\nprove\n\n"
        f"[options]\nbmc: mode bmc\nbmc: depth {bdepth}\n"
        f"prove: mode prove\nprove: depth {pdepth}\n\n"
        f"[engines]\nsmtbmc yices\n\n"
        f"[script]\nbmc: read -formal -DBMC {mod}.v fv_{mod}.v\n"
        f"prove: read -formal {mod}.v fv_{mod}.v\n"
        f"prep -top fv_{mod} -flatten\n\n"
        f"[files]\n{mod}.v\nfv_{mod}.v\n"
    )
    for task in ("bmc", "prove"):
        rc, _, _, timed_out = run_cmd(
            ["sby", "-f", "-d", str(sby_dir / f"run_{task}"), str(sby_path), task],
            cwd=sby_dir, env=s3_env, timeout=15,
        )
        if timed_out:
            return "TIMEOUT", f"{task}_timeout(15s)"
        if rc == 2:
            return "KILLED", f"{task}_cex"
        if rc != 0:
            return "ERROR", f"{task}_rc={rc}"
    return "SURVIVED", "bmc+prove_passed"


def main():
    t_start = time.monotonic()
    sim_env, s3_env = make_envs()

    with tempfile.TemporaryDirectory(prefix="irq_la_mut_") as tmp:
        tmp_path = Path(tmp)
        base_rtl = tmp_path / "base_rtl"
        base_rtl.mkdir()
        for fname in RTL_FILES:
            src = SRC_DIR / fname
            shutil.copy2(src if src.exists() else REPO_ROOT / "extra" / "rtl" / fname, base_rtl / fname)

        st0, det0 = run_s2(base_rtl, tmp_path / "base_build", tmp_path / "base_results.xml", sim_env)
        if st0 != "SURVIVED":
            print(f"S4 BASELINE ERROR: unmutated RTL did not pass S2 ({st0}: {det0})", flush=True)
            sys.exit(1)
        print(f"S4 BASELINE (M00 unmutated) : PASS ({det0})", flush=True)

        rows = []
        errors = 0
        for mid, fname, req_id, desc, old, new in MUTANTS:
            mod = fname[:-2]
            m_rtl = tmp_path / f"{mid}_rtl"
            shutil.copytree(base_rtl, m_rtl)
            target = m_rtl / fname
            src_text = target.read_text()
            cnt = src_text.count(old)
            if cnt != 1:
                print(f"S4 {mid} PATCH ERROR: expected 1 occurrence in {fname}, found {cnt}", flush=True)
                errors += 1
                continue
            target.write_text(src_text.replace(old, new, 1))

            s2_st, s2_det = run_s2(m_rtl, tmp_path / f"{mid}_build", tmp_path / f"{mid}_results.xml", sim_env)
            if s2_st == "ERROR":
                errors += 1

            if mod in FORMAL_DEPTHS:
                s3_st, s3_det = run_s3(mod, target, tmp_path / f"{mid}_s3", s3_env)
                if s3_st == "ERROR":
                    errors += 1
            else:
                s3_st, s3_det = "N/A", "not_in_s3_scope"

            combined = "KILLED" if ("KILLED" in (s2_st, s3_st)) else (
                "ERROR" if ("ERROR" in (s2_st, s3_st)) else "SURVIVED"
            )
            print(
                f"S4 {mid} {fname:20s} | S2:{s2_st:8s} ({s2_det:42s}) | S3:{s3_st:8s} ({s3_det:16s}) => {combined}",
                flush=True,
            )
            rows.append({
                "mutant_id": mid,
                "module": mod,
                "file": fname,
                "requirement_id": req_id,
                "description": desc,
                "s2_status": s2_st,
                "s2_detail": s2_det,
                "s3_status": s3_st,
                "s3_detail": s3_det,
                "combined_status": combined,
            })

    elapsed = time.monotonic() - t_start
    total = len(rows)
    s2_killed = sum(1 for r in rows if r["s2_status"] == "KILLED")
    s3_scoped = [r for r in rows if r["s3_status"] != "N/A"]
    s3_killed = sum(1 for r in s3_scoped if r["s3_status"] == "KILLED")
    comb_killed = sum(1 for r in rows if r["combined_status"] == "KILLED")
    survivors = [r for r in rows if r["combined_status"] == "SURVIVED"]
    s2_only_survivors = [r for r in rows if r["s2_status"] == "SURVIVED" and r["s3_status"] == "KILLED"]

    with (REPORTS_S4 / "mutations.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    md = [
        "# S4 Mutation Testing Summary",
        "",
        f"Injected **{total} single-fault RTL mutants** across all 10 IRQ/LA modules in isolated temporary workspaces (`src/` untouched; unmutated baseline `M00` verified 17/17 PASS first). Runtime: {elapsed:.1f}s.",
        "",
        "## Scoreboard",
        "",
        "| Suite | Mutants Tested | Killed | Survived | Score |",
        "|---|---:|---:|---:|---:|",
        f"| S2 Directed Simulation (`test_irq_la`, 17 tests) | {total} | {s2_killed} | {total - s2_killed} | **{100.0 * s2_killed / total:.1f}%** |",
        f"| S3 Formal (`bmc` + `prove`, 5 core modules) | {len(s3_scoped)} | {s3_killed} | {len(s3_scoped) - s3_killed} | **{100.0 * s3_killed / len(s3_scoped):.1f}%** |",
        f"| **Combined S2 + S3** | **{total}** | **{comb_killed}** | **{len(survivors)}** | **{100.0 * comb_killed / total:.1f}%** |",
        "",
        "## Per-Mutant Results",
        "",
        "| ID | Module | Requirement | Mutation | S2 Sim | S3 Formal | Combined |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        md.append(
            f"| {r['mutant_id']} | `{r['module']}` | {r['requirement_id']} | {r['description']} | "
            f"{r['s2_status']} (`{r['s2_detail']}`) | {r['s3_status']} (`{r['s3_detail']}`) | **{r['combined_status']}** |"
        )

    md += ["", "## Survivor & Complementary-Kill Analysis", ""]
    if s2_only_survivors:
        md.append("Mutants that **survived S2 directed simulation** but were **killed by S3 formal**:")
        md.append("")
        for r in s2_only_survivors:
            md.append(f"- **{r['mutant_id']}** (`{r['module']}`, {r['requirement_id']}): {r['description']} — caught by `{r['s3_detail']}`.")
        md.append("")
    if survivors:
        md.append("Mutants that **survived both S2 and S3** (genuine test/property gaps to inspect):")
        md.append("")
        for r in survivors:
            md.append(f"- **{r['mutant_id']}** (`{r['module']}`, {r['requirement_id']}): {r['description']} (S2: `{r['s2_detail']}`, S3: `{r['s3_detail']}`).")
        md.append("")
    else:
        md.append("Zero combined survivors: every injected fault across all 10 modules was detected by S2 simulation and/or S3 formal.")
        md.append("")

    (REPORTS_S4 / "mutation_summary.md").write_text("\n".join(md))

    print("-" * 80, flush=True)
    print(f"S4 S2 KILL SCORE       : {s2_killed}/{total} ({100.0 * s2_killed / total:.1f}%)", flush=True)
    print(f"S4 S3 KILL SCORE       : {s3_killed}/{len(s3_scoped)} ({100.0 * s3_killed / len(s3_scoped):.1f}%) [5 formal modules]", flush=True)
    print(f"S4 COMBINED KILL SCORE : {comb_killed}/{total} ({100.0 * comb_killed / total:.1f}%)", flush=True)
    print(f"S4 COMBINED SURVIVORS  : {len(survivors)} | HARNESS ERRORS: {errors} | TIME: {elapsed:.1f}s", flush=True)
    if errors > 0:
        print("S4 MUTATION: FAILED (harness/compile errors)", flush=True)
        sys.exit(1)
    print("S4 MUTATION: OK", flush=True)


if __name__ == "__main__":
    main()
