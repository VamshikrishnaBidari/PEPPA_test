import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer


INPUTS = (
    "csr_sel", "csr_addr", "csr_wr_en", "csr_rd_en", "csr_wdata",
    "irq_flags", "phy_error", "config_fault", "frame_fault", "instr_commit",
    "frame_active", "frame_busy", "frame_result_valid", "frame_result_status",
    "frame_result_bits", "engine_restart_ready", "run_armed", "engine_tick",
    "stall_flags", "host_seq_en", "la_hi_done", "rec_cmd_grant", "tx_fifo_count",
    "rx_fifo_count", "tx_underrun", "rx_overflow", "host_tx_push_full",
    "host_rx_pop_empty", "bridge_err_pulse", "bridge_err_code", "gpio_in",
    "gpio_out", "gpio_oe", "desc_accepted", "fifo_tx_pop", "fifo_rx_push", "pc",
    "instr",
)


async def cycles(dut, count=1):
    for _ in range(count):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")


async def reset_dut(dut):
    for name in INPUTS:
        getattr(dut, name).value = 0
    dut.rst_n.value = 0
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await cycles(dut, 3)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await cycles(dut, 3)


async def drive(dut, **values):
    await FallingEdge(dut.clk)
    for name, value in values.items():
        getattr(dut, name).value = value
    await Timer(1, unit="ns")


async def pulse(dut, name):
    await FallingEdge(dut.clk)
    getattr(dut, name).value = 1
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    await FallingEdge(dut.clk)
    getattr(dut, name).value = 0
    await Timer(1, unit="ns")


async def write_reg(dut, offset, value, la=False):
    await FallingEdge(dut.clk)
    dut.csr_sel.value = 1
    dut.csr_wr_en.value = 1
    dut.csr_rd_en.value = 0
    dut.csr_addr.value = offset | (0x10 if la else 0)
    dut.csr_wdata.value = value
    dut.la_hi_done.value = 0
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    error = int(dut.csr_err.value)
    await FallingEdge(dut.clk)
    dut.csr_sel.value = 0
    dut.csr_wr_en.value = 0
    await Timer(1, unit="ns")
    return error


async def read_reg(dut, offset, la=False, hi_done=False):
    await FallingEdge(dut.clk)
    dut.csr_sel.value = 1
    dut.csr_wr_en.value = 0
    dut.csr_rd_en.value = 1
    dut.csr_addr.value = offset | (0x10 if la else 0)
    dut.la_hi_done.value = int(hi_done)
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    value = int(dut.csr_rdata.value)
    await FallingEdge(dut.clk)
    dut.csr_sel.value = 0
    dut.csr_rd_en.value = 0
    dut.la_hi_done.value = 0
    await Timer(1, unit="ns")
    return value


async def wait_command(dut, opcode, limit=32):
    for _ in range(limit):
        if int(dut.rec_cmd_valid.value):
            assert int(dut.rec_cmd_opcode.value) == opcode
            return
        await cycles(dut)
    raise AssertionError(f"timed out waiting for recovery opcode {opcode}")


async def grant_command(dut, opcode, **after_grant):
    await wait_command(dut, opcode)
    await drive(dut, rec_cmd_grant=1)
    await cycles(dut)
    await drive(dut, rec_cmd_grant=0, **after_grant)


