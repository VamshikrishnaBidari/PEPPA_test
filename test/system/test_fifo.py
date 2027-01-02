"""Both FIFOs on the shared SRAM, random traffic every cycle, checked against queues."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

NAMES = ('flush_tx flush_rx tx_push tx_pop rx_push rx_pop rx_mark rx_commit rx_rollback').split()

async def run(dut, cycles, p_push, p_pop, p_flush=0.001, atomic=True):
    cocotb.start_soon(Clock(dut.clk, 25, unit='ns').start())
    dut.rst_n.value = 0
    for e in '01':
        for n in NAMES:
            getattr(dut, n + e).value = 0
        getattr(dut, 'tx_wdata' + e).value = 0
        getattr(dut, 'rx_wdata' + e).value = 0
    await Timer(100, unit='ns')
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    q = [dict(tx=[], pub=[], tent=[], marked=False) for _ in range(2)]
    stats = dict(tx=0, rx=0, rollback=0, commit=0, full=0)
    sig = lambda n, e: getattr(dut, f'{n}{e}')
    for cyc in range(cycles):
        await FallingEdge(dut.clk)
        ctl = []
        for e in (0, 1):
            m = q[e]
            c = {n: 0 for n in NAMES}
            c['flush_tx'] = int(random.random() < p_flush)
            c['flush_rx'] = int(random.random() < p_flush)
            if atomic:
                if not m['marked']:
                    c['rx_mark'] = int(random.random() < 0.02)
                else:
                    r = random.random()
                    c['rx_commit'] = int(r < 0.03)
                    c['rx_rollback'] = int(0.03 <= r < 0.05)
            for n, v in c.items():
                sig(n, e).value = v
            ctl.append(c)
        await Timer(1, unit='ns')
        for e in (0, 1):
            c = ctl[e]
            c['tx_push'] = int(random.random() < p_push and not int(sig('tx_full', e).value))
            c['rx_push'] = int(random.random() < p_push and not int(sig('rx_full', e).value))
            c['tx_pop'] = int(random.random() < p_pop and not int(sig('tx_empty', e).value))
            c['rx_pop'] = int(random.random() < p_pop and not int(sig('rx_empty', e).value))
            c['txd'], c['rxd'] = random.getrandbits(32), random.getrandbits(39)
            sig('tx_wdata', e).value = c['txd']
            sig('rx_wdata', e).value = c['rxd']
            for n in ('tx_push', 'rx_push', 'tx_pop', 'rx_pop'):
                sig(n, e).value = c[n]
        await Timer(1, unit='ns')
        for e in (0, 1):
            c, m = ctl[e], q[e]
            where = f'cycle {cyc} engine {e}'
            if c['flush_tx']:
                m['tx'].clear()
            else:
                if c['tx_pop']:
                    assert m['tx'], f'{where}: TX data appeared from nowhere'
                    assert int(sig('tx_head', e).value) == m['tx'].pop(0), f'{where}: TX data'
                    stats['tx'] += 1
                if c['tx_push']:
                    m['tx'].append(c['txd'])
            if c['flush_rx']:
                m['pub'].clear(); m['tent'].clear(); m['marked'] = False
                continue
            if c['rx_pop']:
                assert m['pub'], f'{where}: RX data appeared from nowhere'
                assert int(sig('rx_head', e).value) == m['pub'].pop(0), f'{where}: RX data'
                stats['rx'] += 1
            if c['rx_rollback'] and m['marked']:
                m['tent'].clear(); m['marked'] = False
                stats['rollback'] += 1
            else:
                if c['rx_push']:
                    m['tent'].append(c['rxd'])
                if c['rx_commit'] or (not m['marked'] and not c['rx_mark']):
                    m['pub'] += m['tent']; m['tent'].clear()
                if c['rx_commit']:
                    m['marked'] = False; stats['commit'] += 1
                elif c['rx_mark']:
                    m['marked'] = True
        await RisingEdge(dut.clk)
        await Timer(1, unit='ns')
        for e in (0, 1):
            assert int(sig('tx_count', e).value) == len(q[e]['tx']), f'cycle {cyc}: tx_count{e}'
            assert int(sig('rx_count', e).value) == len(q[e]['pub']), f'cycle {cyc}: rx_count{e}'
            stats['full'] += len(q[e]['tx']) == 128
    dut._log.info(f'checked words: {stats}')
    return stats

@cocotb.test()
async def balanced_traffic(dut):
    await run(dut, 60000, 0.3, 0.3)

@cocotb.test()
async def push_heavy_hits_full(dut):
    s = await run(dut, 30000, 0.9, 0.05, p_flush=0, atomic=False)
    assert s['full'], 'never reached full'

@cocotb.test()
async def pop_heavy_hits_empty(dut):
    await run(dut, 30000, 0.1, 0.95)

@cocotb.test()
async def max_rate_with_flushes(dut):
    await run(dut, 30000, 1.0, 1.0, p_flush=0.01)
