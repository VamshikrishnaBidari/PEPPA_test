"""Pins-only tests: everything goes through SPI (ui_in[0]=CS_n, [1]=SCLK, [2]=MOSI, uo_out[3]=MISO, uo_out[1]=IRQ)."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

HALF = 12                                   # SCLK half period in core clocks (RTL needs >= 10)
CS_N, SCLK, MOSI = 0, 1, 2
# IRQ / LA registers
RAW, MASK, CLR, ACT, CAUSE, DROP, RETRY, RECOV, WDLIM, WDCTL, CTRL = \
    0x20, 0x21, 0x23, 0x24, 0x25, 0x29, 0x2A, 0x2B, 0x2D, 0x2E, 0x2F
LCTL, LSTAT, LCFG, LIDX, LLO, LHI = 0x30, 0x31, 0x34, 0x35, 0x36, 0x37
# chip registers
MODE, PINS, TXCNT, RXCNT, LASTERR, CMD, STATUS, RESULT = 0x48, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E, 0x49, 0x6C
START, ACK, SUBMIT = 0x01, 0x08, 0x10


class Chip:
    def __init__(self, dut):
        self.d, self.pins = dut, 1 << CS_N

    def _set(self, bit, v):
        self.pins = (self.pins | (1 << bit)) if v else (self.pins & ~(1 << bit))
        self.d.ui_in.value = self.pins

    async def clks(self, n):
        await ClockCycles(self.d.clk, n)

    async def reset(self):
        d = self.d
        d.ena.value, d.uio_in.value = 1, 0x01      # RX line idles high
        d.ui_in.value = self.pins = 1 << CS_N
        d.rst_n.value = 0
        await self.clks(10)
        await FallingEdge(d.clk)
        d.rst_n.value = 1
        await self.clks(20)

    async def _bit(self, out):
        self._set(MOSI, out)
        await self.clks(HALF)
        got = (int(self.d.uo_out.value) >> 3) & 1
        self._set(SCLK, 1)
        await self.clks(HALF)
        self._set(SCLK, 0)
        return got

    async def xfer(self, addr, data=None):
        read = data is None
        header = (int(read) << 31) | (addr << 24)          # single 16-bit word
        self._set(CS_N, 0)
        await self.clks(10)
        for i in range(31, -1, -1):
            await self._bit((header >> i) & 1)
        value = 0
        if read:
            for _ in range(8):
                await self._bit(0)
        for i in range(15, -1, -1):
            value = (value << 1) | await self._bit(0 if read else (data >> i) & 1)
        await self.clks(HALF)
        self._set(CS_N, 1)
        await self.clks(16)
        return value

    async def wr(self, a, v):
        await self.xfer(a, v)

    async def rd(self, a):
        return await self.xfer(a)

    async def ok(self, what):
        err = await self.rd(LASTERR)
        assert err == 0, f"{what}: bus error code {err}"

    async def wait_status(self, mask, value, what, tries=60):
        st = 0
        for _ in range(tries):
            st = await self.rd(STATUS)
            if st & mask == value:
                return st
        raise AssertionError(f"timeout waiting for {what}; STATUS={st:#06x} RECOV={await self.rd(RECOV):#06x} "
                             f"CAUSE={await self.rd(CAUSE):#04x}")

    async def push_tx(self, word):
        await self.wr(0x44, word & 0xFFFF)
        await self.wr(0x45, word >> 16)
        await self.wr(0x46, 1)

    async def submit(self, length):
        for i, v in enumerate((length, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF)):
            await self.wr(0x66 + i, v)
        await self.wr(CMD, SUBMIT)

    async def program(self, link, words, extra=()):
        for a, v in ((16, 1), (14, 8), (13, link)) + tuple(extra):   # descriptor mode, divider 8, link config
            await self.wr(0x50 + a, v)
        for i in range(8):
            await self.wr(i, words[i] if i < len(words) else 0)
        await self.ok("programming")

    async def enable_and_start(self, atomic):
        await self.wr(MODE, (atomic << 1))
        await self.wr(MODE, (atomic << 1) | 1)
        await self.wr(CMD, START)
        await self.wait_status(0x1000, 0x1000, "run_armed")


async def make(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    c = Chip(dut)
    await c.reset()
    return c


@cocotb.test()
async def tx_underrun_recovers_then_good_frame(dut):
    c = await make(dut)
    await c.program(0x0203, [0x0300])
    await c.wr(PINS, 0x01)
    await c.wr(ACT, 0x0008)                      # TX underrun: recover
    await c.wr(MASK, 0x0200)
    await c.enable_and_start(atomic=0)
    await c.push_tx(0xA5A5A5A5)                  # one word only, the frame needs two
    await c.submit(64)
    for _ in range(80):
        if (await c.rd(CAUSE)) & 0x02:
            break
    assert (await c.rd(CAUSE)) & 0x02, "no TX underrun recorded"
    # recovery done: not busy, not held, engine armed again, no frame fault
    await c.wait_status(0xD200, 0x1000, "recovery and re-arm")
    assert (await c.rd(RECOV)) & 0x0F == 0, "controller still disarmed/locked"
    assert (int(dut.uo_out.value) >> 1) & 1 == 1, "IRQ pin not latched after recovery"
    await c.wr(CLR, 0x0200)
    assert (int(dut.uo_out.value) >> 1) & 1 == 0, "IRQ pin not released"
    await c.wr(LASTERR, 1)                       # clear any code raised during the fault
    await c.push_tx(0xDEADBEEF)
    await c.push_tx(0x12345678)
    await c.submit(64)
    await c.wait_status(0x0080, 0x0080, "good frame result")
    assert await c.rd(RESULT) == 0x8000, "frame after recovery is not clean"
    await c.wr(CMD, ACK)
    await c.ok("frame after recovery")


async def rx_setup(c, residue):
    await c.program(0x0005, [0x0781, 0x0200], extra=((12, 0x0010), (6, 0x1021), (7, 0), (10, residue), (11, 0)))


@cocotb.test()
async def rx_bad_crc_is_rolled_back_in_sram(dut):
    c = await make(dut)
    await rx_setup(c, 0x0000)                    # raw CRC of 16 ones is 0x1D0F, so this must mismatch
    await c.wr(ACT, 0x0100)                      # CRC: tier 1
    await c.enable_and_start(atomic=1)
    await c.submit(16)
    for _ in range(80):
        if (await c.rd(CAUSE)) & 0x10:
            break
    assert (await c.rd(CAUSE)) & 0x10, "no CRC fault recorded"
    await c.wait_status(0x4080, 0x0000, "auto-ack")
    assert await c.rd(RXCNT) == 0, "bad frame was published into the RX FIFO"
    assert (await c.rd(STATUS)) & 0x2000, "tier 1 must not disarm the engine"


@cocotb.test()
async def rx_good_frame_is_published(dut):
    c = await make(dut)
    await rx_setup(c, 0x1D0F)
    await c.wr(ACT, 0x0100)
    await c.enable_and_start(atomic=1)
    await c.submit(16)
    await c.wait_status(0x0080, 0x0080, "frame result")
    assert await c.rd(RESULT) == 0x8000, "good frame reported as faulty"
    await c.clks(20)
    assert await c.rd(RXCNT) >= 1, "good frame not published"
    word = (await c.rd(0x41) << 16) | await c.rd(0x40)     # LSB-first shifting fills from the top
    assert word == 0xFFFF0000, f"SRAM read-back wrong: {word:#010x}"
    await c.wr(0x43, 1)
    await c.wr(CMD, ACK)


@cocotb.test()
async def watchdog_quiet_while_idle(dut):
    c = await make(dut)
    await c.program(0x0203, [0x0300])
    await c.wr(PINS, 0x01)
    await c.wr(WDLIM, 64)
    await c.wr(WDCTL, 0xC001)
    await c.wr(ACT, 0x8000)
    await c.enable_and_start(atomic=0)
    await c.clks(20000)
    assert not (await c.rd(CAUSE)) & 0x80, "watchdog fired on an idle engine"


@cocotb.test()
async def analyzer_pc_instr_and_auto_increment(dut):
    c = await make(dut)
    await c.program(0x0203, [0x0300])
    await c.enable_and_start(atomic=0)
    await c.wr(LCFG, 0x2001)                     # aux source {pc, instr}, 1 post-trigger sample
    await c.wr(LCTL, 1)
    await c.clks(20)
    await c.wr(LCTL, 2)                          # force trigger
    st = await c.rd(LSTAT)
    assert st & 0x4, f"capture not done: {st:#x}"
    await c.wr(LIDX, 0x40)                       # index 0, auto-increment
    lo, hi = await c.rd(LLO), await c.rd(LHI)
    assert lo in (0x0300, 0x0000) and hi < 32, f"unexpected pc/instr sample {hi:#x}:{lo:#x}"
    assert (await c.rd(LIDX)) & 0x3F == 1, "no auto-increment after the SPI read of 0x37"
    await c.rd(LHI)
    assert (await c.rd(LIDX)) & 0x3F == 2, "second auto-increment missing"
