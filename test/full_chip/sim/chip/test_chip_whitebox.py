"""Stage S5 RTL-only white-box robustness: synchronizer X-injection & unreachable FSM recovery."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly
from cocotb.handle import Force, Release
from cocotb.types import LogicArray
from test_chip_torture import ChipSpi, reset_chip, wait_clks, assert_no_x

async def inject_x(handle, width, dut, clks=2):
    await FallingEdge(dut.clk)
    handle.value = Force(LogicArray("X" * width))
    await wait_clks(dut, clks)
    await FallingEdge(dut.clk)
    handle.value = Release()
    await wait_clks(dut, 12)

@cocotb.test()
async def test_wb_sync_x_injection_recovery(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)
    top = dut.user_project

    targets = [
        ("top.rs", top.rs),
        ("u_spi.cs_sync", getattr(top, "u_spi").cs_sync),
        ("u_spi.sclk_sync", getattr(top, "u_spi").sclk_sync),
        ("u_engine0.u_gpio_mux.sync_ff1", top.u_engine0.u_gpio_mux.sync_ff1),
    ]
    for name, h in targets:
        w = len(h.value)
        await inject_x(h, w, dut, clks=2)
        await ReadOnly()
        v = str(h.value).lower()
        assert "x" not in v, f"Synchronizer {name} stayed X after release: {v}"
        assert_no_x(dut, f"after-X-{name}")
        if name == "top.rs":
            await reset_chip(dut)
        assert await spi.rd(0x4F) == [0x0402], f"Chip unresponsive after X injection on {name}"
        cocotb.log.info(f"WB X-injection recovery PASS: {name} (w={w})")

@cocotb.test()
async def test_wb_illegal_fsm_encodings(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)
    top = dut.user_project

    h_spi = getattr(top, "u_spi").state
    h_rec = top.u_irq_la.u_irq0.u_fsm.state
    spi_illegal = [6, 7]
    cases = [("u_irq0.u_fsm.state", h_rec, [13, 14, 15])]
    if spi_illegal:
        cases.insert(0, ("u_spi.state", h_spi, spi_illegal))
    else:
        cocotb.log.info("FSM u_spi.state has all encodings defined (0..7); none unreachable.")

    for label, handle, vals in cases:
        for enc_val in vals:
            await FallingEdge(dut.clk)
            handle.value = Force(enc_val)
            await wait_clks(dut, 1)
            await FallingEdge(dut.clk)
            handle.value = Release()
            await wait_clks(dut, 10)
            await ReadOnly()
            after = int(handle.value)
            cocotb.log.info(f"FSM {label} forced={enc_val} -> recovered={after}")
            assert after not in vals, f"FSM {label} stuck in illegal encoding {after} (forced {enc_val})"
        assert await spi.rd(0x4F) == [0x0402], f"SPI failed after forcing {label}"
    cocotb.log.info("WB illegal FSM encoding recovery PASS")
