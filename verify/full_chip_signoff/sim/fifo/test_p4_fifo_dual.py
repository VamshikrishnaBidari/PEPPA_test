"""Stage S2 bench for p4_fifo_dual (USE_SRAM=1 + real sram_model.v + 12x cg_cell)
against an independent Python dual-engine reference queue model."""
from collections import deque
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

class DualFifoRef:
    def __init__(self):
        self.reset()

    def reset(self):
        self.tx = [deque(), deque()]
        self.rx_pub = [deque(), deque()]
        self.rx_pend = [deque(), deque()]
        self.marked = [False, False]

    def check_outputs(self, dut, tag=""):
        for e in (0, 1):
            txc = int(getattr(dut, f"tx_count{e}").value)
            rxc = int(getattr(dut, f"rx_count{e}").value)
            rxp = int(getattr(dut, f"rx_pending{e}").value)
            rxcf = int(getattr(dut, f"rx_capacity_full{e}").value)
            txe = int(getattr(dut, f"tx_empty{e}").value)
            rxe = int(getattr(dut, f"rx_empty{e}").value)
            assert txc == len(self.tx[e]), f"{tag} E{e} tx_count got={txc} ref={len(self.tx[e])}"
            assert rxc == len(self.rx_pub[e]), f"{tag} E{e} rx_count got={rxc} ref={len(self.rx_pub[e])}"
            assert rxp == int(self.marked[e]), f"{tag} E{e} rx_pending got={rxp} ref={self.marked[e]}"
            exp_cf = 1 if (len(self.rx_pub[e]) + len(self.rx_pend[e]) == 64) else 0
            assert rxcf == exp_cf, f"{tag} E{e} rx_capacity_full got={rxcf} ref={exp_cf}"
            if txe == 0:
                s = str(getattr(dut, f"tx_head{e}").value)
                assert "x" not in s.lower() and "z" not in s.lower(), f"{tag} E{e} tx_head X/Z: {s}"
                assert len(self.tx[e]) > 0, f"{tag} E{e} tx_empty=0 while ref empty"
                assert int(s, 2) == self.tx[e][0], f"{tag} E{e} tx_head got=0x{int(s,2):08x} ref=0x{self.tx[e][0]:08x}"
            if rxe == 0:
                s = str(getattr(dut, f"rx_head{e}").value)
                assert "x" not in s.lower() and "z" not in s.lower(), f"{tag} E{e} rx_head X/Z: {s}"
                assert len(self.rx_pub[e]) > 0, f"{tag} E{e} rx_empty=0 while ref empty"
                assert int(s, 2) == self.rx_pub[e][0], f"{tag} E{e} rx_head got=0x{int(s,2):010x} ref=0x{self.rx_pub[e][0]:010x}"

    def step_model(self, dut, stim):
        """Apply accepted transitions sampled right before posedge clk."""
        for e in (0, 1):
            ftx = stim[e]["flush_tx"]
            frx = stim[e]["flush_rx"]
            tx_full = int(getattr(dut, f"tx_full{e}").value)
            tx_empty = int(getattr(dut, f"tx_empty{e}").value)
            rx_full = int(getattr(dut, f"rx_full{e}").value)
            rx_empty = int(getattr(dut, f"rx_empty{e}").value)

            if ftx:
                self.tx[e].clear()
            else:
                if stim[e]["tx_push"] and not tx_full:
                    assert len(self.tx[e]) < 128, f"E{e} TX overflow accepted!"
                    self.tx[e].append(stim[e]["tx_wdata"])
                if stim[e]["tx_pop"] and not tx_empty:
                    self.tx[e].popleft()

            rb = bool(stim[e]["rx_rollback"] and self.marked[e])
            if frx:
                self.rx_pub[e].clear()
                self.rx_pend[e].clear()
                self.marked[e] = False
            else:
                if stim[e]["rx_pop"] and not rx_empty:
                    self.rx_pub[e].popleft()
                if rb:
                    self.rx_pend[e].clear()
                    self.marked[e] = False
                else:
                    if stim[e]["rx_push"] and not rx_full:
                        assert len(self.rx_pub[e]) + len(self.rx_pend[e]) < 64, f"E{e} RX overflow accepted!"
                        self.rx_pend[e].append(stim[e]["rx_wdata"])
                    if stim[e]["rx_commit"] or (not self.marked[e] and not stim[e]["rx_mark"]):
                        self.rx_pub[e].extend(self.rx_pend[e])
                        self.rx_pend[e].clear()
                    if stim[e]["rx_commit"]:
                        self.marked[e] = False
                    elif stim[e]["rx_mark"]:
                        self.marked[e] = True