@cocotb.test()
async def csr_register_access_and_readback(dut):
    await reset_dut(dut)
    assert int(dut.csr_ready.value) == 1
    assert await read_reg(dut, 0x01) == 0x0000
    assert await read_reg(dut, 0x06) == 0x1000
    assert await read_reg(dut, 0x07) == 0x1000
    assert await read_reg(dut, 0x0A) == 0xFF13
    assert await read_reg(dut, 0x0D) == 0x0000
    assert await read_reg(dut, 0x0E) == 0xC000
    assert await read_reg(dut, 0x0F) == 0x2100

    assert await write_reg(dut, 0x06, 0xABCD) == 0
    assert await read_reg(dut, 0x06) == 0xABCD
    assert await write_reg(dut, 0x07, 0xDABC) == 0
    assert await read_reg(dut, 0x07) == 0xDABC
    assert await write_reg(dut, 0x0A, 0xA5E7) == 0
    assert await read_reg(dut, 0x0A) == 0xA5E7

    for offset in (0x00, 0x02, 0x08, 0x0B):
        assert await write_reg(dut, offset, 0xFFFF) == 1
    assert await write_reg(dut, 0x03, 0x0001) == 0

    assert await write_reg(dut, 0x02, 0xABCD, la=True) == 0
    assert await read_reg(dut, 0x02, la=True) == 0xABCD
    assert await write_reg(dut, 0x03, 0x1234, la=True) == 0
    assert await read_reg(dut, 0x03, la=True) == 0x1234
    assert await read_reg(dut, 0x08, la=True) == 0x2704
    for offset in (0x01, 0x06, 0x07, 0x09, 0x0F):
        assert await write_reg(dut, offset, 0xFFFF, la=True) == 1
    for offset in range(0x09, 0x10):
        assert await read_reg(dut, offset, la=True) == 0


@cocotb.test()
async def irq_mask_pending_clear_and_pin(dut):
    await reset_dut(dut)
    for bit in range(8):
        await drive(dut, irq_flags=1 << bit)
        await cycles(dut, 2)
        assert await read_reg(dut, 0x00) == 1 << bit
        assert await read_reg(dut, 0x02) == 0
        assert int(dut.irq_out.value) == 0

    await drive(dut, irq_flags=0x08)
    assert await write_reg(dut, 0x01, 0x0008) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) == 0x0008
    assert await read_reg(dut, 0x02) == 0x0008
    assert int(dut.irq_out.value) == 1

    assert await write_reg(dut, 0x03, 0x0008) == 0
    assert int(dut.irq_ext_clear.value) == 0x08
    await cycles(dut)
    assert int(dut.irq_ext_clear.value) == 0
    await drive(dut, irq_flags=0)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x02) == 0
    assert int(dut.irq_out.value) == 0

    await drive(dut, bridge_err_code=3)
    await pulse(dut, "bridge_err_pulse")
    assert await read_reg(dut, 0x00) & 0x4000
    assert await read_reg(dut, 0x0B) & 0x7000 == 0x3000
    assert await write_reg(dut, 0x03, 0x4000) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x4000 == 0


@cocotb.test()
async def sticky_irq_sources_clear_at_their_sources(dut):
    await reset_dut(dut)
    for signal, raw_bit in (("frame_fault", 9), ("config_fault", 10), ("phy_error", 11)):
        await drive(dut, **{signal: 1})
        await cycles(dut, 2)
        assert await read_reg(dut, 0x00) & (1 << raw_bit)
        assert await write_reg(dut, 0x03, 1 << raw_bit) == 0
        if raw_bit == 11:
            assert int(dut.phy_error_clear.value) == 1
        await cycles(dut, 2)
        assert await read_reg(dut, 0x00) & (1 << raw_bit) == 0
        await drive(dut, **{signal: 0})
        await cycles(dut)


@cocotb.test()
async def watermark_hysteresis(dut):
    await reset_dut(dut)
    await drive(dut, host_seq_en=1, tx_fifo_count=5, rx_fifo_count=6)
    assert await write_reg(dut, 0x01, 0x1000) == 0
    assert await write_reg(dut, 0x0C, 0x00FF) == 0
    assert await write_reg(dut, 0x06, 0x2005) == 0
    assert await write_reg(dut, 0x07, 0x2006) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x3000 == 0x3000
    assert int(dut.irq_out.value) == 1

    await drive(dut, tx_fifo_count=7, rx_fifo_count=4)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x3000 == 0x3000
    assert int(dut.irq_out.value) == 1

    await drive(dut, tx_fifo_count=8, rx_fifo_count=3)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x3000 == 0
    assert int(dut.irq_out.value) == 0

    assert await write_reg(dut, 0x07, 0x2000) == 0
    await drive(dut, rx_fifo_count=100)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x2000 == 0


