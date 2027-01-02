"""Fail-closed Magic DRC exception for this one vendor SRAM macro."""
from decimal import Decimal
from pathlib import Path
import argparse
import re

D = Decimal
MACRO = "RM_IHPSG13_1P_512x32_c2_bm_bist"
TOP = "tt_um_protocol_emulator"
SIZE_UM = (D("416.64"), D("191.34"))
KNOWN_RULES = frozenset({
    "N-Diffusion spacing to N-well in SRAM < 54 (NW.d exception)",
    "This layer can't abut or partially overlap between subcells",
    "N-diffusion overlap of N-diffusion contact < 14 (Cnt.c)",
    "Can't overlap those layers",
    "Metal2 minimum area < 5760 (M2.d)",
    "N-diffusion overlap of contact in SRAM < 4 (Cnt.c SRAM exception)",
    "Extension of tie diffusion beyond tie contact < 6.0um (LU.d, LU.d1)",
})
COORD = r"(-?\d+(?:\.\d+)?)um"
MARKER = re.compile(r"^\s*" + r"\s+".join([COORD]*4) + r"\s*$")
COUNT = re.compile(r"\[INFO\] COUNT: (\d+)")
SEP = re.compile(r"-{8,}")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def macro_bbox(def_file):
    s = Path(def_file).read_text()
    units = re.search(r"^UNITS DISTANCE MICRONS (\d+)\s*;", s, re.M)
    require(units is not None and int(units[1]) > 0, "Cannot read DEF units")
    u = D(units[1])
    section = re.search(r"^COMPONENTS \d+\s*;(.*?)^END COMPONENTS",s,re.M|re.S)
    require(section is not None,"Missing DEF components")
    entries=re.findall(r"^\s*-\s+(\S+)\s+"+re.escape(MACRO)+r"\b([^;]*);",section[1],re.M)
    require(len(entries)==1 and entries[0][0]=="u_sram","Expected exactly one u_sram of the validated macro")
    p=re.search(r"\+\s+FIXED\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(N|FS)\b",entries[0][1])
    require(p is not None,"Expected fixed N or FS SRAM orientation")
    x,y=D(p[1])/u,D(p[2])/u
    return x,y,x+SIZE_UM[0],y+SIZE_UM[1]

def check(report, def_file, expected_count):
    bounds=macro_bbox(def_file)
    report=Path(report)
    require(report.is_file(),"Missing Magic DRC report (cannot grant waiver)")
    lines=report.read_text().splitlines()
    require(bool(lines) and lines[0].strip()==TOP,"Unexpected Magic report header")
    count=0
    footer=None
    rule=None
    phase="separator"
    rejected=[]
    for line in lines[1:]:
        s=line.strip()
        if not s:continue
        if phase=="footer":
            require(s=="[INFO] Should be divided by 3 or 4","Unexpected Magic report footer")
            phase="done"
            continue
        if phase=="done":
            raise ValueError("Unexpected data after report footer")
        m=COUNT.fullmatch(s)
        if m:
            require(phase=="rule","Malformed count footer")
            footer=int(m[1]);phase="footer";continue
        if phase=="separator":
            require(SEP.fullmatch(s) is not None,"Expected rule separator")
            phase="rule";continue
        if phase=="rule":
            require(s in KNOWN_RULES,"Unrecognized rule (not waived): "+s)
            rule=s;phase="rule_separator";continue
        if phase=="rule_separator":
            require(SEP.fullmatch(s) is not None,"Expected marker separator")
            phase="markers";continue
        if phase=="markers":
            if SEP.fullmatch(s):
                phase="rule";continue
            marker=MARKER.fullmatch(s)
            require(marker is not None,"Malformed or unknown marker: "+s)
            x0,y0,x1,y1=map(D,marker.groups());count+=1
            require(x0<x1 and y0<y1,"Invalid marker rectangle")
            # Strict containment: even touching the macro boundary fails.
            if not (bounds[0]<x0<x1<bounds[2] and bounds[1]<y0<y1<bounds[3]):
                if len(rejected)<10:rejected.append((rule,s))
    require(phase in ("footer","done") and footer is not None,"Missing Magic report count")
    require(count==footer==expected_count,
        f"Magic count mismatch: parsed={count}, footer={footer}, metrics={expected_count}")
    require(not rejected,"Magic violation outside/touching SRAM boundary: "+str(rejected))
    print(f"SRAM Magic DRC guard PASS: {count} admitted markers; bbox={bounds}; zero outside/boundary violations.")
    return count

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--report",required=True)
    parser.add_argument("--def",dest="def_file",required=True)
    parser.add_argument("--count",type=int,required=True)
    args=parser.parse_args()
    try:
        check(args.report,args.def_file,args.count)
    except (ValueError,OSError) as exc:
        raise SystemExit("SRAM Magic DRC guard FAIL: "+str(exc))
