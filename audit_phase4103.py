#!/usr/bin/env python3
"""Compare a completed LibreLane run with the verified 40MHz Phase 4.10.2 baseline and Phase 4.10.3 acceptance targets.

Run with the directory containing resolved.json, numbered steps and final/.
A nonzero exit means at least one target failed or evidence is missing.
This is a local engineering gate, not shuttle signoff or a replacement for
Tiny Tapeout's precheck / gate-level regression.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sys

CORNERS = ("nom_fast_1p32V_m40C", "nom_typ_1p20V_25C", "nom_slow_1p08V_125C")
BASE = {'overflow': 0, 'fmax_mhz': 48.06407941859253, 'hold_ns': 0.061918916191370924, 'setup_ns': 4.1944404692291135, 'stdcell_um2': 361817, 'power_mw': 8.437144570052624, 'hold_buffers': 3001, 'clock_buffers': 401, 'timing_repair_buffers': 5242, 'wire_um': 1367615, 'worst_vpwr_mv': 1.43087, 'worst_vgnd_mv': 1.2459500000000001}
BASE_DRC = {'nom_fast_1p32V_m40C': (0, 0, 0), 'nom_typ_1p20V_25C': (0, 0, 0), 'nom_slow_1p08V_125C': (13, 0, 0)}
TOTAL = re.compile(
    r"^\s*Total\s+[\d,]+\s+[\d,]+\s+\d+(?:\.\d+)?%\s+"
    r"\d+\s*/\s*\d+\s*/\s*(\d+)\s*$", re.M
)
GRT_STEPS = ("globalrouting", "repairdesignpostgrt", "resizertimingpostgrt", "repairantennas", "postantennarepair", "recheckantennas")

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
    for step in sorted(root.iterdir()):
        if not any(x in step.name for x in GRT_STEPS):
            continue
        for log in sorted(step.rglob("*.log")):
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

def final_def(root):
    paths=list((root/"final/def").glob("*.def"))
    if len(paths)!=1:
        raise ValueError("Expected one final DEF")
    text=paths[0].read_text(errors="replace")
    header=re.search(r"(?m)^COMPONENTS\s+(\d+)\s*;",text)
    end=re.search(r"(?m)^END COMPONENTS\s*$",text)
    if not header or not end or header.end()>=end.start():
        raise ValueError("Malformed DEF component table")
    components=dict(re.findall(r"(?m)^\s*-\s+(\S+)\s+(\S+)",text[header.end():end.start()]))
    if len(components)!=int(header[1]):
        raise ValueError("Incomplete/duplicate DEF component table")
    return components,text


def final_hold_counts(root):
    components,_=final_def(root)
    # Count actual surviving hold repair instances, not the last stage's
    # overwritten metrics. Also count actual delay-cell masters separately.
    master_counts=Counter(components.values())
    hold_count=sum(bool(re.fullmatch(r"hold\d+",i)) for i in components)
    delay_count=sum(n for m,n in master_counts.items() if m.startswith("sg13cmos5l_dlygate"))
    # A second independent count from the final cell-frequency report.
    paths=list(root.glob("*-odb-cellfrequencytables/cell.rpt"))
    if len(paths)!=1:
        raise ValueError("Expected one final cell-frequency table")
    report=paths[0].read_text(errors="replace")
    rs=re.findall(r"│\s*(sg13cmos5l_dlygate\S*)\s*│\s*([\d,]+)\s*│",report)
    table=sum(int(n.replace(",","")) for _,n in rs)
    if table!=delay_count:
        raise ValueError(f"Delay-cell counts disagree: DEF={delay_count}, table={table}")
    return hold_count,delay_count


def magic_geometry(path):
    # Vertically merge adjacent/overlapping rectangles with the same rule
    # and x extent. This normalizes the exact fragmentation difference seen
    # in the Phase 4 / 4.10 Magic reports. A different tiling may flag for
    # review; never silently discard changed geometry.
    rule=None
    groups=defaultdict(list)
    count=0
    pat=re.compile(r"^\s*(-?\d+(?:\.\d+)?)um\s+(-?\d+(?:\.\d+)?)um\s+(-?\d+(?:\.\d+)?)um\s+(-?\d+(?:\.\d+)?)um\s*$")
    for line in path.read_text().splitlines():
        if not line.strip("- "):
            continue
        mo=pat.fullmatch(line)
        if mo:
            if not rule:
                raise ValueError("Magic rectangle without rule")
            a,b,c,d=(round(float(v)*1000) for v in mo.groups())
            if a>=c or b>=d:
                raise ValueError("Magic rectangle is empty/inverted")
            groups[(rule,a,c)].append((b,d));count+=1
        elif "um" in line and re.match(r"^\s*-?\d",line):
            raise ValueError("Unparsed Magic marker")
        else:
            rule=line.strip()
    h=hashlib.sha256()
    for key,values in sorted(groups.items()):
        merged=[]
        for lo,hi in sorted(values):
            if merged and lo<=merged[-1][1]:
                merged[-1][1]=max(hi,merged[-1][1])
            else:
                merged.append([lo,hi])
        h.update((json.dumps([key,merged],ensure_ascii=True,separators=(",",":"))+"\n").encode())
    return count,h.hexdigest()


MAGIC_BASE_HASH="e24a29b6c0203eb04cfff28bf767b8aa7dbdf6141f8b8e7b10b4a519abc420b7"


# These two entries are deliberately independent of the ECO script
# (which imports OpenDB and cannot be imported by the offline audit).
FINAL_SLEW_TARGETS = (
    ("_31871_", "_17481_", "sg13cmos5l_nor4_2"),
    ("_39173_", "_06896_", "sg13cmos5l_nor3_2"),
)


def verify_final_slew_targets(components, body):
    """Require the two intended drivers at their original output nets.
    If a later tool replaces/renames either target, flag it for review;
    do not infer successful ECO application solely from the counter.
    """
    if "\nNETS " not in body or "\nEND NETS" not in body:
        raise ValueError("Missing final DEF NETS table for selective slew verification")
    nets = body.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0]
    entries = {}
    wanted = {net for _, net, _ in FINAL_SLEW_TARGETS}
    for entry in re.split(r"(?m)^\s*-\s+", nets):
        head = entry.split("+", 1)[0].strip()
        if not head:
            continue
        net = head.split()[0]
        if net in wanted:
            if net in entries:
                raise ValueError(f"Duplicate target net {net}")
            entries[net] = set(re.findall(r"\(\s+(\S+)\s+(\S+)\s+\)", head))
    failures = []
    for inst, net, master in FINAL_SLEW_TARGETS:
        actual = components.get(inst)
        if actual != master:
            failures.append(f"Final slew ECO {inst}: master {actual!r}, expected {master}")
        if (inst, "Y") not in entries.get(net, set()):
            failures.append(f"Final slew ECO {inst}: output Y not connected to {net}")
    return failures


def eco_evidence(root,blockers,missing):
    # Actual observed steps and order, not just config booleans.
    required=[
        "openroad-globalplacement","project-buffersramoutputs",
        "openroad-repairdesignpostgpl","openroad-cts","project-splitclockbranches",
        "project-legalizeclockbranches","openroad-resizertimingpostcts",
        "openroad-globalrouting","openroad-repairdesignpostgrt","openroad-repairantennas",
        "project-splitantennafanout","project-postantennarepair","openroad-resizertimingpostgrt",
        "project-recheckantennas","openroad-detailedrouting","openroad-stapostpnr",
        "project-checkfinalpdn"
    ]
    dirs=[]
    for name in required:
        paths=list(root.glob(f"*-{name}"))
        if len(paths)!=1 or not (paths[0]/"state_out.json").is_file():
            missing.append("Completed "+name)
        else:
            dirs.append((name,paths[0]))
    if len(dirs)==len(required):
        ns=[int(d.name.split('-',1)[0]) for _,d in dirs]
        if ns!=sorted(set(ns)):
            blockers.append("ECO/routing step order invalid")
    print("\nECO EXECUTION")
    for name,mode in (("buffersramoutputs","sram"),("splitclockbranches","clock"),("splitantennafanout","antenna")):
        paths=list(root.glob(f"*-project-{name}/*.log"))
        markers=[]
        for path in paths:
            markers.extend(re.findall(rf"^PHASE4102_ECO_PASS mode={mode} inserted=(\d+) skipped=(\d+)\s*$",path.read_text(errors="replace"),re.M))
        if len(markers)!=1:
            missing.append(f"Unique ECO completion marker for {mode}")
        else:
            n,sk=map(int,markers[0])
            print(f"  {mode}: {n} added, {sk} unsupported branches skipped")
            if mode=="sram" and (n!=32 or sk!=0):
                blockers.append("Expected all 32 SRAM outputs buffered")
    slew_logs=list(root.glob("*-project-splitantennafanout/*.log"))
    slew_counts=[int(x) for p in slew_logs for x in re.findall(
        r"^PHASE4102_SLEW_UPSIZE count=(\d+)\s*$",p.read_text(errors="replace"),re.M)]
    if len(slew_counts)!=1:
        missing.append("Unique selective slew upsize completion marker")
    else:
        print("  Selective NOR upsizes:",slew_counts[0])
        if not 0<=slew_counts[0]<=7:
            blockers.append("Unexpected selective upsize count")
    # The actual final DEF must retain the 32 SRAM isolation cells (not just
    # evidence that a pre-route script created them).
    try:
        components,body=final_def(root)
        residual_failures=verify_final_slew_targets(components,body)
        blockers.extend(residual_failures)
        if not residual_failures:
            print("  Final DEF: both Phase 4.10.3 NOR upsizes retained on original nets")
        expected={f"p4102_sram_{i:02}" for i in range(32)}
        present={i for i in components if i.startswith("p4102_sram_")}
        if present!=expected or any(components[i]!="sg13cmos5l_buf_2" for i in present):
            blockers.append(f"Final SRAM isolation cell mismatch: {len(present)}/32")
        else:
            # Check retained direct connection to each SRAM output. Extra
            # diode loads are allowed here; extracted STA must still pass.
            nets=body.split("\nNETS ",1)[-1].split("\nEND NETS",1)[0]
            direct={}
            for entry in re.split(r"(?m)^\s*-\s+",nets):
                head=entry.split("+",1)[0]
                pinpairs=set(re.findall(r"\(\s+(\S+)\s+(\S+)\s+\)",head))
                for inst,pin in pinpairs:
                    match=re.fullmatch(r"A_DOUT\[(\d+)\]",pin)
                    if inst=="u_sram" and match:
                        b=int(match[1])
                        direct[b]=(f"p4102_sram_{b:02}","A") in pinpairs
            if len(direct)!=32 or not all(direct.values()):
                blockers.append("Final DEF SRAM output-to-buffer direct connectivity mismatch")
            else:
                print("  Final DEF: all 32 SRAM output buffers retained and connected")
        print("  Clock clones retained:",sum(i.startswith("clkbuf_p4102_") for i in components))
        print("  Signal ECO buffers retained:",sum(i.startswith("p4102_ant_") for i in components))
    except (OSError,ValueError) as e:
        missing.append(str(e))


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
        if v is not None and v <= 0:
            blockers.append(f"{key} = {v:g}, expected > 0")
        return v
    def flag(key, value):
        if config.get(key) != value:
            blockers.append(f"resolved {key} = {config.get(key)!r}, expected {value!r}")
    try:
        pdk=read_json(root/"pdk.json")
        for k,v in {"PDK":"ihp-sg13cmos5l","PDK_VERSION":"e73adb4045731ddec21634146d536380057f6a26","FLOW_VERSION":"3.1.0rc1"}.items():
            if pdk.get(k)!=v:
                blockers.append(f"Reference tool/PDK version changed: {k}={pdk.get(k)!r} (expected {v})")
    except (OSError,ValueError) as e:
        missing.append(f"PDK provenance: {e}")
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
        "GRT_DESIGN_REPAIR_MAX_SLEW_PCT":25,
        "GRT_DESIGN_REPAIR_MAX_CAP_PCT":25,
        "RUN_POST_GRT_DESIGN_REPAIR":True,
        "RUN_POST_GRT_RESIZER_TIMING":True,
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
    if config.get("PL_TARGET_DENSITY_PCT") != 55:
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
    eco_evidence(root,blockers,missing)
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
        print("  Phase 4.10.2 slew/cap/fanout:", "/".join(map(str, BASE_DRC[corner])))
    for key in ("route__drc_errors", "klayout__drc_error__count", "design__lvs_error__count",
                "design__critical_disconnected_pin__count", "route__antenna_violation__count",
                "magic__non_sram_error_count"):
        zero(key)
    raw,waived=metric("magic__drc_error__count"),metric("magic__sram_waived_count")
    if raw is not None and waived is not None:
        if raw<0 or raw != waived or raw != int(raw):
            blockers.append("Magic DRC count does not match scoped guard waiver")
        print(f"Magic DRC: {raw:g} total, {waived:g} SRAM-only waived by existing guard")
    try:
        mr=list(root.glob("*-magic-drc/reports/drc.magic.rpt"))
        if len(mr)!=1: raise ValueError("Missing/ambiguous Magic marker report")
        mc,mh=magic_geometry(mr[0])
        if raw!=mc: blockers.append("Magic report rectangle count differs from metric")
        if mh!=MAGIC_BASE_HASH:
            blockers.append("Magic marker geometry differs from Phase 4.10; review before acceptance")
        else: print("Magic geometry: matches Phase 4.10 normalized marker regions")
    except (OSError,ValueError) as e:
        missing.append(str(e))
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
    try:
        final_hold,delay_cells=final_hold_counts(root)
        print(f"\nSurviving hold-named buffers: {final_hold}; delay-cell masters: {delay_cells}")
        if final_hold!=delay_cells:
            advisories.append("Hold-named count differs from delay-master count; inspect final netlist.")
        print("Last-stage hold insert metric (NOT final count):",data.get("design__instance__count__hold_buffer"))
    except (OSError,ValueError) as e:
        missing.append(str(e))
        final_hold=None
    ppa = {
        "overflow":overflow,
        "fmax_mhz":metric("timing__clock__fmax"),
        "hold_ns":metric("timing__hold__ws"),
        "setup_ns":metric("timing__setup__ws"),
        "stdcell_um2":metric("design__instance__area__stdcell"),
        "power_mw":metric("power__total"),
        "hold_buffers":final_hold,
        "timing_repair_buffers":metric("design__instance__count__class:timing_repair_buffer"),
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
            advisories.append(f"{key} did not improve relative to Phase 4.10.2.")
    if ppa["fmax_mhz"] is not None and ppa["fmax_mhz"] <= BASE["fmax_mhz"]:
        advisories.append("Reg-to-reg Fmax estimate did not improve relative to Phase 4.10.2.")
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
    print("PHASE 4.10.3 LOCAL TARGETS:", {0:"PASS",1:"FAIL",2:"INCOMPLETE"}[status])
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
