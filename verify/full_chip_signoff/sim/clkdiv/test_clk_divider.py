"""Stage S2 unit bench for clk_divider against independent Python phase-accumulator model."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

STEP = 1 << 16

class ClkDivRef:
    def __init__(self):
        self.acc = 0
        self.tick = 0

    def reset(self):
        self.acc = 0
        self.tick = 0

    def step(self, en, div_int, div_frac):
        if not en or div_int == 0:
            self.acc = 0
            self.tick = 0
        else:
            divisor = (div_int << 16) | (div_frac & 0xFFFF)
            acc_sum = self.acc + STEP
            if acc_sum >= divisor:
                self.acc = acc_sum - divisor
                self.tick = 1
            else:
                self.acc = acc_sum
                self.tick = 0
        return self.tick

async def step_and_check(dut, ref, en, div_int, div_frac, tag=""):
    await FallingEdge(dut.clk)
    dut.en.value = en
    dut.div_int.value = div_int
    dut.div_frac.value = div_frac
    await RisingEdge(dut.clk)
    exp = ref.step(en, div_int, div_frac)
    await ReadOnly()
    got = int(dut.tick.value)
    assert got == exp, f"{tag}: tick got={got} exp={exp} (en={en}, int={div_int}, frac={div_frac})"
    return got

async def reset_div(dut, ref):
    dut.rst_n.value = 0
    dut.en.value = 0
    dut.div_int.value = 1
    dut.div_frac.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    ref.reset()
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.tick.value) == 0

@cocotb.test()
async def test_directed_divisors_and_live_changes(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = ClkDivRef()
    await reset_div(dut, ref)

    # div_int = 0 -> disabled, 0 ticks
    for i in range(16):
        assert await step_and_check(dut, ref, 1, 0, 0x8000, f"div0-{i}") == 0

    # div_int = 1, 2, 3 (odd), 4 (even), 7 (odd)
    for d in (1, 2, 3, 4, 7):
        ticks = [await step_and_check(dut, ref, 1, d, 0, f"int{d}-{i}") for i in range(d * 6)]
        assert sum(ticks) == 6, f"div={d} expected 6 ticks, got {sum(ticks)}"
        # Reset cleanly between periods
        await step_and_check(dut, ref, 0, d, 0, f"dis-{d}")

    # Fractional divisors: 1.5 (0x8000), 2.25 (0x4000), 3.75 (0xC000)
    for (di, df, cycs, exp_ticks) in ((1, 0x8000, 30, 20), (2, 0x4000, 36, 16), (3, 0xC000, 30, 8)):
        ticks = [await step_and_check(dut, ref, 1, di, df, f"frac-{di}-{i}") for i in range(cycs)]
        assert sum(ticks) == exp_ticks, f"frac {di}.{df:#x}: got {sum(ticks)} exp {exp_ticks}"
        await step_and_check(dut, ref, 0, 1, 0, "clr")

    # Max divisor (65535.65535/65536): no early tick in 64 cycles, live shrink to 2 fires immediately
    for i in range(64):
        assert await step_and_check(dut, ref, 1, 0xFFFF, 0xFFFF, f"max-{i}") == 0
    # Live change to div=2 while acc=64.0 -> fires cleanly without hang or wrap error
    for i in range(80):
        await step_and_check(dut, ref, 1, 2, 0, f"shrink-{i}")

@cocotb.test()
async def test_constrained_random_clkdiv(dut):
    SEED = 0x52D1B0
    rng = random.Random(SEED)
    cocotb.log.info(f"Running 1000-cycle constrained-random clk_divider test seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = ClkDivRef()
    await reset_div(dut, ref)

    en, di, df = 1, 1, 0
    for cyc in range(1000):
        if cyc % 17 == 0 or rng.random() < 0.12:
            en = 0 if rng.random() < 0.15 else 1
            di = rng.choice([0, 1, 2, 3, 4, 5, 11, 25, 0xFFFF])
            df = rng.choice([0, 0x4000, 0x8000, 0xC000, 0xFFFF, rng.getrandbits(16)])
        await step_and_check(dut, ref, en, di, df, f"rand-{cyc}")
