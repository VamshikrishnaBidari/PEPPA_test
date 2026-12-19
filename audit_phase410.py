#!/usr/bin/env python3
"""Compare a completed LibreLane run with the verified 40MHz Phase 4 baseline.

Run with the directory containing resolved.json, numbered steps and final/.
A nonzero exit means at least one target failed or evidence is missing.
This is a local engineering gate, not shuttle signoff or a replacement for
Tiny Tapeout's precheck / gate-level regression.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys

CORNERS = ("nom_fast_1p32V_m40C", "nom_typ_1p20V_25C", "nom_slow_1p08V_125C")
BASE = {
    "overflow": 93, "fmax_mhz": 45.281884149739504,
    "hold_ns": 0.010753842565263629, "setup_ns": 2.9161118789537124,
    "stdcell_um2": 378999, "power_mw": 8.794590830802917,
    "hold_buffers": 2675, "clock_buffers": 398, "wire_um": 1870668,
    "worst_vpwr_mv": 1.15676, "worst_vgnd_mv": 1.13478,
}
BASE_DRC = {
    "nom_fast_1p32V_m40C": (0, 16, 19),
    "nom_typ_1p20V_25C": (4, 16, 19),
    "nom_slow_1p08V_125C": (68, 16, 19),
}
TOTAL = re.compile(
    r"^\s*Total\s+[\d,]+\s+[\d,]+\s+\d+(?:\.\d+)?%\s+"
    r"\d+\s*/\s*\d+\s*/\s*(\d+)\s*$", re.M
)
GRT_STEPS = ("globalrouting", "repairdesignpostgrt", "resizertimingpostgrt", "repairantennas")

def read_json(p):
    data = json.loads(p.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {p}")
    return data

def congestion_reports(root):
    """Keep full congestion reports, including any post-GRT reroutes."""
    reports = []
    warnings = []
    ndr = []
    for step in sorted(root.glob("*-openroad-*")):
        if not any(x in step.name for x in GRT_STEPS):
            continue
        for log in sorted(step.rglob("openroad-*.log")):
            data = log.read_text(errors="replace")
            rel = str(log.relative_to(root))
            chunks = data.split("Final congestion report:")
            for chunk in chunks[1:]:
                # Only accept a Total row within the immediate summary table.
                match = TOTAL.search("\n".join(chunk.splitlines()[:30]))
                if match:
                    reports.append((rel, int(match[1])))
            if "GRT-0115" in data:
                warnings.append(rel)
            for line in data.splitlines():
                if "Disabled NDR" in line and ("GRT-0273" in line or "GRT-0296" in line):
                    ndr.append((rel, line.strip()))
    return reports, warnings, ndr

def pdn_logs(root, mode):
    suffix = "-project-checkcorrectedpdn" if mode == "floorplan" else "-project-checkfinalpdn"
    paths = list(root.glob(f"*{suffix}/phase410_pdn_check.log"))
    if len(paths) != 1:
        return False
    s = paths[0].read_text(errors="replace")
    if "PHASE410_PDN_FAIL" in s or re.search(r"^\s*\[(?:WARNING|ERROR)\s+PSM-\d+\]", s, re.M):
        return False
    for net in ("VPWR", "VGND"):
        if s.count(f"[INFO PSM-0040] All shapes on net {net} are connected.") != 1:
            return False
        if s.count(f"PHASE410_PDN_PASS mode={mode} net={net}") != 1:
            return False
    return True

def assess(root):
    root = Path(root).resolve()
    data = read_json(root / "final/metrics.json")
    config = read_json(root / "resolved.json")
    blockers, advisories, missing = [], [], []
    def metric(key):
        if key not in data or isinstance(data[key], bool):
            missing.append(key)
            return None
        try:
            v = float(data[key])
        except (ValueError, TypeError):
            missing.append(key)
            return None
        if not math.isfinite(v):
            missing.append(key)
            return None
        return v
    def zero(key, label=None):
        v = metric(key)
        if v is not None and v != 0:
            blockers.append(f"{label or key} = {v:g}, expected zero")
        return v
    def nonnegative(key):
        v = metric(key)
        if v is not None and v < 0:
            blockers.append(f"{key} = {v:g}, expected >= 0")
        return v
    def flag(key, value):
        if config.get(key) != value:
            blockers.append(f"resolved {key} = {config.get(key)!r}, expected {value!r}")
    # Timing and physical invariants for a fair same-40MHz trial comparison.
    for k, v in {
        "CLOCK_PERIOD":25,
        "CLOCK_UNCERTAINTY_CONSTRAINT":0.25,
        "TIME_DERATING_CONSTRAINT":5,
        "IO_DELAY_CONSTRAINT":20,
        "MAX_FANOUT_CONSTRAINT":8,
        "GRT_ADJUSTMENT":0.25,
        "GRT_ALLOW_CONGESTION":False,
        "RUN_MAGIC_DRC":True,
        "RUN_KLAYOUT_DRC":True,
        "ERROR_ON_KLAYOUT_DRC":True,
        "RUN_LVS":True,
        "ERROR_ON_LVS_ERROR":True,
        "RUN_IRDROP_REPORT":True,
        "ERROR_ON_ILLEGAL_OVERLAPS":True,
        "RUN_CTS":True,
        "PL_TIMING_DRIVEN":True,
        "PL_ROUTABILITY_DRIVEN":True,
        "PL_RESIZER_ALLOW_SETUP_VIOS":False,
        "GRT_RESIZER_ALLOW_SETUP_VIOS":False,
        "PL_RESIZER_HOLD_SLACK_MARGIN":0.1,
        "GRT_RESIZER_HOLD_SLACK_MARGIN":0.05,
        "PDN_MULTILAYER":False,
        "RT_MAX_LAYER":"Metal4",
    }.items():
        flag(k,v)
    if config.get("DIE_AREA") != [0,0,1724.16,710.64] and config.get("DIE_AREA") != "0 0 1724.16 710.64":
        blockers.append("Die area differs from the successful 8x4 run")
    macros=config.get("MACROS") or {}
    macro=macros.get("RM_IHPSG13_1P_512x32_c2_bm_bist",{})
    instances=macro.get("instances",{})
    loc=instances.get("u_sram",{})
    if len(macros)!=1 or len(instances)!=1 or loc.get("location")!=[3.36,45.36] or loc.get("orientation")!="FS":
        blockers.append("SRAM type, placement or orientation differs from baseline")
    if sorted(config.get("STA_CORNERS") or [])!=sorted(CORNERS):
        blockers.append("STA corner list differs from baseline")
    if config.get("PL_TARGET_DENSITY_PCT") not in (50,55):
        blockers.append("Unexpected placement density for the tested trial profiles")
    flow_log=root/"flow.log"
    if not flow_log.is_file():
        missing.append("flow.log (cannot verify requested repair stages)")
    else:
        flow=flow_log.read_text(errors="replace")
        for key,step in (("RUN_POST_GRT_DESIGN_REPAIR","OpenROAD.RepairDesignPostGRT"),
                         ("RUN_POST_GRT_RESIZER_TIMING","OpenROAD.ResizerTimingPostGRT")):
            enabled=config.get(key)
            print(f"{key}: {enabled}")
            if enabled and not re.search(r"Running ['\"]"+re.escape(step)+r"['\"]",flow):
                missing.append(f"Enabled repair stage not observed: {step}")
    reports,warnings,ndr=congestion_reports(root)
    print("\nGLOBAL ROUTING (full routing summaries)")
    if not reports:
        missing.append("Full GRT congestion summary")
        overflow=None
    else:
        for log,n in reports:
            print(f"  {n:6d}  {log}")
        overflow=max(n for _,n in reports)
        if overflow: blockers.append(f"Routing overflow {overflow} (max across reported GRT passes)")
    if warnings: blockers.append("GRT-0115 congestion warning: "+", ".join(warnings))
    if ndr:
        advisories.append(f"{len(ndr)} clock NDR removal messages; inspect CTS / clock routing.")
        for log,line in ndr[:8]: print("  ",log,line)
    print("\nPOST-ROUTE ELECTRICAL AND TIMING CHECKS")
    print("Corner                         slew       cap    fanout  setup(ns) hold(ns)")
    for corner in CORNERS:
        suf="__corner:"+corner
        d=[zero("design__max_"+kind+"_violation__count"+suf)
           for kind in ("slew","cap","fanout")]
        setup=nonnegative("timing__setup__ws"+suf)
        hold=nonnegative("timing__hold__ws"+suf)
        zero("timing__setup_vio__count"+suf)
        zero("timing__hold_vio__count"+suf)
        actual = ["?" if x is None else str(int(x)) for x in d]
        margin = ["?" if x is None else f"{x:.5f}" for x in (setup,hold)]
        print(f"{corner:30}  {actual[0]:>7} {actual[1]:>9} {actual[2]:>9} {margin[0]:>10} {margin[1]:>8}")
        print("  Baseline slew/cap/fanout:", "/".join(map(str, BASE_DRC[corner])))
    for key in ("route__drc_errors", "klayout__drc_error__count", "design__lvs_error__count",
                "design__critical_disconnected_pin__count", "route__antenna_violation__count",
                "magic__non_sram_error_count"):
        zero(key)
    raw,waived=metric("magic__drc_error__count"),metric("magic__sram_waived_count")
    if raw is not None and waived is not None:
        if raw<0 or raw != waived or raw != int(raw):
            blockers.append("Magic DRC count does not match scoped guard waiver")
        print(f"Magic DRC: {raw:g} total, {waived:g} SRAM-only waived by existing guard")
    for mode in ("floorplan","final"):
        v=metric(f"phase410__pdn__{mode}__passed")
        if v is not None and v != 1:
            blockers.append(f"{mode} PDN check not passed")
        zero(f"phase410__pdn__{mode}__violation_count")
        if not pdn_logs(root,mode):
            missing.append(f"Positive {mode} PDN log for both nets")
    initial=data.get("design__power_grid_violation__count","not reported")
    print("\nPDN initial checker count (historical, NOT final):",initial)
    print("Corrected and final grids require both new positive checks.")
    ppa = {
        "overflow":overflow,
        "fmax_mhz":metric("timing__clock__fmax"),
        "hold_ns":metric("timing__hold__ws"),
        "setup_ns":metric("timing__setup__ws"),
        "stdcell_um2":metric("design__instance__area__stdcell"),
        "power_mw":metric("power__total"),
        "hold_buffers":metric("design__instance__count__hold_buffer"),
        "clock_buffers":metric("design__instance__count__class:clock_buffer"),
        "wire_um":metric("route__wirelength"),
        "worst_vpwr_mv":metric("design_powergrid__drop__worst__net:VPWR__corner:nom_typ_1p20V_25C"),
        "worst_vgnd_mv":metric("design_powergrid__drop__worst__net:VGND__corner:nom_typ_1p20V_25C"),
    }
    for key in ("power_mw","worst_vpwr_mv","worst_vgnd_mv"):
        if ppa[key] is not None: ppa[key]*=1000
    if ppa["hold_ns"] is not None and ppa["hold_ns"] < 0.05:
        advisories.append("Fastest hold margin below 50 ps; investigate, do not relax constraints.")
    for key in ("worst_vpwr_mv","worst_vgnd_mv"):
        if ppa[key] is not None:
            if not 0 <= ppa[key] < 1200:
                blockers.append(f"Invalid nominal IR-drop metric: {key}={ppa[key]}")
            elif ppa[key] > BASE[key]:
                advisories.append(f"{key} increased; evaluate realistic power sources/activity.")
    for key in ("stdcell_um2","power_mw","hold_buffers"):
        if ppa[key] is not None and ppa[key] >= BASE[key]:
            advisories.append(f"{key} did not improve relative to Phase 4.")
    if ppa["fmax_mhz"] is not None and ppa["fmax_mhz"] <= BASE["fmax_mhz"]:
        advisories.append("Reg-to-reg Fmax estimate did not improve relative to Phase 4.")
    print("\nPPA COMPARISON (same 25 ns target; not measured silicon performance)")
    print(f"{'Metric':21} {'Baseline':>13} {'Trial':>13} {'Delta':>13}")
    for key,old in BASE.items():
        new=ppa[key]
        if new is None: print(f"{key:21} {old:13.5g} {'missing':>13}")
        else: print(f"{key:21} {old:13.5g} {new:13.5g} {new-old:+13.5g}")
    print("\nBLOCKING TARGETS:", "\n  "+"\n  ".join(blockers) if blockers else "none")
    print("MISSING EVIDENCE:", "\n  "+"\n  ".join(dict.fromkeys(missing)) if missing else "none")
    print("OPTIMIZATION FOLLOW-UPS:", "\n  "+"\n  ".join(advisories) if advisories else "none")
    print("NOTE: Static IR and vectorless power are estimates. Separate TT precheck and GLS still required.")
    status=2 if missing else 1 if blockers else 0
    print("PHASE 4.10 LOCAL TARGETS:", {0:"PASS",1:"FAIL",2:"INCOMPLETE"}[status])
    return status

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path, help="LibreLane run directory, e.g. runs/wokwi")
    a=p.parse_args()
    try:
        return assess(a.run)
    except (OSError,ValueError,TypeError) as exc:
        print(f"INCOMPLETE: {exc}",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
