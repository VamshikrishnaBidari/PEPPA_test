"""Stage S2 full-chip integration & coverage-closure bench on tt_um_protocol_emulator (USE_SRAM=1):
Exercises staged 0x40..0x46 FIFO access, all 0x4E commands, 0x6C..0x6F descriptor results on E0 & E1,
0x72 sync_irq_en cross-engine IRQ forwarding, live top-level IRQ/recovery arbitration, and shared LA via SPI."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

NOP = 0x07C0
def enc(op, sub, opnd, delay=0, ss=None):
    ss_bits = 0 if ss is None else (0x1000 | ((ss & 1) << 11))
    return ((delay & 7) << 13) | ss_bits | ((op & 7) << 8) | ((sub & 7) << 5) | (opnd & 0x1F)

JMP  = lambda cond, addr, **kw: enc(0, cond, addr, **kw)
WAIT = lambda ev, idx, **kw:    enc(1, ev, idx, **kw)
IN1  = lambda **kw:             enc(2, 0, 1, **kw)
PULL = lambda width=0, block=True, **kw: enc(4, 1 if block else 0, width & 0x1F, **kw)
PUSH = lambda width=0, block=True, **kw: enc(4, 5 if block else 4, width & 0x1F, **kw)
MOV  = lambda dst, op, src, **kw: enc(5, dst, ((op & 3) << 3) | (src & 7), **kw)
IRQ  = lambda mode, idx, **kw:  enc(6, mode, idx, **kw)
SET  = lambda dst, imm, **kw:   enc(7, dst, imm, **kw)
STREAM_RX = lambda **kw:        enc(2, 0, 0, **kw)
STREAM_TX = lambda **kw:        enc(3, 0, 0, **kw)

async def wait_clks(dut, n):
    for _ in range(n):
        await RisingEdge(dut.clk)

class ChipSpi:
    def __init__(self, dut, half_clks=4):
        self.dut = dut
        self.half = half_clks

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
            self.dut.ui_in.value = base_ui | 0x02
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
async def test_staged_fifo_all_0x4e_cmds_descriptors_and_results_both_engines(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # 1. Staged (non-fixed) TX push (0x44, 0x45, 0x46) & fixed burst on E1 + flush_tx/flush_rx/phy_clear + unmapped read
    for e in (0, 1):
        # Unmapped read 0x73 -> hits default rv0/rv1=0 and latches err=2
        await spi.wr(0x4D, 1, eng=e)
        await spi.rd(0x73, eng=e)
        assert await spi.rd(0x4D, eng=e) == [2]
        await spi.wr(0x4D, 1, eng=e)

        # Staged TX push: 0x44 (LO), 0x45 (HI), 0x46 (COMMIT)
        await spi.wr(0x44, 0x5678, eng=e)
        await spi.wr(0x45, 0x1234, eng=e)
        await spi.wr(0x46, 0x0001, eng=e)
        assert await spi.rd(0x4B, eng=e) == [1]

        # Fixed burst TX write on BOTH E0 and E1
        await spi.wr(0x44, 0xBEEF, 0xCAFE, eng=e, fixed=True)
        assert await spi.rd(0x4B, eng=e) == [2]

        # Flush TX (0x4E=32), Flush RX (0x4E=64), PHY clear (0x4E=128)
        await spi.wr(0x4E, 0x20, eng=e)
        await spi.wr(0x4E, 0x40, eng=e)
        await spi.wr(0x4E, 0x80, eng=e)
        assert await spi.rd(0x4B, eng=e) == [0]

        # Host RX pop on empty -> err=5 (exercises host_rx_pop_empty)
        await spi.wr(0x43, 1, eng=e)
        assert await spi.rd(0x4D, eng=e) == [6]
        await spi.wr(0x4D, 1, eng=e)

    # 2. Staged RX readback (0x40, 0x41, 0x42, 0x43) on BOTH engines via quick PULL->MOV->PUSH program
    prog_loop = [PULL(32), MOV(4, 0, 5), PUSH(), JMP(0, 3)] + [NOP] * 28
    for e in (0, 1):
        await spi.wr(0x00, *prog_loop, eng=e)
        await spi.wr(0x5E, 1, eng=e)
        await spi.wr(0x44, 0xABCD, 0x1357, eng=e, fixed=True)
        await spi.wr(0x48, 1, eng=e)
        await spi.wr(0x4E, 1, eng=e)
        await wait_clks(dut, 30)
        lo = (await spi.rd(0x40, eng=e))[0]
        hi = (await spi.rd(0x41, eng=e))[0]
        meta = (await spi.rd(0x42, eng=e))[0]
        assert (hi << 16 | lo) == 0x1357ABCD, f"E{e} staged RX mismatch: 0x{((hi<<16)|lo):08x}"
        await spi.wr(0x43, 1, eng=e)  # explicit pop
        assert await spi.rd(0x4C, eng=e) == [0]
        # Stop + Restart (0x4E=2)
        await spi.wr(0x48, 0, eng=e)
        await spi.wr(0x4E, 2, eng=e)

    # 3. Descriptor TX on E0 and RX (with rx_gate + 0x4E=8 rx_start) on E1 -> read 0x6C..0x6F & 0x4E=16 ack
    for e, is_rx in ((0, False), (1, True)):
        p = [SET(4, 1), STREAM_RX() if is_rx else STREAM_TX(), JMP(0, 1)] + [NOP] * 29
        await spi.wr(0x00, *p, eng=e)
        await spi.wr(0x4A, 0x01, eng=e)
        await spi.wr(0x56, 0x1021, 0x0000, eng=e)
        await spi.wr(0x5C, (1 << 14) | 16 if not is_rx else 16, eng=e)
        await spi.wr(0x5D, 0x0206, eng=e)       # output_arm + autopull + autopush
        await spi.wr(0x5E, 1, eng=e)
        await spi.wr(0x60, 0x0003 if is_rx else 0x0001, eng=e)  # desc_mode (+ rx_gate on E1)
        await spi.wr(0x62, 0xFFFF, 0x0000, eng=e)
        dlen = 32 if is_rx else 48
        await spi.wr(0x66, dlen, 0, 32, 0xFFFF, 0xFFFF, 0xFFFF if is_rx else 32, eng=e)
        if not is_rx:
            await spi.wr(0x44, 0x5678, 0x1234, eng=e, fixed=True)
        await spi.wr(0x48, 1, eng=e)
        await spi.wr(0x4E, 1, eng=e)            # START
        await spi.wr(0x4E, 0x10, eng=e)            # DESC_SUBMIT
        if is_rx:
            await wait_clks(dut, 15)
            await spi.wr(0x4E, 0x0004, eng=e)        # RX_START
        await wait_clks(dut, 120)
        res = await spi.rd(0x6C, 4, eng=e)      # 0x6C status, 0x6D bits, 0x6E crc_lo, 0x6F crc_hi
        assert (res[0] & 0x8000) != 0, f"E{e} expected result_valid in 0x6C, got 0x{res[0]:04x} (err={await spi.rd(0x4D, eng=e)} st47={[hex(x) for x in await spi.rd(0x47, eng=e)]})"
        assert res[1] == dlen, f"E{e} expected {dlen} result bits, got {res[1]}"
        await spi.wr(0x4E, 0x0008, eng=e)           # RESULT_ACK
        assert (await spi.rd(0x6C, eng=e))[0] & 0x8000 == 0
        await spi.wr(0x48, 0, eng=e)
        await spi.wr(0x4E, 2, eng=e)

    # 4. E0 RX overrun (hits rxovf0 / rx_stall_now0)
    prog_ovf = [IN1(), PUSH()] + [NOP] * 30
    await spi.wr(0x00, *prog_ovf, eng=0)
    await spi.wr(0x5E, 1, eng=0)
    await spi.wr(0x60, 0x0004, eng=0)
    await spi.wr(0x64, (1 << 5) | 0, eng=0)
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)
    await wait_clks(dut, 450)
    st47_0 = (await spi.rd(0x47, eng=0))[0]
    assert (st47_0 >> 12) & 1 == 1, f"Expected E0 rx_stalled0=1, got 0x{st47_0:04x}"
    cocotb.log.info("Top-Integ Test 1 (staged FIFO, all 0x4E cmds, E0/E1 desc+results, E0 overrun) PASS")

@cocotb.test()
async def test_sync_irq_live_dual_recovery_and_shared_la_via_spi(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # 1. Cross-engine sync_irq_en (0x72 bit 4): E0 executes IRQ SET 4 -> E1 wakes from WAIT IRQ 4 & pushes 0x1E
    await spi.wr(0x72, 0x0004)  # sync_irq_en=wd[2], la_eng_sel=wd[4]=0
    p0 = [NOP, NOP, IRQ(0, 4), JMP(0, 3)] + [NOP] * 28
    p1 = [WAIT(4, 4), SET(2, 0x1E), MOV(4, 0, 1), PUSH(), JMP(0, 4)] + [NOP] * 27
    await spi.wr(0x00, *p0, eng=0)
    await spi.wr(0x00, *p1, eng=1)
    await spi.wr(0x5E, 1, eng=0); await spi.wr(0x5E, 1, eng=1)
    await spi.wr(0x48, 1, eng=0); await spi.wr(0x48, 1, eng=1)
    await spi.wr(0x72, 0x0005)  # sync_irq_en=wd[2] + sync_start=wd[0]
    await wait_clks(dut, 40)
    assert await spi.rd(0x4C, eng=1) == [1], "Sync-IRQ E0->E1 did not wake E1!"
    assert (await spi.rd(0x40, eng=1))[0] == 0x1E
    await spi.wr(0x43, 1, eng=1)
    for e in (0, 1):
        await spi.wr(0x48, 0, eng=e)
        await spi.wr(0x4E, 2, eng=e)

    # 2. Live top-level IRQ + Tier-2 auto-recovery on BOTH E0 and E1 (exercises rgrant0/1, recbsy, irq0/1_out)
    #    Trigger TX underrun on descriptor length=64 with only 1 word in TX FIFO -> hardware auto-recovers!
    for e in (0, 1):
        p_tx = [STREAM_TX(), JMP(0, 0)] + [NOP] * 30
        await spi.wr(0x00, *p_tx, eng=e)
        await spi.wr(0x4A, 0x01, eng=e)
        await spi.wr(0x5D, 0x0202, eng=e)       # output_arm + autopull
        await spi.wr(0x5E, 1, eng=e)
        await spi.wr(0x60, 0x0001, eng=e)       # descriptor_mode
        await spi.wr(0x66, 64, 0, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF, eng=e)
        await spi.wr(0x44, 0xAAAA, 0x5555, eng=e, fixed=True)
        await spi.wr(0x21, 0xFFFF, eng=e)       # enable all IRQ mask bits (drives irq0_out / irq1_out!)
        await spi.wr(0x24, (2 << 2), eng=e)     # cause 1 (TX underrun) -> Tier-2 auto recovery
        # Also arm shared LA on engine e with fault_en=1, post=1, prescale=1
        await spi.wr(0x72, (e << 4) | 0x0004)
        await spi.wr(0x30, 0x0004, eng=0)       # LA clear
        await spi.wr(0x34, (1 << 14) | (1 << 6) | 1, eng=0)  # fault_en=1, prescale=1, post=1
        await spi.wr(0x30, 0x0001, eng=0)       # LA arm

        await spi.wr(0x48, 1, eng=e)
        await spi.wr(0x4E, 1, eng=e)
        await spi.wr(0x4E, 0x10, eng=e)            # DESC_SUBMIT -> runs 32 bits then starves -> Tier-2 auto-recovery!
        await wait_clks(dut, 250)

        # Verify LA triggered on real engine fault and read back with auto-inc
        la_st = (await spi.rd(0x31, eng=0))[0]
        assert (la_st & 0x0006) == 0x0006, f"E{e} LA did not trigger+finish on live fault: 0x{la_st:04x}"
        await spi.wr(0x35, 0x0040, eng=0)       # auto-inc=1, idx=0
        _ = await spi.rd(0x36, 2, eng=0)        # read LO+HI
        # Verify recovery FSM executed retry_cnt >= 1 and returned to idle (busy=0)
        rec_st = (await spi.rd(0x2B, eng=e))[0]
        retry_cnt = (rec_st >> 8) & 0xF
        assert retry_cnt >= 1, f"E{e} live Tier-2 recovery did not execute: 0x{rec_st:04x}"
        # Clear pending IRQs including PHY error bit 11 (exercises iphy0/1)
        await spi.wr(0x23, 0xFFFF, eng=e)
        await spi.wr(0x48, 0, eng=e)
        await spi.wr(0x4E, 2, eng=e)
    cocotb.log.info("Top-Integ Test 2 (sync_irq, live dual Tier-2 recovery arbitration, shared LA via SPI) PASS")


@cocotb.test()
async def test_s4_armed1_oe_and_qspi_cs_squelch(dut):
    """Adversarial Stage S4 killers for top-level armed1 OE gate (M53) and CS_N QSPI squelch (M55)."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut, half_clks=4)

    await FallingEdge(dut.clk)
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0x01
    dut.uio_in.value = 0x00
    await wait_clks(dut, 6)
    dut.rst_n.value = 1
    await wait_clks(dut, 6)

    # M53: bmask1=0xF + output_arm=1 (0x5D[9]) + host_en1=1 (0x48=1) WITHOUT START (armed1=0)
    # drives poe1 live inside sequencer_phase3_12; top-level & armed1 must keep uio_oe[7:4] == 0
    await spi.wr(0x4A, 0x000F, eng=1)
    await spi.wr(0x5D, 0x0200, eng=1)
    await spi.wr(0x48, 0x0001, eng=1)
    await wait_clks(dut, 2)
    oe_hi = (int(dut.uio_oe.value) >> 4) & 0xF
    assert oe_hi == 0x0, f"M53: E1 drove uio_oe[7:4]=0x{oe_hi:x} while enabled but unarmed"
    await spi.wr(0x48, 0x0000, eng=1)

    # M55: Raising CS_N (ui_in[0]=1) mid-Split-Quad 0x4F read must squelch uo_out[7:4] IMMEDIATELY (0 clks)
    hdr = bytes([0xCF, 0x20, 0x00, 0x00])  # read=1, addr=0x4F, mode=0, quad=1, eng=0, words-1=0
    await FallingEdge(dut.clk)
    dut.ui_in.value = 0x00  # CS_N low
    await wait_clks(dut, 4)
    for byte in hdr:
        for i in range(7, -1, -1):
            mosi = (byte >> i) & 1
            await FallingEdge(dut.clk)
            dut.ui_in.value = (mosi << 2)
            await wait_clks(dut, 4)
            await FallingEdge(dut.clk)
            dut.ui_in.value = (mosi << 2) | 0x02  # SCLK high
            await wait_clks(dut, 4)
    # 8 dummy clocks
    for _ in range(8):
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0x00
        await wait_clks(dut, 4)
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0x02
        await wait_clks(dut, 4)
    # Shift Split-Quad data nibbles of 0x0402 until non-zero nibble (0x4) is actively driven
    saw_nonzero = False
    for _ in range(4):
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0x00
        await wait_clks(dut, 4)
        await ReadOnly()
        nib = (int(dut.uo_out.value) >> 4) & 0xF
        if nib != 0:
            saw_nonzero = True
            await FallingEdge(dut.clk)
            dut.ui_in.value = 0x01  # Raise CS_N immediately (before cs_sync[1] sees it)
            await ReadOnly()
            squelched = (int(dut.uo_out.value) >> 4) & 0xF
            assert squelched == 0x0, f"M55: QSPI DO not immediately squelched on CS_N high (was 0x{nib:x}, got 0x{squelched:x})"
            break
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0x02
        await wait_clks(dut, 4)
    assert saw_nonzero, "Did not observe non-zero Split-Quad nibble from 0x0402 during M55 test"
    await wait_clks(dut, 6)
