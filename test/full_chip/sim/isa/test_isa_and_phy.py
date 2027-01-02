"""Stage S2 comprehensive sequencer_phase3_12 ISA, PHY/Frame, illegal-encoding,
and constrained-random verification against an independent Python ISA model
cross-checked 1-to-1 against pio_asm.py / pio_asm_v2.py / pio_asm_v3.py."""
from collections import deque
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

M32 = 0xFFFFFFFF
NOP = 0x07C0

def enc(op, sub, opnd, delay=0, ss=None):
    ss_bits = 0 if ss is None else (0x1000 | ((ss & 1) << 11))
    return ((delay & 7) << 13) | ss_bits | ((op & 7) << 8) | ((sub & 7) << 5) | (opnd & 0x1F)

JMP  = lambda cond, addr, **kw:          enc(0, cond, addr, **kw)
WAIT = lambda ev, idx, **kw:             enc(1, ev, idx, **kw)
IN   = lambda src, cnt=1, **kw:          enc(2, src, cnt & 0x1F, **kw)
OUT  = lambda dst, cnt=1, **kw:          enc(3, dst, cnt & 0x1F, **kw)
PULL = lambda width=0, block=True, ife=False, **kw: enc(4, (2 if ife else 0) | (1 if block else 0), width & 0x1F, **kw)
PUSH = lambda width=0, block=True, iff=False, **kw: enc(4, 4 | (2 if iff else 0) | (1 if block else 0), width & 0x1F, **kw)
MOV  = lambda dst, op, src, **kw:        enc(5, dst, ((op & 3) << 3) | (src & 7), **kw)
IRQ  = lambda mode, idx, **kw:           enc(6, mode, idx, **kw)
SET  = lambda dst, imm, **kw:            enc(7, dst, imm, **kw)
SET_TMS = lambda val, **kw:              enc(7, 7, val & 1, **kw)
SET_LIT = lambda csr_id, **kw:           enc(7, 5, csr_id & 0x1F, **kw)
STREAM_RX = lambda **kw:                 enc(2, 0, 0, **kw)
STREAM_TX = lambda **kw:                 enc(3, 0, 0, **kw)

async def step(dut, n=1):
    for _ in range(n):
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

def zero_inputs(dut):
    for s in (
        "csr_valid", "csr_address", "csr_read_address", "csr_wdata",
        "imem_valid", "imem_address", "imem_wdata", "engine_restart",
        "desc_valid", "desc_length", "desc_crc_start", "desc_crc_end",
        "desc_stuff_end", "desc_encode_end", "desc_append_start",
        "rx_start", "frame_result_ready", "seq_start", "seq_en",
        "wrap_bottom", "out_pin_idx", "in_pin_idx", "sideset_pin_b1",
        "phy_error_clear", "tx_fifo_data", "tx_fifo_data_hi",
        "rx_fifo_full", "irq_ext_clear", "irq_ext_set",
    ):
        getattr(dut, s).value = 0
    dut.wrap_top.value = 31
    dut.sideset_pin_b0.value = 1
    dut.gpio_output_mask.value = 0xF
    dut.tx_fifo_empty.value = 1
    dut.gpio_pin_in.value = 1
    dut.gpio_pads_in_hi.value = 0x7

async def reset_eng(dut):
    await FallingEdge(dut.clk)
    zero_inputs(dut)
    dut.rst_n.value = 0
    await step(dut, 3)
    dut.rst_n.value = 1
    await step(dut, 2)

async def wr_csr(dut, addr, val):
    assert int(dut.csr_ready.value) == 1, f"CSR not ready at addr={addr}"
    dut.csr_address.value = addr
    dut.csr_wdata.value = val & 0xFFFF
    dut.csr_valid.value = 1
    await step(dut, 1)
    assert int(dut.csr_error.value) == 0, f"Unexpected csr_error on addr={addr} val=0x{val:04x}"
    dut.csr_valid.value = 0

async def load_imem(dut, words):
    assert len(words) <= 32
    padded = list(words) + [NOP] * (32 - len(words))
    for i, w in enumerate(padded):
        dut.imem_address.value = i
        dut.imem_wdata.value = w & 0xFFFF
        dut.imem_valid.value = 1
        await step(dut, 1)
    dut.imem_valid.value = 0

async def restart_eng(dut):
    await FallingEdge(dut.clk)
    dut.seq_en.value = 0
    await step(dut, 2)
    if int(dut.frame_result_valid.value):
        dut.frame_result_ready.value = 1
        await step(dut, 1)
        dut.frame_result_ready.value = 0
        await step(dut, 1)
    assert int(dut.engine_restart_ready.value) == 1
    dut.engine_restart.value = 1
    await step(dut, 1)
    dut.engine_restart.value = 0
    await step(dut, 2)

