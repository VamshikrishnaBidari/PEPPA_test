#!/usr/bin/env python3
"""Run all Stage S3 SymbiYosys tasks with per-task timeouts and live progress."""
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

FDIR = Path(__file__).resolve().parent
SIGN = FDIR.parent
S3 = SIGN / "reports" / "s3"
S3.mkdir(parents=True, exist_ok=True)
TIMEOUT_S = int(os.environ.get("S3_TIMEOUT", "90"))

SUITES = [
    ("clk_divider",       ("prove", "bmc", "cover"), "Period/fractional NCO accuracy, div=0 silence, glitch-free tick"),
    ("frame_config_v4",   ("prove", "bmc", "cover"), "24-CSR symbolic no-lost/dup write & readback, 1-hot dir"),
    ("pc_control_v3",     ("prove", "bmc", "cover"), "No stuck PC, wrap correctness, stall freeze, trap/JMP priority"),
    ("host_spi_ctrl_v2",  ("prove", "bmc", "cover"), "FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort"),
    ("osr_v6",            ("prove", "bmc", "cover"), "Shift count bounds, empty/bit_out, golden model + real cg_cell"),
    ("isr_v5",            ("prove", "bmc", "cover"), "Saturating count <=32, full flag, preview port + real cg_cell"),
    ("p4_fifo_dual",      ("bmc", "cover"),          "USE_SRAM=1 bank iso, rollback, 2-item ordering, no starvation"),
    ("irq_la_dual",       ("bmc", "cover"),          "Bidirectional E0/E1 isolation, csr_ready=1, dual IRQ/LA reachability"),
    ("la_capture",        ("prove", "bmc", "cover"), "c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx"),
    ("irq_watchdog",      ("prove", "bmc", "cover"), "Delta re-verification on c4e9cda"),
    ("la_trigger",        ("prove", "bmc", "cover"), "Delta re-verification on c4e9cda"),
    ("irq_event_capture", ("prove", "bmc", "cover"), "Delta re-verification on c4e9cda (incl. la_fault_now)"),
    ("irq_recovery_fsm",  ("prove", "bmc", "cover"), "Delta re-verification on c4e9cda"),
    ("top_reset_iso",     ("bmc", "cover"),          "Top-level reset/ena pin safety, QSPI gate, public-pin SPI cover"),
]

def run_with_timeout(cmd, cwd, timeout_s):
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True,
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
        return -9, (out or "") + f"\nTIMEOUT after {timeout_s}s\n", True

def main():
    rows = []
    fails = []
    for name, tasks, desc in SUITES:
        sby_file = FDIR / f"{name}.sby"
        if not sby_file.exists():
            continue
        sby_txt = sby_file.read_text()
        for t in tasks:
            dm = re.search(rf"^{t}:\s*depth\s+(\d+)", sby_txt, re.M)
            depth = dm.group(1) if dm else "?"
            wdir = S3 / f"{name}_{t}"
            log = S3 / f"{name}_{t}.log"
            print(f"START {name:18s} {t:6s} (d={depth:>2s})", flush=True)
            t0 = time.monotonic()
            rc, out, timed_out = run_with_timeout(
                ["sby", "-f", "-d", str(wdir), str(sby_file), t],
                str(FDIR), TIMEOUT_S,
            )
            dt = time.monotonic() - t0
            log.write_text(out)
            st = "TIMEOUT" if timed_out else ("PASS" if rc == 0 else "FAIL")
            rows.append((name, t, depth, st, dt, desc))
            print(f"S3    {name:18s} {t:6s} (d={depth:>2s}) : {st} ({dt:.2f}s)", flush=True)
            if st != "PASS":
                fails.append((name, t, st, out))

    passed = sum(1 for r in rows if r[3] == "PASS")
    total = len(rows)

    md = [
        "# Stage S3 Formal Verification Summary (`c4e9cda`)",
        "",
        f"- **Tool:** SymbiYosys v0.72 + Yices-SMT2 / Bitwuzla (per-task timeout: `{TIMEOUT_S}s`; `async2sync` for single-clock modules, `multiclock on` + `clk2fflogic` for modules with `src/cg_cell.v`).",
        f"- **Result:** **{passed}/{total} tasks PASS**.",
        "",
        "| Suite | Task | Depth | Result | Runtime | Scope |",
        "| --- | --- | ---: | :---: | ---: | --- |",
    ]
    for name, t, depth, st, dt, desc in rows:
        md.append(f"| `{name}` | {t} | {depth} | {st} | {dt:.2f}s | {desc} |")
    (S3 / "formal_summary.md").write_text("\n".join(md) + "\n")

    if fails:
        print(f"\nS3 FORMAL: {passed}/{total} passed ({len(fails)} failed/timed out)")
        for name, t, st, out in fails:
            print(f"--- {st}: {name} {t} ---")
            matched = [l for l in out.splitlines() if any(k in l for k in (
                "Assert failed", "Unreached cover", "ERROR", "failed assertion",
                "Status:", "TIMEOUT", "Trying induction", "Checking cover", "Checking assertions",
            ))]
            for l in (matched[-8:] if matched else out.splitlines()[-8:]):
                print(" ", l)
        sys.exit(1)
    print(f"\nS3 FORMAL: OK ({passed}/{total} prove+bmc+cover tasks passed)")

if __name__ == "__main__":
    main()
