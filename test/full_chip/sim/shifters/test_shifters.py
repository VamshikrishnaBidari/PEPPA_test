"""Stage S2 unit bench for osr_v6, osr_field_v5, and isr_v5 against independent Python models."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

M32 = 0xFFFFFFFF

def ref_osr_field(osr_val, bits_left, bit_count, dir_lsb, dir_msb):
    valid_mask = sum((1 << k) for k in range(32) if bits_left > k)
    field_mask = sum((1 << k) for k in range(32) if bit_count > k)
    msb_mask = sum((1 << k) for k in range(32) if (bits_left <= 32 and bits_left > (31 - k)))
    lsb_field = osr_val & valid_mask & field_mask
    msb_shift = (-bit_count) & 0x1F
    msb_field = 0 if bit_count == 0 else ((osr_val & msb_mask) >> msb_shift)
    extracted = (lsb_field if dir_lsb else 0) | (msb_field if dir_msb else 0)
    has_rem = bits_left > bit_count
    rem_width = (bits_left - bit_count) if has_rem else 0
    bc5 = bit_count & 0x1F
    rem_l_mask = 1 | sum((1 << k) for k in range(1, 32) if not (bc5 > (31 - k)))
    if has_rem and ((dir_lsb and bit_count < 32) or (dir_msb and bits_left <= 32)):
        if dir_msb:
            rem_data = (osr_val & rem_l_mask) >> ((-bits_left) & 0x1F)
        else:
            rem_data = osr_val >> bc5
    else:
        rem_data = 0
    return extracted & M32, rem_data & M32, rem_width & 0x3F

class OsrRef:
    def __init__(self):
        self.reg = 0
        self.left = 0

    def step(self, fc, load_en, load_data, load_w, shift_en, lsb, msb):
        vw = min(load_w, 32)
        if fc:
            self.reg = 0
            self.left = 0
        elif load_en:
            mask = ((1 << vw) - 1) & M32
            if lsb:
                self.reg = load_data & mask
            elif msb:
                self.reg = 0 if vw == 0 else ((load_data << (32 - vw)) & M32)
            else:
                self.reg = 0
            self.left = vw
        elif shift_en and self.left != 0:
            if lsb:
                self.reg = (self.reg >> 1) & M32
            elif msb:
                self.reg = (self.reg << 1) & M32
            else:
                self.reg = 0
            self.left -= 1

    def bit_out(self, lsb, msb):
        if self.left == 0:
            return 0
        return int((lsb and (self.reg & 1)) or (msb and ((self.reg >> 31) & 1)))

class IsrRef:
    def __init__(self):
        self.reg = 0
        self.cnt = 0
        self.preflushed = False

    def shift_base(self):
        return 0 if self.preflushed else self.reg

    def preview_next(self, multi_en, multi_cnt, multi_data, shift_en, bit_in, lsb, msb):
        sb = self.shift_base()
        cnt_mask = ((1 << min(multi_cnt, 32)) - 1) & M32
        masked_multi = multi_data & cnt_mask
        shamt = multi_cnt & 0x1F
        if multi_en:
            if multi_cnt >= 32:
                return masked_multi
            elif lsb:
                win = (((multi_data & 0x7FFFFFFF) << 32) | sb) >> shamt
                return win & M32
            elif msb:
                return ((sb << shamt) | masked_multi) & M32
            return 0
        elif shift_en:
            if lsb:
                return ((bit_in << 31) | (sb >> 1)) & M32
            elif msb:
                return (((sb << 1) | bit_in)) & M32
            return 0
        return self.reg

    def step(self, clear_en, preflush_en, ap_clr, ap_rst, load_en, load_data, load_w,
             shift_en, bit_in, multi_en, multi_cnt, multi_data, lsb, msb):
        clear = bool(clear_en or ap_clr)
        restart = bool(ap_clr and ap_rst and not clear_en)
        do_load = not clear and bool(load_en)
        do_multi = not clear and not load_en and bool(multi_en)
        do_serial = not clear and not load_en and not multi_en and bool(shift_en)
        isr_we = clear or do_load or do_multi or do_serial

        if isr_we:
            if clear:
                if restart:
                    self.reg = (((1 if (lsb and bit_in) else 0) << 31) |
                                (1 if (msb and bit_in) else 0)) & M32
                else:
                    self.reg = 0
            elif do_load:
                self.reg = load_data & M32
            elif do_multi:
                self.reg = self.preview_next(True, multi_cnt, multi_data, False, bit_in, lsb, msb)
            elif do_serial:
                self.reg = self.preview_next(False, 0, 0, True, bit_in, lsb, msb)
            self.preflushed = False
        elif preflush_en:
            self.preflushed = True

        if clear or preflush_en:
            self.cnt = 1 if restart else 0
        elif do_load:
            self.cnt = min(load_w, 32)
        elif do_multi:
            self.cnt = min(self.cnt + multi_cnt, 32)
        elif do_serial and self.cnt < 32:
            self.cnt += 1

def zero_inputs(dut):
    for sig in (
        "osr_frame_clear", "osr_load_en", "osr_shift_en", "osr_dir_lsb", "osr_dir_msb",
        "osr_load_data", "osr_load_width", "fld_osr_value", "fld_bits_left", "fld_bit_count",
        "fld_dir_lsb", "fld_dir_msb", "isr_clear_en", "isr_preflush_en", "isr_autopush_clear",
        "isr_autopush_restart", "isr_load_en", "isr_shift_en", "isr_dir_lsb", "isr_dir_msb",
        "isr_bit_in", "isr_multi_en", "isr_load_data", "isr_multi_data", "isr_load_width", "isr_multi_cnt"
    ):
        getattr(dut, sig).value = 0

async def reset_all(dut):
    zero_inputs(dut)
    dut.rst_n.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

@cocotb.test()
async def test_osr_field_v5_boundaries_and_random(dut):
    SEED = 0x52F1D5
    rng = random.Random(SEED)
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_all(dut)

    boundary_vals = [0, 1, 7, 8, 15, 16, 31, 32, 33]
    for lsb, msb in ((1, 0), (0, 1)):
        for bl in boundary_vals:
            for bc in boundary_vals:
                val = 0xA55A_F00D if (bl + bc) % 2 == 0 else 0x8000_0001
                await FallingEdge(dut.clk)
                dut.fld_osr_value.value = val
                dut.fld_bits_left.value = bl
                dut.fld_bit_count.value = bc
                dut.fld_dir_lsb.value = lsb
                dut.fld_dir_msb.value = msb
                await ReadOnly()
                ex, rd, rw = ref_osr_field(val, bl, bc, bool(lsb), bool(msb))
                assert int(dut.fld_extracted.value) == ex, f"bl={bl} bc={bc} lsb={lsb} ext"
                assert int(dut.fld_rem_data.value) == rd, f"bl={bl} bc={bc} lsb={lsb} rem_data"
                assert int(dut.fld_rem_width.value) == rw, f"bl={bl} bc={bc} lsb={lsb} rem_width"

    for i in range(500):
        lsb = rng.randint(0, 1)
        msb = 1 - lsb
        val = rng.getrandbits(32)
        bl = rng.randint(0, 40)
        bc = rng.randint(0, 40)
        await FallingEdge(dut.clk)
        dut.fld_osr_value.value = val
        dut.fld_bits_left.value = bl
        dut.fld_bit_count.value = bc
        dut.fld_dir_lsb.value = lsb
        dut.fld_dir_msb.value = msb
        await ReadOnly()
        ex, rd, rw = ref_osr_field(val, bl, bc, bool(lsb), bool(msb))
        assert (int(dut.fld_extracted.value), int(dut.fld_rem_data.value), int(dut.fld_rem_width.value)) == (ex, rd, rw)

@cocotb.test()
async def test_osr_v6_and_isr_v5_directed_and_random(dut):
    SEED = 0x525AF7
    rng = random.Random(SEED)
    cocotb.log.info(f"Running OSR/ISR directed + 600-cyc random test seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_all(dut)
    osr = OsrRef()
    isr = IsrRef()

    # Directed OSR counts 0, 1, 31, 32, 33 + underflow shift + load-over-shift + frame_clear
    for lsb, msb in ((1, 0), (0, 1)):
        for lw in (0, 1, 8, 31, 32, 33):
            word = 0xDEADBEEF
            await FallingEdge(dut.clk)
            dut.osr_frame_clear.value = 0; dut.osr_load_en.value = 1; dut.osr_shift_en.value = 1
            dut.osr_load_data.value = word; dut.osr_load_width.value = lw
            dut.osr_dir_lsb.value = lsb; dut.osr_dir_msb.value = msb
            await RisingEdge(dut.clk)
            osr.step(0, 1, word, lw, 1, lsb, msb)
            await ReadOnly()
            assert int(dut.osr_value.value) == osr.reg
            assert int(dut.osr_bits_remaining.value) == osr.left
            # Shift out all bits + 2 extra underflow shifts
            for _ in range(min(lw, 32) + 2):
                await FallingEdge(dut.clk)
                dut.osr_load_en.value = 0; dut.osr_shift_en.value = 1
                await ReadOnly()
                assert int(dut.osr_bit_out.value) == osr.bit_out(lsb, msb)
                await RisingEdge(dut.clk)
                osr.step(0, 0, 0, 0, 1, lsb, msb)
                await ReadOnly()
                assert int(dut.osr_value.value) == osr.reg
                assert int(dut.osr_bits_remaining.value) == osr.left
                assert int(dut.osr_shift_empty.value) == int(osr.left == 0)

    # Directed ISR: serial 32+overflow, multi_shift 0/1/31/32, preflush, autopush_clear+restart
    for lsb, msb in ((1, 0), (0, 1)):
        await FallingEdge(dut.clk)
        dut.isr_clear_en.value = 1; dut.isr_preflush_en.value = 0; dut.isr_autopush_clear.value = 0; dut.isr_autopush_restart.value = 0; dut.isr_load_en.value = 0; dut.isr_shift_en.value = 0; dut.isr_multi_en.value = 0; dut.isr_dir_lsb.value = lsb; dut.isr_dir_msb.value = msb
        await RisingEdge(dut.clk)
        isr.step(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, lsb, msb)

        # Shift 34 serial bits (must saturate bits_pushed at 32)
        for k in range(34):
            b = (0xA55A_C33C >> (k % 32)) & 1
            await FallingEdge(dut.clk)
            dut.isr_clear_en.value = 0; dut.isr_shift_en.value = 1; dut.isr_bit_in.value = b
            await RisingEdge(dut.clk)
            isr.step(0, 0, 0, 0, 0, 0, 0, 1, b, 0, 0, 0, lsb, msb)
            await ReadOnly()
            assert int(dut.isr_value.value) == isr.reg
            assert int(dut.isr_bits_pushed.value) == isr.cnt
            assert int(dut.isr_full.value) == int(isr.cnt == 32)

        # Preflush retains isr_value but zeroes shift_base and bits_pushed
        await FallingEdge(dut.clk)
        dut.isr_shift_en.value = 0; dut.isr_preflush_en.value = 1
        await RisingEdge(dut.clk)
        isr.step(0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, lsb, msb)
        await ReadOnly()
        assert int(dut.isr_value.value) == isr.reg and int(dut.isr_shift_base.value) == 0 and int(dut.isr_bits_pushed.value) == 0

        # Autopush clear + restart with bit_in=1
        await FallingEdge(dut.clk)
        dut.isr_preflush_en.value = 0; dut.isr_autopush_clear.value = 1; dut.isr_autopush_restart.value = 1; dut.isr_bit_in.value = 1
        await RisingEdge(dut.clk)
        isr.step(0, 0, 1, 1, 0, 0, 0, 0, 1, 0, 0, 0, lsb, msb)
        await ReadOnly()
        assert int(dut.isr_value.value) == isr.reg and int(dut.isr_bits_pushed.value) == 1

    # 600-cycle constrained-random lockstep for BOTH OSR and ISR simultaneously
    for cyc in range(600):
        ol = rng.randint(0, 1); om = 1 - ol
        fc = 1 if rng.random() < 0.08 else 0
        ole = 1 if rng.random() < 0.20 else 0
        ose = 1 if rng.random() < 0.65 else 0
        old = rng.getrandbits(32)
        olw = rng.choice([0, 1, 7, 8, 16, 31, 32, 33])

        il = rng.randint(0, 1); im = 1 - il
        iclr = 1 if rng.random() < 0.06 else 0
        ipre = 1 if rng.random() < 0.08 else 0
        iapc = 1 if rng.random() < 0.08 else 0
        iapr = rng.randint(0, 1)
        ile = 1 if rng.random() < 0.12 else 0
        ild = rng.getrandbits(32)
        ilw = rng.choice([0, 1, 8, 16, 31, 32, 35])
        ise = 1 if rng.random() < 0.45 else 0
        ibi = rng.randint(0, 1)
        ime = 1 if rng.random() < 0.25 else 0
        imc = rng.choice([0, 1, 4, 8, 16, 31, 32, 35])
        imd = rng.getrandbits(32)

        await FallingEdge(dut.clk)
        dut.osr_frame_clear.value = fc; dut.osr_load_en.value = ole; dut.osr_shift_en.value = ose
        dut.osr_load_data.value = old; dut.osr_load_width.value = olw
        dut.osr_dir_lsb.value = ol; dut.osr_dir_msb.value = om

        dut.isr_clear_en.value = iclr; dut.isr_preflush_en.value = ipre
        dut.isr_autopush_clear.value = iapc; dut.isr_autopush_restart.value = iapr
        dut.isr_load_en.value = ile; dut.isr_load_data.value = ild; dut.isr_load_width.value = ilw
        dut.isr_shift_en.value = ise; dut.isr_bit_in.value = ibi
        dut.isr_multi_en.value = ime; dut.isr_multi_cnt.value = imc; dut.isr_multi_data.value = imd
        dut.isr_dir_lsb.value = il; dut.isr_dir_msb.value = im

        await ReadOnly()
        assert int(dut.osr_bit_out.value) == osr.bit_out(ol, om), f"cyc={cyc} osr bit_out"
        assert int(dut.isr_shift_base.value) == isr.shift_base(), f"cyc={cyc} isr shift_base"
        assert int(dut.isr_next_value.value) == isr.preview_next(ime, imc, imd, ise, ibi, il, im), f"cyc={cyc} isr next_val"

        await RisingEdge(dut.clk)
        osr.step(fc, ole, old, olw, ose, ol, om)
        isr.step(iclr, ipre, iapc, iapr, ile, ild, ilw, ise, ibi, ime, imc, imd, il, im)
        await ReadOnly()
        assert int(dut.osr_value.value) == osr.reg and int(dut.osr_bits_remaining.value) == osr.left
        assert int(dut.isr_value.value) == isr.reg and int(dut.isr_bits_pushed.value) == isr.cnt