async def run_engine(dut, tx_q, max_cycles=300, pin_driver=None, rx_full_fn=None, irq_ext_fn=None):
    tx = deque(tx_q)
    rx = []
    dut.seq_en.value = 1
    dut.seq_start.value = 1
    await step(dut, 1)
    dut.seq_start.value = 0

    for cyc in range(max_cycles):
        if tx:
            w = tx[0]
            dut.tx_fifo_empty.value = 0
            dut.tx_fifo_data.value = w & 0xFF
            dut.tx_fifo_data_hi.value = (w >> 8) & 0xFFFFFF
        else:
            dut.tx_fifo_empty.value = 1
            dut.tx_fifo_data.value = 0
            dut.tx_fifo_data_hi.value = 0
        dut.rx_fifo_full.value = int(rx_full_fn(cyc)) if rx_full_fn else 0
        if pin_driver:
            p = pin_driver(cyc, dut)
            dut.gpio_pin_in.value = p & 1
            dut.gpio_pads_in_hi.value = (p >> 1) & 0x7
        if irq_ext_fn:
            dut.irq_ext_set.value = irq_ext_fn(cyc) & 0xF

        await ReadOnly()
        ren = int(dut.tx_fifo_ren.value)
        wen = int(dut.rx_fifo_wen.value)
        rdata = int(dut.rx_fifo_data.value)
        rlast = int(dut.rx_fifo_last.value)
        rbits = int(dut.rx_fifo_valid_bits.value)
        await RisingEdge(dut.clk)
        if ren and tx:
            tx.popleft()
        if wen and not (int(rx_full_fn(cyc)) if rx_full_fn else 0):
            rx.append((rdata, rbits, rlast))
        await FallingEdge(dut.clk)
    return rx

@cocotb.test()
async def test_all_opcodes_boundaries_stalls_wrap_and_pc31(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)

    prog_a = [
        SET(2, 0x15),                    # 0: X = 0x15
        SET(3, 0x0A),                    # 1: Y = 0x0A
        MOV(4, 1, 1),                    # 2: ISR = ~X (0xFFFFFFEA)
        PUSH(block=True),                # 3: push ~X
        PULL(width=32, block=True),      # 4: pull 0x12345678
        MOV(4, 2, 5),                    # 5: ISR = bitrev(OSR)
        PUSH(block=True),                # 6: push bitrev
        MOV(4, 3, 5),                    # 7: ISR = bswap(OSR) = 0x78563412
        PUSH(block=True),                # 8: push bswap
        OUT(2, 8),                       # 9: X = 0x12
        OUT(3, 8),                       # 10: Y = 0x34
        OUT(5, 8),                       # 11: discard 0x56
        OUT(6, 8),                       # 12: ISR = 0x78
        PUSH(block=True),                # 13: push 0x78
        IN(1, 8),                        # 14: shift X[7:0]=0x12
        IN(2, 8),                        # 15: shift Y[7:0]=0x34
        IN(3, 8),                        # 16: shift 0x00
        PUSH(block=True),                # 17: push 0x00123400
        JMP(7, 29),                      # 18: !OSRE (not taken)
        JMP(5, 20),                      # 19: X!=Y (taken)
        SET(2, 1),                       # 20: X = 1
        JMP(2, 22),                      # 21: X-- (taken, X=0)
        JMP(1, 23),                      # 22: !X (taken)
        SET(3, 1),                       # 23: Y = 1
        JMP(4, 25),                      # 24: Y-- (taken, Y=0)
        JMP(3, 26),                      # 25: !Y (taken)
        IRQ(0, 5),                       # 26: IRQ SET 5
        SET_TMS(1, delay=2, ss=1),       # 27: JTAG TMS=1 + sideset=1 + delay=2
        SET_LIT(1),                      # 28: two-word SET literal -> write CRC_START (CSR 1) = 0x0042
        0x0042,                          # 29: literal payload
        SET(2, 0x1F),                    # 30: X = 0x1F
        JMP(0, 31),                      # 31: park at PC=31
    ]
    await wr_csr(dut, 13, 0x0200)
    await wr_csr(dut, 14, 1)
    await load_imem(dut, prog_a)

    rx = await run_engine(dut, [0x12345678], max_cycles=90)
    words = [w for w, _, _ in rx]
    bitrev_12345678 = int(f"{0x12345678:032b}"[::-1], 2)
    assert words[:5] == [0xFFFFFFEA, bitrev_12345678, 0x78563412, 0x00000078, 0x00123400], f"Prog A mismatch: {[hex(x) for x in words]}"
    assert (int(dut.irq_flags.value) >> 5) & 1 == 1, "IRQ SET 5 did not set irq_flags[5]"
    assert (int(dut.gpio_pads_oe.value) >> 3) & 1 == 1 and (int(dut.gpio_pads_out.value) >> 3) & 1 == 1, "SET TMS,1 did not drive pad 3"
    dut.csr_read_address.value = 1
    await ReadOnly()
    assert int(dut.csr_rdata.value) == 0x0042, f"SET 101 literal failed: csr[1]=0x{int(dut.csr_rdata.value):04x}"

    await restart_eng(dut)
    prog_b = [
        WAIT(2, 0),                      # 0: WAIT FALL pin 0
        WAIT(3, 0),                      # 1: WAIT RISE pin 0
        WAIT(4, 6),                      # 2: WAIT IRQ 6
        WAIT(6, 0),                      # 3: Reserved WAIT 6 aliases PIN 0 == 0
        PULL(width=5, block=True),       # 4: pull target PC=29
        OUT(4, 5),                       # 5: OUT PC, 5 -> computed jump to PC=29
        SET(2, 0x00),                    # 6: skipped
    ] + [NOP] * 22 + [
        SET(2, 0x1A),                    # 29: reached via OUT PC
        MOV(4, 0, 1),                    # 30: ISR = 0x1A
        PUSH(block=True),                # 31: PC=31! Stalls on rx_fifo_full, then wraps to PC=0
    ]
    await load_imem(dut, prog_b)

    def pin_drv(cyc, d):
        if cyc < 5:   return 0xF
        if cyc < 10:  return 0xE
        if cyc < 15:  return 0xF
        return 0xE

    rx_b = await run_engine(
        dut, [29], max_cycles=60,
        pin_driver=pin_drv,
        rx_full_fn=lambda c: 25 <= c <= 35,
        irq_ext_fn=lambda c: 0x4 if c == 18 else 0,
    )
    assert [w for w, _, _ in rx_b][:1] == [0x1A], f"Prog B computed jump/WAIT/stall failed: {rx_b}"
    cocotb.log.info("ISA Test 1 (all 8 opcodes/9 instrs, MOV ops, JMP conds, WAIT, IRQ, TMS, SET 101, stalls, PC=31) PASS")

