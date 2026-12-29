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
from phase4102_odb_eco import (
    require, center, pname, parts, find_master, get_master,
    check_plain_net, new_buffer, pin_signature, connections,
)
from phase4102_policy import balanced_groups, centroid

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


@click.command()
@click.option("--mode", type=click.Choice(["drivers"]), required=True)
@click_odb
def main(reader, mode):
    require(reader.block.getDefUnits() == 1000, "Expected CMOS5L 1000 DBU/um")
    {"drivers": do_drivers}[mode](reader)


if __name__ == "__main__":
    main()
