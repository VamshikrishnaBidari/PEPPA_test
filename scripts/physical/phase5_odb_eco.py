"""Project-local Phase 5 OpenDB ECO: upsize overloaded fanout buffers/inverters
and _1 drivers, or insert a local buffer to isolate overloaded _1-only cells.
Invoked by the LibreLane OdbpyStep after OpenROAD.RepairDesignPostGPL and
before OpenROAD.DetailedPlacement.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import click
from reader import click_odb
from math import ceil
from phase4102_odb_eco import (
    MACRO, require, rect, io, center, pname, parts, find_master, get_master,
    check_plain_net, new_buffer, pin_signature, connections,
)
from phase4102_policy import balanced_groups, centroid, clamp_seed

PREFIX = "p5_"
FANOUT_LIMIT = 8
SRAM_BRANCH_MAX = 7
WIRE_CAP_FF_PER_UM = 0.092   # SG13CMOS5L Metal3 cap/um
PIN_CAP_FF = 3.5             # conservative stdcell input pin cap
MAX_ISOLATED = 512           # fail-closed guard against runaway insertion
CLK_PIN_NAMES = frozenset({"CLK", "GCLK", "A_CLK", "A_BIST_CLK"})
SKIP_MASTER_SUBSTRS = (
    "lgcp", "dlygate", "tiehi", "tielo", "antennanp",
    "fill_", "decap_", "ebufn", "einvn",
)


def find_master_optional(reader, name):
    """Return master matching name across reader.db libs, or None if absent."""
    matches = [
        m for lib in reader.db.getLibs()
        for m in lib.getMasters()
        if m.getName() == name
    ]
    require(len(matches) <= 1, f"Ambiguous cell master {name}")
    return matches[0] if matches else None


def net_hpwl_um(drv, loads):
    """Manhattan bounding-box half-perimeter in um (1000 DBU/um)."""
    pts = [center(p) for p in [drv] + list(loads)]
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    return ((max(xs) - min(xs)) + (max(ys) - min(ys))) / 1000.0


def is_protected_net(drv, loads):
    """True for nets whose driver or sinks must not be touched by Phase 5 ECO."""
    inst = drv.getInst()
    master = inst.getMaster()
    if inst.isDoNotTouch():
        return True
    if master.isBlock():
        return True
    if inst.getName().startswith(("clkbuf_", "p4102_", PREFIX)):
        return True
    mname = master.getName()
    if any(sub in mname for sub in SKIP_MASTER_SUBSTRS):
        return True
    if any(p.getMTerm().getName() in CLK_PIN_NAMES for p in loads):
        return True
    return False


def safe_swap(reader, inst, target_name):
    """Swap inst to target_name only if present with identical pin signature."""
    target = find_master_optional(reader, target_name)
    if target is None or pin_signature(inst.getMaster()) != pin_signature(target):
        return False
    before = connections(inst)
    require(inst.swapMaster(target), f"Unable to swap {inst.getName()} to {target_name}")
    require(connections(inst) == before, f"Swap changed connectivity of {inst.getName()}")
    return True


def do_drivers(reader):
    block = reader.block
    swap_buf_plans = []
    swap_gate_plans = []
    iso_plans = []
    sram_fan_plans = []
    planned_swap_insts = set()
    protected_insts = set()
    skipped_prot = 0

    # Snapshot all eligible flat internal SIGNAL nets before mutating the DB
    # so newly created p5_drv_*_out / p5_sram_fan_*_out nets are never re-processed.
    for net in sorted(block.getNets(), key=lambda n: n.getName()):
        if net.getSigType() != "SIGNAL" or net.isSpecial() or net.getWire() is not None:
            continue
        p = parts(net)
        if p is None:
            continue
        drv, loads = p
        inst = drv.getInst()
        iname = inst.getName()
        # Pass C — Split overloaded p4102_sram_* output nets (>FANOUT_LIMIT loads)
        # without modifying the DoNotTouch p4102_sram_* cell or u_sram/A_DOUT[*].
        if iname.startswith("p4102_sram_") and len(loads) > FANOUT_LIMIT:
            if any(lp.getMTerm().getName() in CLK_PIN_NAMES for lp in loads):
                skipped_prot += 1
                protected_insts.add(iname)
                continue
            groups = balanced_groups(loads, center, pname, SRAM_BRANCH_MAX)
            require(
                len(groups) <= FANOUT_LIMIT,
                f"Unexpected SRAM fanout branch count on {net.getName()}: {len(groups)}",
            )
            sram_fan_plans.append((net, groups))
            skipped_prot += 1
            protected_insts.add(iname)
            continue
        if is_protected_net(drv, loads):
            skipped_prot += 1
            protected_insts.add(iname)
            continue

        hpwl_um = net_hpwl_um(drv, loads)
        est_cap = len(loads) * PIN_CAP_FF + hpwl_um * WIRE_CAP_FF_PER_UM
        mname = inst.getMaster().getName()

        # Pass A — Overloaded buf_1 / inv_1 fanout-tree upsizing
        if mname == "sg13cmos5l_buf_1":
            target_name = None
            if est_cap >= 160.0:
                target_name = "sg13cmos5l_buf_8"
            elif est_cap >= 90.0:
                target_name = "sg13cmos5l_buf_4"
            elif est_cap >= 45.0:
                target_name = "sg13cmos5l_buf_2"
            if target_name is not None and inst.getName() not in planned_swap_insts:
                swap_buf_plans.append((inst, target_name, net.getName(), mname, est_cap, hpwl_um))
                planned_swap_insts.add(inst.getName())
        elif mname == "sg13cmos5l_inv_1":
            target_name = None
            if est_cap >= 90.0:
                target_name = "sg13cmos5l_inv_4"
            elif est_cap >= 45.0:
                target_name = "sg13cmos5l_inv_2"
            if target_name is not None and inst.getName() not in planned_swap_insts:
                swap_buf_plans.append((inst, target_name, net.getName(), mname, est_cap, hpwl_um))
                planned_swap_insts.add(inst.getName())
        # Pass B — Overloaded _1 combinational/flop drivers
        elif mname.startswith("sg13cmos5l_") and mname.endswith("_1") and (
            est_cap >= 45.0 or hpwl_um >= 150.0
        ):
            target_name = mname[:-1] + "2"
            target = find_master_optional(reader, target_name)
            if target is not None and pin_signature(inst.getMaster()) == pin_signature(target):
                if inst.getName() not in planned_swap_insts:
                    swap_gate_plans.append((inst, target_name, net.getName(), mname, est_cap, hpwl_um))
                    planned_swap_insts.add(inst.getName())
            elif est_cap >= 60.0:
                buf_name = "sg13cmos5l_buf_4" if est_cap >= 100.0 else "sg13cmos5l_buf_2"
                iso_plans.append((net, center(drv), list(loads), buf_name, mname, est_cap, hpwl_um))

    require(
        len(iso_plans) <= MAX_ISOLATED,
        f"Unexpected heavy-driver isolation count: {len(iso_plans)}",
    )
    # Fail closed before any DB mutation if required buffer masters are missing/invalid.
    needed_bufs = {p[3] for p in iso_plans}
    if sram_fan_plans:
        needed_bufs.add("sg13cmos5l_buf_2")
    buf_masters = {
        buf_name: get_master(reader, buf_name)
        for buf_name in sorted(needed_bufs)
    }
    # Do not swap a multi-output instance if any of its other nets are protected.
    swap_buf_plans = [p for p in swap_buf_plans if p[0].getName() not in protected_insts]
    swap_gate_plans = [p for p in swap_gate_plans if p[0].getName() not in protected_insts]

    upsized_buf = 0
    for inst, target_name, net_name, old_name, est_cap, hpwl_um in swap_buf_plans:
        if safe_swap(reader, inst, target_name):
            upsized_buf += 1
            print(
                f"ECO p5 buf swap {inst.getName()} on {net_name}: "
                f"{old_name} -> {target_name} est_cap={est_cap:.1f}fF hpwl={hpwl_um:.1f}um"
            )

    upsized_gate = 0
    for inst, target_name, net_name, old_name, est_cap, hpwl_um in swap_gate_plans:
        if safe_swap(reader, inst, target_name):
            upsized_gate += 1
            print(
                f"ECO p5 gate swap {inst.getName()} on {net_name}: "
                f"{old_name} -> {target_name} est_cap={est_cap:.1f}fF hpwl={hpwl_um:.1f}um"
            )

    isolated_complex = 0
    for idx, (net, seed, loads, buf_name, old_name, est_cap, hpwl_um) in enumerate(iso_plans):
        check_plain_net(net, "SIGNAL")
        name = f"{PREFIX}drv_{idx:04}"
        new_buffer(block, buf_masters[buf_name], name, net, "SIGNAL", seed, loads, net, preserve=False)
        isolated_complex += 1
        print(
            f"ECO p5 isolate {name} ({buf_name}) on {net.getName()} "
            f"drv_master={old_name} est_cap={est_cap:.1f}fF hpwl={hpwl_um:.1f}um"
        )

    sram_fan_split = 0
    for net, groups in sram_fan_plans:
        check_plain_net(net, "SIGNAL")
        for group in groups:
            name = f"{PREFIX}sram_fan_{sram_fan_split:03}"
            seed = centroid([center(x) for x in group])
            new_buffer(block, buf_masters["sg13cmos5l_buf_2"], name, net, "SIGNAL", seed, group, net, preserve=False)
            sram_fan_split += 1
        require(
            len(parts(net)[1]) <= FANOUT_LIMIT,
            f"SRAM output fanout split invalid on {net.getName()}",
        )

    print(
        f"PHASE5_ECO_PASS mode=drivers upsized_buf={upsized_buf} "
        f"upsized_gate={upsized_gate} isolated_complex={isolated_complex} "
        f"sram_fan_split={sram_fan_split} skipped_prot={skipped_prot}"
    )


def macro_pin_seed(macro, pin_boxes, orient, core, width, height, halo=10000, margin=6000):
    """Transform all macro pin boxes into chip DBU and seed outside the nearest edge."""
    mx0, my0, mx1, my1 = macro
    require(pin_boxes, "Macro pin has no geometry boxes")
    tboxes = []
    for box in pin_boxes:
        x0, y0, x1, y1 = rect(box)
        if orient == "MX":
            tboxes.append((mx0 + x0, my1 - y1, mx0 + x1, my1 - y0))
        elif orient == "R0":
            tboxes.append((mx0 + x0, my0 + y0, mx0 + x1, my0 + y1))
        else:
            raise ValueError(f"Unsupported macro orientation: {orient}")
    px0 = min(b[0] for b in tboxes)
    py0 = min(b[1] for b in tboxes)
    px1 = max(b[2] for b in tboxes)
    py1 = max(b[3] for b in tboxes)
    pcx = (px0 + px1) // 2
    pcy = (py0 + py1) // 2
    edges = (
        (my1 - pcy, (pcx - width // 2, my1 + halo + margin)),
        (pcy - my0, (pcx - width // 2, my0 - halo - margin - height)),
        (mx1 - pcx, (mx1 + halo + margin, pcy - height // 2)),
        (pcx - mx0, (mx0 - halo - margin - width, pcy - height // 2)),
    )
    _, seed = min(edges, key=lambda e: e[0])
    return clamp_seed(seed, core, width, height)


def do_sram_in(reader):
    block = reader.block
    inst = block.findInst("u_sram")
    require(
        inst is not None and inst.getMaster().getName() == MACRO and inst.getOrient() in ("MX", "R0"),
        "Expected u_sram macro with MX or R0 orientation",
    )
    buf_master = get_master(reader, "sg13cmos5l_buf_8")
    macro = rect(inst.getBBox())
    core = rect(block.getCoreArea())
    orient = inst.getOrient()
    bw, bh = buf_master.getWidth(), buf_master.getHeight()

    plans = []
    skipped_tie = 0
    skipped_other = 0

    for pin in sorted(inst.getITerms(), key=lambda p: p.getMTerm().getName()):
        mterm = pin.getMTerm()
        pin_name = mterm.getName()
        if io(pin) != "INPUT":
            skipped_other += 1
            continue
        if mterm.getSigType() in ("POWER", "GROUND", "CLOCK"):
            skipped_other += 1
            continue
        if pin_name in CLK_PIN_NAMES or "CLK" in pin_name:
            skipped_other += 1
            continue
        net = pin.getNet()
        if net is None or net.getSigType() != "SIGNAL" or net.isSpecial() or net.getWire() is not None:
            skipped_other += 1
            continue
        drv_iterms = [p for p in net.getITerms() if io(p) == "OUTPUT"]
        in_bterms = [bt for bt in net.getBTerms() if bt.getIoType() == "INPUT"]
        if not drv_iterms and not in_bterms:
            skipped_other += 1
            continue
        if any(
            sub in p.getInst().getMaster().getName().lower()
            for p in drv_iterms
            for sub in ("tiehi", "tielo")
        ):
            skipped_tie += 1
            continue
        if any(p.getInst().getName().startswith(f"{PREFIX}sram_in_") for p in drv_iterms):
            skipped_other += 1
            continue
        boxes = [box for mp in mterm.getMPins() for box in mp.getGeometry()]
        seed = macro_pin_seed(macro, boxes, orient, core, bw, bh)
        plans.append((pin, net, seed))

    require(len(plans) <= 128, f"Unexpected u_sram input pin count: {len(plans)}")

    inserted = 0
    for idx, (pin, net, seed) in enumerate(plans):
        check_plain_net(net, "SIGNAL")
        name = f"{PREFIX}sram_in_{idx:03}"
        new_buffer(block, buf_master, name, net, "SIGNAL", seed, [pin], net, preserve=False)
        out_net = pin.getNet()
        require(
            out_net is not None and out_net.getName() == name + "_out" and len(list(out_net.getITerms())) == 2,
            f"SRAM input buffer output invalid for {pin.getMTerm().getName()}",
        )
        inserted += 1

    print(
        f"PHASE5_ECO_PASS mode=sram_in inserted={inserted} "
        f"skipped_tie={skipped_tie} skipped_other={skipped_other}"
    )
    isolate_signoff_drv_nets(reader)


SIGNOFF_DRV_FIX_TARGETS = (
    ("_48492_", 4),
    ("_26630_", 3),
    ("_30159_", 4),
)


def isolate_signoff_drv_nets(reader):
    """Isolate the 3 signoff DRV nets with non-inverting sg13cmos5l_buf_4 cells."""
    block = reader.block
    buf4 = get_master(reader, "sg13cmos5l_buf_4")
    total_inserted = 0

    for inst_name, max_per_buf in SIGNOFF_DRV_FIX_TARGETS:
        inst = block.findInst(inst_name)
        require(inst is not None, f"Targeted DRV driver not found: {inst_name}")
        out_pins = [p for p in inst.getITerms() if io(p) == "OUTPUT"]
        require(len(out_pins) == 1, f"Expected single output pin on {inst_name}, got {len(out_pins)}")
        out_pin = out_pins[0]
        net = out_pin.getNet()
        require(net is not None, f"Targeted DRV driver {inst_name} output is unconnected")
        check_plain_net(net, "SIGNAL")
        require(not list(net.getBTerms()), f"Unexpected top-level BTerm on {net.getName()}")

        loads = [p for p in net.getITerms() if p != out_pin]
        require(len(loads) > 0, f"No loads found on targeted DRV net {net.getName()}")
        if all(p.getInst().getName().startswith(f"{PREFIX}drv_fix_") for p in loads):
            print(f"ECO p5 drv_fix skip {inst_name} on {net.getName()} (already isolated)")
            continue

        seed = inst.getLocation()
        ordered = sorted(
            loads,
            key=lambda p: (
                center(p)[0],
                center(p)[1],
                p.getInst().getName(),
                p.getMTerm().getName(),
            ),
        )
        k = ceil(len(ordered) / max_per_buf)
        q, r = divmod(len(ordered), k)
        groups = []
        offset = 0
        for g in range(k):
            size = q + (g < r)
            groups.append(ordered[offset:offset + size])
            offset += size

        inserted_names = set()
        for gidx, group in enumerate(groups):
            name = f"{PREFIX}drv_fix_{inst_name.strip('_')}_{gidx}"
            new_buffer(block, buf4, name, net, "SIGNAL", seed, group, net, preserve=False)
            inserted_names.add(name)
            total_inserted += 1

        for p in loads:
            pnet = p.getNet()
            require(
                pnet is not None and pnet.getName().startswith(f"{PREFIX}drv_fix_") and pnet.getName().endswith("_out"),
                f"Load {pname(p)} was not moved onto a p5_drv_fix_*_out net",
            )
        remaining_loads = [p for p in net.getITerms() if p != out_pin]
        require(
            len(remaining_loads) == len(inserted_names)
            and {p.getInst().getName() for p in remaining_loads} == inserted_names,
            f"Original net {net.getName()} does not drive only inserted p5_drv_fix buffers",
        )
        print(
            f"ECO p5 drv_fix {inst_name} on {net.getName()}: "
            f"loads={len(loads)} branches={len(groups)} sizes={[len(g) for g in groups]}"
        )

    print(
        f"PHASE5_ECO_PASS mode=sram_in_drv_fix drivers={len(SIGNOFF_DRV_FIX_TARGETS)} "
        f"inserted={total_inserted}"
    )


@click.command()
@click.option("--mode", type=click.Choice(["drivers", "sram_in"]), required=True)
@click_odb
def main(reader, mode):
    require(reader.block.getDefUnits() == 1000, "Expected CMOS5L 1000 DBU/um")
    {"drivers": do_drivers, "sram_in": do_sram_in}[mode](reader)


if __name__ == "__main__":
    main()