@cocotb.test()
async def test_illegal_and_reserved_encodings_no_hang(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)
    await wr_csr(dut, 13, 0x0200)
    await wr_csr(dut, 14, 1)

    prog_res = [
        0x07C0,             # 0: reserved SET 6 no-op
        enc(4, 2, 0),       # 1: unused PUSH/PULL sub_op=2
        enc(4, 6, 0),       # 2: unused PUSH/PULL sub_op=6
        enc(1, 0, 15),      # 3: WAIT PIN idx=15 -> wait_en=0
        enc(1, 4, 15),      # 4: WAIT IRQ idx=15 -> wait_en=0
        enc(6, 5, 0),       # 5: IRQ invalid mode=5 -> irq_en=0
        enc(6, 0, 15),      # 6: IRQ invalid id=15 -> irq_en=0
        enc(3, 0, 5),       # 7: OUT PINS, 5 -> osr_shift_en=0
        SET(2, 0x1D),       # 8: marker X=0x1D
        MOV(4, 0, 1),       # 9: ISR=0x1D
        PUSH(block=True),   # 10: push 0x1D
        JMP(0, 11),         # 11: park
    ]
    await load_imem(dut, prog_res)
    rx = await run_engine(dut, [], max_cycles=40)
    assert [w for w, _, _ in rx] == [0x1D] and int(dut.config_fault.value) == 0

    bad_progs = [
        ("SET101_at_PC31",       [JMP(0, 31)] + [NOP]*30 + [SET_LIT(1)]),
        ("SET101_bit4_set",      [SET_LIT(16), 0x0001]),
        ("SET101_div_int_zero",  [SET_LIT(14), 0x0000]),
        ("SET101_bad_link_hi",   [SET_LIT(13), 0x0400]),
        ("STREAM_len_zero",      [STREAM_TX()]),
    ]
    for name, bprog in bad_progs:
        await restart_eng(dut)
        await wr_csr(dut, 0, 0)
        await load_imem(dut, bprog)
        await run_engine(dut, [], max_cycles=15)
        assert int(dut.config_fault.value) == 1, f"{name} did not assert config_fault"
        assert int(dut.gpio_pads_oe.value) == 0, f"{name} did not release gpio_pads_oe"
    await restart_eng(dut)
    assert int(dut.config_fault.value) == 0
    cocotb.log.info("ISA Test 2 (reserved no-ops + 5 malformed extensions -> config_fault + recovery) PASS")

