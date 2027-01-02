"""Stage S2 dual-engine IRQ + shared LA bench for irq_la_dual (all 10 IRQ/LA modules + cg_cell).
Re-verifies every prior single-engine IRQ/LA requirement on BOTH u_irq0 and u_irq1,
plus dual-engine isolation, simultaneous faults, la_eng_sel switching, and all post-5079866 RTL deltas."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

ENG_IN_ZERO = (
    "irq_flags", "phy_error", "config_fault", "frame_fault", "instr_commit",
    "frame_active", "frame_busy", "frame_result_valid", "frame_result_status",
    "frame_result_bits", "engine_restart_ready", "run_armed", "engine_tick",
    "stall_flags", "host_seq_en", "rec_cmd_grant", "tx_fifo_count", "rx_fifo_count",
    "tx_underrun", "rx_overflow", "host_tx_push_full", "host_rx_pop_empty",
    "bridge_err_pulse", "bridge_err_code", "gpio_in", "gpio_out", "gpio_oe",
    "desc_accepted", "fifo_tx_pop", "fifo_rx_push", "pc", "instr",
)

async def step(dut, n=1):
    for _ in range(n):
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

def set_eng(dut, eng, **kw):
    for k, v in kw.items():
        getattr(dut, f"{k}{eng}").value = v

async def reset_dut(dut):
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    dut.csr_sel.value = 0
    dut.csr_eng.value = 0
    dut.csr_addr.value = 0
    dut.csr_wr_en.value = 0
    dut.csr_wr_allow0.value = 1
    dut.csr_wr_allow1.value = 1
    dut.csr_rd_en.value = 0
    dut.csr_wdata.value = 0
    dut.la_hi_done.value = 0
    dut.la_eng_sel.value = 0
    for e in (0, 1):
        for s in ENG_IN_ZERO:
            getattr(dut, f"{s}{e}").value = 0
    await step(dut, 3)
    dut.rst_n.value = 1
    await step(dut, 2)

async def wr_reg(dut, eng, offset, value, la=False):
    dut.csr_sel.value = 1
    dut.csr_eng.value = eng
    dut.csr_addr.value = (0x10 if la else 0x00) | (offset & 0xF)
    dut.csr_wr_en.value = 1
    dut.csr_rd_en.value = 0
    dut.csr_wdata.value = value & 0xFFFF
    await step(dut, 1)
    err = int(dut.csr_err.value)
    dut.csr_sel.value = 0
    dut.csr_wr_en.value = 0
    return err

async def rd_reg(dut, eng, offset, la=False, hi_done=False):
    dut.csr_sel.value = 1
    dut.csr_eng.value = eng
    dut.csr_addr.value = (0x10 if la else 0x00) | (offset & 0xF)
    dut.csr_wr_en.value = 0
    dut.csr_rd_en.value = 1
    dut.la_hi_done.value = 1 if hi_done else 0
    await step(dut, 1)
    val = int(dut.csr_rdata.value)
    dut.csr_sel.value = 0
    dut.csr_rd_en.value = 0
    dut.la_hi_done.value = 0
    return val

async def wait_rec_cmd(dut, eng, opcode, limit=40):
    for _ in range(limit):
        if int(getattr(dut, f"rec_cmd_valid{eng}").value) == 1:
            got = int(getattr(dut, f"rec_cmd_opcode{eng}").value)
            assert got == opcode, f"E{eng} expected rec opcode {opcode}, got {got}"
            return int(getattr(dut, f"rec_cmd_flush_mask{eng}").value)
        await step(dut, 1)
    raise AssertionError(f"E{eng} timed out waiting for rec_cmd opcode={opcode}")

async def grant_rec_cmd(dut, eng, opcode, **after_grant):
    fmask = await wait_rec_cmd(dut, eng, opcode)
    set_eng(dut, eng, rec_cmd_grant=1)
    await step(dut, 1)
    set_eng(dut, eng, rec_cmd_grant=0, **after_grant)
    await step(dut, 1)
    return fmask

@cocotb.test()
async def test_dual_csr_defaults_isolation_and_wr_allow(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # Check reset defaults independently on E0 and E1 + LA build info (DEPTH=4)
    for e in (0, 1):
        assert await rd_reg(dut, e, 0x01) == 0x0000
        assert await rd_reg(dut, e, 0x06) == 0x1000
        assert await rd_reg(dut, e, 0x07) == 0x1000
        assert await rd_reg(dut, e, 0x0A) == 0xFF13
        assert await rd_reg(dut, e, 0x0E) == 0xC000
        assert await rd_reg(dut, e, 0x0F) == 0x2100
        # Writing RO offset 0x00 raises csr_err
        assert await wr_reg(dut, e, 0x00, 0x1234) == 1
    la_info = await rd_reg(dut, 0, 0x08, la=True)
    assert (la_info & 0x3F) == 4 and (la_info >> 12) == 2
    assert await wr_reg(dut, 0, 0x08, 0xFFFF, la=True) == 1

    # Independent R/W on E0 vs E1
    assert await wr_reg(dut, 0, 0x01, 0xA5A5) == 0
    assert await wr_reg(dut, 1, 0x01, 0x5A5A) == 0
    assert await rd_reg(dut, 0, 0x01) == 0xA5A5
    assert await rd_reg(dut, 1, 0x01) == 0x5A5A

    # csr_wr_allow gating: block E0 policy write while E1 remains writable
    dut.csr_wr_allow0.value = 0
    assert await wr_reg(dut, 0, 0x04, 0xAAAA) == 0
    assert await rd_reg(dut, 0, 0x04) == 0x0000
    assert await wr_reg(dut, 1, 0x04, 0x5555) == 0
    assert await rd_reg(dut, 1, 0x04) == 0x5555
    dut.csr_wr_allow0.value = 1

@cocotb.test()
async def test_dual_irq_mask_w1c_watermarks_and_simultaneous_pins(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # Enable masks on both engines; keep mask=0 test first (M07 coverage)
    set_eng(dut, 0, irq_flags=0x05)
    set_eng(dut, 1, irq_flags=0x0A)
    await step(dut, 2)
    assert int(dut.irq_out0.value) == 0 and int(dut.irq_out1.value) == 0

    await wr_reg(dut, 0, 0x01, 0xFFFF)
    await wr_reg(dut, 1, 0x01, 0xFFFF)
    await step(dut, 2)
    assert int(dut.irq_out0.value) == 1 and int(dut.irq_out1.value) == 1
    assert await rd_reg(dut, 0, 0x02) & 0xFF == 0x05
    assert await rd_reg(dut, 1, 0x02) & 0xFF == 0x0A

    # Clear E0 only; E1 stays asserted
    set_eng(dut, 0, irq_flags=0x00)
    await step(dut, 2)
    assert int(dut.irq_out0.value) == 0 and int(dut.irq_out1.value) == 1
    set_eng(dut, 1, irq_flags=0x00)
    await step(dut, 2)
    assert int(dut.irq_out1.value) == 0

    # Watermark hysteresis boundary check on BOTH engines (M04 > vs >= check)
    for e in (0, 1):
        set_eng(dut, e, host_seq_en=1)
        # TX threshold=4, hyst=2 -> assert at <=4, release only at >6 (still high at 6, clears at 7)
        await wr_reg(dut, e, 0x06, (2 << 12) | 4)
        # RX threshold=10, hyst=2 -> assert at >=10, release only at +2 < 10 (still high at 8, clears at 7)
        await wr_reg(dut, e, 0x07, (2 << 12) | 10)
        set_eng(dut, e, tx_fifo_count=4, rx_fifo_count=10)
        await step(dut, 2)
        raw = await rd_reg(dut, e, 0x00)
        assert (raw >> 12) & 3 == 3, f"E{e} watermarks did not assert: 0x{raw:04x}"
        set_eng(dut, e, tx_fifo_count=6, rx_fifo_count=8)
        await step(dut, 2)
        raw = await rd_reg(dut, e, 0x00)
        assert (raw >> 12) & 3 == 3, f"E{e} hysteresis released too early: 0x{raw:04x}"
        set_eng(dut, e, tx_fifo_count=7, rx_fifo_count=7)
        await step(dut, 2)
        raw = await rd_reg(dut, e, 0x00)
        assert (raw >> 12) & 3 == 0, f"E{e} watermarks did not release: 0x{raw:04x}"

@cocotb.test()
async def test_dual_watchdog_and_tier1_tier2_isolation(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # Start both engines enabled & armed
    for e in (0, 1):
        set_eng(dut, e, host_seq_en=1, run_armed=1)
    await step(dut, 2)
    assert int(dut.seq_en_gated0.value) == 1 and int(dut.seq_en_gated1.value) == 1

    # Configure E0: watchdog limit=4, enable=1, ignore=0xC0 (desc wait [6] + rx gate [7]), action[7]=Tier-2 (2<<14)
    # Configure E1: CRC mismatch action[4]=Tier-1 (1<<8)
    await wr_reg(dut, 0, 0x0D, 4)
    await wr_reg(dut, 0, 0x0E, 0xC001)
    await wr_reg(dut, 0, 0x04, (2 << 14))
    await wr_reg(dut, 1, 0x04, (1 << 8))

    # Idle descriptor wait on E0 (flags 6 + 4 overlapping) must NOT trip watchdog
    set_eng(dut, 0, stall_flags=0x50)
    for _ in range(10):
        set_eng(dut, 0, engine_tick=1)
        await step(dut, 1)
        set_eng(dut, 0, engine_tick=0)
        await step(dut, 1)
    assert int(dut.recovery_busy0.value) == 0

    # Unmasked stall on E0 trips watchdog -> E0 enters Tier-2 recovery while E1 stays running & executes Tier-1 CRC rollback+ACK!
    set_eng(dut, 0, stall_flags=0x01)
    for _ in range(5):
        set_eng(dut, 0, engine_tick=1)
        await step(dut, 1)
        set_eng(dut, 0, engine_tick=0)
        await step(dut, 1)
    assert int(dut.recovery_busy0.value) == 1
    assert int(dut.seq_en_gated0.value) == 0  # E0 disarmed
    assert int(dut.seq_en_gated1.value) == 1  # E1 UNTOUCHED!

    # Inject E1 CRC mismatch (status bit 4) while E0 is mid-Tier-2
    set_eng(dut, 1, frame_result_valid=1, frame_result_status=0x10, frame_result_bits=64)
    await step(dut, 2)
    # E1 must issue RX_ROLLBACK (5) BEFORE RESULT_ACK (1), never disarming E1
    await grant_rec_cmd(dut, 1, 5)
    assert int(dut.seq_en_gated1.value) == 1
    await grant_rec_cmd(dut, 1, 1, frame_result_valid=0)
    assert int(dut.recovery_busy1.value) == 0
    assert (await rd_reg(dut, 1, 0x09) >> 8) == 1  # drop_cnt incremented
    assert await rd_reg(dut, 1, 0x08) == 64         # detail captured

    # Complete E0 Tier-2 recovery: RX_ROLLBACK(5) -> FLUSH_TX(2, mask=1) -> RESTART(3) -> REARM(4)
    set_eng(dut, 0, engine_restart_ready=1, run_armed=0)
    await grant_rec_cmd(dut, 0, 5)
    fmask = await grant_rec_cmd(dut, 0, 2)
    assert fmask == 1
    await grant_rec_cmd(dut, 0, 3)
    await grant_rec_cmd(dut, 0, 4, run_armed=1)
    await step(dut, 2)
    assert int(dut.recovery_busy0.value) == 0 and int(dut.seq_en_gated0.value) == 1

    # Config fault on E1 locks out without restart; release clears hold
    await wr_reg(dut, 1, 0x04, (2 << 12))
    set_eng(dut, 1, config_fault=1, engine_restart_ready=1)
    await step(dut, 3)
    await grant_rec_cmd(dut, 1, 5)
    await grant_rec_cmd(dut, 1, 2)
    await step(dut, 3)
    assert int(dut.recovery_hold1.value) == 1 and int(dut.irq_out1.value) == 1
    assert (await rd_reg(dut, 1, 0x0B) & 0x0004) != 0
    assert int(dut.recovery_hold0.value) == 0  # E0 unaffected
    set_eng(dut, 1, config_fault=0)
    await wr_reg(dut, 1, 0x0F, 0x0010)  # release hold
    await step(dut, 2)
    assert int(dut.recovery_hold1.value) == 0

@cocotb.test()
async def test_modified_irq_event_capture_la_dedup_and_shared_la_eng_sel(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # 1. Shared LA observing Engine 0: force trigger, prescale=0, post=1, verify vector layout & auto-inc
    dut.la_eng_sel.value = 0
    set_eng(dut, 0, gpio_in=0xA, gpio_out=0x5, gpio_oe=0xC, irq_flags=0x33,
            host_seq_en=1, run_armed=1, frame_active=1, pc=0x15, instr=0xBEEF)
    set_eng(dut, 1, gpio_in=0x1, gpio_out=0x2, gpio_oe=0x3, irq_flags=0xCC,
            host_seq_en=1, run_armed=1, pc=0x07, instr=0xCAFE)
    await wr_reg(dut, 0, 0x04, 0x0001, la=True)  # post=1, normal vector
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)  # arm
    await step(dut, 2)
    set_eng(dut, 0, instr_commit=1)
    await wr_reg(dut, 0, 0x00, 0x0002, la=True)  # force trigger
    set_eng(dut, 0, instr_commit=0)
    await step(dut, 4)
    st = await rd_reg(dut, 0, 0x01, la=True)
    assert (st & 0x03F7) == 0x0046, f"Expected done+triggered+n_valid=4 (0x0046), got 0x{st:04x}"
    assert int(dut.la_trig_out.value) == 0, "la_trig_out stuck high after DONE (M25 regression)"
    # la_event routed ONLY to E0 (raw[15]), NOT E1
    assert (await rd_reg(dut, 0, 0x00) >> 15) & 1 == 1
    assert (await rd_reg(dut, 1, 0x00) >> 15) & 1 == 0

    # Read with auto-inc enabled on HI_DONE
    await wr_reg(dut, 0, 0x05, 0x0040, la=True)  # idx=0, auto_inc=1
    lo0 = await rd_reg(dut, 0, 0x06, la=True)
    hi0 = await rd_reg(dut, 0, 0x07, la=True, hi_done=True)
    idx_after = await rd_reg(dut, 0, 0x05, la=True) & 0x3F
    assert idx_after == 1, f"LA auto-inc failed: idx={idx_after}"
    sample0 = (hi0 << 16) | lo0
    assert (sample0 & 0xFFF) == ((0xC << 8) | (0x5 << 4) | 0xA), f"E0 vector layout mismatch: 0x{sample0:08x}"

    # 2. Switch la_eng_sel=1, aux mode ({pc1, instr1}), masked upper-half edge trigger on E1
    dut.la_eng_sel.value = 1
    await wr_reg(dut, 0, 0x00, 0x0004, la=True)  # clear
    await wr_reg(dut, 0, 0x02, 0x001F, la=True)  # mask pc[4:0] in upper half
    await wr_reg(dut, 0, 0x03, 0x0007, la=True)  # value pc1=0x07
    # post=0, prescale=0, half_sel=1 (bit12), aux=1 (bit13), edge=1 (bit15)
    await wr_reg(dut, 0, 0x04, (1 << 15) | (1 << 13) | (1 << 12) | 0, la=True)
    set_eng(dut, 1, pc=0x02, instr=0x1111)
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)  # arm
    await step(dut, 2)
    assert (await rd_reg(dut, 0, 0x01, la=True) & 0x4) == 0  # not triggered yet
    set_eng(dut, 1, pc=0x07, instr=0xCAFE)
    await step(dut, 3)
    st = await rd_reg(dut, 0, 0x01, la=True)
    assert (st & 0x4) == 0x4, f"E1 aux edge trigger failed: st=0x{st:04x}"
    # la_event routed ONLY to E1 now
    assert (await rd_reg(dut, 1, 0x00) >> 15) & 1 == 1
    await wr_reg(dut, 0, 0x05, 0x0000, la=True)
    n_val = (st >> 4) & 0x3F
    await wr_reg(dut, 0, 0x05, n_val - 1, la=True)
    lo = await rd_reg(dut, 0, 0x06, la=True)
    hi = await rd_reg(dut, 0, 0x07, la=True)
    assert ((hi << 16) | lo) == ((0x07 << 16) | 0xCAFE), f"E1 aux sample mismatch: 0x{((hi<<16)|lo):08x}"

    # 3. Post-5079866 irq_event_capture.v ff_la_seen deduplication test:
    # Source frame_fault triggers LA once; rearming LA while frame_fault stays high
    # must NOT retrigger when the matching abort result arrives, whereas a distinct CRC error MUST trigger!
    await wr_reg(dut, 0, 0x00, 0x0004, la=True)  # clear
    await wr_reg(dut, 0, 0x02, 0x0000, la=True)  # mask=0
    await wr_reg(dut, 0, 0x04, (1 << 14) | 0, la=True)  # fault_en=1, post=0
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)  # arm
    await step(dut, 2)
    set_eng(dut, 1, frame_fault=1)
    await step(dut, 3)
    assert (await rd_reg(dut, 0, 0x01, la=True) & 0x4) == 0x4, "Source frame_fault did not trigger LA"

    # Rearm while frame_fault still asserted, then raise matching abort result (status=0x02 TX underrun) -> must NOT retrigger
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)
    await step(dut, 1)
    set_eng(dut, 1, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 3)
    assert (await rd_reg(dut, 0, 0x01, la=True) & 0x4) == 0, "Duplicate abort result retriggered LA!"

    # Clear result & frame_fault, then inject distinct CRC mismatch result (status=0x10) -> MUST trigger LA
    set_eng(dut, 1, frame_result_valid=0, frame_fault=0)
    await step(dut, 2)
    set_eng(dut, 1, frame_result_valid=1, frame_result_status=0x10)
    await step(dut, 3)
    assert (await rd_reg(dut, 0, 0x01, la=True) & 0x4) == 0x4, "Distinct CRC result failed to trigger LA"


@cocotb.test()
async def test_dual_abort_promotion_zero_retry_timeout_and_manual_controls(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # 1. E0: Tier-1 (01) on abort status (bit 1 TX underrun) MUST promote to Tier-2 disarm+restart
    set_eng(dut, 0, host_seq_en=1, run_armed=1, engine_restart_ready=1)
    await wr_reg(dut, 0, 0x04, (1 << 2))  # cause 1 = Tier-1
    set_eng(dut, 0, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 3)
    assert int(dut.seq_en_gated0.value) == 0, "Tier-1 abort failed to promote & disarm E0"
    await grant_rec_cmd(dut, 0, 5)
    await grant_rec_cmd(dut, 0, 1, frame_result_valid=0)
    await grant_rec_cmd(dut, 0, 2)
    await grant_rec_cmd(dut, 0, 3, run_armed=0)
    await grant_rec_cmd(dut, 0, 4, run_armed=1)
    await step(dut, 2)
    assert int(dut.recovery_busy0.value) == 0

    # 2. E1: Zero retry limit (retry_cfg[3:0]=0) locks out without issuing RESTART(3)
    set_eng(dut, 1, host_seq_en=1, run_armed=1, engine_restart_ready=1)
    await wr_reg(dut, 1, 0x0A, 0x0200)  # max_retries=0, timeout=2
    await wr_reg(dut, 1, 0x04, 0x0002)  # cause 0 (invalid desc) = Tier-2
    set_eng(dut, 1, frame_result_valid=1, frame_result_status=0x01)
    await step(dut, 3)
    await grant_rec_cmd(dut, 1, 5)
    await grant_rec_cmd(dut, 1, 1, frame_result_valid=0)
    await grant_rec_cmd(dut, 1, 2)
    await step(dut, 3)
    assert (await rd_reg(dut, 1, 0x0B) & 0x0004) != 0 and int(dut.rec_cmd_valid1.value) == 0
    await wr_reg(dut, 1, 0x0F, 0x0010)  # release
    await step(dut, 2)

    # 3. E0: Step timeout lockout (timeout=1 -> 64 clks with no grant)
    await wr_reg(dut, 0, 0x0A, 0x0113)  # timeout=1 (64 clks), retries=3
    await wr_reg(dut, 0, 0x04, (2 << 2))
    set_eng(dut, 0, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 80)  # withhold grant > 64 clks
    st0 = await rd_reg(dut, 0, 0x0B)
    assert (st0 & 0x000C) == 0x000C, f"Expected step_fail+lockout, got 0x{st0:04x}"
    assert int(dut.irq_out0.value) == 1
    set_eng(dut, 0, frame_result_valid=0)
    await wr_reg(dut, 0, 0x0F, 0x0010)  # release
    await step(dut, 2)

    # 4. E1: Manual disarm (0x2F[2]) & recover_now (0x2F[5])
    await wr_reg(dut, 1, 0x0A, 0xFF13)
    await wr_reg(dut, 1, 0x0F, 0x0004)  # manual disarm=1
    await step(dut, 2)
    assert int(dut.seq_en_gated1.value) == 0
    await wr_reg(dut, 1, 0x0F, 0x0000)  # manual disarm=0
    await step(dut, 2)
    assert int(dut.seq_en_gated1.value) == 1
    await wr_reg(dut, 1, 0x0F, 0x0020)  # recover_now
    await step(dut, 2)
    await grant_rec_cmd(dut, 1, 5)
    await grant_rec_cmd(dut, 1, 2)
    await grant_rec_cmd(dut, 1, 3, run_armed=0)
    await grant_rec_cmd(dut, 1, 4, run_armed=1)
    await step(dut, 2)
    assert int(dut.recovery_busy1.value) == 0


@cocotb.test()
async def test_coverage_closure_action3_evgood_holdoff_and_la_wrap(dut):
    """Close remaining branches in irq_recovery_fsm, irq_controller, and la_capture."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # 1. E0: action=3 (2'b11 HOLD without restart) + auto_rearm=0 + ev_good retry_cnt reset + phy_error_clear
    set_eng(dut, 0, host_seq_en=1, run_armed=1, engine_restart_ready=1)
    await wr_reg(dut, 0, 0x04, (3 << 2))     # cause 1 = action 3 (HOLD)
    set_eng(dut, 0, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 3)
    cmds_hold = []
    for _ in range(5):
        await step(dut, 2)
        if not int(dut.rec_cmd_valid0.value):
            break
        op = int(dut.rec_cmd_opcode0.value)
        cmds_hold.append(op)
        if op == 1:
            await grant_rec_cmd(dut, 0, op, frame_result_valid=0)
        elif op == 3:
            await grant_rec_cmd(dut, 0, op, run_armed=0)
        else:
            await grant_rec_cmd(dut, 0, op)
    assert 5 in cmds_hold and 4 not in cmds_hold, f"M_HOLD cmds unexpected: {cmds_hold}"
    assert int(dut.recovery_hold0.value) == 1 and int(dut.rec_cmd_valid0.value) == 0
    await wr_reg(dut, 0, 0x0F, 0x0010)       # release hold
    await step(dut, 2)

    # Tier-2 with auto_rearm=0 (retry_cfg[4]=0) -> stops after RESTART(3) without REARM(4), then ev_good resets retry_cnt
    await wr_reg(dut, 0, 0x0A, 0xFF03)       # auto_rearm=0, max_retries=3
    await wr_reg(dut, 0, 0x04, (2 << 2))
    set_eng(dut, 0, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 3)
    await grant_rec_cmd(dut, 0, 5)
    await grant_rec_cmd(dut, 0, 1, frame_result_valid=0)
    await grant_rec_cmd(dut, 0, 2)
    await grant_rec_cmd(dut, 0, 3, run_armed=0, engine_restart_ready=1)
    for _ in range(300):
        await step(dut, 1)
        assert not (int(dut.rec_cmd_valid0.value) and int(dut.rec_cmd_opcode0.value) == 4), "Unexpected REARM when auto_rearm=0"
        if int(dut.recovery_busy0.value) == 0:
            break
    assert int(dut.recovery_busy0.value) == 0
    assert int(dut.recovery_hold0.value) == 1
    assert ((await rd_reg(dut, 0, 0x0B) >> 8) & 0xF) == 1
    # Release S_HOLD, then run 1 auto_rearm=1 recovery back to S_IDLE so ev_good resets retry_cnt
    await wr_reg(dut, 0, 0x0F, 0x0010)
    await step(dut, 2)
    await wr_reg(dut, 0, 0x0A, 0xFF13)       # auto_rearm=1, max_retries=3
    set_eng(dut, 0, host_seq_en=1, run_armed=1, engine_restart_ready=1, frame_result_valid=1, frame_result_status=0x02)
    await step(dut, 3)
    await grant_rec_cmd(dut, 0, 5)
    await grant_rec_cmd(dut, 0, 1, frame_result_valid=0)
    await grant_rec_cmd(dut, 0, 2)
    await grant_rec_cmd(dut, 0, 3, run_armed=0, engine_restart_ready=1)
    for _ in range(10):
        await step(dut, 1)
        if int(dut.rec_cmd_valid0.value):
            break
    await grant_rec_cmd(dut, 0, 4, run_armed=1)
    await step(dut, 2)
    assert int(dut.recovery_busy0.value) == 0 and int(dut.recovery_hold0.value) == 0
    assert ((await rd_reg(dut, 0, 0x0B) >> 8) & 0xF) == 1
    # Now in S_IDLE: good frame result (status=0) triggers ev_good and resets retry_cnt -> 0
    set_eng(dut, 0, frame_result_valid=1, frame_result_status=0x00)
    await step(dut, 3)
    set_eng(dut, 0, frame_result_valid=0)
    await step(dut, 2)
    assert ((await rd_reg(dut, 0, 0x0B) >> 8) & 0xF) == 0

    # 2. E1: Watermark holdoff (0x0C) + tick64 countdown + phy_error/host_tx_push_full/host_rx_pop_empty
    await wr_reg(dut, 1, 0x01, 0x3800)       # enable watermarks + phy_error
    await wr_reg(dut, 1, 0x0C, 0x0001)       # holdoff = 1 (64 clks)
    await wr_reg(dut, 1, 0x06, 0x1004)       # TX low thr=4
    set_eng(dut, 1, host_seq_en=1, tx_fifo_count=2, phy_error=1, host_tx_push_full=1, host_rx_pop_empty=1)
    await step(dut, 2)
    assert int(dut.irq_out1.value) == 1
    # Clear phy_error via W1C bit 11 + raise tx_fifo_count above threshold -> irq_out1 falls -> triggers hold_cnt!
    set_eng(dut, 1, phy_error=0, tx_fifo_count=20, host_tx_push_full=0, host_rx_pop_empty=0)
    await wr_reg(dut, 1, 0x03, 0x0800)
    await step(dut, 75)  # allow tick64 to decrement hold_cnt to 0

    # 3. Shared LA: prescale=2, ring buffer wrap (>4 samples before trigger), post=2, and mid-capture clear
    dut.la_eng_sel.value = 0
    await wr_reg(dut, 0, 0x00, 0x0004, la=True)          # clear
    await wr_reg(dut, 0, 0x04, (1 << 8) | 2, la=True)    # prescale=1 (div2), post=2
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)          # arm
    for k in range(72):
        set_eng(dut, 0, gpio_in=k & 0xF)
        await step(dut, 1)
    await wr_reg(dut, 0, 0x00, 0x0002, la=True)          # force trigger after ring wrapped
    await step(dut, 12)
    st = await rd_reg(dut, 0, 0x01, la=True)
    assert (st & 0x03F7) == 0x0046, f"Expected done+triggered+n_valid=4 (0x0046), got 0x{st:04x}"
    # Arm then clear mid-capture
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)
    await step(dut, 3)
    await wr_reg(dut, 0, 0x00, 0x0004, la=True)
    await step(dut, 1)
    assert (await rd_reg(dut, 0, 0x01, la=True) & 0x7) == 0


