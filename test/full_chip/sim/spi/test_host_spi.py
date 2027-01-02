"""Stage S2 unit bench for host_spi_ctrl_v2 against independent Python bus-slave model."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

def pack_hdr(read, addr, mode, quad, eng, count_m1, rsvd=0):
    b0 = ((1 if read else 0) << 7) | (addr & 0x7F)
    b1 = ((mode & 3) << 6) | ((1 if quad else 0) << 5) | ((1 if eng else 0) << 4) | (rsvd & 0xF)
    return bytes([b0, b1, (count_m1 >> 8) & 0xFF, count_m1 & 0xFF])

class SlaveModel:
    def __init__(self, dut):
        self.dut = dut
        self.mem = {0: {a: (0xA000 | a) for a in range(128)},
                    1: {a: (0xB000 | a) for a in range(128)}}
        self.fifo_tx = {0: [], 1: []}
        self.fifo_rx = {0: [], 1: []}
        self.rd_latency = 2
        self.drop_rvalid = False
        self.err_addrs = set()
        self.events = []
        self.err_log = []
        self._pipe = []

    def reset_logs(self):
        self.events.clear()
        self.err_log.clear()

    async def run(self):
        while True:
            await RisingEdge(self.dut.clk)
            await ReadOnly()
            wr = int(self.dut.bus_wr_en.value)
            rd = int(self.dut.bus_rd_en.value)
            addr = int(self.dut.bus_addr.value)
            eng = int(self.dut.bus_eng.value)
            wdata = int(self.dut.bus_wdata.value)
            fixed = int(self.dut.bus_fixed.value)
            rd_done = int(self.dut.bus_rd_done.value)
            fend = int(self.dut.frame_end.value)
            serr = int(self.dut.spi_err.value)
            scode = int(self.dut.spi_err_code.value)

            if serr:
                self.err_log.append(scode)
            if fend:
                self.events.append(("END", eng))
                self._pipe.clear()
            if rd_done:
                self.events.append(("RD_DONE", eng, addr, fixed))
            berr = 0
            if wr:
                if addr in self.err_addrs:
                    berr = 1
                else:
                    if fixed and addr == 0x44:
                        self.fifo_tx[eng].append(wdata)
                    else:
                        self.mem[eng][addr] = wdata
                    self.events.append(("WR", eng, addr, fixed, wdata))
            if rd:
                if addr in self.err_addrs:
                    berr = 1
                else:
                    if fixed and addr == 0x40 and self.fifo_rx[eng]:
                        val = self.fifo_rx[eng].pop(0)
                    else:
                        val = self.mem[eng][addr]
                    if not self.drop_rvalid:
                        self._pipe.append([self.rd_latency, val])
                    self.events.append(("RD", eng, addr, fixed, val))

            # Advance read pipeline for next cycle
            rvalid_next = 0
            rdata_next = 0
            still = []
            for item in self._pipe:
                item[0] -= 1
                if item[0] <= 0:
                    rvalid_next = 1
                    rdata_next = item[1]
                else:
                    still.append(item)
            self._pipe = still

            await FallingEdge(self.dut.clk)
            self.dut.bus_err.value = berr
            self.dut.bus_rvalid.value = rvalid_next
            self.dut.bus_rdata.value = rdata_next

async def wait_clks(dut, n):
    for _ in range(n):
        await RisingEdge(dut.clk)

async def reset_spi(dut):
    dut.rst_n.value = 0
    dut.spi_cs_n.value = 1
    dut.spi_sclk.value = 0
    dut.spi_mosi.value = 0
    dut.spi_io_in.value = 0
    dut.bus_rdata.value = 0
    dut.bus_rvalid.value = 0
    dut.bus_err.value = 0
    await wait_clks(dut, 4)
    dut.rst_n.value = 1
    await wait_clks(dut, 4)

async def spi_xfer(dut, hdr_bytes, words_out=(), n_read=0, quad=False, half_clks=10,
                   cs_gap=5, trunc_after_clks=None, extra_clks=0, cpol=0, cpha=0):
    """Bit-bang SPI transaction in core clock ticks; supports Mode 0-3, Split-Quad, truncation, extra clocks."""
    dut.spi_sclk.value = cpol
    dut.spi_cs_n.value = 1
    await wait_clks(dut, cs_gap)
    dut.spi_cs_n.value = 0
    await wait_clks(dut, cs_gap)

    clks_done = 0
    async def pulse_bit(mosi_val, io_val=0):
        nonlocal clks_done
        if trunc_after_clks is not None and clks_done >= trunc_after_clks:
            return None
        if cpha == 0:
            dut.spi_mosi.value = mosi_val
            dut.spi_io_in.value = io_val
            await wait_clks(dut, half_clks)
            # Sample before rising (leading) edge in Mode 0
            await ReadOnly()
            miso = int(dut.spi_miso.value)
            io_o = int(dut.spi_io_out.value)
            io_oe = int(dut.spi_io_oe.value)
            miso_oe = int(dut.spi_miso_oe.value)
            await FallingEdge(dut.clk)
            dut.spi_sclk.value = 1 ^ cpol
            await wait_clks(dut, half_clks)
            dut.spi_sclk.value = cpol
        else:
            dut.spi_sclk.value = 1 ^ cpol
            dut.spi_mosi.value = mosi_val
            dut.spi_io_in.value = io_val
            await wait_clks(dut, half_clks)
            await ReadOnly()
            miso = int(dut.spi_miso.value)
            io_o = int(dut.spi_io_out.value)
            io_oe = int(dut.spi_io_oe.value)
            miso_oe = int(dut.spi_miso_oe.value)
            await FallingEdge(dut.clk)
            dut.spi_sclk.value = cpol
            await wait_clks(dut, half_clks)
        clks_done += 1
        return (miso, io_o, miso_oe, io_oe)

    # 32-bit header (always 1-wire)
    for b in hdr_bytes:
        for i in range(7, -1, -1):
            if await pulse_bit((b >> i) & 1) is None:
                dut.spi_cs_n.value = 1
                await wait_clks(dut, cs_gap)
                return []

    is_read = bool(hdr_bytes[0] & 0x80)
    rx_words = []
    if is_read:
        # 8 dummy clocks
        for _ in range(8):
            if await pulse_bit(0) is None:
                dut.spi_cs_n.value = 1
                await wait_clks(dut, cs_gap)
                return rx_words
        for _ in range(n_read):
            w = 0
            if quad:
                for _ in range(4):
                    res = await pulse_bit(0)
                    if res is None:
                        dut.spi_cs_n.value = 1
                        await wait_clks(dut, cs_gap)
                        return rx_words
                    w = (w << 4) | res[1]
            else:
                for _ in range(16):
                    res = await pulse_bit(0)
                    if res is None:
                        dut.spi_cs_n.value = 1
                        await wait_clks(dut, cs_gap)
                        return rx_words
                    w = (w << 1) | res[0]
            rx_words.append(w)
    else:
        for w in words_out:
            if quad:
                for sh in (12, 8, 4, 0):
                    if await pulse_bit(0, (w >> sh) & 0xF) is None:
                        dut.spi_cs_n.value = 1
                        await wait_clks(dut, cs_gap)
                        return []
            else:
                for sh in range(15, -1, -1):
                    if await pulse_bit((w >> sh) & 1) is None:
                        dut.spi_cs_n.value = 1
                        await wait_clks(dut, cs_gap)
                        return []

    for _ in range(extra_clks):
        await pulse_bit(0)

    await wait_clks(dut, cs_gap)
    dut.spi_cs_n.value = 1
    dut.spi_sclk.value = 0
    await wait_clks(dut, cs_gap)
    return rx_words

@cocotb.test()
async def test_mode0_1wire_and_split_quad(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_spi(dut)
    slave = SlaveModel(dut)
    cocotb.start_soon(slave.run())

    for half_clks in (10, 5):  # 2 MHz and 4 MHz SCLK at 40 MHz core
        for quad in (False, True):
            for eng in (0, 1):
                slave.reset_logs()
                # Single write + readback
                val = 0x1357 if eng == 0 else 0x2468
                await spi_xfer(dut, pack_hdr(False, 0x12, 0, quad, eng, 0), words_out=[val], quad=quad, half_clks=half_clks)
                got = await spi_xfer(dut, pack_hdr(True, 0x12, 0, quad, eng, 0), n_read=1, quad=quad, half_clks=half_clks)
                assert got == [val], f"single mismatch quad={quad} eng={eng} half={half_clks}: {got}"
                assert slave.err_log == []

                # Increment burst up to boundary addr=127 (addr 125..127 -> 3 words)
                burst = [0xBEEF, 0xCAFE, 0x5A5A]
                await spi_xfer(dut, pack_hdr(False, 125, 2, quad, eng, 2), words_out=burst, quad=quad, half_clks=half_clks)
                got = await spi_xfer(dut, pack_hdr(True, 125, 2, quad, eng, 2), n_read=3, quad=quad, half_clks=half_clks)
                assert got == burst and slave.err_log == []

                # Fixed FIFO write (0x44) and read (0x40)
                slave.fifo_tx[eng].clear()
                slave.fifo_rx[eng] = [0x1111, 0x2222, 0x3333]
                await spi_xfer(dut, pack_hdr(False, 0x44, 1, quad, eng, 1), words_out=[0xABCD, 0xEF01], quad=quad, half_clks=half_clks)
                assert slave.fifo_tx[eng] == [0xABCD, 0xEF01]
                got_rx = await spi_xfer(dut, pack_hdr(True, 0x40, 1, quad, eng, 2), n_read=3, quad=quad, half_clks=half_clks)
                assert got_rx == [0x1111, 0x2222, 0x3333] and slave.err_log == []

@cocotb.test()
async def test_errors_truncation_extra_clks_and_modes1to3(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_spi(dut)
    slave = SlaveModel(dut)
    cocotb.start_soon(slave.run())

    # 1. Bad headers: mode=3, reserved bits != 0, fixed wrong addr (write 0x40 / read 0x44), inc wrap (addr=127, count=2)
    bad_hdrs = [
        pack_hdr(False, 0x10, 3, False, 0, 0),
        pack_hdr(False, 0x10, 0, False, 0, 0, rsvd=1),
        pack_hdr(False, 0x40, 1, False, 0, 1),
        pack_hdr(True,  0x44, 1, False, 0, 2),
        pack_hdr(False, 127,  2, False, 0, 1),
    ]
    for h in bad_hdrs:
        slave.reset_logs()
        await spi_xfer(dut, h, words_out=[0x1234], n_read=1)
        assert 2 in slave.err_log, f"Expected spi_err_code=2 for bad hdr {h.hex()}, got {slave.err_log}"
        assert not any(e[0] in ("WR", "RD") for e in slave.events)

    # 2. Truncated CS mid-HEADER, mid-DUMMY, mid-DATA
    for cut in (10, 35, 44):
        slave.reset_logs()
        await spi_xfer(dut, pack_hdr(True, 0x10, 0, False, 0, 0), n_read=1, trunc_after_clks=cut)
        assert 3 in slave.err_log, f"Expected code=3 on trunc at {cut}, got {slave.err_log}"
        assert int(dut.spi_miso_oe.value) == 0 and int(dut.spi_io_oe.value) == 0

    # 3. Extra clocks after DONE
    slave.reset_logs()
    await spi_xfer(dut, pack_hdr(False, 0x11, 0, False, 0, 0), words_out=[0x9999], extra_clks=2)
    assert 3 in slave.err_log, f"Expected code=3 on extra clocks, got {slave.err_log}"

    # 4. Slave bus_err mid-burst cancels remaining words without raising spi_err
    slave.reset_logs()
    slave.err_addrs = {0x15}
    await spi_xfer(dut, pack_hdr(False, 0x14, 2, False, 0, 2), words_out=[0x1111, 0x2222, 0x3333])
    assert slave.mem[0][0x14] == 0x1111
    assert slave.mem[0][0x16] != 0x3333
    assert slave.err_log == []
    slave.err_addrs.clear()

    # 5. Missing bus_rvalid -> first_bit_late -> spi_err_code=1
    slave.reset_logs()
    slave.drop_rvalid = True
    await spi_xfer(dut, pack_hdr(True, 0x10, 0, False, 0, 0), n_read=1)
    assert 1 in slave.err_log, f"Expected code=1 on late rvalid, got {slave.err_log}"
    slave.drop_rvalid = False

    # 6. Modes 1, 2, 3 characterization: must never hang and must recover cleanly on CS high for Mode 0
    for (cpol, cpha) in ((0, 1), (1, 0), (1, 1)):
        slave.reset_logs()
        await spi_xfer(dut, pack_hdr(True, 0x10, 0, False, 0, 0), n_read=1, cpol=cpol, cpha=cpha)
        assert int(dut.spi_miso_oe.value) == 0 and int(dut.spi_io_oe.value) == 0
        # Subsequent Mode 0 transaction must succeed cleanly
        slave.reset_logs()
        got = await spi_xfer(dut, pack_hdr(True, 0x14, 0, False, 0, 0), n_read=1)
        assert got == [0x1111] and slave.err_log == []

    # 7. Reset asserted mid-frame while CS is low -> no false CS falling edge after reset release
    dut.spi_cs_n.value = 0
    await wait_clks(dut, 4)
    dut.rst_n.value = 0
    await wait_clks(dut, 3)
    dut.rst_n.value = 1
    await wait_clks(dut, 5)
    assert int(dut.bus_wr_en.value) == 0 and int(dut.bus_rd_en.value) == 0
    dut.spi_cs_n.value = 1
    await wait_clks(dut, 5)
    got = await spi_xfer(dut, pack_hdr(True, 0x14, 0, False, 0, 0), n_read=1)
    assert got == [0x1111]

@cocotb.test()
async def test_constrained_random_spi(dut):
    SEED = 0x525B10
    rng = random.Random(SEED)
    cocotb.log.info(f"Running constrained-random SPI test with seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_spi(dut)
    slave = SlaveModel(dut)
    cocotb.start_soon(slave.run())

    for i in range(80):
        slave.reset_logs()
        quad = rng.choice([False, True])
        eng = rng.randint(0, 1)
        is_read = rng.choice([False, True])
        mode = rng.choice([0, 2])
        half = rng.choice([5, 6, 8, 10])
        if mode == 0:
            addr = rng.randint(0, 127)
            n = 1
        else:
            addr = rng.randint(0, 120)
            n = rng.randint(2, 6)
        if is_read:
            exp = [slave.mem[eng][addr + k] for k in range(n)]
            got = await spi_xfer(dut, pack_hdr(True, addr, mode, quad, eng, n - 1), n_read=n, quad=quad, half_clks=half)
            assert got == exp and slave.err_log == [], f"iter={i} rd mismatch got={got} exp={exp}"
        else:
            ws = [rng.getrandbits(16) for _ in range(n)]
            await spi_xfer(dut, pack_hdr(False, addr, mode, quad, eng, n - 1), words_out=ws, quad=quad, half_clks=half)
            got = [slave.mem[eng][addr + k] for k in range(n)]
            assert got == ws and slave.err_log == [], f"iter={i} wr mismatch got={got} exp={ws}"
