"""Module-to-module wiring: host <-> registers <-> engines <-> FIFO <-> pads <-> IRQ."""
import random
import cocotb
from cocotb.triggers import with_timeout
from common import *

async def new(dut):
    c = Chip(dut)
    await c.start()
    return c

@cocotb.test()
async def reset_is_safe(dut):
    c = await new(dut)
    assert int(dut.uio_oe.value) == 0 and int(dut.uo_out.value) == 0
    for e in (0, 1):
        assert await c.rd1(0x4f, eng=e) == 0x0402
        await c.no_error(e)

@cocotb.test()
async def engines_have_separate_registers(dut):
    c = await new(dut)
    prog = [[random.getrandbits(16) for _ in range(32)] for _ in range(2)]
    for e in (0, 1):
        await c.wr(0, *prog[e], eng=e)
        await c.wr(0x4a, 0x3 << e, eng=e)
        await c.wr(0x66, *[100*e + i for i in range(6)], eng=e)
    for e in (0, 1):
        assert await c.rd(0, 32, eng=e) == prog[e]
        assert await c.rd1(0x4a, eng=e) == 0x3 << e
        assert await c.rd(0x66, 6, eng=e) == [100*e + i for i in range(6)]
        await c.no_error(e)

async def uart_tx(dut, eng):
    c = await new(dut)
    data = [0x00, 0xff, 0x55, 0xaa, 0xa6]
    await c.setup(eng, UART_TX, UART_DIV, 1)
    await c.push_tx(eng, data)
    mon = cocotb.start_soon(uart_decode(dut, 4*eng, len(data), UART_DIV*CLK_NS))
    await c.run(eng)
    assert await with_timeout(mon, 2, 'ms') == data
    other = (int(dut.uio_oe.value) >> (0 if eng else 4)) & 0xf
    assert other == 0, 'idle engine is driving pads'
    assert await c.rd1(0x4b, eng=eng) == 0
    await c.wr(0x48, 0, eng=eng)
    assert int(dut.uio_oe.value) == 0, 'disable did not release pads'

@cocotb.test()
async def engine0_uart_tx(dut):
    await uart_tx(dut, 0)

@cocotb.test()
async def engine1_uart_tx(dut):
    await uart_tx(dut, 1)

async def link(dut, src, data):
    """host -> src TX FIFO -> src engine -> wire -> dst engine -> dst RX FIFO -> host"""
    c = await new(dut)
    dst = 1 - src
    (dut.loop01 if src == 0 else dut.loop10).value = 1
    await c.setup(src, UART_TX, UART_DIV, 1)
    await c.setup(dst, UART_RX, UART_DIV // 4, 0)
    await c.run(dst)
    await c.push_tx(src, data)
    await c.run(src)
    await ns((len(data) * 15 + 4) * UART_DIV * CLK_NS)
    assert await c.rd1(0x4c, eng=dst) == len(data)
    got = await c.pop_rx(dst, len(data))
    assert [rx_byte(w) for w, _ in got] == data, [hex(w) for w, _ in got]
    for e in (0, 1):
        await c.no_error(e)

@cocotb.test()
async def engine0_to_engine1(dut):
    await link(dut, 0, [0x01, 0x80, 0x00, 0xff, 0x3c, 0xc3])

@cocotb.test()
async def engine1_to_engine0(dut):
    await link(dut, 1, [0x01, 0x80, 0x00, 0xff, 0x3c, 0xc3])

@cocotb.test()
async def both_engines_transmit_together(dut):
    c = await new(dut)
    data = [[random.randrange(256) for _ in range(6)] for _ in range(2)]
    mons = []
    for e in (0, 1):
        await c.setup(e, UART_TX, UART_DIV, 1)
        await c.push_tx(e, data[e])
        mons.append(cocotb.start_soon(uart_decode(dut, 4*e, 6, UART_DIV*CLK_NS)))
        await c.wr(0x48, 1, eng=e)
    await c.wr(0x72, 1)                               # sync start
    for e in (0, 1):
        assert await with_timeout(mons[e], 3, 'ms') == data[e]
    await c.wr(0x72, 2)                               # sync stop
    assert int(dut.uio_oe.value) == 0

@cocotb.test()
async def irq_routing_per_engine(dut):
    c = await new(dut)
    for e in (0, 1):
        await c.wr(0x21, 0x4000, eng=e)               # unmask bridge-error cause
    for e in (1, 0):
        await c.wr(0x70 + 3, 0, eng=e)                # unmapped address -> error
        await ns(500)
        out = int(dut.uo_out.value)
        assert (out >> 1) & 1, 'IRQ_ANY not set'
        assert (out >> 2) & 1 == e, 'IRQ1 pin wrong'
        assert await c.rd1(0x4d, eng=e) == 2
        assert await c.rd1(0x4d, eng=1-e) == 0, 'error leaked to other engine'
        await c.wr(0x4d, 1, eng=e)
        await c.wr(0x23, 0x4000, eng=e)
        await ns(500)
        assert (int(dut.uo_out.value) >> 1) & 1 == 0, 'IRQ did not clear'

@cocotb.test()
async def reset_and_deselect_mid_transmission(dut):
    c = await new(dut)
    for signal in (dut.rst_n, dut.ena):
        await c.reset()
        await c.setup(0, UART_TX, UART_DIV, 1)
        await c.push_tx(0, [0x55] * 8)
        await c.run(0)
        await ns(3 * UART_DIV * CLK_NS)
        signal.value = 0
        await ns(10)
        assert int(dut.uio_oe.value) == 0, 'pads not released immediately'
        await ns(500)
        signal.value = 1
        await ns(500)
        assert await c.rd1(0x4b) == 0, 'TX FIFO survived reset'
        assert await c.rd1(0x48) == 0

@cocotb.test()
async def read_only_global_write_is_reported(dut):
    """BUG-005: writing the ID register (0x4F) must set LAST_ERR=2 and raise the IRQ."""
    c = await new(dut)
    for e in (0, 1):
        await c.wr(0x21, 0x4000, eng=e)
    for e in (0, 1):
        await c.wr(0x4f, 0x1234, eng=e)
        await ns(500)
        assert await c.rd1(0x4d, eng=e) == 2, f'engine {e}: no error latched'
        assert await c.rd1(0x4d, eng=1-e) == 0, 'error leaked to other engine'
        assert (int(dut.uo_out.value) >> 1) & 1, 'IRQ not raised'
        assert await c.rd1(0x4f, eng=e) == 0x0402, 'ID changed'
        await c.wr(0x4d, 1, eng=e)
        await c.wr(0x23, 0x4000, eng=e)
        await c.wr(0x72, 0, eng=e)                    # legal global write: no error
        await c.no_error(e)
