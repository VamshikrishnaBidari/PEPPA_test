"""Stage S2 unit bench for gpio_pad_mux_v4 (JTAG_TMS_ENABLE=1) against independent Python model."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

class GpioMuxRef:
    def __init__(self):
        self.reset()

    def reset(self):
        self.reg_out = 0x1
        self.reg_oe = 0xF
        self.pin_written = 0x0
        self.aux_claimed = 0
        self.sync_ff1 = 0xF
        self.sync_ff2 = 0xF
        self.filt_h1 = 0xF
        self.filt_h2 = 0xF
        self.filt_h3 = 0xF
        self.filt_in = 0xF
        self.prev_eff_in = 0xF
        self.prev_tick_in = 0xF
        self.trap_pending = 0
        self.trap_type = 0

    def comb(self, inp):
        aux_normal = (inp["out_pin_idx"] == 3) or (inp["sideset_pin_idx"] == 3)
        aux_route_ok = (not aux_normal) and (inp["in_pin_idx"] != 3)
        pad_out = 0 if inp["open_drain_en"] else self.reg_out
        if not aux_normal:
            dir_oe = (self.reg_oe & 0x7) | ((1 << 3) if (aux_route_ok and self.aux_claimed) else 0)
        else:
            dir_oe = self.reg_oe
        pad_oe = (dir_oe & (~self.reg_out & 0xF) & self.pin_written) if inp["open_drain_en"] else dir_oe
        eff_in = self.sync_ff2 if inp["in_deglitch_mode"] == 0 else self.filt_in
        in_pin_sync = (eff_in >> inp["in_pin_idx"]) & 1
        cur = (eff_in >> inp["wait_pin_idx"]) & 1
        prv = (self.prev_tick_in >> inp["wait_pin_idx"]) & 1
        ev = inp["wait_event"]
        if ev == 0: wmet = int(cur == 0)
        elif ev == 1: wmet = int(cur == 1)
        elif ev == 2: wmet = int(prv == 1 and cur == 0)
        elif ev == 3: wmet = int(prv == 0 and cur == 1)
        else: wmet = int(cur == 0)
        return pad_out, pad_oe, self.pin_written, eff_in, in_pin_sync, wmet, self.trap_pending, self.trap_type

    def step(self, inp):
        aux_normal = (inp["out_pin_idx"] == 3) or (inp["sideset_pin_idx"] == 3)
        aux_route_ok = (not aux_normal) and (inp["in_pin_idx"] != 3)

        # Output / OE / TMS registers
        new_out = self.reg_out
        new_oe = self.reg_oe
        new_pw = self.pin_written
        new_aux = self.aux_claimed

        if inp["preset_strobe"]:
            new_out |= inp["preset_high"]
        if inp["instr_execute_en"]:
            if inp["pin_write_en"]:
                idx = inp["out_pin_idx"]
                new_out = (new_out & ~(1 << idx)) | ((inp["pin_write_val"] & 1) << idx)
                new_pw |= (1 << idx)
            if inp["pindir_write_en"]:
                idx = inp["out_pin_idx"]
                new_oe = (new_oe & ~(1 << idx)) | ((inp["pindir_write_val"] & 1) << idx)
        if not aux_route_ok:
            new_aux = 0
        elif inp["aux_write_en"]:
            new_out = (new_out & ~0x8) | ((inp["aux_write_val"] & 1) << 3)
            new_pw |= 0x8
            new_aux = 1
        if (inp["instr_execute_en"] or inp["sideset_tick_en"]) and inp["sideset_en"]:
            idx = inp["sideset_pin_idx"]
            new_out = (new_out & ~(1 << idx)) | ((inp["sideset_val"] & 1) << idx)
            new_pw |= (1 << idx)

        # Input synchronizer, deglitch, dual-pin trap
        eff_in = self.sync_ff2 if inp["in_deglitch_mode"] == 0 else self.filt_in
        dm = inp["in_deglitch_mode"]
        if dm == 1:
            f_all1 = self.sync_ff2 & self.filt_h1
            f_all0 = (~(self.sync_ff2 | self.filt_h1)) & 0xF
        elif dm == 2:
            f_all1 = self.sync_ff2 & self.filt_h1 & self.filt_h2
            f_all0 = (~(self.sync_ff2 | self.filt_h1 | self.filt_h2)) & 0xF
        elif dm == 3:
            f_all1 = self.sync_ff2 & self.filt_h1 & self.filt_h2 & self.filt_h3
            f_all0 = (~(self.sync_ff2 | self.filt_h1 | self.filt_h2 | self.filt_h3)) & 0xF
        else:
            f_all1 = self.sync_ff2
            f_all0 = (~self.sync_ff2) & 0xF

        ta_cur = (eff_in >> inp["trap_pin_a"]) & 1
        ta_prv = (self.prev_eff_in >> inp["trap_pin_a"]) & 1
        tb_ok = ((eff_in >> inp["trap_pin_b"]) & 1) == inp["trap_pin_b_pol"]
        ev0 = bool((inp["trap_en"] & 1) and ta_prv and not ta_cur and tb_ok)
        ev1 = bool((inp["trap_en"] & 2) and not ta_prv and ta_cur and tb_ok)

        next_s1 = inp["pad_in"] & 0xF
        next_s2 = self.sync_ff1
        next_h1 = self.sync_ff2
        next_h2 = self.filt_h1
        next_h3 = self.filt_h2
        next_fi = (self.filt_in & (~f_all0 & 0xF)) | f_all1
        next_pe = eff_in
        next_pt = eff_in if inp["tick"] else self.prev_tick_in

        next_tp = self.trap_pending
        next_tt = self.trap_type
        if inp["trap_en"] == 0:
            next_tp, next_tt = 0, 0
        elif ev0:
            next_tp, next_tt = 1, 0
        elif ev1:
            next_tp, next_tt = 1, 1
        elif inp["trap_ack"]:
            next_tp = 0

        self.reg_out, self.reg_oe, self.pin_written, self.aux_claimed = new_out, new_oe, new_pw, new_aux
        self.sync_ff1, self.sync_ff2 = next_s1, next_s2
        self.filt_h1, self.filt_h2, self.filt_h3, self.filt_in = next_h1, next_h2, next_h3, next_fi
        self.prev_eff_in, self.prev_tick_in = next_pe, next_pt
        self.trap_pending, self.trap_type = next_tp, next_tt

def default_inp():
    return dict(
        tick=0, instr_execute_en=0, sideset_tick_en=0, open_drain_en=0,
        out_pin_idx=0, in_pin_idx=0, sideset_pin_idx=1,
        pin_write_en=0, pin_write_val=0, pindir_write_en=0, pindir_write_val=0,
        sideset_en=0, sideset_val=0, aux_write_en=0, aux_write_val=0,
        wait_event=0, wait_pin_idx=0, in_deglitch_mode=0,
        trap_en=0, trap_pin_a=0, trap_pin_b=1, trap_pin_b_pol=1, trap_ack=0,
        preset_strobe=0, preset_high=0, pad_in=0xF,
    )

async def apply_and_step(dut, ref, inp, tag=""):
    for k, v in inp.items():
        getattr(dut, k).value = v
    await ReadOnly()
    exp = ref.comb(inp)
    got = (
        int(dut.pad_out.value), int(dut.pad_oe.value), int(dut.pin_written.value),
        int(dut.pins_in_sync.value), int(dut.in_pin_sync.value), int(dut.wait_pin_met.value),
        int(dut.trap_pending.value), int(dut.trap_type.value),
    )
    assert got == exp, f"{tag}: got={got} exp={exp}"
    await RisingEdge(dut.clk)
    ref.step(inp)
    await FallingEdge(dut.clk)

async def reset_gpio(dut, ref):
    inp = default_inp()
    for k, v in inp.items():
        getattr(dut, k).value = v
    dut.rst_n.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    ref.reset()
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)

@cocotb.test()
async def test_open_drain_a1_tms_deglitch_and_i2c_trap(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = GpioMuxRef()
    await reset_gpio(dut, ref)

    # 1. Finding A1: open-drain before any write keeps pad_oe=0 (even on pin 1 where reset reg_out=0)
    inp = default_inp(); inp["open_drain_en"] = 1
    await apply_and_step(dut, ref, inp, "a1-init")
    assert int(dut.pad_oe.value) == 0

    # Explicit write 0 to pin 1 via sideset -> pulls pin 1 low (pad_oe=2, pad_out=0)
    inp["sideset_tick_en"] = 1; inp["sideset_en"] = 1; inp["sideset_val"] = 0
    await apply_and_step(dut, ref, inp, "a1-drive0")
    inp["sideset_tick_en"] = 0; inp["sideset_en"] = 0
    await apply_and_step(dut, ref, inp, "a1-check0")
    assert int(dut.pad_oe.value) == 0x2 and int(dut.pad_out.value) == 0

    # 2. JTAG TMS aux_write_en claim & route conflict release
    inp = default_inp(); inp["aux_write_en"] = 1; inp["aux_write_val"] = 1
    await apply_and_step(dut, ref, inp, "tms-claim")
    inp["aux_write_en"] = 0
    await apply_and_step(dut, ref, inp, "tms-active")
    assert (int(dut.pad_oe.value) >> 3) & 1 == 1 and (int(dut.pad_out.value) >> 3) & 1 == 1
    inp["in_pin_idx"] = 3  # conflict clears aux_claimed
    await apply_and_step(dut, ref, inp, "tms-conflict")
    inp["in_pin_idx"] = 0
    await apply_and_step(dut, ref, inp, "tms-released")
    assert (int(dut.pad_oe.value) >> 3) & 1 == 0

    # 3. 3-sample deglitch (mode=2) rejects 2-cycle low glitch on SDA(0), accepts 4-cycle I2C START (SDA fall while SCL=1)
    inp = default_inp(); inp["in_deglitch_mode"] = 2; inp["trap_en"] = 3; inp["trap_pin_a"] = 0; inp["trap_pin_b"] = 1; inp["trap_pin_b_pol"] = 1
    for _ in range(5):
        await apply_and_step(dut, ref, inp, "filt-idle")
    # 2-cycle glitch low on pin 0
    for k in range(2):
        inp["pad_in"] = 0xE
        await apply_and_step(dut, ref, inp, f"glitch-{k}")
    inp["pad_in"] = 0xF
    for k in range(6):
        await apply_and_step(dut, ref, inp, f"post-glitch-{k}")
    assert int(dut.trap_pending.value) == 0

    # Sustained low (I2C START) -> trap_pending=1, trap_type=0 (fall)
    inp["pad_in"] = 0xE
    for k in range(6):
        await apply_and_step(dut, ref, inp, f"start-{k}")
    assert int(dut.trap_pending.value) == 1 and int(dut.trap_type.value) == 0
    inp["trap_ack"] = 1
    await apply_and_step(dut, ref, inp, "ack-start")
    inp["trap_ack"] = 0; inp["pad_in"] = 0xF
    for k in range(6):
        await apply_and_step(dut, ref, inp, f"stop-{k}")
    assert int(dut.trap_pending.value) == 1 and int(dut.trap_type.value) == 1

@cocotb.test()
async def test_constrained_random_gpio_mux(dut):
    SEED = 0x526910
    rng = random.Random(SEED)
    cocotb.log.info(f"Running 500-cycle constrained-random gpio_pad_mux_v4 test seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = GpioMuxRef()
    await reset_gpio(dut, ref)
    for cyc in range(500):
        inp = dict(
            tick=rng.randint(0, 1),
            instr_execute_en=rng.randint(0, 1),
            sideset_tick_en=rng.randint(0, 1),
            open_drain_en=rng.randint(0, 1),
            out_pin_idx=rng.randint(0, 3),
            in_pin_idx=rng.randint(0, 3),
            sideset_pin_idx=rng.randint(0, 3),
            pin_write_en=rng.randint(0, 1),
            pin_write_val=rng.randint(0, 1),
            pindir_write_en=rng.randint(0, 1),
            pindir_write_val=rng.randint(0, 1),
            sideset_en=rng.randint(0, 1),
            sideset_val=rng.randint(0, 1),
            aux_write_en=1 if rng.random() < 0.2 else 0,
            aux_write_val=rng.randint(0, 1),
            wait_event=rng.randint(0, 7),
            wait_pin_idx=rng.randint(0, 3),
            in_deglitch_mode=rng.randint(0, 3) if cyc % 10 == 0 else (cyc // 10) % 4,
            trap_en=rng.randint(0, 3),
            trap_pin_a=rng.randint(0, 3),
            trap_pin_b=rng.randint(0, 3),
            trap_pin_b_pol=rng.randint(0, 1),
            trap_ack=rng.randint(0, 1),
            preset_strobe=1 if rng.random() < 0.1 else 0,
            preset_high=rng.randint(0, 15),
            pad_in=rng.randint(0, 15),
        )
        await apply_and_step(dut, ref, inp, f"rand-{cyc}")