@cocotb.test()
async def watchdog_counts_engine_ticks_and_honors_ignore_mask(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x0D, 2) == 0
    assert await write_reg(dut, 0x0E, 0x4041) == 0
    await drive(dut, run_armed=1, host_seq_en=1, stall_flags=0x70)
    for _ in range(4):
        await pulse(dut, "engine_tick")
    assert await read_reg(dut, 0x00) & 0x0200 == 0

    assert await write_reg(dut, 0x0E, 0x8081) == 0
    await drive(dut, stall_flags=0xC0)
    for _ in range(4):
        await pulse(dut, "engine_tick")
    assert await read_reg(dut, 0x00) & 0x0200 == 0

    assert await write_reg(dut, 0x0E, 0x0001) == 0
    await drive(dut, stall_flags=0)
    await pulse(dut, "engine_tick")
    await pulse(dut, "engine_tick")
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x0200


@cocotb.test()
async def tier_one_recovery_rolls_back_before_ack(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x04, 0x0001) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1, frame_result_bits=0x1234)
    await cycles(dut, 6)
    assert int(dut.result_action.value) == 1
    assert await read_reg(dut, 0x00) & 0x0100
    assert await read_reg(dut, 0x08) == 0x1234
    assert int(dut.rec_cmd_valid.value) == 1
    assert int(dut.rec_cmd_opcode.value) == 5
    await cycles(dut, 2)
    assert int(dut.rec_cmd_valid.value) == 1
    assert int(dut.rec_cmd_opcode.value) == 5

    await drive(dut, rec_cmd_grant=1)
    await cycles(dut)
    await drive(dut, rec_cmd_grant=0)
    await cycles(dut, 2)
    assert int(dut.rec_cmd_valid.value) == 1
    assert int(dut.rec_cmd_opcode.value) == 1

    await drive(dut, rec_cmd_grant=1)
    await cycles(dut)
    await drive(dut, rec_cmd_grant=0, frame_result_valid=0)
    await cycles(dut, 3)
    assert int(dut.rec_cmd_valid.value) == 0
    assert await read_reg(dut, 0x08) == 0x1234
    assert await read_reg(dut, 0x05) & 0x01
    assert await write_reg(dut, 0x05, 0x01) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x05) & 0x01 == 0
    assert await read_reg(dut, 0x09) >> 8 == 1
    assert await write_reg(dut, 0x09, 0xFFFF) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x09) >> 8 == 0


@cocotb.test()
async def tier_one_abort_promotes_to_restart(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x04, 0x0040) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=0x08)
    await cycles(dut, 6)
    assert int(dut.result_action.value) == 2


@cocotb.test()
async def la_force_capture_readback_and_auto_increment(dut):
    await reset_dut(dut)
    await drive(dut, gpio_in=0xFA, pc=0x13, instr=0xCAFE)
    assert await write_reg(dut, 0x04, 0x0003, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0003, la=True) == 0
    await drive(dut, gpio_in=0xFA)
    await cycles(dut)
    for gpio_value in (0xFB, 0xFC, 0xFD):
        await drive(dut, gpio_in=gpio_value)
        await cycles(dut)
    await cycles(dut)

    status = await read_reg(dut, 0x01, la=True)
    assert status & 0x0007 == 0x0006
    assert int(dut.la_trig_out.value) == 0
    assert (status >> 4) & 0x3F == 4
    assert await write_reg(dut, 0x05, 0x0040, la=True) == 0
    assert await read_reg(dut, 0x06, la=True) & 0x000F == 0x000A
    await read_reg(dut, 0x07, la=True, hi_done=True)
    assert await read_reg(dut, 0x05, la=True) == 0x0041
    assert await read_reg(dut, 0x06, la=True) & 0x000F == 0x000A

    assert await read_reg(dut, 0x00) & 0x8000
    assert await write_reg(dut, 0x03, 0x8000) == 0
    await cycles(dut, 2)
    assert await read_reg(dut, 0x00) & 0x8000 == 0

    assert await write_reg(dut, 0x05, 0x0040, la=True) == 0
    await drive(dut, gpio_in=0xF5)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x06, la=True) & 0x000F == 0x000A

    assert await write_reg(dut, 0x04, 0x2000, la=True) == 0
    assert await write_reg(dut, 0x05, 0x0000, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0003, la=True) == 0
    await cycles(dut, 6)
    status = await read_reg(dut, 0x01, la=True)
    assert status & 0x0004
    assert await read_reg(dut, 0x06, la=True) == 0xCAFE
    assert await read_reg(dut, 0x07, la=True) == 0x0013