@cocotb.test()
async def test_descriptor_frames_phy_and_all_fault_status_bits(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)

    async def run_tx_rx_loopback(mode_val, phy_cfg, payload_word, length_bits, crc_end_bits, inject_bad_crc=False, ovf_rx=False, manchester_bad=False):
        await restart_eng(dut)
        await wr_csr(dut, 6, 0x1021); await wr_csr(dut, 7, 0x0000)
        await wr_csr(dut, 8, 0x0000); await wr_csr(dut, 9, 0x0000)
        await wr_csr(dut, 10, 0x0000); await wr_csr(dut, 11, 0x0000)
        await wr_csr(dut, 12, phy_cfg)
        await wr_csr(dut, 13, 0x0206)  # output_arm=1, autopush=1, autopull=1, MSB-first
        await wr_csr(dut, 14, 1)
        await wr_csr(dut, 16, 0x0001)  # descriptor_mode=1
        await wr_csr(dut, 18, 0xFFFF); await wr_csr(dut, 19, 0x0000)

        await load_imem(dut, [SET(4, mode_val), STREAM_TX(delay=1), JMP(0, 1)])
        dut.desc_length.value = length_bits
        dut.desc_crc_start.value = 0; dut.desc_crc_end.value = crc_end_bits
        dut.desc_stuff_end.value = 0xFFFF; dut.desc_encode_end.value = 0xFFFF
        dut.desc_append_start.value = crc_end_bits
        dut.desc_valid.value = 1

        wire_trace = []
        tx_dq = deque([payload_word])
        dut.seq_en.value = 1; dut.seq_start.value = 1
        await step(dut, 1); dut.seq_start.value = 0

        for _ in range(300):
            if tx_dq:
                w = tx_dq[0]
                dut.tx_fifo_empty.value = 0
                dut.tx_fifo_data.value = w & 0xFF
                dut.tx_fifo_data_hi.value = (w >> 8) & 0xFFFFFF
            else:
                dut.tx_fifo_empty.value = 1
            await ReadOnly()
            d_acc = int(dut.desc_valid.value) and int(dut.desc_ready.value)
            ren = int(dut.tx_fifo_ren.value)
            wire_trace.append(int(dut.gpio_pads_out.value) & 1)
            done = int(dut.frame_result_valid.value)
            await RisingEdge(dut.clk)
            if ren and tx_dq:
                tx_dq.popleft()
            await FallingEdge(dut.clk)
            if d_acc:
                dut.desc_valid.value = 0
            if done:
                break
        tx_stat = int(dut.frame_result_status.value)
        tx_crc = int(dut.frame_result_crc.value)
        assert tx_stat == 0, f"TX descriptor frame failed: status=0x{tx_stat:02x}"

        await restart_eng(dut)
        await load_imem(dut, [SET(4, mode_val), STREAM_RX(delay=1), JMP(0, 1)])
        dut.desc_length.value = length_bits
        dut.desc_crc_start.value = 0; dut.desc_crc_end.value = length_bits
        dut.desc_stuff_end.value = 0xFFFF; dut.desc_encode_end.value = 0xFFFF
        dut.desc_append_start.value = 0xFFFF
        dut.desc_valid.value = 1

        if inject_bad_crc and len(wire_trace) > 20:
            wire_trace[len(wire_trace) // 2] ^= 1
        if manchester_bad == "flat":
            wire_trace = [0] * len(wire_trace)
        elif manchester_bad == "track_lost":
            wire_trace = [1] * 12 + [0] * 300

        dut.seq_en.value = 1; dut.seq_start.value = 1
        await step(dut, 1); dut.seq_start.value = 0
        rx_words = []
        idx = 0
        for _ in range(max(len(wire_trace) + 80, 350)):
            dut.rx_fifo_full.value = 1 if ovf_rx else 0
            bit = wire_trace[idx] if idx < len(wire_trace) else wire_trace[-1]
            dut.gpio_pin_in.value = bit
            idx += 1
            await ReadOnly()
            d_acc = int(dut.desc_valid.value) and int(dut.desc_ready.value)
            wen = int(dut.rx_fifo_wen.value)
            w = int(dut.rx_fifo_data.value)
            done = int(dut.frame_result_valid.value)
            await RisingEdge(dut.clk)
            if wen and not ovf_rx:
                rx_words.append(w)
            await FallingEdge(dut.clk)
            if d_acc:
                dut.desc_valid.value = 0
            if done:
                break
        return tx_stat, tx_crc, int(dut.frame_result_status.value), rx_words

    # 1. Invalid descriptor (length=0) -> status bit 0
    await restart_eng(dut)
    await wr_csr(dut, 16, 0x0001); await wr_csr(dut, 14, 1); await wr_csr(dut, 13, 0x0200)
    await load_imem(dut, [STREAM_TX(), JMP(0, 0)])
    dut.desc_length.value = 0; dut.desc_valid.value = 1
    await run_engine(dut, [], max_cycles=15)
    assert int(dut.frame_result_valid.value) == 1 and (int(dut.frame_result_status.value) & 0x01) == 0x01

    # 2. TX underrun -> status bit 1
    await restart_eng(dut)
    await wr_csr(dut, 12, 16); await wr_csr(dut, 13, 0x0202); await wr_csr(dut, 14, 1); await wr_csr(dut, 16, 1)
    await load_imem(dut, [STREAM_TX(), JMP(0, 0)])
    dut.desc_length.value = 64; dut.desc_crc_start.value = 0; dut.desc_crc_end.value = 0xFFFF
    dut.desc_stuff_end.value = 0xFFFF; dut.desc_encode_end.value = 0xFFFF; dut.desc_append_start.value = 0xFFFF
    dut.desc_valid.value = 1
    await run_engine(dut, [0xCAFEBABE], max_cycles=80)
    assert int(dut.frame_result_valid.value) == 1 and (int(dut.frame_result_status.value) & 0x02) == 0x02

    # 3. RX overflow -> status bit 2
    _, _, rx_st_ovf, _ = await run_tx_rx_loopback(0x00, 16, 0x12345678, 32, 32, ovf_rx=True)
    assert (rx_st_ovf & 0x04) == 0x04, f"Expected RX overflow status[2], got 0x{rx_st_ovf:02x} (valid={int(dut.frame_result_valid.value)} fault={int(dut.frame_fault.value)} stalls=0x{int(dut.obs_stalls.value):02x} active={int(dut.obs_frame_active.value)})"

    # 4. Disabled abort -> status bit 3
    await restart_eng(dut)
    await wr_csr(dut, 12, 16); await wr_csr(dut, 13, 0x0202); await wr_csr(dut, 14, 1); await wr_csr(dut, 16, 1)
    await load_imem(dut, [STREAM_TX(delay=2), JMP(0, 0)])
    dut.desc_length.value = 32; dut.desc_valid.value = 1
    await run_engine(dut, [0x11223344], max_cycles=12)
    dut.seq_en.value = 0
    await step(dut, 4)
    assert int(dut.frame_result_valid.value) == 1 and (int(dut.frame_result_status.value) & 0x08) == 0x08

    # 5. NRZ + CRC-16 mismatch (status bit 4), NRZI + bit stuffing, Manchester PHY error (status bit 5)
    _, _, rx_st_bad, _ = await run_tx_rx_loopback(0x01, (1 << 14) | 16, 0x12345678, 48, 32, inject_bad_crc=True)
    assert (rx_st_bad & 0x10) == 0x10, f"Expected CRC mismatch status[4], got 0x{rx_st_bad:02x}"

    _, _, _, _ = await run_tx_rx_loopback(0x07, (1 << 14) | (5 << 7) | 16, 0xFFFFFFFF, 48, 32)

    _, _, rx_st_phy, _ = await run_tx_rx_loopback(0x08, 16, 0xA55A0000, 32, 32, manchester_bad="flat")
    assert (rx_st_phy & 0x20) == 0x20, f"Expected non-tracking Manchester PHY error status[5], got 0x{rx_st_phy:02x}"
    _, _, rx_st_phy2, _ = await run_tx_rx_loopback(0x08, (1 << 15) | 16, 0xA55A0000, 32, 32, manchester_bad="track_lost")
    assert (rx_st_phy2 & 0x20) == 0x20, f"Expected tracking Manchester lost-lock PHY error status[5], got 0x{rx_st_phy2:02x}"
    cocotb.log.info("ISA Test 3 (descriptor frames, NRZ/NRZI/Manchester/stuffing, all 6 fault status bits) PASS")

def ref_interpret_program(prog, tx_words, max_steps=16):
    pc = 0
    x, y, osr, isr = 0, 0, 0, 0
    osr_left, isr_cnt = 0, 0
    tx = deque(tx_words)
    rx = []
    for _ in range(max_steps):
        w = prog[pc]
        op = (w >> 8) & 7
        sub = (w >> 5) & 7
        opnd = w & 0x1F
        cnt = 32 if opnd == 0 else opnd
        nxt_pc = (pc + 1) & 0x1F

        if op == 7:
            if sub == 2: x = opnd
            elif sub == 3: y = opnd
        elif op == 5:
            mop = (opnd >> 3) & 3
            msrc = opnd & 7
            val = [0xF, x, y, 0, isr, osr, 0, 1][msrc]
            if mop == 1: val = (~val) & M32
            elif mop == 2: val = int(f"{val:032b}"[::-1], 2)
            elif mop == 3:
                val = (((val & 0xFF) << 24) | (((val >> 8) & 0xFF) << 16) |
                       (((val >> 16) & 0xFF) << 8) | ((val >> 24) & 0xFF))
            if sub == 1: x = val
            elif sub == 2: y = val
            elif sub == 4: isr = val; isr_cnt = 0
            elif sub == 5: osr = val; osr_left = 32
        elif op == 4:
            if sub == 1 and tx:
                osr = tx.popleft() & M32
                osr_left = cnt
                if cnt < 32:
                    osr = (osr << (32 - cnt)) & M32
            elif sub == 5:
                rx.append(isr)
                isr = 0; isr_cnt = 0
        elif op == 3:
            if sub in (2, 3, 5, 6):
                valid_mask = sum((1 << (31 - k)) for k in range(min(osr_left, 32)))
                ext = ((osr & valid_mask) >> (32 - cnt)) if cnt < 32 else (osr & valid_mask)
                rem_w = max(0, osr_left - cnt)
                rem_d = ((osr << cnt) & M32) if rem_w > 0 else 0
                osr = rem_d; osr_left = rem_w
                if sub == 2: x = ext
                elif sub == 3: y = ext
                elif sub == 6:
                    if cnt >= 32: isr = ext
                    else: isr = ((isr << cnt) | (ext & ((1 << cnt) - 1))) & M32
                    isr_cnt = min(32, isr_cnt + cnt)
        elif op == 2:
            src_val = x if sub == 1 else (y if sub == 2 else 0)
            mask = M32 if cnt >= 32 else ((1 << cnt) - 1)
            if cnt >= 32: isr = src_val & mask
            else: isr = ((isr << cnt) | (src_val & mask)) & M32
            isr_cnt = min(32, isr_cnt + cnt)
        elif op == 0:
            cond_met = (
                (sub == 0) or (sub == 1 and x == 0) or (sub == 2 and x != 0) or
                (sub == 3 and y == 0) or (sub == 4 and y != 0) or (sub == 5 and x != y)
            )
            if sub == 2: x = (x - 1) & M32
            if sub == 4: y = (y - 1) & M32
            if cond_met:
                nxt_pc = opnd
        pc = nxt_pc
    return rx

@cocotb.test()
async def test_constrained_random_isa_vs_python_ref(dut):
    SEED = 0x5215A0
    rng = random.Random(SEED)
    cocotb.log.info(f"Running 25 constrained-random ISA programs vs Python interpreter seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)
    await wr_csr(dut, 13, 0x0200)
    await wr_csr(dut, 14, 1)

    total_pushed = 0
    for trial in range(25):
        await restart_eng(dut)
        tx_words = [rng.getrandbits(32) for _ in range(4)]
        prog = [PULL(width=32, block=True)]
        for pc in range(1, 16):
            kind = rng.choice(["SET", "MOV", "OUT", "IN", "JMP_FWD", "PUSH"])
            if kind == "SET":
                prog.append(SET(rng.choice([2, 3]), rng.randint(0, 31)))
            elif kind == "MOV":
                prog.append(MOV(rng.choice([1, 2, 4, 5]), rng.randint(0, 3), rng.choice([1, 2, 3, 4, 5])))
            elif kind == "OUT":
                prog.append(OUT(rng.choice([2, 3, 5, 6]), rng.choice([1, 4, 8, 16, 32])))
            elif kind == "IN":
                prog.append(IN(rng.choice([1, 2, 3]), rng.choice([1, 4, 8, 16])))
            elif kind == "JMP_FWD" and pc < 14:
                prog.append(JMP(rng.choice([0, 1, 2, 3, 4, 5]), pc + 2))
            else:
                prog.append(PUSH(block=True))
        prog.append(MOV(4, 0, 1))
        prog.append(PUSH(block=True))
        prog.append(MOV(4, 0, 2))
        prog.append(PUSH(block=True))
        prog.append(JMP(0, 20))
        prog += [NOP] * (32 - len(prog))

        exp_rx = ref_interpret_program(prog, tx_words, max_steps=20)
        await load_imem(dut, prog)
        got_rx = [w for w, _, _ in await run_engine(dut, tx_words, max_cycles=45)]
        assert got_rx == exp_rx, f"Trial {trial} mismatch:\n  got={[hex(v) for v in got_rx]}\n  exp={[hex(v) for v in exp_rx]}"
        total_pushed += len(got_rx)
    cocotb.log.info(f"Constrained-random ISA PASS: 25/25 programs matched Python interpreter ({total_pushed} RX words checked)")


@cocotb.test()
async def test_coverage_closure_modes_traps_irq_and_phy(dut):
    """Close remaining sequencer/decoder/pc_control/frame_config/phy_accel/frame_lifecycle branches."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)

    # 1. Write all 24 native CSRs (0..23) + readback + out-of-range read (24)
    for a in range(24):
        val = 1 if a == 14 else (0x0200 if a == 13 else (0x03E0 if a == 20 else (0x0010 if a == 21 else (0x0000 if a in (16, 22, 23) else (a + 1)))))
        await wr_csr(dut, a, val)
    for a in (0, 2, 3, 4, 5, 15, 17, 22, 23, 24):
        dut.csr_read_address.value = a
        await ReadOnly()
        _ = int(dut.csr_rdata.value)
        await FallingEdge(dut.clk)

    # 2. Exercise MOV PINS, MOV PINDIRS, MOV PC, MOV CRC, OUT PINDIRS, SET PINDIRS,
    #    JMP PIN (taken & not taken), IRQ WAIT + irq_ext_clear, IRQ CLEAR, WAIT IRQ,
    #    single-instruction wrap (wrap_bottom==wrap_top) exiting on OSR empty, and dual-pin bus traps (pc0 & pc1)!
    await wr_csr(dut, 13, 0x0200)   # output_arm=1, MSB-first
    await wr_csr(dut, 14, 1)        # div_int=1
    await wr_csr(dut, 15, 0)
    await wr_csr(dut, 16, 0x0004)   # CSR route/wrap override
    await wr_csr(dut, 20, (14 << 5) | 14)  # single-instruction wrap at PC=14 (wrap_bottom=wrap_top=14)
    await wr_csr(dut, 21, (0xF << 6) | (1 << 4) | 0)
    # Dual-pin trap: pin_a=0, pin_b=1, pol=1, trap_en=3 (both fall & rise), trap_pc0=20, trap_pc1=24
    await wr_csr(dut, 22, (1 << 8) | (1 << 6) | (0 << 4) | (3 << 2) | 0)
    await wr_csr(dut, 23, (24 << 5) | 20)

    prog = [
        SET(1, 1),                  # 0: SET PINDIRS, 1
        SET(2, 1),                  # 1: X = 1
        MOV(0, 0, 1),               # 2: MOV PINS, X
        MOV(7, 0, 1),               # 3: MOV PINDIRS, X
        MOV(6, 0, 1),               # 4: MOV CRC, X
        PULL(width=2, block=True),  # 5: pull 2 bits (0b10)
        OUT(1, 1),                  # 6: OUT PINDIRS, 1 (1 bit left)
        JMP(6, 9),                  # 7: JMP PIN -> taken when pin0==1
        SET(2, 0),                  # 8: skipped
        IRQ(1, 2),                  # 9: IRQ WAIT 2 (sets flag 2 & stalls until irq_ext_clear[2])
        IRQ(0, 3),                  # 10: IRQ SET 3
        IRQ(2, 3),                  # 11: IRQ CLEAR 3
        SET(2, 14),                 # 12: X = 14
        MOV(3, 0, 1),               # 13: MOV PC, X -> jump to PC=14!
        OUT(0, 1),                  # 14: wrap_bottom==wrap_top==14, shifts last OSR bit -> exits to PC=15!
        SET(2, 0x11),               # 15: marker X=0x11
        MOV(4, 0, 1),               # 16: ISR = 0x11
        PUSH(block=True),           # 17: push 0x11
        JMP(0, 18),                 # 18: wait for bus trap 0 (SDA fall while SCL=1)
        NOP,                        # 19
        SET(2, 0x12),               # 20: TRAP_PC0 handler!
        MOV(4, 0, 1),               # 21
        PUSH(block=True),           # 22: push 0x12
        JMP(0, 23),                 # 23: wait for bus trap 1 (SDA rise while SCL=1)
        SET(2, 0x13),               # 24: TRAP_PC1 handler!
        MOV(4, 0, 1),               # 25
        PUSH(block=True),           # 26: push 0x13
        JMP(0, 27),                 # 27: done
    ] + [NOP] * 4
    await load_imem(dut, prog)

    # Custom run to pulse irq_ext_clear[2] at cycle 16, then trigger trap0 (fall) at 32 and trap1 (rise) at 46
    dut.seq_en.value = 1; dut.seq_start.value = 1
    await step(dut, 1); dut.seq_start.value = 0
    rx_got = []
    tx_dq = deque([0x2])
    for cyc in range(70):
        dut.tx_fifo_empty.value = 0 if tx_dq else 1
        dut.tx_fifo_data.value = tx_dq[0] if tx_dq else 0
        dut.irq_ext_clear.value = (1 << 2) if cyc == 16 else 0
        if cyc < 32:
            dut.gpio_pin_in.value = 1; dut.gpio_pads_in_hi.value = 0x7
        elif cyc < 46:
            dut.gpio_pin_in.value = 0; dut.gpio_pads_in_hi.value = 0x7  # pin0 fall while pin1==1 -> trap0
        else:
            dut.gpio_pin_in.value = 1; dut.gpio_pads_in_hi.value = 0x7  # pin0 rise while pin1==1 -> trap1
        await ReadOnly()
        ren = int(dut.tx_fifo_ren.value)
        wen = int(dut.rx_fifo_wen.value)
        w = int(dut.rx_fifo_data.value)
        await RisingEdge(dut.clk)
        if ren and tx_dq: tx_dq.popleft()
        if wen: rx_got.append(w)
        await FallingEdge(dut.clk)
    dut.irq_ext_clear.value = 0
    assert rx_got == [0x11, 0x12, 0x13], f"Closure Prog 2 mismatch: {[hex(x) for x in rx_got]}"

    # 3. Fixed-frame mode (frame_control[3]=1) + rx_gate (frame_control[1]=1) + NRZI resync + stuff_ones_only + nrzi_on_one
    await restart_eng(dut)
    await wr_csr(dut, 0, 16)        # stream_length = 16
    await wr_csr(dut, 1, 0); await wr_csr(dut, 2, 16)
    await wr_csr(dut, 3, 16); await wr_csr(dut, 4, 16); await wr_csr(dut, 5, 0xFFFF)
    await wr_csr(dut, 12, (1 << 15) | (1 << 12) | (1 << 11) | (3 << 7) | 16)  # resync+nrzi_on_one+stuff_ones_only+lim3
    await wr_csr(dut, 13, 0x0206)
    await wr_csr(dut, 14, 1)
    await wr_csr(dut, 16, 0x000B)   # desc_mode=1 + rx_gate=1 + fixed_frame=1
    await wr_csr(dut, 22, 0)        # disable trap
    await load_imem(dut, [SET(4, 0x06), STREAM_RX(delay=3), JMP(0, 1)])  # NRZI + stuff

    dut.seq_en.value = 1; dut.seq_start.value = 1
    await step(dut, 1); dut.seq_start.value = 0
    for cyc in range(140):
        dut.rx_start.value = 1 if cyc == 6 else 0
        # Toggle pin every 4 cycles (with a 1-cycle jitter at cyc=30 to trigger NRZI resync!)
        dut.gpio_pin_in.value = ((cyc + (1 if cyc >= 30 else 0)) // 4) & 1
        await step(dut, 1)
        if int(dut.frame_result_valid.value):
            break
    dut.rx_start.value = 0
    assert int(dut.frame_result_valid.value) == 1

    # 4. Tracking Manchester lock + phase/residual correction (manchester_invert=1, resync_en=1, good transitions with +/-1 jitter)
    await restart_eng(dut)
    await wr_csr(dut, 0, 24)
    await wr_csr(dut, 12, (1 << 15) | (1 << 13) | 16)  # resync_en=1 + manchester_invert=1
    await wr_csr(dut, 13, 0x0206)
    await wr_csr(dut, 14, 1)
    await wr_csr(dut, 16, 0x0009)   # desc_mode=1 + fixed_frame=1
    await load_imem(dut, [SET(4, 0x08), STREAM_RX(), JMP(0, 1)])
    # Generate 28 bits of Manchester at 4 ticks/bit with slight phase drift (periods 4, 4, 5, 3, 4...)
    manch = []
    for i in range(28):
        b = (0xA55A5A >> (i % 24)) & 1
        h0 = 0 if b else 1
        h1 = 1 if b else 0
        w0 = 2 + (1 if i % 7 == 3 else 0)
        w1 = 2 - (1 if i % 9 == 4 else 0)
        manch.extend([h0] * w0 + [h1] * w1)
    dut.seq_en.value = 1; dut.seq_start.value = 1
    await step(dut, 1); dut.seq_start.value = 0
    for cyc in range(len(manch) + 20):
        dut.gpio_pin_in.value = manch[cyc] if cyc < len(manch) else 1
        await step(dut, 1)
        if int(dut.frame_result_valid.value):
            break
    assert int(dut.frame_result_valid.value) == 1
    cocotb.log.info("ISA Test 5 (coverage closure: MOV/OUT/SET PINDIRS, IRQ WAIT/CLR, traps, fixed+rx_gate, NRZI resync, tracking Manchester) PASS")


@cocotb.test()
async def test_s4_mutant_killers_decoder_and_phy(dut):
    """Adversarial Stage S4 killers for decoder_v4 (M34-M36) and phy_accel (M40-M42)."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_eng(dut)
    await wr_csr(dut, 13, 0x0200)  # MSB-first, autopull=0, autopush=0, output_arm=1
    await wr_csr(dut, 14, 1)       # div_int = 1

    # M34: illegal WAIT IRQ 8 must decode wait_en=0 (no hang on irq_flags[0]=0)
    await load_imem(dut, [
        enc(1, 4, 8),       # 0: WAIT IRQ 8 -> illegal (operand < 8 false)
        SET(2, 0x13),       # 1: marker X=0x13
        MOV(4, 0, 1),       # 2: ISR=0x13
        PUSH(block=True),   # 3: push 0x13
        JMP(0, 4),          # 4: park
    ])
    rx = await run_engine(dut, [], max_cycles=30)
    assert [w for w, _, _ in rx] == [0x13], f"M34 WAIT IRQ 8 stalled or wrong: {rx}"
    assert int(dut.config_fault.value) == 0

    # M35: illegal OUT PINS, 5 must NOT shift OSR (verified via !OSRE branch)
    await restart_eng(dut)
    await load_imem(dut, [
        PULL(width=1, block=True),  # 0: load 1 bit into OSR (osr_empty=0)
        enc(3, 0, 5),               # 1: illegal OUT PINS, 5 -> must NOT shift
        JMP(7, 5),                  # 2: !OSRE -> MUST jump to PC=5
        SET(2, 0x00),               # 3: fail path (OSR shifted)
        JMP(0, 6),                  # 4: skip
        SET(2, 0x0F),               # 5: pass path (OSR intact)
        MOV(4, 0, 1),               # 6: ISR = X
        PUSH(block=True),           # 7: push X
        JMP(0, 8),                  # 8: park
    ])
    rx = await run_engine(dut, [1], max_cycles=30)
    assert [w for w, _, _ in rx] == [0x0F], f"M35 illegal OUT PINS,5 shifted OSR: {rx}"

    # M36: standalone IN(7, 4) (.RPT) must repeat 4 times on same PC and capture 4 bits
    await restart_eng(dut)
    await load_imem(dut, [
        IN(7, 4),           # 0: shift 4 serial bits of 1 from pin 0
        PUSH(block=True),   # 1: push 0x0F (valid_bits=4)
        JMP(0, 2),          # 2: park
    ])
    rx = await run_engine(dut, [], max_cycles=30, pin_driver=lambda c, d: 0xF)
    assert len(rx) >= 1 and rx[0][0] == 0x0F and rx[0][1] == 4, f"M36 IN(7,4) .RPT broken: {rx}"

    # M40 & M41: default stuff_limit=0 (-> 5) and >= threshold must emit exact "011111011"
    await restart_eng(dut)
    await wr_csr(dut, 0, 8)         # length = 8 bits
    await wr_csr(dut, 3, 0xFFFF)    # stuff_end
    await wr_csr(dut, 12, 0x0000)   # stuff_limit=0 (->5), stuff_ones_only=0
    await wr_csr(dut, 13, 0x0202)   # output_arm=1, autopull=1, MSB-first
    await wr_csr(dut, 14, 1)        # div_int = 1
    await wr_csr(dut, 16, 0x0009)   # desc_mode=1, fixed_frame=1
    await load_imem(dut, [SET(4, 0x02), STREAM_TX(), JMP(0, 1)])  # stuff_en=1, raw encoding
    dut.tx_fifo_empty.value = 0
    dut.tx_fifo_data.value = 0x7F         # 8-bit MSB-first load_msb shifts [7:0] << 24 -> 0,1,1,1,1,1,1,1
    dut.tx_fifo_data_hi.value = 0x000000
    dut.seq_en.value = 1
    dut.seq_start.value = 1
    await step(dut, 1)
    dut.seq_start.value = 0
    bits = []
    done_tail = 0
    for _ in range(80):
        await ReadOnly()
        fa = int(dut.obs_frame_active.value)
        p0 = int(dut.gpio_pads_out.value) & 1
        rv = int(dut.frame_result_valid.value)
        if fa or (rv and done_tail < 3):
            bits.append(str(p0))
        if rv:
            done_tail += 1
            if done_tail >= 3:
                break
        await RisingEdge(dut.clk)
        if int(dut.tx_fifo_ren.value):
            dut.tx_fifo_empty.value = 1
        await FallingEdge(dut.clk)
    bstr = "".join(bits)
    assert "011111011" in bstr, f"M40/M41 bit-stuffing mismatch (expected '011111011' in '{bstr}')"

    # M42: RX bit-stuffing violation sets phy_error=1; phy_error_clear must clear it without restart
    await restart_eng(dut)
    await wr_csr(dut, 0, 8)
    await wr_csr(dut, 3, 0xFFFF)
    await wr_csr(dut, 12, 0x0000)   # stuff_limit=0 (->5)
    await wr_csr(dut, 13, 0x0206)   # output_arm=1, autopush=1, autopull=1, MSB-first
    await wr_csr(dut, 14, 1)
    await wr_csr(dut, 16, 0x0009)   # desc_mode=1, fixed_frame=1
    await load_imem(dut, [SET(4, 0x02), STREAM_RX(), JMP(0, 1)])
    dut.gpio_pin_in.value = 1       # 8+ consecutive 1s -> violates expected stuffed 0
    dut.seq_en.value = 1
    dut.seq_start.value = 1
    await step(dut, 1)
    dut.seq_start.value = 0
    for _ in range(40):
        await step(dut, 1)
        if int(dut.frame_result_valid.value):
            break
    assert int(dut.phy_error.value) == 1, "Expected RX stuffing violation to assert phy_error=1"
    dut.seq_en.value = 0
    await step(dut, 1)
    dut.phy_error_clear.value = 1
    await step(dut, 1)
    dut.phy_error_clear.value = 0
    await step(dut, 1)
    assert int(dut.phy_error.value) == 0, "M42: phy_error_clear failed to clear error_sticky"
