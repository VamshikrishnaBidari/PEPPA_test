"""Project-local OpenDB ECOs, before legalization and timing/routing repair.
No edits to PDK files or existing macro/power geometry.
Invoked by the LibreLane OdbpyStep under the pinned CMOS5L flow.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import click
import odb
from reader import click_odb
from phase4102_policy import balanced_groups, centroid, distance, signal_move, macro_output_seed, clamp_seed

MACRO = "RM_IHPSG13_1P_512x32_c2_bm_bist"
BUF = "sg13cmos5l_buf_2"
LIMIT = 8
PREFIX = "p4102_"


def require(condition, description):
    if not condition:
        raise click.ClickException(description)


def rect(r):
    return r.xMin(),r.yMin(),r.xMax(),r.yMax()


def pname(p):
    return p.getInst().getName()+"/"+p.getMTerm().getName()


def center(p):
    i=p.getInst()
    a,b,c,d=rect(i.getBBox())
    return (a+c)//2,(b+d)//2


def io(p):
    return p.getMTerm().getIoType()


def same(p,q):
    return pname(p)==pname(q)


def parts(net):
    """Only single-driver flat internal signal/clock nets; reject inouts."""
    if net is None or list(net.getBTerms()):
        return None
    pins=list(net.getITerms())
    drv=[p for p in pins if io(p)=="OUTPUT"]
    loads=[p for p in pins if io(p)=="INPUT"]
    if len(drv)!=1 or not loads or len(drv)+len(loads)!=len(pins):
        return None
    return drv[0],loads


def find_master(reader, name):
    masters=[m for lib in reader.db.getLibs() for m in lib.getMasters() if m.getName()==name]
    require(len(masters)==1, f"Expected one cell master {name}")
    return masters[0]


def get_master(reader,name):
    m=find_master(reader,name)
    for pn,sig,di in (("A","SIGNAL","INPUT"),("X","SIGNAL","OUTPUT"),
                      ("VDD","POWER",None),("VSS","GROUND",None)):
        t=m.findMTerm(pn)
        # Clock buffer masters still have SIGNAL terminals in the library.
        require(t is not None and t.getSigType()==sig and (di is None or t.getIoType()==di),
                f"Unexpected {name}.{pn} interface")
    require(len([t for t in m.getMTerms() if t.getSigType() not in ("POWER","GROUND")])==2,
            f"{name} is not a two-signal-pin buffer")
    return m


def check_plain_net(net, kind):
    require(net.getSigType()==kind, f"Unexpected net type {net.getName()}")
    require(not net.isSpecial() and net.getWire() is None,
            f"Refusing to edit special/detailed-routed net {net.getName()}")


def new_buffer(block, master, name, source, out_type, seed, moved, old_out,
               preserve=False):
    """Connect all terminals explicitly. Leave legal placement to native flow.
    source may equal old_out (series) or be the original buffer input (clone).
    """
    require(not block.findInst(name) and not block.findNet(name+"_out"),
            f"ECO instance/net already exists: {name}")
    require(moved and all(p.getNet() is not None and p.getNet().getName()==old_out.getName()
                          for p in moved), f"Missing original loads on {old_out.getName()}")
    check_plain_net(old_out,out_type)
    check_plain_net(source,out_type)
    power=block.findNet("VPWR"); ground=block.findNet("VGND")
    require(power is not None and ground is not None and power.getSigType()=="POWER"
            and ground.getSigType()=="GROUND","Missing original supply nets")
    seed=clamp_seed(seed,rect(block.getCoreArea()),master.getWidth(),master.getHeight())
    make_inst=getattr(odb,"dbInst_create",None)
    make_net=getattr(odb,"dbNet_create",None)
    inst=(make_inst or odb.dbInst.create)(block,master,name)
    net=(make_net or odb.dbNet.create)(block,name+"_out")
    require(inst is not None and net is not None, "OpenDB allocation failed")
    net.setSigType(out_type)
    ndr=old_out.getNonDefaultRule()
    if ndr is not None:
        net.setNonDefaultRule(ndr)
    for terminal,n in (("A",source),("X",net),("VDD",power),("VSS",ground)):
        pin=inst.findITerm(terminal)
        require(pin is not None, f"Missing {terminal} on {name}")
        pin.connect(n)
    for p in moved:
        p.disconnect()
        p.connect(net)
    inst.setSourceType("TIMING")
    inst.setLocation(*seed)
    inst.setPlacementStatus("PLACED")
    # Protect only the inserted cell from removal; not the loads, nets or
    # neighboring gates. Native legalization may still move the cell.
    if preserve:
        inst.setDoNotTouch(True)
    for p in moved:
        require(p.getNet().getName()==net.getName(),"Load move did not take effect")
    require(len(list(net.getITerms()))==len(moved)+1,"Wrong output connection count")
    print(f"ECO added {name} source={source.getName()} target={net.getName()} moved={len(moved)} seed_dbu={seed}")


def do_sram(reader):
    block=reader.block
    inst=block.findInst("u_sram")
    require(inst is not None and inst.getMaster().getName()==MACRO and inst.getOrient()=="MX",
            "Expected original FS SRAM")
    master=get_master(reader,BUF)
    macro=rect(inst.getBBox()); core=rect(block.getCoreArea())
    plans=[]
    # All used DOUT bits have the same 64 fF limit. Seven failed previously;
    # other bits may become worst after routing changes. 32 modest buffers
    # avoid chasing bit numbers and keep SRAM-side pin wires short.
    for b in range(32):
        pn=f"A_DOUT[{b}]"
        pin=inst.findITerm(pn)
        require(pin is not None and io(pin)=="OUTPUT", f"Missing SRAM pin {pn}")
        net=pin.getNet()
        require(net is not None, f"Unconnected used SRAM output {pn}")
        p=parts(net)
        require(p is not None and same(p[0],pin),f"Unsupported SRAM output {pn}")
        check_plain_net(net,"SIGNAL")
        # Use the original LEF pin geometry transformed for FS/MX orientation.
        boxes=[box for mp in pin.getMTerm().getMPins() for box in mp.getGeometry()]
        require(len(boxes)==1 and boxes[0].getTechLayer().getName()=="Metal2",
                f"Unexpected SRAM pin shape {pn}")
        x,y,z,w=rect(boxes[0]); a,b0,c,d=macro
        physical=(a+x,d-w,a+z,d-y)
        seed=macro_output_seed(macro,physical,core,master.getWidth(),master.getHeight())
        plans.append((f"{PREFIX}sram_{b:02}",net,p[1],seed))
    for name,net,loads,seed in plans:
        new_buffer(block,master,name,net,"SIGNAL",seed,loads,net,preserve=True)
        require(len(parts(net)[1])==1,"SRAM output is not isolated")
    print(f"PHASE4102_ECO_PASS mode=sram inserted={len(plans)} skipped=0")


def do_clock(reader):
    block=reader.block
    plans=[]; skipped=0; planned={}
    # No names from the old synthesis netlist are assumed. Only clone an
    # existing non-inverting CTS buffer whose loads are all CTS buffers;
    # do not touch clock pins on flops, the root port or SRAM clock nets.
    for net in sorted(block.getNets(),key=lambda n:n.getName()):
        if net.getSigType()!="CLOCK":
            continue
        p=parts(net)
        if not p or len(p[1])<=LIMIT:
            continue
        drv,loads=p
        original=drv.getInst(); m=original.getMaster(); name=m.getName()
        if not (original.getName().startswith("clkbuf_") and
                name in ("sg13cmos5l_buf_2","sg13cmos5l_buf_4","sg13cmos5l_buf_8","sg13cmos5l_buf_16") and
                all(x.getInst().getName().startswith("clkbuf_") and
                    x.getMTerm().getName()=="A" and
                    x.getInst().getMaster().getName().startswith("sg13cmos5l_buf_") for x in loads)):
            print(f"ECO clock skip unsupported branch {net.getName()} fanout={len(loads)}")
            skipped+=1; continue
        src=original.findITerm("A").getNet()
        upstream=parts(src)
        groups=balanced_groups(loads,center,pname,LIMIT)
        extra=len(groups)-1
        if (src is None or src.getSigType()!="CLOCK" or not upstream or
                len(upstream[1])+planned.get(src.getName(),0)+extra>LIMIT):
            print(f"ECO clock skip no upstream fanout room {net.getName()}")
            skipped+=1; continue
        check_plain_net(net,"CLOCK");check_plain_net(src,"CLOCK")
        get_master(reader,name)
        planned[src.getName()]=planned.get(src.getName(),0)+extra
        loc=center(drv)
        groups.sort(key=lambda g:(distance(centroid([center(x) for x in g]),loc),tuple(pname(x) for x in g)))
        # Keep nearest group on original driver. Clones share input, not
        # a new series clock stage, and start at original driver location.
        plans.append((original,net,src,groups,loc))
    count=sum(len(groups)-1 for _,_,_,groups,_ in plans)
    require(count<=16,"Unexpected clock topology; review before cloning >16 branches")
    serial=0
    for original,net,src,groups,loc in plans:
        for group in groups[1:]:
            name=f"clkbuf_{PREFIX}{serial:03}"
            serial+=1
            new_buffer(block,original.getMaster(),name,src,"CLOCK",loc,group,net)
        require(len(parts(net)[1])<=LIMIT and len(parts(src)[1])<=LIMIT,"Clock fanout split invalid")
    print(f"PHASE4102_ECO_PASS mode=clock inserted={count} skipped={skipped}")


# Phase 4.10.4 final DEF + all-corner checks.rpt, verified against step 52.
SLEW_TARGETS = (
    ('_26570_', '_16158_', 'sg13cmos5l_a221oi_1'),
    ('_39656_', '_06984_', 'sg13cmos5l_a221oi_1'),
    ('_35701_', '_03479_', 'sg13cmos5l_nor3_1'),
    ('_39676_', '_07001_', 'sg13cmos5l_a221oi_1'),
    ('_38225_', '_05700_', 'sg13cmos5l_a221oi_1'),
    ('_33526_', '_18681_', 'sg13cmos5l_nor3_1'),
    ('_36049_', '_03792_', 'sg13cmos5l_o21ai_1'),
    ('_24656_', '_10347_', 'sg13cmos5l_nand4_1'),
    ('_39762_', '_07079_', 'sg13cmos5l_a221oi_1'),
    ('_27160_', '_11979_', 'sg13cmos5l_nor4_1'),
    ('_33499_', '_18656_', 'sg13cmos5l_nor3_1'),
    ('_38002_', '_05504_', 'sg13cmos5l_nor2_1'),
    ('_25392_', '_16052_', 'sg13cmos5l_nor4_1'),
    ('_37199_', '_04782_', 'sg13cmos5l_nor4_1'),
    ('_39700_', '_07023_', 'sg13cmos5l_o21ai_1'),
    ('_37956_', '_05462_', 'sg13cmos5l_o21ai_1'),
    ('_33988_', '_19094_', 'sg13cmos5l_nor3_1'),
    ('_38054_', '_05549_', 'sg13cmos5l_o21ai_1'),
    ('_36114_', '_03850_', 'sg13cmos5l_o21ai_1'),
    ('_37709_', '_05241_', 'sg13cmos5l_nor3_1'),
    ('_24630_', '_10324_', 'sg13cmos5l_a221oi_1'),
    ('_33532_', '_18686_', 'sg13cmos5l_nor2_1'),
    ('_34092_', '_19183_', 'sg13cmos5l_nor2_1'),
    ('_39349_', '_06707_', 'sg13cmos5l_o21ai_1'),
    ('_23456_', '_09625_', 'sg13cmos5l_nor3_1'),
)
FANOUT_TARGETS = (
    ('_41652_', 'Q', 'u_engine.crc_reg[21]', 'sg13cmos5l_dfrbpq_1', 4),
    ('_33542_', 'Y', '_18695_', 'sg13cmos5l_nand2_1', 2),
    ('_35389_', 'X', '_03257_', 'sg13cmos5l_a21o_1', 2),
    ('_40203_', 'Q', 'tick', 'sg13cmos5l_dfrbpq_1', 2),
    ('_41416_', 'Q', 'u_engine.isr_value[6]', 'sg13cmos5l_dfrbpq_1', 2),
    ('_41643_', 'Q', 'u_engine.crc_reg[12]', 'sg13cmos5l_dfrbpq_1', 2),
    ('_41644_', 'Q', 'u_engine.crc_reg[13]', 'sg13cmos5l_dfrbpq_1', 2),
    ('place3171', 'X', 'net3171', 'sg13cmos5l_buf_1', 2),
    ('place3301', 'X', 'net3301', 'sg13cmos5l_buf_1', 2),
    ('place3369', 'X', 'net3369', 'sg13cmos5l_buf_1', 2),
    ('place4224', 'X', 'net4224', 'sg13cmos5l_buf_1', 2),
    ('place4425', 'X', 'net4425', 'sg13cmos5l_buf_1', 2),
)


def pin_signature(master):
    return sorted((m.getName(),m.getIoType(),m.getSigType()) for m in master.getMTerms())


def connections(inst):
    return {p.getMTerm().getName():p.getNet().getName() if p.getNet() is not None else None
            for p in inst.getITerms()}


def normalize_net(name):
    return name.replace(chr(92), "")


def matched_driver(reader, inst_name, pin_name, net_name, master_name):
    inst=reader.block.findInst(inst_name)
    if not inst or inst.getMaster().getName()!=master_name or inst.isDoNotTouch():
        return None
    pin=inst.findITerm(pin_name)
    if not pin or not pin.getNet() or normalize_net(pin.getNet().getName())!=normalize_net(net_name):
        return None
    net=pin.getNet()
    p=parts(net)
    if not p or not same(p[0],pin) or net.getSigType()!="SIGNAL":
        return None
    check_plain_net(net,"SIGNAL")
    return net,pin,p[1]


def upsize_slew_targets(reader):
    block=reader.block; count=0; buffered=0; skipped=0
    master=get_master(reader,BUF)
    for inst_name,net_name,cell in SLEW_TARGETS:
        match=matched_driver(reader,inst_name,"Y",net_name,cell)
        if not match:
            print(f"ECO slew skip changed/already repaired driver {inst_name}")
            skipped+=1; continue
        net,drv,loads=match
        inst=drv.getInst()
        replacement_name=cell[:-1]+"2"
        replacements=[m for lib in reader.db.getLibs() for m in lib.getMasters()
                      if m.getName()==replacement_name]
        require(len(replacements)<=1, f"Ambiguous {replacement_name}")
        if replacements and pin_signature(inst.getMaster())==pin_signature(replacements[0]):
            old=connections(inst)
            require(inst.swapMaster(replacements[0]), f"Unable to upsize {inst_name}")
            require(connections(inst)==old, f"Upsize changed connectivity of {inst_name}")
            count+=1
            print(f"ECO slew upsize {inst_name} on {net_name}: {cell} -> {replacement_name}")
        else:
            # Some complex gates have no stronger compatible master. Isolate
            # their load with a small buffer, at most six sinks per new branch.
            groups=balanced_groups(loads,center,pname,6)
            require(len(groups)<=3, f"Unexpected slew load count on {net_name}")
            for idx,group in enumerate(groups):
                new_buffer(block,master,f"p4105_slew_{inst_name.strip('_')}_{idx}",
                           net,"SIGNAL",centroid([center(x) for x in group]),group,net)
                buffered+=1
            print(f"ECO slew buffered {inst_name} on {net_name}: branches={len(groups)}")
    print(f"PHASE4102_SLEW_UPSIZE count={count}")
    print(f"PHASE4105_SLEW_PASS upsized={count} buffered={buffered} skipped={skipped}")
    return count


def fanout_partition(loads, position, key, driver, reserve):
    # Reserve room for observed late diodes. The original driver also sees
    # the new buffer inputs; include them in the fanout calculation.
    n=len(loads)
    cap=LIMIT-reserve
    ordered=sorted(loads,key=lambda p:(distance(position(p),driver),key(p)))
    for keep in range(min(n//2,cap-1),-1,-1):
        moved=ordered[keep:]
        if not moved:
            continue
        groups=balanced_groups(moved,position,key,6)
        if keep+len(groups)<=cap:
            return ordered[:keep],groups
    raise ValueError("cannot reserve fanout headroom")


def reserve_late_fanout(reader):
    count=0; skipped=0; already=0
    block=reader.block; master=get_master(reader,BUF)
    for inst,pin,net_name,cell,reserve in FANOUT_TARGETS:
        match=matched_driver(reader,inst,pin,net_name,cell)
        if not match:
            print(f"ECO fanout skip changed driver {inst} {net_name}")
            skipped+=1; continue
        net,drv,loads=match
        if len(loads)<=LIMIT-reserve:
            already+=1; continue
        require(len(loads)<=15,f"Unexpected late fanout on {net_name}")
        keep,groups=fanout_partition(loads,center,pname,center(drv),reserve)
        for idx,group in enumerate(groups):
            name=f"p4105_fan_{inst.strip('_')}_{idx}"
            new_buffer(block,master,name,net,"SIGNAL",centroid([center(x) for x in group]),group,net,preserve=True)
            count+=1
        require(len(parts(net)[1])<=LIMIT-reserve,"Insufficient original-net fanout headroom")
    print(f"PHASE4105_FANOUT_PASS inserted={count} already_safe={already} skipped={skipped}")


def protect_final_antenna(reader):
    # The final Metal3 violation was a single gate on a two-terminal net.
    # A native diode is added before ordinary legalization/rerouting,
    # not on detailed-routed geometry. Exact driver/sink identity required.
    match=matched_driver(reader,"_31782_","X","_17114_","sg13cmos5l_and3_1")
    if not match:
        print("PHASE4105_ANTENNA_TARGET skipped=changed_driver"); return
    net,drv,loads=match
    sinks=[p for p in loads if pname(p)=="_31789_/A2" and
           p.getInst().getMaster().getName()=="sg13cmos5l_a221oi_1"]
    if len(sinks)!=1:
        print("PHASE4105_ANTENNA_TARGET skipped=changed_sink"); return
    diode_name="sg13cmos5l_antennanp"
    if any(p.getInst().getMaster().getName()==diode_name for p in loads):
        print("PHASE4105_ANTENNA_TARGET existing=1"); return
    if len(loads)!=1:
        print("PHASE4105_ANTENNA_TARGET skipped=changed_loads"); return
    block=reader.block; master=find_master(reader,diode_name)
    terminals=list(master.getMTerms())
    signal=[t for t in terminals if t.getSigType() not in ("POWER","GROUND")]
    require(len(signal)==1 and signal[0].getName()=="A" and
            signal[0].getIoType()=="INPUT","Unexpected diode signal interface")
    supply={"POWER":block.findNet("VPWR"),"GROUND":block.findNet("VGND")}
    for kind,n in supply.items():
        require(n is not None and n.getSigType()==kind,"Missing diode supply")
    # Match the reference native diode's actual supply terminals; no
    # assumption about which supply pins exist on this PDK diode master.
    refs=[i for i in block.getInsts() if i.getMaster().getName()==diode_name]
    require(refs,"No native diode available to validate supply mapping")
    for t in terminals:
        kind=t.getSigType()
        if kind in supply:
            rp=refs[0].findITerm(t.getName())
            require(rp is not None and rp.getNet() is not None and
                    rp.getNet().getName()==supply[kind].getName(),"Unexpected native diode supply")
    name="p4105_target_diode"
    require(not block.findInst(name),"Duplicate target diode")
    create=getattr(odb,"dbInst_create",None) or odb.dbInst.create
    inst=create(block,master,name)
    require(inst is not None,"Diode allocation failed")
    for t in terminals:
        p=inst.findITerm(t.getName())
        require(p is not None,"Missing diode terminal")
        p.connect(net if t.getName()=="A" else supply[t.getSigType()])
    inst.setLocation(*clamp_seed(center(sinks[0]),rect(block.getCoreArea()),master.getWidth(),master.getHeight()))
    inst.setPlacementStatus("PLACED")
    inst.setDoNotTouch(True)
    require(inst.findITerm("A").getNet().getName()==net.getName(),"Diode connection failed")
    print("PHASE4105_ANTENNA_TARGET inserted=1 net=_17114_")


def late_diode_risk(drv, net):
    """Retain the structurally guarded logical CSR hint, not old generated IDs."""
    inst=drv.getInst()
    if inst.getMaster().getName().startswith("sg13cmos5l_buf_"):
        a=inst.findITerm("A")
        return bool(a and a.getNet() and a.getNet().getName()=="u_engine.csr_wdata[15]")
    return False


def do_antenna(reader):
    block=reader.block; master=get_master(reader,BUF)
    protect_final_antenna(reader)
    upsize_slew_targets(reader)
    reserve_late_fanout(reader)
    plans=[]; skipped=0
    for net in sorted(block.getNets(),key=lambda n:n.getName()):
        if net.getSigType()!="SIGNAL":
            continue
        p=parts(net)
        if not p or len(p[1])<LIMIT:
            continue
        drv,loads=p
        if not (any(x.getInst().getMaster().getName()=="sg13cmos5l_antennanp" for x in loads)
                or late_diode_risk(drv,net)):
            continue
        # Also split an antenna-loaded 8-load net to reserve headroom for
        # one late diode. No edits to other signals, reset, clocks, pads.
        if (len(loads)>2*LIMIT-1 or drv.getInst().getMaster().isBlock()
            or drv.getInst().getName().startswith(PREFIX+"sram_")):
            print(f"ECO antenna skip unsupported {net.getName()} fanout={len(loads)}")
            skipped+=1;continue
        check_plain_net(net,"SIGNAL")
        _,moved=signal_move(loads,center,pname,center(drv),LIMIT)
        plans.append((net,moved,centroid([center(x) for x in moved])))
    require(len(plans)<=64,"Unexpected antenna fanout population; inspect rather than blanket buffer")
    for idx,(net,loads,seed) in enumerate(plans):
        new_buffer(block,master,f"{PREFIX}ant_{idx:03}",net,"SIGNAL",seed,loads,net)
        require(len(parts(net)[1])<=LIMIT,"Antenna split still overloaded")
    print(f"PHASE4102_ECO_PASS mode=antenna inserted={len(plans)} skipped={skipped}")


@click.command()
@click.option("--mode", type=click.Choice(["sram","clock","antenna"]),required=True)
@click_odb
def main(reader,mode):
    require(reader.block.getDefUnits()==1000,"Expected CMOS5L 1000 DBU/um")
    {"sram":do_sram,"clock":do_clock,"antenna":do_antenna}[mode](reader)


if __name__=="__main__":
    main()
