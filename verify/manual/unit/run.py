#!/usr/bin/env python3
import os, sys, pathlib
from cocotb_tools.runner import get_runner
here = pathlib.Path(__file__).resolve().parent
src = (here / sys.argv[1]).resolve() if not os.path.isabs(sys.argv[1]) else pathlib.Path(sys.argv[1])
seeds = int(sys.argv[2]) if len(sys.argv) > 2 else 5
mods = "irq_interface irq_controller irq_regs irq_event_capture irq_recovery_fsm irq_watchdog la_top la_regs la_capture la_trigger".split()
r = get_runner("icarus")
build = os.environ.get("SIM_BUILD", str(here / "sim_build"))
r.build(sources=[src / f"{m}.v" for m in mods], hdl_toplevel="irq_interface", build_dir=build,
        always=True, timescale=("1ns", "1ps"))
bad = 0
for seed in range(1, seeds + 1):
    xml = r.test(hdl_toplevel="irq_interface", test_module="test_irq_la", build_dir=build, test_dir=build,
                 seed=seed, extra_env={"PYTHONPATH": str(here)})
    from cocotb_tools.check_results import get_results
    n, f = get_results(xml)
    print(f"SEED {seed}: tests={n} failed={f}")
    bad += f
print("SIM PASS" if bad == 0 else f"SIM FAIL ({bad})")
sys.exit(1 if bad else 0)
