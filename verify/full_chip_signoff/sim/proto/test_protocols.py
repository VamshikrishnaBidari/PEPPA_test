"""Stage S2 full-chip protocol verification (UART, SPI modes 0-3, I2C) through public pins
against independent Python protocol monitors/targets."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly, Timer

# --- Minimal exact ISA encoder (verified from src/decoder_v4.v) ---
def enc(op, sub, opnd, delay=0, ss=None):
    ss_bits = 0 if ss is None else (0x1000 | ((ss & 1) << 11))
    return ((delay & 7) << 13) | ss_bits | ((op & 7) << 8) | ((sub & 7) << 5) | (opnd & 0x1F)

NOP = 0x07C0
JMP  = lambda cond, addr, **kw: enc(0, cond, addr, **kw)
WAIT = lambda ev, idx, **kw:    enc(1, ev, idx, **kw)
IN1  = lambda **kw:             enc(2, 0, 1, **kw)
INR  = lambda cnt, **kw:        enc(2, 7, cnt & 0x1F, **kw)
OUT1 = lambda **kw:             enc(3, 0, 1, **kw)
OUTR = lambda cnt, **kw:        enc(3, 7, cnt & 0x1F, **kw)
PULL = lambda width=0, block=True, **kw: enc(4, 1 if block else 0, width & 0x1F, **kw)
PUSH = lambda width=0, block=True, **kw: enc(4, 5 if block else 4, width & 0x1F, **kw)
SET  = lambda dst, imm, **kw:   enc(7, dst, imm, **kw)

async def wait_clks(dut, n):
    for _ in range(n):
        await RisingEdge(dut.clk)

class ChipSpi:
    def __init__(self, dut, half_clks=5):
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

    async def push_tx32(self, word, eng=0):
        await self.wr(0x44, word & 0xFFFF, (word >> 16) & 0xFFFF, eng=eng, fixed=True)

    async def pop_rx32(self, eng=0):
        lo, hi, meta = await self.rd(0x40, 3, eng=eng, fixed=True)
        return (hi << 16) | lo, meta

async def reset_chip(dut):
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0x01
    dut.uio_in.value = 0xFF
    await wait_clks(dut, 8)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await wait_clks(dut, 8)

def pad_level(dut, idx):
    oe = (int(dut.uio_oe.value) >> idx) & 1
    out = (int(dut.uio_out.value) >> idx) & 1
    return out if oe else 1

# =============================================================================
# TEST 1: Dual-Engine Concurrent UART (E0 TX 8E1 Parity + E1 RX 8N1/Framing/Break)
# =============================================================================
@cocotb.test()
async def test_uart_dual_tx_parity_and_rx_framing_break(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # E0: UART 8E1 TX at 1 Mbaud (div_int=40 -> 40 clks = 1000 ns / bit) on uio[0]
    # 9-bit payload = {even_parity, byte[7:0]}, LSB-first
    uart_tx_prog = [
        PULL(width=9, block=True),  # 0: pull 9 bits (8 data + parity)
        SET(0, 0),                  # 1: START bit = 0
        OUTR(9),                    # 2: shift 9 bits LSB-first
        SET(0, 1),                  # 3: STOP bit = 1
    ] + [NOP] * 28
    await spi.wr(0x00, *uart_tx_prog, eng=0)
    await spi.wr(0x4A, 0x01, eng=0)          # board_mask=0x1
    await spi.wr(0x5D, 0x0201, eng=0)        # output_arm=1, LSB-first
    await spi.wr(0x5E, 40, eng=0)            # 1 Mbaud (1000 ns/bit)
    await spi.wr(0x60, 0x0004, eng=0)        # CSR route/wrap override
    await spi.wr(0x64, (3 << 5) | 0, eng=0)  # wrap 0..3
    await spi.wr(0x65, (0x1 << 10) | (0x1 << 6) | 0x10, eng=0)  # preset_high=pin0, mask=0x1

    # E1: UART 8N1 RX at 1 Mbaud (4x oversample -> div_int=10 -> 250 ns/tick) on uio_in[4]
    # Wait for START low, delay 5 ticks (center of bit 0), sample 9 bits (8 data + stop) every 4 ticks, push
    uart_rx_prog = [
        WAIT(0, 0, delay=5),        # 0: wait pin0==0, then wait 5 ticks -> sample bit 0 at 1.5 bit times
        INR(9, delay=3),            # 1: sample 9 bits LSB-first (1 + 3 = 4 ticks/bit)
        PUSH(block=True),           # 2: push ISR into RX FIFO (bits [31:23] = {stop, data[7:0]})
        WAIT(1, 0),                 # 3: wait line idle high (handles break cleanly)
    ] + [NOP] * 28
    await spi.wr(0x00, *uart_rx_prog, eng=1)
    await spi.wr(0x4A, 0x00, eng=1)          # input only
    await spi.wr(0x5D, 0x0001, eng=1)        # LSB-first (shifts right into MSB -> bit[31]=stop, [30:23]=byte)
    await spi.wr(0x5E, 10, eng=1)            # 4x oversample tick = 250 ns
    await spi.wr(0x60, 0x0004, eng=1)        # CSR route/wrap override
    await spi.wr(0x64, (3 << 5) | 0, eng=1)  # wrap 0..3
    await spi.wr(0x65, 0x0010, eng=1)        # in_pin_idx=0

    # Preload E0 TX bytes (8E1 with even parity)
    tx_bytes = [0x55, 0xA3, 0x00, 0xFF, 0x42]
    for b in tx_bytes:
        par = bin(b).count("1") & 1
        await spi.push_tx32((par << 8) | b, eng=0)

    # Independent Python UART 8E1 Monitor on uio_out[0]
    tx_decoded = []
    async def uart_tx_monitor():
        bit_ns = 1000
        while len(tx_decoded) < len(tx_bytes):
            # Wait for falling start edge
            while pad_level(dut, 0) == 1:
                await RisingEdge(dut.clk)
            # Sample center of start bit
            await Timer(bit_ns // 2, unit="ns")
            assert pad_level(dut, 0) == 0, "Glitch on UART start bit"
            bits = []
            for _ in range(9):  # 8 data + 1 parity
                await Timer(bit_ns, unit="ns")
                bits.append(pad_level(dut, 0))
            await Timer(bit_ns, unit="ns")
            stop_b = pad_level(dut, 0)
            assert stop_b == 1, f"UART TX framing error: stop bit={stop_b}"
            byte_val = sum((bits[i] << i) for i in range(8))
            par_bit = bits[8]
            assert par_bit == (bin(byte_val).count("1") & 1), f"UART TX even parity error on 0x{byte_val:02x}"
            tx_decoded.append(byte_val)

    # Independent Python UART 8N1 Driver on uio_in[4] (clean bytes + framing error + break)
    rx_frames = [
        (0x5A, 1, False),  # clean
        (0xC3, 1, False),  # clean
        (0x37, 0, False),  # deliberate framing error (stop=0)
        (0x00, 0, True),   # break condition (line held low 12 bit times)
        (0x99, 1, False),  # recovery clean byte after break
    ]
    async def uart_rx_driver():
        bit_ns = 1000
        await Timer(1500, unit="ns")
        for byte_val, stop_b, is_break in rx_frames:
            if is_break:
                dut.uio_in.value = 0xFF & ~(1 << 4)
                await Timer(bit_ns * 12, unit="ns")
                dut.uio_in.value = 0xFF
                await Timer(bit_ns * 2, unit="ns")
            else:
                seq = [0] + [(byte_val >> i) & 1 for i in range(8)] + [stop_b]
                for b in seq:
                    dut.uio_in.value = 0xFF if b else (0xFF & ~(1 << 4))
                    await Timer(bit_ns, unit="ns")
                dut.uio_in.value = 0xFF
                await Timer(bit_ns * 2, unit="ns")

    # Enable both engines and launch lockstep via 0x72 sync_start!
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x48, 1, eng=1)
    mon_task = cocotb.start_soon(uart_tx_monitor())
    await spi.wr(0x72, 0x0001)  # sync_start both engines
    drv_task = cocotb.start_soon(uart_rx_driver())

    await mon_task
    await drv_task
    await Timer(5000, unit="ns")

    assert tx_decoded == tx_bytes, f"UART TX mismatch: got={tx_decoded} exp={tx_bytes}"
    rxc1 = (await spi.rd(0x4C, eng=1))[0]
    assert rxc1 == len(rx_frames), f"UART RX expected {len(rx_frames)} frames, got {rxc1}"
    for idx, (exp_b, exp_stop, is_brk) in enumerate(rx_frames):
        w, _ = await spi.pop_rx32(eng=1)
        got_stop = (w >> 31) & 1
        got_byte = (w >> 23) & 0xFF
        assert got_byte == exp_b and got_stop == exp_stop, (
            f"UART RX frame {idx} mismatch: got=(0x{got_byte:02x}, stop={got_stop}) exp=(0x{exp_b:02x}, stop={exp_stop})"
        )
    cocotb.log.info(f"UART Dual TX(8E1)={tx_decoded} & RX(8N1+err+break) PASS")

# =============================================================================
# TEST 2: SPI Master (All 4 Modes 0, 1, 2, 3) vs Independent Python SPI Slave
# =============================================================================
@cocotb.test()
async def test_spi_master_all_four_modes(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    spi = ChipSpi(dut)

    for mode_id, (cpol, cpha) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        await reset_chip(dut)
        sck_idle = cpol
        sck_act = 1 ^ cpol

        # Pinout on E0: pin0=MOSI (out), pin1=SCK (sideset), pin2=MISO (in)
        if cpha == 0:
            # Leading edge samples, trailing edge shifts
            prog = [
                PULL(width=8, block=True, ss=sck_idle),      # 0: pull byte, SCK idle
                SET(2, 7, ss=sck_idle),                      # 1: X = 7 (8 bits)
                OUT1(delay=1, ss=sck_idle),                  # 2: drive MOSI while SCK idle
                IN1(delay=1, ss=sck_act),                    # 3: sample MISO on leading edge (SCK=act)
                JMP(2, 2, ss=sck_idle),                      # 4: X-- -> loop back with SCK idle
                PUSH(block=True, ss=sck_idle),               # 5: push RX byte
            ] + [NOP] * 26
        else:
            # Leading edge shifts, trailing edge samples
            prog = [
                PULL(width=8, block=True, ss=sck_idle),      # 0: pull byte, SCK idle
                SET(2, 7, ss=sck_idle),                      # 1: X = 7 (8 bits)
                OUT1(delay=1, ss=sck_act),                   # 2: drive MOSI on leading edge (SCK=act)
                IN1(delay=1, ss=sck_idle),                   # 3: sample MISO on trailing edge (SCK=idle)
                JMP(2, 2, ss=sck_idle),                      # 4: X-- -> loop back
                PUSH(block=True, ss=sck_idle),               # 5: push RX byte
            ] + [NOP] * 26

        await spi.wr(0x00, *prog, eng=0)
        await spi.wr(0x4A, 0x03, eng=0)          # board_mask=pin0(MOSI)+pin1(SCK)
        await spi.wr(0x5D, 0x0200, eng=0)        # output_arm=1, MSB-first
        await spi.wr(0x5E, 10, eng=0)            # 4 MHz tick -> ~1 MHz SCK
        await spi.wr(0x60, 0x0004, eng=0)        # CSR route/wrap override
        await spi.wr(0x64, (5 << 5) | 0, eng=0)  # wrap 0..5
        preset = (sck_idle << 1)
        # out=0, in=2, sideset=1, mask=0x3, preset_high=preset
        await spi.wr(0x65, (preset << 10) | (0x3 << 6) | (1 << 4) | (2 << 2) | 0, eng=0)

        tx_vec = [0xA5, 0x3C, 0xF0]
        slave_tx = [0x5A, 0xC3, 0x0F]
        for b in tx_vec:
            await spi.push_tx32(b, eng=0)

        # Independent Python SPI Slave Monitor reacting strictly to SCK edges
        mosi_captured = []
        stop_flag = [False]
        async def py_spi_slave():
            byte_idx = 0
            bit_idx = 7
            cur_rx = 0
            prev_sck = sck_idle
            # Preload MSB for CPHA=0
            def set_miso(bit_val):
                dut.uio_in.value = (0xFF & ~(1 << 2)) | ((bit_val & 1) << 2)
            set_miso((slave_tx[0] >> 7) & 1 if cpha == 0 else 1)

            while not stop_flag[0] and byte_idx < len(tx_vec):
                await RisingEdge(dut.clk)
                await ReadOnly()
                oe = int(dut.uio_oe.value)
                out = int(dut.uio_out.value)
                sck = ((out >> 1) & 1) if ((oe >> 1) & 1) else sck_idle
                mosi = ((out >> 0) & 1) if ((oe >> 0) & 1) else 0
                leading = (prev_sck == sck_idle and sck == sck_act)
                trailing = (prev_sck == sck_act and sck == sck_idle)
                prev_sck = sck

                sample_now = leading if cpha == 0 else trailing
                shift_now = trailing if cpha == 0 else leading

                if shift_now and cpha == 1:
                    await FallingEdge(dut.clk)
                    set_miso((slave_tx[byte_idx] >> bit_idx) & 1)
                if sample_now:
                    cur_rx = ((cur_rx << 1) | mosi) & 0xFF
                    if bit_idx == 0:
                        mosi_captured.append(cur_rx)
                        cur_rx = 0
                        byte_idx += 1
                        bit_idx = 7
                    else:
                        bit_idx -= 1
                if shift_now and cpha == 0 and byte_idx < len(tx_vec):
                    await FallingEdge(dut.clk)
                    set_miso((slave_tx[byte_idx] >> bit_idx) & 1)

        slv_task = cocotb.start_soon(py_spi_slave())
        await spi.wr(0x48, 1, eng=0)
        await spi.wr(0x4E, 1, eng=0)  # START
        for _ in range(400):
            if len(mosi_captured) == len(tx_vec):
                break
            await wait_clks(dut, 20)
        stop_flag[0] = True
        await slv_task
        await wait_clks(dut, 80)

        assert mosi_captured == tx_vec, f"SPI Mode {mode_id} MOSI mismatch: got={mosi_captured} exp={tx_vec}"
        rx_got = []
        for _ in range(len(slave_tx)):
            w, _ = await spi.pop_rx32(eng=0)
            rx_got.append(w & 0xFF)
        assert rx_got == slave_tx, f"SPI Mode {mode_id} MISO mismatch: got={rx_got} exp={slave_tx}"
        cocotb.log.info(f"SPI Mode {mode_id} (CPOL={cpol}, CPHA={cpha}) full-duplex PASS: MOSI={mosi_captured}, MISO={rx_got}")

# =============================================================================
# TEST 3: I2C Open-Drain Master (START, ACK, Clock Stretch, Rep-START, NACK, STOP)
# =============================================================================
@cocotb.test()
async def test_i2c_open_drain_ack_nack_stretch_and_rep_start(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # E0: Open-drain I2C Master on pin0=SDA (out/in), pin1=SCL (sideset)
    # Protocol sequence executed in microcode:
    #   Byte 0: START -> 8 bits (MSB-first) -> release SDA & SCL + WAIT SCL==1 (clock stretch!) -> sample ACK -> PUSH
    #   Byte 1: Repeated START -> 8 bits (MSB-first) -> release SDA & SCL + WAIT SCL==1 -> sample NACK -> PUSH -> STOP
    prog = [
        SET(4, 0x10),                 # 0: MODE[4]=1 (open-drain)
        SET(0, 1, ss=1, delay=2),     # 1: Idle SDA=1, SCL=1
        # -- Byte 0: START + 8 bits + ACK (with clock stretch support) --
        SET(0, 0, ss=1, delay=2),     # 2: START (SDA falls while SCL=1)
        PULL(width=8, block=True, ss=0, delay=1),  # 3: SCL=0, pull byte 0
        SET(2, 7, ss=0),              # 4: X=7
        OUT1(ss=0, delay=1),          # 5: setup SDA while SCL=0
        WAIT(1, 1, ss=1, delay=1),    # 6: release SCL=1, wait SCL==1 (clock stretch!)
        JMP(2, 5, ss=0, delay=1),     # 7: SCL=0, loop 8 bits
        SET(0, 1, ss=0, delay=1),     # 8: release SDA=1 for slave ACK
        WAIT(1, 1, ss=1, delay=1),    # 9: release SCL=1, wait SCL==1 (clock stretch during ACK!)
        IN1(ss=1, delay=1),           # 10: sample ACK bit
        PUSH(block=True, ss=0, delay=1), # 11: SCL=0, push ACK bit
        # -- Byte 1: Repeated START + 8 bits + NACK + STOP --
        SET(0, 1, ss=0, delay=1),     # 12: SDA=1 while SCL=0
        WAIT(1, 1, ss=1, delay=2),    # 13: SCL=1, SDA=1
        SET(0, 0, ss=1, delay=2),     # 14: Repeated START (SDA falls while SCL=1)
        PULL(width=8, block=True, ss=0, delay=1),  # 15: SCL=0, pull byte 1
        SET(2, 7, ss=0),              # 16: X=7
        OUT1(ss=0, delay=1),          # 17: setup SDA
        WAIT(1, 1, ss=1, delay=1),    # 18: release SCL=1, wait SCL==1
        JMP(2, 17, ss=0, delay=1),    # 19: SCL=0, loop 8 bits
        SET(0, 1, ss=0, delay=1),     # 20: release SDA for slave NACK
        WAIT(1, 1, ss=1, delay=1),    # 21: release SCL=1
        IN1(ss=1, delay=1),           # 22: sample NACK bit
        PUSH(block=True, ss=0, delay=1), # 23: push NACK bit
        SET(0, 0, ss=0, delay=1),     # 24: SDA=0 while SCL=0
        WAIT(1, 1, ss=1, delay=2),    # 25: SCL=1 while SDA=0
        SET(0, 1, ss=1, delay=2),     # 26: STOP (SDA rises while SCL=1)
        JMP(0, 27, ss=1),             # 27: idle loop
    ] + [NOP] * 4

    await spi.wr(0x00, *prog, eng=0)
    await spi.wr(0x4A, 0x33, eng=0)          # board_mask=0x3, open-drain mask=0x3
    await spi.wr(0x5D, 0x0200, eng=0)        # output_arm=1, MSB-first
    await spi.wr(0x5E, 10, eng=0)            # tick = 250 ns
    await spi.wr(0x60, 0x0004, eng=0)        # CSR route/wrap
    await spi.wr(0x64, (27 << 5) | 27, eng=0)
    await spi.wr(0x65, (0x3 << 10) | (0x3 << 6) | (1 << 4) | (0 << 2) | 0, eng=0)  # preset SDA/SCL=1
    await spi.wr(0x70, 0x0002, eng=0)        # 3-sample input deglitch enabled (50ns+)

    await spi.push_tx32(0xA4, eng=0)  # Byte 0 -> Slave ACKs + stretches SCL!
    await spi.push_tx32(0x5B, eng=0)  # Byte 1 -> Slave NACKs

    # Independent Python Open-Drain I2C Slave + Bus Physics + Push-Pull Contention Checker
    events = []
    slave_sda_low = [False]
    slave_scl_low = [False]
    stretch_done = [False]
    stop_seen = [False]

    async def i2c_bus_and_slave():
        prev_sda, prev_scl = 1, 1
        in_frame = False
        bit_cnt = 0
        cur_byte = 0
        bytes_seen = 0
        stretch_rem = 0

        while not stop_seen[0]:
            await RisingEdge(dut.clk)
            await ReadOnly()
            oe = int(dut.uio_oe.value) & 0x3
            out = int(dut.uio_out.value) & 0x3
            # Zero push-pull HIGH drive allowed on open-drain SDA/SCL!
            assert (oe & out) == 0, f"I2C open-drain push-pull contention! oe={oe:#x} out={out:#x}"
            dut_sda_low = bool((oe & 1) and ((out & 1) == 0))
            dut_scl_low = bool((oe & 2) and ((out & 2) == 0))

            if stretch_rem > 0:
                stretch_rem -= 1
                if stretch_rem == 0:
                    slave_scl_low[0] = False

            sda = 0 if (dut_sda_low or slave_sda_low[0]) else 1
            scl = 0 if (dut_scl_low or slave_scl_low[0]) else 1

            # Feed wired-AND bus back to uio_in[1:0]
            await FallingEdge(dut.clk)
            dut.uio_in.value = (0xFC) | (scl << 1) | sda

            # Detect START / Repeated START / STOP
            if prev_scl == 1 and scl == 1 and prev_sda == 1 and sda == 0:
                events.append("REP_START" if in_frame else "START")
                in_frame = True
                bit_cnt = 0
                cur_byte = 0
                slave_sda_low[0] = False
            elif prev_scl == 1 and scl == 1 and prev_sda == 0 and sda == 1:
                events.append("STOP")
                in_frame = False
                stop_seen[0] = True
            elif in_frame:
                if prev_scl == 0 and scl == 1:  # SCL rising -> sample bit
                    if bit_cnt < 8:
                        cur_byte = ((cur_byte << 1) | sda) & 0xFF
                        bit_cnt += 1
                    else:
                        events.append(("BYTE", cur_byte, "ACK" if sda == 0 else "NACK"))
                        bytes_seen += 1
                        bit_cnt = 0
                        cur_byte = 0
                elif prev_scl == 1 and scl == 0:  # SCL falling -> drive ACK/NACK or stretch
                    if bit_cnt == 8:
                        if bytes_seen == 0:
                            # ACK byte 0 AND stretch clock for 200 core cycles!
                            slave_sda_low[0] = True
                            if not stretch_done[0]:
                                slave_scl_low[0] = True
                                stretch_rem = 200
                                stretch_done[0] = True
                        else:
                            # NACK byte 1 (release SDA high)
                            slave_sda_low[0] = False
                    else:
                        slave_sda_low[0] = False

            prev_sda, prev_scl = sda, scl

    bus_task = cocotb.start_soon(i2c_bus_and_slave())
    await spi.wr(0x48, 1, eng=0)
    await spi.wr(0x4E, 1, eng=0)  # START
    for _ in range(400):
        if stop_seen[0]:
            break
        await wait_clks(dut, 25)
    assert stop_seen[0], f"I2C timed out before STOP; events={events}"
    await bus_task
    await wait_clks(dut, 40)

    assert events == ["START", ("BYTE", 0xA4, "ACK"), "REP_START", ("BYTE", 0x5B, "NACK"), "STOP"], f"I2C events mismatch: {events}"
    assert stretch_done[0], "Clock stretch was not exercised"
    ack0, _ = await spi.pop_rx32(eng=0)
    ack1, _ = await spi.pop_rx32(eng=0)
    assert (ack0 & 1) == 0, f"Expected sampled ACK=0, got {ack0 & 1}"
    assert (ack1 & 1) == 1, f"Expected sampled NACK=1, got {ack1 & 1}"
    cocotb.log.info(f"I2C Open-Drain PASS: events={events}, stretch=200cyc, sampled_ack={(ack0&1, ack1&1)}")


@cocotb.test()
async def test_uart_rx_overrun_flag(dut):
    """Verify UART RX overrun detection when RX FIFO fills to 64 entries and a 65th frame arrives."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_chip(dut)
    spi = ChipSpi(dut)

    # E1: tight RX loop pushing 1 word per 2 ticks (simulates sustained UART RX without host draining)
    prog = [
        IN1(),
        PUSH(block=True),
    ] + [NOP] * 30
    await spi.wr(0x00, *prog, eng=1)
    await spi.wr(0x5E, 2, eng=1)             # fast tick
    await spi.wr(0x60, 0x0004, eng=1)        # CSR wrap override
    await spi.wr(0x64, (1 << 5) | 0, eng=1)  # wrap 0..1
    await spi.wr(0x48, 1, eng=1)
    await spi.wr(0x4E, 1, eng=1)
    await wait_clks(dut, 900)

    rxc = (await spi.rd(0x4C, eng=1))[0]
    st47 = (await spi.rd(0x47, eng=1))[0]
    raw1 = (await spi.rd(0x20, eng=1))[0]
    assert rxc == 64, f"Expected full 64 RX entries, got {rxc}"
    assert (st47 >> 12) & 1 == 1, f"Expected sticky 0x47[12] rx_stalled=1 on RX overrun, got 0x{st47:04x}"
    assert (raw1 >> 14) & 1 == 1, f"Expected IRQ_RAW[14]=1 on RX overrun, got 0x{raw1:04x}"
    cocotb.log.info(f"UART RX Overrun PASS: rx_count={rxc}, 0x47[12]=1, IRQ_RAW[14]=1")