def idle_stim():
    return [
        dict(flush_tx=0, flush_rx=0, tx_push=0, tx_wdata=0, tx_pop=0,
             rx_push=0, rx_wdata=0, rx_pop=0, rx_mark=0, rx_commit=0, rx_rollback=0)
        for _ in range(2)
    ]

def drive_stim(dut, stim):
    for e in (0, 1):
        for k, v in stim[e].items():
            getattr(dut, f"{k}{e}").value = v

async def tick(dut, ref, stim, tag=""):
    drive_stim(dut, stim)
    await ReadOnly()
    ref.check_outputs(dut, tag)
    ref.step_model(dut, stim)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)

async def reset_fifo(dut, ref):
    await FallingEdge(dut.clk)
    drive_stim(dut, idle_stim())
    dut.rst_n.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    ref.reset()
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)

@cocotb.test()
async def test_exact_128tx_64rx_boundaries_overflow_underflow(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = DualFifoRef()
    await reset_fifo(dut, ref)

    # Underflow pops on empty must be ignored
    st = idle_stim()
    st[0]["tx_pop"] = 1; st[0]["rx_pop"] = 1
    st[1]["tx_pop"] = 1; st[1]["rx_pop"] = 1
    await tick(dut, ref, st, "underflow")

    # Fill BOTH engines to exact 128 TX and 64 RX concurrently
    tx_sent = [0, 0]
    rx_sent = [0, 0]
    for cyc in range(800):
        st = idle_stim()
        for e in (0, 1):
            if tx_sent[e] < 128 and not int(getattr(dut, f"tx_full{e}").value):
                st[e]["tx_push"] = 1
                st[e]["tx_wdata"] = ((e + 1) << 28) | (tx_sent[e] << 8) | (tx_sent[e] ^ 0x5A)
                tx_sent[e] += 1
            if rx_sent[e] < 64 and not int(getattr(dut, f"rx_full{e}").value):
                st[e]["rx_push"] = 1
                meta = ((rx_sent[e] & 1) << 6) | ((rx_sent[e] % 32) + 1)
                data = ((e + 3) << 28) | (rx_sent[e] << 4) | 0xA
                st[e]["rx_wdata"] = (meta << 32) | data
                rx_sent[e] += 1
        await tick(dut, ref, st, f"fill-{cyc}")
        if tx_sent == [128, 128] and rx_sent == [64, 64]:
            break
    assert tx_sent == [128, 128] and rx_sent == [64, 64]

    # Wait for staging to drain into SRAM, then attempt 129th TX and 65th RX overflow pushes
    for _ in range(16):
        await tick(dut, ref, idle_stim(), "settle-full")
    assert int(dut.tx_full0.value) == 1 and int(dut.tx_full1.value) == 1
    assert int(dut.rx_capacity_full0.value) == 1 and int(dut.rx_capacity_full1.value) == 1
    st = idle_stim()
    for e in (0, 1):
        st[e]["tx_push"] = 1; st[e]["tx_wdata"] = 0xDEADBEEF
        st[e]["rx_push"] = 1; st[e]["rx_wdata"] = 0x7F_DEADBEEF
    await tick(dut, ref, st, "overflow-reject")

    # Simultaneous push+pop at N (full) and N-1, then drain completely verifying every word + 39-bit RX meta
    for cyc in range(800):
        st = idle_stim()
        for e in (0, 1):
            if not int(getattr(dut, f"tx_empty{e}").value):
                st[e]["tx_pop"] = 1
            if not int(getattr(dut, f"rx_empty{e}").value):
                st[e]["rx_pop"] = 1
        await tick(dut, ref, st, f"drain-{cyc}")
        if len(ref.tx[0]) == 0 and len(ref.tx[1]) == 0 and len(ref.rx_pub[0]) == 0 and len(ref.rx_pub[1]) == 0:
            break
    assert len(ref.tx[0]) == 0 and len(ref.tx[1]) == 0
    assert len(ref.rx_pub[0]) == 0 and len(ref.rx_pub[1]) == 0

@cocotb.test()
async def test_atomic_rx_rollback_commit_flush_and_reset_nonempty(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = DualFifoRef()
    await reset_fifo(dut, ref)

    # Publish 3 good RX words on E0 and 3 on E1
    for idx in range(3):
        for _ in range(10):
            if not int(dut.rx_full0.value) and not int(dut.rx_full1.value):
                break
            await tick(dut, ref, idle_stim())
        st = idle_stim()
        st[0]["rx_push"] = 1; st[0]["rx_wdata"] = (0x48 << 32) | (0x1000 + idx)
        st[1]["rx_push"] = 1; st[1]["rx_wdata"] = (0x58 << 32) | (0x2000 + idx)
        await tick(dut, ref, st, f"pub-{idx}")

    # Mark E0, push 4 tentative words, then ROLLBACK E0 while E1 commits 2 words
    st = idle_stim()
    st[0]["rx_mark"] = 1
    st[1]["rx_mark"] = 1
    await tick(dut, ref, st, "mark-both")

    for idx in range(4):
        for _ in range(10):
            if not int(dut.rx_full0.value) and not int(dut.rx_full1.value):
                break
            await tick(dut, ref, idle_stim())
        st = idle_stim()
        st[0]["rx_push"] = 1; st[0]["rx_wdata"] = (0x20 << 32) | (0xBAD0 + idx)
        if idx < 2:
            st[1]["rx_push"] = 1; st[1]["rx_wdata"] = (0x30 << 32) | (0x600D + idx)
        await tick(dut, ref, st, f"tent-{idx}")

    st = idle_stim()
    st[0]["rx_rollback"] = 1
    st[1]["rx_commit"] = 1
    await tick(dut, ref, st, "rb0-cm1")
    for _ in range(16):
        await tick(dut, ref, idle_stim(), "post-rb")
    assert int(dut.rx_count0.value) == 3 and int(dut.rx_count1.value) == 5

    # Flush E0 RX only -> E1 must remain completely untouched
    st = idle_stim()
    st[0]["flush_rx"] = 1
    await tick(dut, ref, st, "flush-rx0")
    for _ in range(16):
        await tick(dut, ref, idle_stim(), "post-flush")
    assert int(dut.rx_count0.value) == 0 and int(dut.rx_count1.value) == 5

    # Drain E1 and verify all 5 entries intact
    for _ in range(80):
        st = idle_stim()
        if not int(dut.rx_empty1.value):
            st[1]["rx_pop"] = 1
        await tick(dut, ref, st, "drain-e1")
        if len(ref.rx_pub[1]) == 0:
            break
    assert len(ref.rx_pub[1]) == 0

    # Reset while non-empty & mid-activity
    st = idle_stim()
    st[0]["tx_push"] = 1; st[0]["tx_wdata"] = 0xCAFE0001
    st[1]["tx_push"] = 1; st[1]["tx_wdata"] = 0xCAFE0002
    await tick(dut, ref, st, "pre-rst")
    await reset_fifo(dut, ref)
    # Push new values after reset and verify no stale data
    st = idle_stim()
    st[0]["tx_push"] = 1; st[0]["tx_wdata"] = 0x11223344
    st[1]["tx_push"] = 1; st[1]["tx_wdata"] = 0x55667788
    await tick(dut, ref, st, "post-rst-push")
    for _ in range(20):
        st = idle_stim()
        if not int(dut.tx_empty0.value): st[0]["tx_pop"] = 1
        if not int(dut.tx_empty1.value): st[1]["tx_pop"] = 1
        await tick(dut, ref, st, "post-rst-pop")
        if len(ref.tx[0]) == 0 and len(ref.tx[1]) == 0:
            break
    assert len(ref.tx[0]) == 0 and len(ref.tx[1]) == 0

@cocotb.test()
async def test_multi_wrap_and_constrained_random_dual_contention(dut):
    SEED = 0x52F1F0
    rng = random.Random(SEED)
    cocotb.log.info(f"Running 5000-cycle dual-engine SRAM FIFO constrained-random test seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    ref = DualFifoRef()
    await reset_fifo(dut, ref)

    # First: deterministic pointer multi-wrap (>300 TX, >200 RX per engine)
    tx_done = [0, 0]
    rx_done = [0, 0]
    for cyc in range(4500):
        st = idle_stim()
        for e in (0, 1):
            if tx_done[e] < 300 and not int(getattr(dut, f"tx_full{e}").value):
                st[e]["tx_push"] = 1; st[e]["tx_wdata"] = (e << 31) | tx_done[e]
                tx_done[e] += 1
            if not int(getattr(dut, f"tx_empty{e}").value) and (cyc % 2 == e):
                st[e]["tx_pop"] = 1
            if rx_done[e] < 200 and not int(getattr(dut, f"rx_full{e}").value):
                st[e]["rx_push"] = 1; st[e]["rx_wdata"] = ((rx_done[e] & 0x7F) << 32) | (e << 31) | rx_done[e]
                rx_done[e] += 1
            if not int(getattr(dut, f"rx_empty{e}").value) and (cyc % 3 != e):
                st[e]["rx_pop"] = 1
        await tick(dut, ref, st, f"wrap-{cyc}")
        if tx_done == [300, 300] and rx_done == [200, 200]:
            break
    assert tx_done == [300, 300] and rx_done == [200, 200]

    # Second: 5,000 cycles constrained-random dual-engine stress
    stats = {"tx_push": [0, 0], "tx_pop": [0, 0], "rx_push": [0, 0], "rx_pop": [0, 0],
             "commit": [0, 0], "rollback": [0, 0], "flush": [0, 0]}
    for cyc in range(5000):
        st = idle_stim()
        for e in (0, 1):
            if rng.random() < 0.004:
                st[e]["flush_tx"] = 1; stats["flush"][e] += 1
            if rng.random() < 0.004:
                st[e]["flush_rx"] = 1; stats["flush"][e] += 1
            if rng.random() < 0.45:
                st[e]["tx_push"] = 1; st[e]["tx_wdata"] = rng.getrandbits(32)
                if not int(getattr(dut, f"tx_full{e}").value) and not st[e]["flush_tx"]:
                    stats["tx_push"][e] += 1
            if rng.random() < 0.45:
                st[e]["tx_pop"] = 1
                if not int(getattr(dut, f"tx_empty{e}").value) and not st[e]["flush_tx"]:
                    stats["tx_pop"][e] += 1
            if rng.random() < 0.40:
                st[e]["rx_push"] = 1; st[e]["rx_wdata"] = rng.getrandbits(39)
                if not int(getattr(dut, f"rx_full{e}").value) and not st[e]["flush_rx"] and not (st[e]["rx_rollback"] and ref.marked[e]):
                    stats["rx_push"][e] += 1
            if rng.random() < 0.45:
                st[e]["rx_pop"] = 1
                if not int(getattr(dut, f"rx_empty{e}").value) and not st[e]["flush_rx"]:
                    stats["rx_pop"][e] += 1
            if not ref.marked[e] and rng.random() < 0.04:
                st[e]["rx_mark"] = 1
            elif ref.marked[e] and rng.random() < 0.08:
                if rng.random() < 0.6:
                    st[e]["rx_commit"] = 1; stats["commit"][e] += 1
                else:
                    st[e]["rx_rollback"] = 1; stats["rollback"][e] += 1
        await tick(dut, ref, st, f"rand-{cyc}")
    cocotb.log.info(f"Dual SRAM FIFO 5000-cyc random PASS: {stats}")


@cocotb.test()
async def test_s4_arbiter_turn_and_rr_wrap(dut):
    """Adversarial Stage S4 killers for p4_fifo_dual arbiter fairness (M43) and rr_mod wrap (M44)."""
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())

    async def clr_and_rst():
        await FallingEdge(dut.clk)
        dut.rst_n.value = 0
        for e in (0, 1):
            for s in ("flush_tx", "flush_rx", "tx_push", "tx_wdata", "tx_pop",
                      "rx_push", "rx_wdata", "rx_pop", "rx_mark", "rx_commit", "rx_rollback"):
                getattr(dut, f"{s}{e}").value = 0
        for _ in range(3):
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        for _ in range(2):
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)

    def clear_ops():
        for e in (0, 1):
            for s in ("tx_push", "tx_pop", "rx_push", "rx_pop", "rx_mark", "rx_commit", "rx_rollback"):
                getattr(dut, f"{s}{e}").value = 0

    # M43: Simultaneous urgent RX reads (DATA+META back-to-back) must alternate E0/E1 (0, 1, 0, 1)
    await clr_and_rst()
    dut.rx_mark0.value = 1
    dut.rx_mark1.value = 1
    dut.rx_push0.value = 1; dut.rx_wdata0.value = 0x10_1111_0001
    dut.rx_push1.value = 1; dut.rx_wdata1.value = 0x20_2222_0002
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    clear_ops()
    for _ in range(10):
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    assert int(dut.rx_empty0.value) == 1 and int(dut.rx_empty1.value) == 1
    # Commit both engines simultaneously -> urg_rf0 && urg_rf1 collide
    dut.rx_commit0.value = 1; dut.rx_commit1.value = 1
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    clear_ops()
    rd_engs = []
    for _ in range(6):
        await ReadOnly()
        if int(dut.obs_mem_en.value) == 1 and int(dut.obs_mem_we.value) == 0:
            rd_engs.append((int(dut.obs_mem_addr.value) >> 8) & 1)
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    assert rd_engs[:4] == [0, 1, 0, 1], f"M43 urgent arbiter fairness violated: reads={rd_engs}"

    # M44: rr_turn=5 wrap (rr_sum==6 -> idx 0 = g_tf0 READ beats idx 1 = g_tw0 WRITE)
    await clr_and_rst()
    for i in range(3):
        dut.tx_push0.value = 1; dut.tx_wdata0.value = 0xA000_0000 | i
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
        dut.tx_push0.value = 0
        for _ in range(4):
            await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    for i in range(2):
        dut.tx_push1.value = 1; dut.tx_wdata1.value = 0xB000_0000 | i
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
        dut.tx_push1.value = 0
        for _ in range(4):
            await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    for _ in range(6):
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    # 3rd E1 TX push executes g_tw1 and parks rr_turn=5
    dut.tx_push1.value = 1; dut.tx_wdata1.value = 0xB000_0002
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    dut.tx_push1.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    # Simultaneous E0 pop + push -> next cycle has want_tf0=1 & want_tw0=1, urg=0, rr_turn=5
    dut.tx_pop0.value = 1
    dut.tx_push0.value = 1; dut.tx_wdata0.value = 0xA000_0003
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    dut.tx_pop0.value = 0
    dut.tx_push0.value = 0
    await ReadOnly()
    assert int(dut.tx_empty0.value) == 0, (
        "M44: 2-deep TX prefetch stalled before pop+push (tx_empty0=1 after 1 pop with 3 queued)"
    )
    men = int(dut.obs_mem_en.value)
    mwe = int(dut.obs_mem_we.value)
    maddr = int(dut.obs_mem_addr.value)
    assert men == 1 and mwe == 0 and ((maddr >> 7) & 3) == 0, (
        f"M44 rr_mod==6 wrap failed: expected E0 TX read (g_tf0), got en={men} we={mwe} addr=0x{maddr:03x}"
    )
