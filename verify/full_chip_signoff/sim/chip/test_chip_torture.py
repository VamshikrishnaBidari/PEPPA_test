"""Stage S5 full-chip adversarial torture suite (100% public pins only; GLS-reusable)."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

NOP = 0x07C0
def enc(op, sub, opnd, delay=0, ss=None):
    ss_bits = 0 if ss is None else (0x1000 | ((ss & 1) << 11))
    return ((delay & 7) << 13) | ss_bits | ((op & 7) << 8) | ((sub & 7) << 5) | (opnd & 0x1F)

JMP  = lambda cond, addr, **kw: enc(0, cond, addr, **kw)
PULL = lambda width=0, block=True, **kw: enc(4, 1 if block else 0, width & 0x1F, **kw)
PUSH = lambda width=0, block=True, **kw: enc(4, 5 if block else 4, width & 0x1F, **kw)
MOV  = lambda dst, op, src, **kw: enc(5, dst, ((op & 3) << 3) | (src & 7), **kw)
STREAM_TX = lambda **kw: enc(3, 0, 0, **kw)

def bswap32(w):
    return (((w & 0xFF) << 24) | (((w >> 8) & 0xFF) << 16) |
            (((w >> 16) & 0xFF) << 8) | ((w >> 24) & 0xFF))

async def wait_clks(dut, n):
    for _ in range(n):
        await RisingEdge(dut.clk)

def assert_no_x(dut, tag=""):
    for s in ("uo_out", "uio_out", "uio_oe"):
        v = str(getattr(dut, s).value).lower()
        assert "x" not in v and "z" not in v, f"{tag} X/Z on {s}={v}"

class ChipSpi:
    def __init__(self, dut, half_clks=4):
        self.dut = dut
        self.half = half_clks

    async def clk_bit(self, mosi=0, qin=0):
        await FallingEdge(self.dut.clk)
        base_ui = ((qin & 0xF) << 3) | ((mosi & 1) << 2)
        self.dut.ui_in.value = base_ui
        await wait_clks(self.dut, self.half)
        await ReadOnly()
        uo = int(self.dut.uo_out.value)
        miso = (uo >> 3) & 1
        qout = (uo >> 4) & 0xF
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = base_ui | 0x02
        await wait_clks(self.dut, self.half)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = base_ui
        return miso, qout

    async def xfer(self, read, addr, words=(), n=1, mode=None, quad=True, eng=0):
        if mode is None:
            mode = 2 if (n > 1 or len(words) > 1) else 0
        cnt = n if read else len(words)
        b0 = ((1 if read else 0) << 7) | (addr & 0x7F)
        b1 = ((mode & 3) << 6) | ((1 if quad else 0) << 5) | ((1 if eng else 0) << 4)
        hdr = bytes([b0, b1, ((cnt - 1) >> 8) & 0xFF, (cnt - 1) & 0xFF])
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01
        await wait_clks(self.dut, 4)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x00
        await wait_clks(self.dut, 4)
        for b in hdr:
            for sh in range(7, -1, -1):
                await self.clk_bit((b >> sh) & 1)
        out = []
        if read:
            for _ in range(8):
                await self.clk_bit(0)
            for _ in range(n):
                w = 0
                if quad:
                    for _ in range(4):
                        _, q = await self.clk_bit(0)
                        w = (w << 4) | q
                else:
                    for _ in range(16):
                        m, _ = await self.clk_bit(0)
                        w = (w << 1) | m
                out.append(w)
        else:
            for w in words:
                if quad:
                    for sh in (12, 8, 4, 0):
                        await self.clk_bit(0, (w >> sh) & 0xF)
                else:
                    for sh in range(15, -1, -1):
                        await self.clk_bit((w >> sh) & 1)
        await wait_clks(self.dut, 4)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01
        await wait_clks(self.dut, 4)
        return out

    async def wr(self, addr, *words, eng=0, fixed=False):
        mode = 1 if fixed else (2 if len(words) > 1 else 0)
        await self.xfer(False, addr, words=words, mode=mode, quad=True, eng=eng)

    async def rd(self, addr, n=1, eng=0, fixed=False):
        mode = 1 if fixed else (2 if n > 1 else 0)
        return await self.xfer(True, addr, n=n, mode=mode, quad=True, eng=eng)

    async def raw_hdr_start(self, read, addr, mode=0, quad=True, eng=0, cnt=1):
        b0 = ((1 if read else 0) << 7) | (addr & 0x7F)
        b1 = ((mode & 3) << 6) | ((1 if quad else 0) << 5) | ((1 if eng else 0) << 4)
        hdr = bytes([b0, b1, ((cnt - 1) >> 8) & 0xFF, (cnt - 1) & 0xFF])
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01
        await wait_clks(self.dut, 4)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x00
        await wait_clks(self.dut, 4)
        return hdr

    async def cs_high(self):
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01
        await wait_clks(self.dut, 6)

async def reset_chip(dut, hold=8, post=8):
    await FallingEdge(dut.clk)
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0x01
    dut.uio_in.value = 0x00
    await wait_clks(dut, hold)
    await ReadOnly()
    assert int(dut.uo_out.value) == 0, f"uo_out!=0 in reset: {dut.uo_out.value}"
    assert int(dut.uio_oe.value) == 0, f"uio_oe!=0 in reset: {dut.uio_oe.value}"
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, post)
    await ReadOnly()
    assert_no_x(dut, "post-reset")

def prog_echo():
    return [PULL(0, True), MOV(4, 0, 5), PUSH(0, True), JMP(0, 0)] + [NOP] * 28

def prog_bswap(ss_toggle=False):
    if ss_toggle:
        return [PULL(0, True, ss=0), MOV(4, 3, 5, ss=1), PUSH(0, True, ss=0), JMP(0, 0, ss=1)] + [NOP] * 28
    return [PULL(0, True), MOV(4, 3, 5), PUSH(0, True), JMP(0, 0)] + [NOP] * 28

def prog_uart_tx():
    return [STREAM_TX(), JMP(0, 0)] + [NOP] * 30

@cocotb.test()
async def test_01_reset_powerup_and_ena_torture(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut, hold=50, post=8)
    assert await spi.rd(0x4F) == [0x0402]

    # ena=0 isolation
    await FallingEdge(dut.clk)
    dut.ena.value = 0
    await wait_clks(dut, 1)
    await ReadOnly()
    assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
    await wait_clks(dut, 5)
    await FallingEdge(dut.clk)
    dut.ena.value = 1
    await wait_clks(dut, 8)
    assert_no_x(dut, "post-ena-restore")
    assert await spi.rd(0x4F) == [0x0402]

    # 1-cycle glitch reset
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await wait_clks(dut, 1)
    await ReadOnly()
    assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)
    assert_no_x(dut, "post-1cyc-glitch-rst")
    assert await spi.rd(0x4F) == [0x0402]

    # Reset during active SPI header
    hdr = await spi.raw_hdr_start(True, 0x4F)
    for sh in range(7, -1, -1):
        await spi.clk_bit((hdr[0] >> sh) & 1)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await wait_clks(dut, 3)
    await ReadOnly()
    assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    dut.ui_in.value = 0x01
    await wait_clks(dut, 8)
    assert_no_x(dut, "post-mid-hdr-rst")
    assert await spi.rd(0x4F) == [0x0402]

    # Reads during reset
    hdr = await spi.raw_hdr_start(True, 0x4F)
    for b in hdr:
        for sh in range(7, -1, -1):
            await spi.clk_bit((b >> sh) & 1)
    for _ in range(9):
        await spi.clk_bit(0)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    for _ in range(3):
        await spi.clk_bit(0)
        await ReadOnly()
        assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    dut.ui_in.value = 0x01
    await wait_clks(dut, 8)
    assert_no_x(dut, "post-mid-data-rst")
    assert await spi.rd(0x4F) == [0x0402]

    # Reset mid-frame + BUG-007 coincident RESTART+rst_n
    await spi.wr(0x00, *prog_uart_tx(), eng=0)
    await spi.wr(0x4A, 0x01, eng=0)
    await spi.wr(0x5D, 0x0202, eng=0)
    await spi.wr(0x5E, 8, eng=0)
    await spi.wr(0x60, 0x0001, eng=0)
    await spi.wr(0x66, 64, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, eng=0)
    await spi.wr(0x44, 0xAAAA, 0x5555, eng=0, fixed=True)
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)
    await spi.wr(0x4E, 0x10, eng=0)
    await wait_clks(dut, 20)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await wait_clks(dut, 4)
    await ReadOnly()
    assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)
    assert_no_x(dut, "post-mid-frame-rst")
    assert (await spi.rd(0x4B, eng=0))[0] == 0
    for dly in (1, 2, 3, 4):
        await spi.wr(0x4E, 2, eng=0)
        await wait_clks(dut, dly)
        await FallingEdge(dut.clk)
        dut.rst_n.value = 0
        await wait_clks(dut, 2)
        await ReadOnly()
        assert int(dut.uo_out.value) == 0 and int(dut.uio_oe.value) == 0
        await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        await wait_clks(dut, 8)
        assert_no_x(dut, f"bug007-dly{dly}")
    assert await spi.rd(0x4F) == [0x0402]
    cocotb.log.info("S5 Test 01 (reset/power-up/ena/mid-op/BUG-007 torture) PASS")

def decode_uart_8n1(samples, bit_clks=4):
    active = [v for oe, v in samples if oe]
    assert len(active) > bit_clks * 10, f"Too few UART active samples: {len(active)}"
    idx = next((i for i in range(1, len(active)) if active[i - 1] == 1 and active[i] == 0), None)
    if idx is None:
        idx = next((i for i, v in enumerate(active) if v == 0), None)
    assert idx is not None, "No UART start bit (0) observed on uio_out[0]"
    bits, cur, run = [], active[idx], 0
    for v in active[idx:]:
        if v == cur:
            run += 1
        else:
            bits.extend([cur] * max(1, round(run / bit_clks)))
            cur, run = v, 1
            if len(bits) >= 10:
                break
    if len(bits) < 10 and run > 0:
        bits.extend([cur] * max(1, round(run / bit_clks)))
    assert len(bits) >= 9 and bits[0] == 0, f"UART frame bad/truncated: {bits}"
    if len(bits) >= 10:
        assert bits[9] == 1, f"UART bad stop bit: {bits}"
    return sum((bits[1 + b] & 1) << b for b in range(8)), bits[:10]

@cocotb.test()
async def test_02_mixed_protocols_uart_bswap_no_reset(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)

    for rnd, (uart_byte, test_word) in enumerate([(0x5A, 0x12345678), (0xA3, 0xDEADBEEF)]):
        await spi.wr(0x00, *prog_uart_tx(), eng=0)
        await spi.wr(0x4A, 0x01, eng=0)
        await spi.wr(0x5D, 0x0203, eng=0)
        await spi.wr(0x5E, 4, eng=0)
        await spi.wr(0x60, 0x0001, eng=0)
        await spi.wr(0x66, 10, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, eng=0)
        uart_frame = (1 << 9) | (uart_byte << 1)
        await spi.wr(0x44, uart_frame & 0xFFFF, (uart_frame >> 16) & 0xFFFF, eng=0, fixed=True)

        # E1: bswap32 + sideset toggle on sideset_pin=1 -> uio_out[5]
        await spi.wr(0x00, *prog_bswap(ss_toggle=True), eng=1)
        await spi.wr(0x4A, 0x03, eng=1)
        await spi.wr(0x5D, 0x0200, eng=1)
        await spi.wr(0x5E, 1, eng=1)
        await spi.wr(0x60, 0x0000, eng=1)
        await spi.wr(0x44, test_word & 0xFFFF, (test_word >> 16) & 0xFFFF, eng=1, fixed=True)

        u0_samples, e1_pin_vals, stop_cap = [], set(), False
        async def capture():
            while not stop_cap:
                await ReadOnly()
                oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
                u0_samples.append((oe & 1, out & 1))
                if (oe >> 5) & 1:
                    e1_pin_vals.add((out >> 5) & 1)
                await RisingEdge(dut.clk)

        cap_task = cocotb.start_soon(capture())
        await spi.wr(0x48, 1, eng=0)
        await spi.wr(0x48, 1, eng=1)
        await spi.wr(0x72, 0x0001)
        await spi.wr(0x4E, 0x10, eng=0)
        await wait_clks(dut, 180)
        stop_cap = True
        await cap_task

        got_byte, bits = decode_uart_8n1(u0_samples, bit_clks=4)
        assert got_byte == uart_byte, f"Round {rnd}: UART exp 0x{uart_byte:02x}, got 0x{got_byte:02x} bits={bits}"
        assert e1_pin_vals == {0, 1}, f"Round {rnd}: E1 sideset pin uio_out[5] did not toggle: {e1_pin_vals}"

        rstat0 = (await spi.rd(0x6C, eng=0))[0]
        assert (rstat0 & 0x803F) == 0x8000, f"Round {rnd}: E0 UART bad result 0x{rstat0:04x}"
        await spi.wr(0x4E, 0x08, eng=0)

        assert (await spi.rd(0x4C, eng=1))[0] == 1, f"Round {rnd}: E1 expected 1 RX word"
        rx1 = await spi.rd(0x40, 3, eng=1, fixed=True)
        got_w1 = (rx1[1] << 16) | rx1[0]
        assert got_w1 == bswap32(test_word), f"Round {rnd}: E1 bswap got 0x{got_w1:08x}, exp 0x{bswap32(test_word):08x}"

        await spi.wr(0x48, 0, eng=0)
        await spi.wr(0x48, 0, eng=1)
        await spi.wr(0x4E, 0x02, eng=0)
        await spi.wr(0x4E, 0x02, eng=1)
        await wait_clks(dut, 6)
        assert_no_x(dut, f"mixed-rnd{rnd}")
    cocotb.log.info("S5 Test 02 (mixed UART TX + bswap32 + sideset toggle, no chip reset) PASS")

@cocotb.test()
async def test_03_dual_sram_saturation_and_isolation(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)

    await spi.wr(0x00, *prog_echo(), eng=0)
    await spi.wr(0x00, *prog_bswap(), eng=1)
    await spi.wr(0x5D, 0x0000, eng=0)
    await spi.wr(0x5D, 0x0000, eng=1)
    await spi.wr(0x5E, 1, eng=0)
    await spi.wr(0x5E, 1, eng=1)

    rng = random.Random(0x55A403)
    w0 = [rng.getrandbits(32) for _ in range(128)]
    w1 = [rng.getrandbits(32) ^ 0xA5A55A5A for _ in range(128)]

    for base in range(0, 128, 16):
        hw0 = [x for w in w0[base:base + 16] for x in (w & 0xFFFF, (w >> 16) & 0xFFFF)]
        hw1 = [x for w in w1[base:base + 16] for x in (w & 0xFFFF, (w >> 16) & 0xFFFF)]
        await spi.wr(0x44, *hw0, eng=0, fixed=True)
        await spi.wr(0x44, *hw1, eng=1, fixed=True)

    assert (await spi.rd(0x4B, eng=0))[0] == 128
    assert (await spi.rd(0x4B, eng=1))[0] == 128
    assert ((await spi.rd(0x47, eng=0))[0] & 0x01) == 1
    assert ((await spi.rd(0x47, eng=1))[0] & 0x01) == 1

    for e in (0, 1):
        await spi.wr(0x4D, 1, eng=e)
        await spi.wr(0x44, 0xDEAD, 0xBEEF, eng=e, fixed=True)
        assert (await spi.rd(0x4D, eng=e))[0] == 5, f"E{e} 129th push did not latch last_err=5"
        assert (await spi.rd(0x4B, eng=e))[0] == 128

    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x48, 1, eng=1)
    await spi.wr(0x72, 0x0001)
    for _ in range(80):
        c0 = (await spi.rd(0x4C, eng=0))[0]
        c1 = (await spi.rd(0x4C, eng=1))[0]
        if c0 == 64 and c1 == 64:
            break
    assert c0 == 64 and c1 == 64, f"Expected both RX banks full (64), got c0={c0} c1={c1}"
    for e in (0, 1):
        st = (await spi.rd(0x47, eng=e))[0]
        assert (st & 0x0208) == 0x0208, f"E{e} expected rxf+rxcf at 64 entries, got 0x{st:04x}"

    got0, got1 = [], []
    for _ in range(4):
        d0 = await spi.rd(0x40, 48, eng=0, fixed=True)
        d1 = await spi.rd(0x40, 48, eng=1, fixed=True)
        for i in range(0, 48, 3):
            got0.append((d0[i + 1] << 16) | d0[i])
            got1.append((d1[i + 1] << 16) | d1[i])

    for _ in range(80):
        c0 = (await spi.rd(0x4C, eng=0))[0]
        c1 = (await spi.rd(0x4C, eng=1))[0]
        if c0 == 64 and c1 == 64:
            break
    assert c0 == 64 and c1 == 64, f"Expected second RX batch full (64), got c0={c0} c1={c1}"
    for _ in range(4):
        d0 = await spi.rd(0x40, 48, eng=0, fixed=True)
        d1 = await spi.rd(0x40, 48, eng=1, fixed=True)
        for i in range(0, 48, 3):
            got0.append((d0[i + 1] << 16) | d0[i])
            got1.append((d1[i + 1] << 16) | d1[i])

    assert got0 == w0, "E0 128-word echo mismatch under dual SRAM saturation!"
    assert got1 == [bswap32(x) for x in w1], "E1 128-word bswap mismatch under dual SRAM saturation!"
    assert (await spi.rd(0x4B, eng=0))[0] == 0 and (await spi.rd(0x4B, eng=1))[0] == 0
    assert (await spi.rd(0x4C, eng=0))[0] == 0 and (await spi.rd(0x4C, eng=1))[0] == 0
    assert_no_x(dut, "post-dual-sram-sat")
    cocotb.log.info("S5 Test 03 (dual 128-TX / 64-RX SRAM saturation + zero bank leakage) PASS")

@cocotb.test()
async def test_04_fault_reset_e0_while_e1_live(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)

    await spi.wr(0x00, *prog_uart_tx(), eng=1)
    await spi.wr(0x4A, 0x01, eng=1)
    await spi.wr(0x5D, 0x0202, eng=1)
    await spi.wr(0x5E, 16, eng=1)
    await spi.wr(0x60, 0x0001, eng=1)
    await spi.wr(0x66, 64, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, eng=1)
    await spi.wr(0x44, 0x3CC3, 0xA55A, 0x55AA, 0xF00F, eng=1, fixed=True)
    await spi.wr(0x48, 1, eng=1)
    await spi.wr(0x4E, 1, eng=1)
    await spi.wr(0x4E, 0x10, eng=1)

    st1 = (await spi.rd(0x49, eng=1))[0]
    assert (st1 & 0x0100) != 0, f"Expected E1 frmbsy=1 while streaming, got 0x{st1:04x}"

    await spi.wr(0x00, *prog_uart_tx(), eng=0)
    await spi.wr(0x50, 0, eng=0)
    await spi.wr(0x5E, 1, eng=0)
    await spi.wr(0x44, 0x1111, 0x2222, eng=0, fixed=True)
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)
    await wait_clks(dut, 20)
    st0 = (await spi.rd(0x49, eng=0))[0]
    assert (st0 & 0x0002) != 0, f"Expected E0 config_fault=1, got 0x{st0:04x}"
    await spi.wr(0x48, 0, eng=0)
    await spi.wr(0x4E, 0x20, eng=0)
    await spi.wr(0x4E, 0x40, eng=0)
    await spi.wr(0x4E, 0x02, eng=0)
    await wait_clks(dut, 6)
    assert ((await spi.rd(0x49, eng=0))[0] & 0x0002) == 0

    for _ in range(30):
        res1 = (await spi.rd(0x6C, eng=1))[0]
        if res1 & 0x8000:
            break
        await wait_clks(dut, 40)
    assert (res1 & 0x803F) == 0x8000, f"E1 disturbed by E0 fault/restart! 0x6C=0x{res1:04x}"
    assert (await spi.rd(0x6D, eng=1))[0] == 64
    assert (await spi.rd(0x4B, eng=1))[0] == 0
    assert ((await spi.rd(0x49, eng=1))[0] & 0x0202) == 0
    cocotb.log.info("S5 Test 04 (fault/flush/restart E0 while E1 mid-frame) PASS")

@cocotb.test()
async def test_05_irq_storm_recovery_collision_and_busy_writes(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)

    await spi.wr(0x00, *prog_echo(), eng=0)
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)
    for addr, val in [(0x00, 0x1234), (0x5E, 5), (0x4A, 0x0003), (0x48, 0x0003)]:
        await spi.wr(0x4D, 1, eng=0)
        await spi.wr(addr, val, eng=0)
        err = (await spi.rd(0x4D, eng=0))[0]
        assert err == 4, f"Busy write to 0x{addr:02x}=0x{val:04x} expected last_err=4, got {err}"
    await spi.wr(0x48, 0, eng=0)
    await spi.wr(0x4E, 2, eng=0)

    for e in (0, 1):
        await spi.wr(0x00, *prog_uart_tx(), eng=e)
        await spi.wr(0x4A, 0x01, eng=e)
        await spi.wr(0x5D, 0x0202, eng=e)
        await spi.wr(0x5E, 1, eng=e)
        await spi.wr(0x60, 0x0001, eng=e)
        await spi.wr(0x66, 64, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, eng=e)
        await spi.wr(0x44, 0xAAAA, 0x5555, eng=e, fixed=True)
        await spi.wr(0x21, 0xFFFF, eng=e)
        await spi.wr(0x24, (2 << 2), eng=e)
        await spi.wr(0x48, 1, eng=e)

    await spi.wr(0x72, 0x0005)
    await spi.wr(0x4E, 0x10, eng=0)
    await spi.wr(0x4E, 0x10, eng=1)
    await wait_clks(dut, 30)
    await spi.wr(0x24, 0x0000, eng=0)
    await spi.wr(0x4E, 0x10, eng=0)
    await spi.wr(0x72, 0x0005)
    await spi.wr(0x24, 0x0000, eng=1)
    await wait_clks(dut, 300)

    for e in (0, 1):
        rec = (await spi.rd(0x2B, eng=e))[0]
        assert ((rec >> 8) & 0xF) >= 1, f"E{e} did not complete Tier-2 recovery: 0x{rec:04x}"
        assert ((rec >> 1) & 1) == 0, f"E{e} stuck in recovery_busy: 0x{rec:04x}"
        await spi.wr(0x23, 0xFFFF, eng=e)
    await wait_clks(dut, 4)
    await ReadOnly()
    assert_no_x(dut, "post-irq-storm")
    cocotb.log.info("S5 Test 05 (writes-while-busy + dual Tier-2 IRQ/recovery storm) PASS")

@cocotb.test()
async def test_06_malformed_spi_partial_bursts_jitter_and_bugs(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)
    await reset_chip(dut)

    await spi.wr(0x4D, 1, eng=0)
    hdr = await spi.raw_hdr_start(True, 0x4F)
    for sh in range(7, -1, -1):
        await spi.clk_bit((hdr[0] >> sh) & 1)
    for sh in range(7, 3, -1):
        await spi.clk_bit((hdr[1] >> sh) & 1)
    await spi.cs_high()
    assert (await spi.rd(0x4D, eng=0))[0] == 3, "Truncated header did not latch last_err=3"
    assert await spi.rd(0x4F) == [0x0402]

    await spi.wr(0x4D, 1, eng=0)
    hdr = await spi.raw_hdr_start(True, 0x4F, quad=True, cnt=1)
    for b in hdr:
        for sh in range(7, -1, -1):
            await spi.clk_bit((b >> sh) & 1)
    for _ in range(8 + 4 + 3):
        await spi.clk_bit(0)
    await spi.cs_high()
    assert (await spi.rd(0x4D, eng=0))[0] == 3, "Extra trailing SCLKs did not latch last_err=3"

    await spi.wr(0x4D, 1, eng=0)
    await spi.wr(0x44, 0x1234, eng=0, fixed=True)
    assert (await spi.rd(0x4D, eng=0))[0] == 3, "Partial 0x44 write did not latch last_err=3"
    await spi.wr(0x4E, 0x20, eng=0)

    await spi.wr(0x00, *prog_echo(), eng=0)
    await spi.wr(0x44, 0xBEEF, 0xCAFE, eng=0, fixed=True)
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)
    await wait_clks(dut, 30)
    assert (await spi.rd(0x4C, eng=0))[0] == 1
    await spi.wr(0x4D, 1, eng=0)
    _ = await spi.rd(0x40, 1, eng=0, fixed=True)
    assert (await spi.rd(0x4D, eng=0))[0] == 3, "Partial 0x40 read did not latch last_err=3"
    await spi.wr(0x48, 0, eng=0)
    await spi.wr(0x4E, 0x40, eng=0)
    await spi.wr(0x4E, 0x02, eng=0)

    for e, bad_list in [
        (0, [(0x73, 1), (0x7F, 1), (0x72, 0x0003), (0x72, 0x0008), (0x72, 0x0020), (0x20, 0x1234), (0x38, 0x5678)]),
        (1, [(0x20, 0x4321)]),
    ]:
        for addr, val in bad_list:
            await spi.wr(0x4D, 1, eng=e)
            await spi.wr(addr, val, eng=e)
            got = (await spi.rd(0x4D, eng=e))[0]
            assert got == 2, f"E{e} bad write 0x{addr:02x}=0x{val:04x} expected last_err=2, got {got}"

    await spi.wr(0x4D, 1, eng=0)
    await spi.wr(0x4F, 0x1234, eng=0)
    idv = (await spi.rd(0x4F))[0]
    assert idv == 0x0402, f"RO 0x4F corrupted: 0x{idv:04x}"
    b5_e0 = (await spi.rd(0x4D, eng=0))[0]
    assert b5_e0 == 2, f"BUG-005 regression on E0: write RO 0x4F expected last_err=2, got {b5_e0}"
    await spi.wr(0x4D, 1, eng=1)
    await spi.wr(0x4F, 0x5678, eng=1)
    assert (await spi.rd(0x4F))[0] == 0x0402
    b5_e1 = (await spi.rd(0x4D, eng=1))[0]
    assert b5_e1 == 2, f"BUG-005 regression on E1: write RO 0x4F expected last_err=2, got {b5_e1}"
    cocotb.log.info("BUG-005 FIXED & VERIFIED on E0 & E1 (RO 0x4F write latches last_err=2)")

    for e in (0, 1):
        await spi.wr(0x00, *prog_echo(), eng=e)
        await spi.wr(0x4A, 0x0F, eng=e)
        await spi.wr(0x5D, 0x0200, eng=e)
        await spi.wr(0x48, 1, eng=e)
        await spi.wr(0x4E, 1, eng=e)
    await wait_clks(dut, 4)
    await ReadOnly()
    assert int(dut.uio_oe.value) != 0, "Expected non-zero uio_oe when both engines armed with output_arm=1"
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await ReadOnly()
    assert int(dut.uio_oe.value) == 0, f"BUG-006: uio_oe did not drop combinationally on rst_n=0 ({dut.uio_oe.value})"
    await wait_clks(dut, 3)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)

    rng = random.Random(0x1177E5)
    for _ in range(64):
        await FallingEdge(dut.clk)
        dut.uio_in.value = rng.getrandbits(8)
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert_no_x(dut, "jitter")
    assert await spi.rd(0x4F) == [0x0402]
    cocotb.log.info("S5 Test 06 (malformed SPI, partial bursts, RO errs, BUG-005/006 probes, jitter) PASS")