@cocotb.test()
async def la_sample_matches_documented_vector_layout(dut):
    await reset_dut(dut)
    await drive(
        dut,
        gpio_in=0xFA,
        gpio_out=0xB5,
        gpio_oe=0xC6,
        irq_flags=0xA5,
        host_seq_en=1,
        run_armed=1,
        frame_active=1,
        frame_busy=1,
        frame_fault=1,
        config_fault=1,
        phy_error=1,
        frame_result_valid=1,
        instr_commit=1,
        fifo_tx_pop=1,
        fifo_rx_push=1,
        desc_accepted=1,
    )
    await cycles(dut, 2)
    assert await write_reg(dut, 0x04, 0x0001, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0003, la=True) == 0
    await cycles(dut, 4)

    status = await read_reg(dut, 0x01, la=True)
    assert status & 0x0004
    assert await read_reg(dut, 0x06, la=True) == 0x565A
    assert await read_reg(dut, 0x07, la=True) == 0xFFFA


@cocotb.test()
async def report_only_action_does_not_issue_recovery(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x04, 0x0000) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1)
    await cycles(dut, 10)
    assert int(dut.rec_cmd_valid.value) == 0
    assert int(dut.recovery_busy.value) == 0


@cocotb.test()
async def tier_two_recovery_command_order(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x04, 0x0002) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1,
                engine_restart_ready=1, host_seq_en=1)
    await cycles(dut, 6)
    assert int(dut.result_action.value) == 2

    await grant_command(dut, 5)
    await wait_command(dut, 1)
    await grant_command(dut, 1, frame_result_valid=0)

    await wait_command(dut, 2)
    assert int(dut.rec_cmd_flush_mask.value) == 1
    await grant_command(dut, 2)
    await wait_command(dut, 3)
    await grant_command(dut, 3)
    await wait_command(dut, 4)
    await grant_command(dut, 4)
    await cycles(dut, 3)
    assert int(dut.recovery_busy.value) == 0
    assert int(dut.recovery_hold.value) == 0


@cocotb.test()
async def config_fault_locks_without_restart_and_release_clears_hold(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x04, 0x2000) == 0
    await drive(dut, config_fault=1, engine_restart_ready=1, host_seq_en=1)
    await cycles(dut, 6)

    await grant_command(dut, 5)
    await grant_command(dut, 2)
    await cycles(dut, 3)
    assert int(dut.recovery_hold.value) == 1
    assert await read_reg(dut, 0x0B) & 0x0004
    assert int(dut.rec_cmd_valid.value) == 0

    assert await write_reg(dut, 0x0F, 0x0010) == 0
    await cycles(dut, 2)
    assert int(dut.recovery_hold.value) == 0
    assert await read_reg(dut, 0x0B) & 0x0004 == 0


@cocotb.test()
async def zero_retry_limit_locks_without_restart(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x0A, 0x0000) == 0
    assert await write_reg(dut, 0x04, 0x0002) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1,
                engine_restart_ready=1, host_seq_en=1)
    await cycles(dut, 6)

    await grant_command(dut, 5)
    await wait_command(dut, 1)
    await grant_command(dut, 1, frame_result_valid=0)
    await wait_command(dut, 2)
    await grant_command(dut, 2)
    await cycles(dut, 3)
    assert int(dut.recovery_hold.value) == 1
    assert int(dut.rec_cmd_valid.value) == 0
    assert await read_reg(dut, 0x0B) & 0x0004


