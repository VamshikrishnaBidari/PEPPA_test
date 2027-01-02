#!/usr/bin/env python3
import csv, re, subprocess, sys
from collections import defaultdict
from pathlib import Path

SIGN_DIR = Path(__file__).resolve().parent
REPO = SIGN_DIR.parent.parent
REPORTS = SIGN_DIR / "reports"

FROZEN_COMMIT = "c4e9cda"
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

def parse_info_yaml():
    txt = (REPO / "info.yaml").read_text()
    blk = txt.split("source_files:")[1].split("pinout:")[0]
    return re.findall(r'-\s*"([^"]+)"', blk)

def parse_test_makefile():
    txt = (REPO / "test/Makefile").read_text()
    m = re.search(r'^PROJECT_SOURCES\s*=\s*(.+)$', txt, flags=re.M)
    return m.group(1).split() if m else []

def base_mod_name(yosys_name: str) -> str:
    # Normalize $paramod$hash\modname and $paramod\modname\PARAM=... -> modname
    if yosys_name.startswith("$paramod"):
        parts = yosys_name.split("\\")
        if len(parts) >= 2:
            return parts[1]
    return yosys_name.lstrip("\\")

def extract_module_name(vpath: Path) -> str:
    s = vpath.read_text()
    s = re.sub(r'//.*', '', s)
    s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
    m = re.search(r'\bmodule\s+(\w+)', s)
    return m.group(1) if m else "UNKNOWN"

def run_preflight_hierarchy():
    srcs = [str(REPO / "src" / f) for f in FROZEN_FILES]
    cmd = (
        "read_verilog " + " ".join(srcs) + "; "
        "hierarchy -check -top tt_um_protocol_emulator; "
        "stat"
    )
    r = subprocess.run(["yosys", "-Q", "-p", cmd], capture_output=True, text=True)
    print(f"YOSYS_HIERARCHY_RC={r.returncode}")
    if r.stderr.strip():
        print("YOSYS_STDERR:")
        print(r.stderr.strip())
    if r.returncode != 0:
        sys.exit(r.returncode)

    # Parse every === <mod> === block and its direct child cell/submodule counts
    children = defaultdict(list)
    cur_mod = None
    in_cells = False
    for line in r.stdout.splitlines():
        hm = re.match(r'^===\s+(.+?)\s+===$', line.strip())
        if hm:
            name = hm.group(1)
            cur_mod = None if name == "design hierarchy" else name
            in_cells = False
            continue
        if cur_mod is None:
            continue
        if re.match(r'^\s*\d+\s+cells\s*$', line) or re.match(r'^\s*\d+\s+submodules\s*$', line):
            in_cells = True
            continue
        if in_cells:
            cm = re.match(r'^\s+(\d+)\s+(\S+)\s*$', line)
            if cm:
                cnt, cname = int(cm.group(1)), cm.group(2)
                if cname in ("cells", "submodules", "wires", "wire", "ports", "memories", "processes"):
                    continue
                if not cname.startswith("$") or cname.startswith("$paramod"):
                    children[cur_mod].append((cname, cnt))

    # Recursively sum elaborated instance counts starting from tt_um_protocol_emulator
    totals = defaultdict(int)
    def walk(mod, mult):
        totals[base_mod_name(mod)] += mult
        for child, cnt in children.get(mod, []):
            walk(child, mult * cnt)

    walk("tt_um_protocol_emulator", 1)

    print("=== REACHABILITY & ELABORATED INSTANCE COUNT (31 FROZEN FILES) ===")
    missing = []
    for fn in FROZEN_FILES:
        mod = extract_module_name(REPO / "src" / fn)
        cnt = totals.get(mod, 0)
        flag = "OK" if cnt > 0 else "UNINSTANTIATED"
        if cnt == 0:
            missing.append((fn, mod))
        print(f"  {fn:28s} -> {mod:32s} : {cnt:3d}  [{flag}]")
    if missing:
        print("FAIL: Uninstantiated files in build list:", missing)
        sys.exit(1)
    print("PREFLIGHT_HIERARCHY: OK (31/31 frozen files instantiated & reachable)")

def run_s0_validate():
    errs = []
    head = subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], text=True).strip()
    rtl_changed = subprocess.check_output(
        ["git", "-C", str(REPO), "diff", "--name-only", FROZEN_COMMIT, "HEAD", "--", "src/*.v"],
        text=True).strip()
    dirty_src = subprocess.check_output(
        ["git", "-C", str(REPO), "status", "--short", "--", "src/*.v", "src/config.json"],
        text=True).strip()
    print(f"HEAD={head} (frozen={FROZEN_COMMIT}) | rtl_changed_vs_frozen={bool(rtl_changed)} | dirty_src={bool(dirty_src)}")
    if rtl_changed:
        errs.append(f"RTL differs from frozen {FROZEN_COMMIT}:\n{rtl_changed}")
    if dirty_src:
        errs.append(f"Uncommitted edits in RTL/config:\n{dirty_src}")
    info_files = parse_info_yaml()
    mk_files = parse_test_makefile()
    if info_files != FROZEN_FILES:
        errs.append(f"info.yaml source_files mismatch: {set(info_files) ^ set(FROZEN_FILES)}")
    if mk_files != FROZEN_FILES:
        errs.append(f"test/Makefile PROJECT_SOURCES mismatch: {set(mk_files) ^ set(FROZEN_FILES)}")
    print(f"SCOPE_PARITY: info.yaml={len(info_files)}, test/Makefile={len(mk_files)}, frozen={len(FROZEN_FILES)}")

    pf = REPORTS / "preflight.log"
    if not pf.exists() or "PREFLIGHT_HIERARCHY: OK" not in pf.read_text():
        errs.append("reports/preflight.log missing or did not pass PREFLIGHT_HIERARCHY: OK")

    req_ids = re.findall(r'\*\*(REQ-[A-Z]+-\d+)\*\*', (REPORTS / "requirements.md").read_text())
    spec_ids = re.findall(r'^\|\s*(REQ-[A-Z]+-\d+)\s*\|', (REPORTS / "spec_vs_rtl.md").read_text(), flags=re.M)
    with (REPORTS / "traceability.csv").open() as f:
        rows = list(csv.DictReader(f))
    csv_ids = [r["requirement_id"] for r in rows]
    if not (req_ids == spec_ids == csv_ids) or len(req_ids) != len(set(req_ids)):
        errs.append(f"REQ ID mismatch: req={len(req_ids)} spec={len(spec_ids)} csv={len(csv_ids)}")

    with (REPORTS / "bug_log.csv").open() as f:
        bugs = list(csv.DictReader(f))
    open_bugs = [b["bug_id"] for b in bugs if b["status"] != "CLOSED"]

    counts = {}
    for r in rows:
        counts[r["s0_status"]] = counts.get(r["s0_status"], 0) + 1
    print(f"REQ_PARITY: {len(csv_ids)} unique IDs (MATCH={counts.get('MATCH',0)}, SPEC-SILENT={counts.get('SPEC-SILENT',0)}, MISMATCH={counts.get('MISMATCH',0)})")
    print(f"BUG_LOG: {len(bugs)} total, {len(open_bugs)} open ({', '.join(open_bugs)})")

    if errs:
        print("S0 VALIDATION: FAIL")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    print("S0 VALIDATION: OK")

if __name__ == "__main__":
    if "--preflight-hierarchy" in sys.argv:
        run_preflight_hierarchy()
    else:
        run_s0_validate()
