"""Measured time of the whole process. RTL cycle behaviour only, NOT silicon timing."""
import random
import cocotb
from cocotb.utils import get_sim_time
from common import *

now = lambda: get_sim_time('ns')

async def spi_ok(c, quad):
    """Write then read back 32 words; True if intact."""
    w = [random.getrandbits(16) for _ in range(32)]
    await c.wr(0, *w, quad=quad)
    return await c.rd(0, 32, quad=quad) == w

@cocotb.test()
async def spi_clock_sweep(dut):
    """Find the shortest SCLK half period that still works. Spec: 250 ns (2 MHz)."""
    c = Chip(dut)
    await c.start()
    for quad in (False, True):
        best = None
        for half in (250, 200, 150, 125, 100, 75, 50):
            await c.reset()
            c.half = half
            ok = all([await spi_ok(c, quad) for _ in range(3)])
            dut._log.info(f'quad={quad} SCLK {500/half:.1f} MHz: {"ok" if ok else "FAIL"}')
            if not ok:
                break
            best = half
        assert best is not None, 'fails even at the specified 2 MHz'

@cocotb.test()
async def whole_process_time(dut):
    """Load -> push -> transmit -> receive -> read back, each phase timed."""
    c = Chip(dut)
    await c.start()
    for quad in (False, True):
        await c.reset()
        dut.loop01.value = 1
        data = [random.randrange(256) for _ in range(32)]
        t = [now()]
        await c.setup(0, UART_TX, UART_DIV, 1)
        await c.setup(1, UART_RX, UART_DIV // 4, 0)
        await c.run(1)
        t.append(now())
        await c.push_tx(0, data, quad=quad)
        t.append(now())
        await c.run(0)
        while await c.rd1(0x4c, eng=1) < len(data):
            assert now() - t[-1] < 10e6, 'timeout'
        t.append(now())
        got = await c.pop_rx(1, len(data), quad=quad)
        t.append(now())
        assert [rx_byte(w) for w, _ in got] == data
        names = ('configure', 'push 32', 'on the wire', 'read 32')
        dut._log.info(f'quad={quad}: ' + ', '.join(
            f'{n} {(b-a)/1000:.0f} us' for n, a, b in zip(names, t, t[1:]))
            + f', total {(t[-1]-t[0])/1000:.0f} us')

@cocotb.test()
async def uart_divider_sweep(dut):
    """Fastest engine-to-engine link that stays byte exact."""
    c = Chip(dut)
    await c.start()
    passed = []
    for div in (348, 160, 80, 40, 20, 12, 8, 4):
        await c.reset()
        dut.loop01.value = 1
        data = [random.randrange(256) for _ in range(16)]
        await c.setup(0, UART_TX, div, 1)
        await c.setup(1, UART_RX, div // 4, 0)
        await c.run(1)
        await c.push_tx(0, data)
        await c.run(0)
        await ns((len(data) * 15 + 4) * div * CLK_NS + 5000)
        n = await c.rd1(0x4c, eng=1)
        ok = n == len(data) and [rx_byte(w) for w, _ in await c.pop_rx(1, n)] == data
        dut._log.info(f'div {div} ({40e6/div/1e3:.0f} kbaud): {"ok" if ok else f"FAIL ({n} entries)"}')
        if ok:
            passed.append(div)
    assert 348 in passed, '115200 baud link broken'

@cocotb.test()
async def single_write_read_time(dut):
    """Wall-clock time of ONE write and ONE read-back, at 40 and 44.3 MHz core clock."""
    from cocotb.clock import Clock
    from cocotb.triggers import RisingEdge
    clock = None
    for mhz, period_ps, half in ((40.0, 25000, 250), (44.3, 22574, 226)):
        c = Chip(dut, half=half)
        if clock:
            clock.cancel()
        clock = cocotb.start_soon(Clock(dut.clk, period_ps, unit='ps').start())
        await c.reset()
        for quad in (False, True):
            async def landed():
                await RisingEdge(dut.dut.wr)
                return now()
            mon = cocotb.start_soon(landed())
            t0 = now()
            await c.wr(0, 0xBEEF, quad=quad)
            t1, hit = now(), await mon
            assert await c.rd1(0, quad=quad) == 0xBEEF
            t2 = now()
            dut._log.info(
                f'{mhz} MHz quad={quad}: write 16 bit {(t1-t0)/1000:.2f} us '
                f'(in register after {(hit-t0)/1000:.2f} us), read 16 bit {(t2-t1)/1000:.2f} us, '
                f'write+read {(t2-t0)/1000:.2f} us')
            t0 = now()
            await c.push_tx(0, [0x12345678], quad=quad)
            dut._log.info(f'{mhz} MHz quad={quad}: push one 32-bit FIFO entry {(now()-t0)/1000:.2f} us')
            await c.no_error()
            await c.wr(0x4e, 0x20)