@cocotb.test()
async def recovery_wait_timeout_locks_out(dut):
    await reset_dut(dut)
    assert await write_reg(dut, 0x0A, 0x0113) == 0
    assert await write_reg(dut, 0x04, 0x0001) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1)
    await cycles(dut, 6)
    await wait_command(dut, 5)
    await cycles(dut, 100)

    assert int(dut.rec_cmd_valid.value) == 0
    assert int(dut.recovery_hold.value) == 1
    assert await read_reg(dut, 0x0B) & 0x0008


@cocotb.test()
async def manual_disarm_action_three_hold_and_recover_now(dut):
    await reset_dut(dut)
    await drive(dut, host_seq_en=1, engine_restart_ready=1)
    assert await write_reg(dut, 0x0F, 0x0004) == 0
    await cycles(dut)
    assert await read_reg(dut, 0x0F) == 0x2104
    assert int(dut.seq_en_gated.value) == 0
    assert await write_reg(dut, 0x0F, 0x0000) == 0
    await cycles(dut)
    assert int(dut.seq_en_gated.value) == 1

    assert await write_reg(dut, 0x04, 0x0003) == 0
    await drive(dut, frame_result_valid=1, frame_result_status=1)
    await cycles(dut, 6)
    assert int(dut.result_action.value) == 3
    await grant_command(dut, 5)
    await wait_command(dut, 1)
    await grant_command(dut, 1, frame_result_valid=0)
    await wait_command(dut, 2)
    await grant_command(dut, 2)
    await cycles(dut, 3)
    assert int(dut.recovery_hold.value) == 1

    assert await write_reg(dut, 0x0F, 0x0010) == 0
    await cycles(dut, 2)
    assert int(dut.recovery_hold.value) == 0

    assert await write_reg(dut, 0x0F, 0x0020) == 0
    await cycles(dut, 4)
    await grant_command(dut, 5)
    await wait_command(dut, 2)
    await grant_command(dut, 2)
    await wait_command(dut, 3)
    await grant_command(dut, 3)
    await wait_command(dut, 4)
    await grant_command(dut, 4)
    await cycles(dut, 3)
    assert int(dut.recovery_busy.value) == 0


@cocotb.test()
async def la_fault_trigger_waits_for_sample_and_capture_freezes(dut):
    await reset_dut(dut)
    await drive(dut, gpio_in=0x0A)
    assert await write_reg(dut, 0x04, 0x4101, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0001, la=True) == 0
    await cycles(dut, 2)
    await drive(dut, config_fault=1)
    await cycles(dut, 10)

    status = await read_reg(dut, 0x01, la=True)
    assert status & 0x0004
    assert 2 <= ((status >> 4) & 0x3F) <= 4
    assert await read_reg(dut, 0x06, la=True) & 0x000F == 0x000A
    await drive(dut, gpio_in=0x05)
    await cycles(dut, 2)
    assert await read_reg(dut, 0x06, la=True) & 0x000F == 0x000A


@cocotb.test()
async def la_masked_compare_selects_low_and_upper_halves(dut):
    await reset_dut(dut)
    await drive(dut, gpio_in=0x01, host_seq_en=1)
    assert await write_reg(dut, 0x02, 0x0001, la=True) == 0
    assert await write_reg(dut, 0x03, 0x0001, la=True) == 0
    assert await write_reg(dut, 0x04, 0x0000, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0001, la=True) == 0
    await cycles(dut, 6)
    assert await read_reg(dut, 0x01, la=True) & 0x0004

    assert await write_reg(dut, 0x02, 0x0010, la=True) == 0
    assert await write_reg(dut, 0x03, 0x0010, la=True) == 0
    assert await write_reg(dut, 0x04, 0x1000, la=True) == 0
    assert await write_reg(dut, 0x05, 0x0000, la=True) == 0
    assert await write_reg(dut, 0x00, 0x0001, la=True) == 0
    await cycles(dut, 6)
    assert await read_reg(dut, 0x01, la=True) & 0x0004
    assert await read_reg(dut, 0x07, la=True) & 0x0010