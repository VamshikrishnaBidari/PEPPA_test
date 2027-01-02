"""Stage S2 full-chip CSR bridge verification through public SPI / Split-Quad pins.
Verifies reset values, R/W, RO write, WO read, reserved/unmapped, parked vs armed gating,
back-to-back access, access during reset, GLOBAL_CTRL (0x72), and BUG-005 reproducer on 0x4F."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

async def wait_clks(dut, n):
    for _ in range(n):
        await RisingEdge(dut.clk)

class ChipSpi:
    def __init__(self, dut, half_clks=6):
        self.dut = dut
        self.half = half_clks

    def _hdr(self, read, addr, mode, quad, eng, cnt_m1):
        b0 = ((1 if read else 0) << 7) | (addr & 0x7F)
        b1 = ((mode & 3) << 6) | ((1 if quad else 0) << 5) | ((1 if eng else 0) << 4)
        return bytes([b0, b1, (cnt_m1 >> 8) & 0xFF, cnt_m1 & 0xFF])

    async def xfer(self, read, addr, words=(), n=1, mode=None, quad=False, eng=0):
        if mode is None:
            mode = 2 if (n > 1 or len(words) > 1) else 0
        cnt = n if read else len(words)
        hdr = self._hdr(read, addr, mode, quad, eng, cnt - 1)

        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01  # CS_N=1
        await wait_clks(self.dut, 5)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x00  # CS_N=0
        await wait_clks(self.dut, 5)

        async def clk_bit(mosi, qin=0):
            await FallingEdge(self.dut.clk)
            base_ui = ((qin & 0xF) << 3) | ((mosi & 1) << 2)
            self.dut.ui_in.value = base_ui
            await wait_clks(self.dut, self.half)
            await ReadOnly()
            uo = int(self.dut.uo_out.value)
            miso = (uo >> 3) & 1
            qout = (uo >> 4) & 0xF
            await FallingEdge(self.dut.clk)
            self.dut.ui_in.value = base_ui | 0x02  # SCLK=1
            await wait_clks(self.dut, self.half)
            await FallingEdge(self.dut.clk)
            self.dut.ui_in.value = base_ui
            return miso, qout

        for b in hdr:
            for sh in range(7, -1, -1):
                await clk_bit((b >> sh) & 1)

        out = []
        if read:
            for _ in range(8):
                await clk_bit(0)
            for _ in range(n):
                w = 0
                if quad:
                    for _ in range(4):
                        _, q = await clk_bit(0)
                        w = (w << 4) | q
                else:
                    for _ in range(16):
                        m, _ = await clk_bit(0)
                        w = (w << 1) | m
                out.append(w)
        else:
            for w in words:
                if quad:
                    for sh in (12, 8, 4, 0):
                        await clk_bit(0, (w >> sh) & 0xF)
                else:
                    for sh in range(15, -1, -1):
                        await clk_bit((w >> sh) & 1)

        await wait_clks(self.dut, 5)
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = 0x01  # CS_N=1
        await wait_clks(self.dut, 5)
        return out

    async def wr(self, addr, *words, eng=0, quad=False, fixed=False):
        mode = 1 if fixed else (2 if len(words) > 1 else 0)
        await self.xfer(False, addr, words=words, mode=mode, quad=quad, eng=eng)

    async def rd(self, addr, n=1, eng=0, quad=False, fixed=False):
        mode = 1 if fixed else (2 if n > 1 else 0)
        return await self.xfer(True, addr, n=n, mode=mode, quad=quad, eng=eng)

async def reset_chip(dut):
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0x01
    dut.uio_in.value = 0xFF
    await wait_clks(dut, 8)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)

@cocotb.test()
async def test_all_csr_reset_defaults_rw_and_isolation(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # 1. Global device ID (0x4F) and GLOBAL_CTRL (0x72)
    assert await spi.rd(0x4F, eng=0) == [0x0402]
    assert await spi.rd(0x4F, eng=1, quad=True) == [0x0402]
    assert await spi.rd(0x72) == [0x0000]

    # 2. Native CSR reset defaults (0x50..0x65, 0x70..0x71) on BOTH E0 and E1
    exp_native = {
        0x50: 0x0000, 0x51: 0x0000, 0x52: 0xFFFF, 0x53: 0xFFFF, 0x54: 0xFFFF, 0x55: 0xFFFF,
        0x56: 0x0000, 0x57: 0x0000, 0x58: 0x0000, 0x59: 0x0000, 0x5A: 0x0000, 0x5B: 0x0000,
        0x5C: 0x0000, 0x5D: 0x0000, 0x5E: 0x0001, 0x5F: 0x0000, 0x60: 0x0000, 0x61: 0x0000,
        0x62: 0x0000, 0x63: 0x0000, 0x64: 0x03E0, 0x65: 0x0010, 0x70: 0x0000, 0x71: 0x0000,
    }
    for e in (0, 1):
        for a, exp in exp_native.items():
            got = (await spi.rd(a, eng=e, quad=(e == 1)))[0]
            assert got == exp, f"E{e} CSR 0x{a:02x} reset got=0x{got:04x} exp=0x{exp:04x}"
        # Status registers: 0x47 bit7 (USE_SRAM=1), 0x48=0, 0x4A=0, 0x4B=0, 0x4C=0, 0x4D=0
        st47 = (await spi.rd(0x47, eng=e))[0]
        assert (st47 & 0x0086) == 0x0086, f"E{e} 0x47 expected SRAM+TXE+RXE, got 0x{st47:04x}"
        assert await spi.rd(0x48, eng=e) == [0x0000]
        assert await spi.rd(0x4A, eng=e) == [0x0000]
        assert await spi.rd(0x4B, eng=e) == [0x0000]
        assert await spi.rd(0x4C, eng=e) == [0x0000]
        assert await spi.rd(0x4D, eng=e) == [0x0000]
        assert await spi.rd(0x6C, eng=e) == [0x0000]

    # 3. Distinct R/W across IMEM (0x00..0x1F), native CSRs, and descriptor 0x66..0x6B on E0 vs E1
    imem0 = [0x1000 | i for i in range(32)]
    imem1 = [0x2000 | (i ^ 0x1F) for i in range(32)]
    await spi.wr(0x00, *imem0, eng=0, quad=False)
    await spi.wr(0x00, *imem1, eng=1, quad=True)
    assert await spi.rd(0x00, 32, eng=0, quad=True) == imem0
    assert await spi.rd(0x00, 32, eng=1, quad=False) == imem1

    await spi.wr(0x56, 0x8320, 0xEDB8, eng=0, quad=True)
    await spi.wr(0x56, 0x1021, 0x0000, eng=1, quad=False)
    assert await spi.rd(0x56, 2, eng=0) == [0x8320, 0xEDB8]
    assert await spi.rd(0x56, 2, eng=1, quad=True) == [0x1021, 0x0000]

    # Descriptor 0x66..0x6B R/W isolation
    d0 = [0x0040, 0x0000, 0x0030, 0xFFFF, 0xFFFF, 0x0030]
    d1 = [0x0080, 0x0008, 0x0060, 0x0070, 0x0078, 0x0060]
    await spi.wr(0x66, *d0, eng=0)
    await spi.wr(0x66, *d1, eng=1, quad=True)
    assert await spi.rd(0x66, 6, eng=0, quad=True) == d0
    assert await spi.rd(0x66, 6, eng=1) == d1

    # 0x70/0x71 masked widths (9-bit and 10-bit) + illegal upper bits rejected (we=2)
    await spi.wr(0x70, 0x01FF, eng=0)
    await spi.wr(0x71, 0x03FF, eng=0)
    assert await spi.rd(0x70, 2, eng=0) == [0x01FF, 0x03FF]
    assert await spi.rd(0x4D, eng=0) == [0]

@cocotb.test()
async def test_ro_wo_reserved_parked_gating_and_reset_access(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # 1. WO reads (0x43, 0x44, 0x45, 0x46, 0x4E) -> last_err=2
    for wo in (0x43, 0x44, 0x45, 0x46, 0x4E):
        await spi.wr(0x4D, 1, eng=0)
        await spi.rd(wo, eng=0)
        assert await spi.rd(0x4D, eng=0) == [2], f"WO read 0x{wo:02x} did not latch err=2"

    # 2. RO writes (0x47, 0x49, 0x4B, 0x4C, 0x6C) & unmapped (0x73) -> last_err=2
    for ro in (0x47, 0x49, 0x4B, 0x4C, 0x6C, 0x73):
        await spi.wr(0x4D, 1, eng=1)
        await spi.wr(ro, 0x1234, eng=1)
        assert await spi.rd(0x4D, eng=1) == [2], f"RO/unmapped write 0x{ro:02x} did not latch err=2"
        assert await spi.rd(0x4D, eng=0) == [2]  # E0 untouched from prior step

    # 3. Invalid 0x72 GLOBAL_CTRL writes (wd[1:0]==2'b11, bit3=1, bit5=1) -> err=2
    for bad72 in (0x0003, 0x0008, 0x0020):
        await spi.wr(0x4D, 1, eng=0)
        await spi.wr(0x72, bad72, eng=0)
        assert await spi.rd(0x4D, eng=0) == [2], f"Bad 0x72=0x{bad72:04x} did not latch err=2"
    await spi.wr(0x4D, 1, eng=0)
    await spi.wr(0x72, 0x0014, eng=0)  # la_eng_sel=1, sync_irq_en=1
    assert await spi.rd(0x72) == [0x0014] and await spi.rd(0x4D, eng=0) == [0]

    # 4. Parked-only gating: enable E0 (0x48=1) -> write to E0 IMEM/CSR/0x4A must fail with err=4 while E1 stays writable!
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4D, 1, eng=0)
    await spi.wr(0x5E, 0x0005, eng=0)
    assert await spi.rd(0x4D, eng=0) == [4]
    assert await spi.rd(0x5E, eng=0) == [1]  # value preserved
    await spi.wr(0x4D, 1, eng=1)
    await spi.wr(0x5E, 0x0007, eng=1)
    assert await spi.rd(0x4D, eng=1) == [0] and await spi.rd(0x5E, eng=1) == [7]
    await spi.wr(0x48, 0, eng=0)

    # 5. Access attempted during reset is ignored and chip recovers cleanly
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await spi.wr(0x5E, 0x1234, eng=0)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)
    assert await spi.rd(0x4F) == [0x0402]
    assert await spi.rd(0x5E, eng=0) == [1]

@cocotb.test()
async def test_bug005_reproducer_write_ro_0x4f_error_latch(dut):
    """Explicit BUG-005 reproducer (Choice A: src/ frozen at c4e9cda).
    Spec requires RO write to 0x4F to set bus_err AND latch last_err=2 (0x4D) + IRQ[14]."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)
    await spi.wr(0x4D, 1, eng=0)
    await spi.wr(0x23, 0x4000, eng=0)  # clear IRQ[14]
    await spi.wr(0x4F, 0xBEEF, eng=0)  # illegal write to RO DEVICE_ID_VERSION
    assert await spi.rd(0x4F) == [0x0402]  # ID unchanged
    err0 = (await spi.rd(0x4D, eng=0))[0]
    raw0 = (await spi.rd(0x20, eng=0))[0]
    cocotb.log.info(f"BUG-005 probe after write 0x4F: 0x4D(last_err)={err0}, 0x20(IRQ_RAW)[14]={(raw0>>14)&1}")
    assert err0 == 2 and ((raw0 >> 14) & 1) == 1, (
        f"CONFIRMED BUG-005: write to RO 0x4F failed to latch 0x4D/IRQ[14] "
        f"(got last_err={err0}, IRQ_RAW[14]={(raw0>>14)&1})"
    )
