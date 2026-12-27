"""cocotb tests for irq_interface (IRQ 0x00-0x0F, LA 0x10-0x1F on the 5-bit port).
Expected values come from the module header comments: CONFIRM them against INTERFACE.md."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

RAW, MASK, PEND, CLR, ACT, CAUSE, TXTHR, RXTHR, DETAIL, DROP, RETRY, RECOV, HOLD, WDLIM, WDCTL, CTRL = range(16)
LCTL, LSTAT, LMASK, LVAL, LCFG, LIDX, LLO, LHI, LINFO = range(16, 25)
INPUTS = """csr_sel csr_addr csr_wr_en csr_rd_en csr_wdata irq_flags phy_error config_fault frame_fault instr_commit
frame_active frame_busy frame_result_valid frame_result_status frame_result_bits engine_restart_ready run_armed
engine_tick stall_flags host_seq_en la_hi_done rec_cmd_grant tx_fifo_count rx_fifo_count tx_underrun rx_overflow
host_tx_push_full host_rx_pop_empty bridge_err_pulse bridge_err_code gpio_in gpio_out gpio_oe desc_accepted
fifo_tx_pop fifo_rx_push pc instr""".split()


class Env:
    def __init__(self, dut):
        self.d, self.cmds, self.errors = dut, [], []
        self.grant_delay, self.never_grant = 0, False

    async def start(self):
        d = self.d
        cocotb.start_soon(Clock(d.clk, 25, unit="ns").start())
        await self.reset()
        cocotb.start_soon(self.engine())
        cocotb.start_soon(self.monitor())

    async def reset(self):
        d = self.d
        await FallingEdge(d.clk)
        d.rst_n.value = 0
        for n in INPUTS:
            if hasattr(d, n):
                getattr(d, n).value = 0
        d.tx_fifo_count.value = 20
        await ClockCycles(d.clk, 3)
        await FallingEdge(d.clk)
        d.rst_n.value = 1
        self.cmds, self.never_grant, self.grant_delay = [], False, 0
        await ClockCycles(d.clk, 2)

    async def engine(self):
        """Arbiter + minimal engine reaction to the recovery commands."""
        d, wait = self.d, 0
        while True:
            await FallingEdge(d.clk)
            if int(d.rst_n.value) == 0:
                d.rec_cmd_grant.value = 0
                continue
            d.engine_restart_ready.value = int(not int(d.seq_en_gated.value) and not int(d.frame_result_valid.value)
                                               and not int(d.frame_busy.value))
            grant = 0
            if int(d.rec_cmd_valid.value) and not self.never_grant:
                if wait >= self.grant_delay:
                    grant, wait = 1, 0
                    op = int(d.rec_cmd_opcode.value)
                    self.cmds.append(op)
                    if op == 1:
                        d.frame_result_valid.value = 0
                        d.frame_busy.value = 0
                    if op == 3:
                        d.frame_fault.value = 0
                        d.config_fault.value = 0
                        d.run_armed.value = 0
                    if op == 4:
                        d.run_armed.value = 1
                else:
                    wait += 1
            d.rec_cmd_grant.value = grant

    async def monitor(self):
        """Invariants checked on every cycle of every test."""
        d, prev = self.d, None
        while True:
            await RisingEdge(d.clk)
            await ReadOnly()
            if int(d.rst_n.value) == 0:
                prev = None
                continue
            c = d.u_irq
            now = (int(d.rec_cmd_valid.value), int(d.rec_cmd_opcode.value), int(d.rec_cmd_grant.value))
            gated, host = int(d.seq_en_gated.value), int(d.host_seq_en.value)
            if gated and not host:
                self.errors.append("seq_en_gated high while host_seq_en low")
            if gated and int(c.disarm_any.value):
                self.errors.append("seq_en_gated high while disarmed")
            if now[0] and now[1] not in (1, 2, 3, 4, 5):
                self.errors.append(f"illegal opcode {now[1]}")
            if prev and prev[0] and not prev[2] and now[0] and now[1] != prev[1]:
                self.errors.append("opcode changed before grant")
            if int(c.pending.value) != (int(c.raw.value) & int(c.mask.value)):
                self.errors.append("pending != raw & mask")
            if int(c.lockout.value) and not int(c.disarm_any.value):
                self.errors.append("lockout without disarm")
            prev = now

    def check(self):
        assert not self.errors, f"invariant violations: {sorted(set(self.errors))}"

    async def wr(self, a, v):
        d = self.d
        await FallingEdge(d.clk)
        d.csr_sel.value, d.csr_wr_en.value, d.csr_addr.value, d.csr_wdata.value = 1, 1, a, v
        await FallingEdge(d.clk)
        d.csr_wr_en.value = 0
        err = int(d.csr_err.value)
        await ClockCycles(d.clk, 2)
        return err

    async def rd(self, a):
        d = self.d
        await FallingEdge(d.clk)
        d.csr_sel.value, d.csr_rd_en.value, d.csr_addr.value = 1, 1, a
        await FallingEdge(d.clk)
        d.csr_rd_en.value = 0
        return int(d.csr_rdata.value)

    async def clks(self, n):
        await ClockCycles(self.d.clk, n)

    async def pulse(self, sig, v=1):
        await FallingEdge(self.d.clk)
        sig.value = v
        await FallingEdge(self.d.clk)
        sig.value = 0

    async def arm_engine(self):
        await FallingEdge(self.d.clk)
        self.d.host_seq_en.value, self.d.run_armed.value = 1, 1

    async def fault(self, status, abort=False):
        await FallingEdge(self.d.clk)
        self.d.frame_result_status.value = status
        if abort:
            self.d.frame_fault.value = 1
        self.d.frame_result_valid.value = 1

    async def settle(self, n=200):
        for _ in range(n):
            await self.clks(1)
        return int(self.d.u_irq.fsm_state.value)


async def make(dut):
    e = Env(dut)
    await e.start()
    return e


@cocotb.test()
async def reset_values(dut):
    e = await make(dut)
    for a, v in {MASK: 0, ACT: 0, CAUSE: 0, TXTHR: 0x1000, RXTHR: 0x1000, RETRY: 0xFF13, HOLD: 0, WDLIM: 0, WDCTL: 0xC000}.items():
        got = await e.rd(a)
        assert got == v, f"reg {a:#x}: {got:#x} != {v:#x}"
    assert int(dut.irq_out.value) == 0
    e.check()


@cocotb.test()
async def register_write_bits_and_errors(dut):
    e = await make(dut)
    for a, mask in ((MASK, 0xFFFF), (ACT, 0xFFFF), (TXTHR, 0xFFFF), (RXTHR, 0xFFFF), (RETRY, 0xFFFF), (WDLIM, 0x0FFF)):
        for bit in range(16):
            for v in (1 << bit, 0xFFFF ^ (1 << bit)):
                assert not await e.wr(a, v), f"valid write flagged at {a:#x}"
                got = await e.rd(a)
                assert got & mask == v & mask, f"reg {a:#x} wrote {v:#x} read {got:#x}"
    for a in (RAW, PEND, DETAIL, RECOV, LSTAT, LLO, LHI, LINFO, 30, 31):
        assert await e.wr(a, 0xFFFF), f"write to read-only {a:#x} not flagged"
    e.check()


@cocotb.test()
async def sticky_set_wins_over_clear(dut):
    e = await make(dut)
    await e.pulse(dut.bridge_err_pulse)
    await e.clks(2)
    assert (await e.rd(RAW)) & 0x4000
    await e.wr(CLR, 0x4000)
    assert not (await e.rd(RAW)) & 0x4000, "W1C did not clear"
    for offset in range(4):                      # event lands around the clear
        async def later(n=offset):
            await e.clks(n)
            await e.pulse(dut.bridge_err_pulse)
        task = cocotb.start_soon(later())
        await e.wr(CLR, 0x4000)
        await task
        await e.clks(3)
        if offset >= 1:
            assert (await e.rd(RAW)) & 0x4000, f"event at offset {offset} was lost"
        await e.wr(CLR, 0x4000)
    e.check()


@cocotb.test()
async def mask_pending_pin(dut):
    e = await make(dut)
    for flags in (0x00, 0x01, 0x80, 0xA5, 0xFF):
        for mask in (0x0000, 0x00FF, 0x005A):
            await e.wr(MASK, mask)
            dut.irq_flags.value = flags
            await e.clks(3)
            assert await e.rd(PEND) == flags & mask
            assert int(dut.irq_out.value) == int(bool(flags & mask))
    e.check()


@cocotb.test()
async def action_matrix(dut):
    """Every result-status bit x every action code. Abort causes (bits 1-3) promote 01 to 10."""
    e = await make(dut)
    for bit in range(6):
        for act in range(4):
            await e.reset()
            await e.wr(ACT, act << (2 * bit))
            await e.arm_engine()
            abort = bit in (1, 2, 3)
            await e.fault(1 << bit, abort)
            state = await e.settle(200)
            eff = 2 if (act == 1 and abort) else act
            tag = f"bit{bit} act{act} cmds={e.cmds} state={state}"
            if eff == 0:
                assert e.cmds == [], tag
            elif eff == 1:
                assert sorted(e.cmds) == [1, 5] and state == 0, tag
            elif eff == 2:
                assert 3 in e.cmds and 4 in e.cmds and 1 in e.cmds and state == 0, tag
                assert int(dut.seq_en_gated.value) == 1, tag
            else:
                assert 3 not in e.cmds and state == 12 and int(dut.seq_en_gated.value) == 0, tag
            e.check()


@cocotb.test()
async def retry_limit_and_lockout(dut):
    e = await make(dut)
    for limit in (0, 1, 2, 15):
        await e.reset()
        await e.wr(ACT, 2 << 2)
        await e.wr(RETRY, 0xFF10 | limit)
        await e.arm_engine()
        for i in range(limit + 1):
            await e.fault(0b10, abort=True)
            await e.settle(80)
        assert e.cmds.count(3) == limit, f"limit {limit}: restarts={e.cmds.count(3)}"
        assert (await e.rd(RECOV)) & 0x4, f"limit {limit}: no lockout"
        assert int(dut.irq_out.value) == 1 and int(dut.seq_en_gated.value) == 0
        await e.wr(CTRL, 0x10)
        assert not (await e.rd(RECOV)) & 0x4, "release did not clear lockout"
    e.check()


@cocotb.test()
async def never_grant_times_out(dut):
    e = await make(dut)
    await e.wr(ACT, 2 << 2)
    await e.wr(RETRY, 0x0213)          # step timeout 2 x 64 clk
    await e.arm_engine()
    e.never_grant = True
    await e.fault(0b10, abort=True)
    await e.settle(1500)
    st = await e.rd(RECOV)
    assert st & 0xC == 0xC, f"expected lockout+step_fail, status={st:#x}"
    e.check()


@cocotb.test()
async def slow_grants_still_recover(dut):
    e = await make(dut)
    for delay in (1, 3, 10, 40):
        await e.reset()
        e.grant_delay = delay
        await e.wr(ACT, 2 << 2)
        await e.arm_engine()
        await e.fault(0b10, abort=True)
        await e.settle(500)
        assert 3 in e.cmds and 4 in e.cmds and not (await e.rd(RECOV)) & 0x4, f"delay {delay}: {e.cmds}"
    e.check()


async def watchdog_run(e, pattern, limit=20, cycles=300):
    await e.reset()
    await e.wr(WDLIM, limit)
    await e.wr(WDCTL, 0xC201)          # ignore bits 7, 6, 1
    await e.arm_engine()
    tripped = 0
    for i in range(cycles):
        await FallingEdge(e.d.clk)
        e.d.engine_tick.value = 1
        e.d.stall_flags.value = pattern(i)
        tripped |= int(e.d.u_irq.wd_timeout.value)
    return tripped


@cocotb.test()
async def watchdog_basic(dut):
    e = await make(dut)
    assert await watchdog_run(e, lambda i: 0x01), "blocked stall must trip"
    assert not await watchdog_run(e, lambda i: 0x02), "ignored stall must not trip"
    assert not await watchdog_run(e, lambda i: 0x50), "idle descriptor wait must not trip"
    assert not await watchdog_run(e, lambda i: 0x01, limit=0), "limit 0 disables"
    e.check()


@cocotb.test(expect_fail=True)
async def known_finding_alternating_stalls(dut):
    """9 blocked + 1 ignored cycle. Expected to FAIL until the watchdog change is made; then remove expect_fail."""
    e = await make(dut)
    assert await watchdog_run(e, lambda i: 0x02 if i % 10 == 9 else 0x01)


@cocotb.test()
async def analyzer_capture_and_readback(dut):
    e = await make(dut)
    depth = (await e.rd(LINFO)) & 0x3F
    for post in range(0, depth + 2):
        dut.pc.value, dut.instr.value = 5, 0xBEEF
        await e.wr(LCTL, 4)
        await e.wr(LCFG, 0x2000 | post)      # aux source {pc, instr}
        await e.wr(LCTL, 1)
        await e.clks(depth + 6)
        await e.wr(LCTL, 2)                  # force trigger
        await e.clks(depth + 6)
        st = await e.rd(LSTAT)
        n, trig = (st >> 4) & 0x3F, st >> 10
        assert st & 4 and n == depth, f"post {post}: status {st:#x}"
        assert trig == n - 1 - min(post, depth - 1), f"post {post}: trigger index {trig}"
        for i in range(n):
            await e.wr(LIDX, i)
            assert await e.rd(LLO) == 0xBEEF and await e.rd(LHI) == 5
    e.check()


@cocotb.test()
async def analyzer_never_loses_a_pulse(dut):
    e = await make(dut)
    depth = (await e.rd(LINFO)) & 0x3F
    for prescale in (0, 2, 4):
        for phase in range(1 << prescale):
            await e.wr(LCTL, 4)
            await e.wr(LCFG, (prescale << 8) | (depth - 1))
            await e.wr(LCTL, 1)
            await e.clks(phase + 1)
            await e.wr(LCTL, 2)
            await e.clks(2)
            await e.pulse(dut.instr_commit)
            await e.clks((depth + 3) << prescale)
            st, seen = await e.rd(LSTAT), 0
            for i in range((st >> 4) & 0x3F):
                await e.wr(LIDX, i)
                seen += (await e.rd(LHI) >> 12) & 1
            assert seen == 1, f"prescale {prescale} phase {phase}: pulse seen {seen} times"
    e.check()


@cocotb.test()
async def random_stress(dut):
    """Random traffic on every input. Invariants must hold and the FSM must be releasable afterwards."""
    e = await make(dut)
    rnd = random.Random(cocotb.RANDOM_SEED)
    await e.wr(ACT, rnd.randrange(65536))
    await e.wr(MASK, rnd.randrange(65536))
    await e.wr(RETRY, 0x0100 | rnd.randrange(32))
    for _ in range(4000):
        await FallingEdge(dut.clk)
        r = rnd.random()
        e.grant_delay = rnd.choice((0, 0, 1, 5))
        dut.engine_tick.value = rnd.random() < 0.5
        dut.instr_commit.value = rnd.random() < 0.2
        dut.host_seq_en.value = rnd.random() < 0.9
        dut.frame_busy.value = rnd.random() < 0.05
        dut.stall_flags.value = rnd.choice((0, 0x01, 0x02, 0x50, 0xC0, rnd.randrange(256)))
        if r < 0.03:
            dut.frame_result_status.value = rnd.randrange(64)
            dut.frame_result_valid.value = 1
            dut.frame_fault.value = rnd.random() < 0.4
        elif r < 0.035:
            dut.config_fault.value = 1
        elif r < 0.05:
            dut.bridge_err_pulse.value = 1
        else:
            dut.bridge_err_pulse.value = 0
        if rnd.random() < 0.02:
            await e.wr(rnd.choice((CLR, CAUSE, CTRL, ACT, MASK)), rnd.randrange(65536))
    for n in ("frame_busy", "frame_result_valid", "frame_fault", "config_fault", "stall_flags", "instr_commit", "bridge_err_pulse"):
        getattr(dut, n).value = 0
    await e.wr(ACT, 0)
    await e.wr(CTRL, 0)
    await e.clks(2000)
    await e.wr(CTRL, 0x10)
    state = await e.settle(100)
    assert state in (0, 12), f"FSM stuck in state {state}"
    e.check()