@cocotb.test()
async def test_s4_la_event_iso_and_wr_allow1(dut):
    """Adversarial Stage S4 killers for irq_la_dual LA event isolation (M50) and csr_wr_allow1 (M52)."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # M50: Shared LA watching E1 (la_eng_sel=1) must route la_event ONLY to E1 IRQ_RAW[15], never E0
    dut.la_eng_sel.value = 1
    await wr_reg(dut, 0, 0x00, 0x0004, la=True)  # LA clear
    await wr_reg(dut, 0, 0x04, 0x0000, la=True)  # prescale=0, post=0
    await wr_reg(dut, 0, 0x00, 0x0001, la=True)  # LA arm
    await step(dut, 2)
    await wr_reg(dut, 0, 0x00, 0x0002, la=True)  # force trigger
    await step(dut, 4)
    raw0 = await rd_reg(dut, 0, 0x00)
    raw1 = await rd_reg(dut, 1, 0x00)
    assert (raw1 & 0x8000) == 0x8000, f"Expected E1 IRQ_RAW[15]=1 with la_eng_sel=1, got 0x{raw1:04x}"
    assert (raw0 & 0x8000) == 0x0000, f"M50: LA event leaked into E0 IRQ_RAW[15]=1 (0x{raw0:04x})"

    # M52: csr_wr_allow1=0 must block E1 IRQ CSR writes while leaving E0 writable
    dut.csr_wr_allow1.value = 0
    assert await wr_reg(dut, 1, 0x04, 0xAAAA) == 0
    assert await rd_reg(dut, 1, 0x04) == 0x0000, "M52: csr_wr_allow1=0 failed to block E1 policy write"
    assert await wr_reg(dut, 0, 0x04, 0x5555) == 0
    assert await rd_reg(dut, 0, 0x04) == 0x5555, "E0 policy write should still succeed when only E1 locked"
    dut.csr_wr_allow1.value = 1
