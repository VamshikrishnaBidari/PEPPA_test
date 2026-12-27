#!/usr/bin/env python3
"""Full-chip test through the public pins only, SRAM FIFO build. Usage: python3 run.py [src_dir]"""
import pathlib, sys
from cocotb_tools.runner import get_runner
from cocotb_tools.check_results import get_results
here = pathlib.Path(__file__).resolve().parent
src = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else here / "../../src").resolve()
mods = """tt_um_protocol_emulator host_spi_ctrl_v2 p4_fifo sequencer_phase3_12 clk_divider crc_engine decoder_v4
frame_config_v4 frame_lifecycle_v5 frame_stream_v5 gpio_pad_mux_v4 instr_mem_v4 isa_extension_v4 isr_v5
osr_field_v5 osr_v6 pc_control_v3 phy_accel scratch_xy irq_interface irq_controller irq_regs irq_event_capture
irq_recovery_fsm irq_watchdog la_top la_regs la_capture la_trigger""".split()
r = get_runner("icarus")
r.build(sources=[src / f"{m}.v" for m in mods] + [here / "sram_model.v"], hdl_toplevel="tt_um_protocol_emulator",
        build_dir=here / "build", always=True, timescale=("1ns", "1ps"))
xml = r.test(hdl_toplevel="tt_um_protocol_emulator", test_module="test_chip", build_dir=here / "build",
             test_dir=here / "build", extra_env={"PYTHONPATH": str(here)})
n, f = get_results(xml)
print(f"CHIP TESTS: {n} run, {f} failed -> {'PASS' if f == 0 else 'FAIL'}")
sys.exit(1 if f else 0)
