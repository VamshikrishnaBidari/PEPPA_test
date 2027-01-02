"""Reads/writes and data consistency through the real SPI pins."""
import random
import cocotb
from common import *

async def new(dut):
    c = Chip(dut)
    await c.start()
    return c

@cocotb.test()
async def random_memory_traffic(dut):
    """Random single/burst, 1-bit/quad IMEM accesses on both engines vs a model."""
    c = await new(dut)
    model = [[0]*32, [0]*32]
    for e in (0, 1):
        await c.wr(0, *model[e], eng=e)
    for i in range(150):
        e, quad = random.randrange(2), random.random() < 0.5
        a = random.randrange(32)
        n = random.randint(1, 32 - a)
        if random.random() < 0.5:
            w = [random.getrandbits(16) for _ in range(n)]
            await c.wr(a, *w, eng=e, quad=quad)
            model[e][a:a+n] = w
        else:
            got = await c.rd(a, n, eng=e, quad=quad)
            assert got == model[e][a:a+n], f'op {i}: eng{e} addr {a} len {n} quad {quad}'
    for e in (0, 1):
        assert await c.rd(0, 32, eng=e) == model[e]
        await c.no_error(e)

@cocotb.test()
async def aborted_write_keeps_completed_words_only(dut):
    c = await new(dut)
    for cut in (1, 15, 17, 31, 33):
        await c.wr(0, 0, 0, 0)
        await c.wr(0, 0x1111, 0x2222, 0x3333, cut=cut)
        want = [0x1111, 0x2222, 0x3333][:cut // 16]
        assert await c.rd(0, 3) == want + [0]*(3-len(want)), f'cut after {cut} bits'
        assert await c.rd1(0x4d) == 3
        await c.wr(0x4d, 1)

@cocotb.test()
async def tx_fifo_full_overflow_flush(dut):
    c = await new(dut)
    for e in (0, 1):
        await c.push_tx(e, [random.getrandbits(32) for _ in range(128)], quad=True)
        await c.no_error(e)
        assert await c.rd1(0x4b, eng=e) == 128
        assert await c.rd1(0x47, eng=e) & 1, 'full flag not set'
        await c.push_tx(e, [0xdeadbeef])
        assert await c.rd1(0x4d, eng=e) == 5, 'overflow not reported'
        assert await c.rd1(0x4b, eng=e) == 128
        await c.wr(0x4d, 1, eng=e)
    await c.wr(0x4e, 0x20, eng=0)                      # flush engine 0 only
    assert await c.rd1(0x4b, eng=0) == 0
    assert await c.rd1(0x4b, eng=1) == 128

@cocotb.test()
async def empty_and_partial_accesses_flagged(dut):
    c = await new(dut)
    await c.xfer(0x40, n=3, read=True, fixed=True)
    assert await c.rd1(0x4d) == 6, 'empty RX read'
    await c.wr(0x4d, 1)
    await c.wr(0x44, 0x1234, 0x5678, fixed=True, cut=16)
    assert await c.rd1(0x4b) == 0, 'half entry was pushed'
    assert await c.rd1(0x4d) == 3
    await c.wr(0x4d, 1)
    await c.push_tx(0, [0xcafef00d])
    await c.no_error()
    assert await c.rd1(0x4b) == 1

@cocotb.test()
async def long_random_end_to_end(dut):
    """40 random bytes each way, host to host, byte for byte."""
    c = await new(dut)
    for src in (0, 1):
        await c.reset()
        dst = 1 - src
        (dut.loop01 if src == 0 else dut.loop10).value = 1
        data = [random.randrange(256) for _ in range(40)]
        await c.setup(src, UART_TX, UART_DIV, 1)
        await c.setup(dst, UART_RX, UART_DIV // 4, 0)
        await c.run(dst)
        await c.push_tx(src, data, quad=True)
        await c.run(src)
        await ns((len(data) * 15 + 4) * UART_DIV * CLK_NS)
        assert await c.rd1(0x4c, eng=dst) == len(data)
        got = []
        while len(got) < len(data):                     # read back in random chunks
            n = min(random.randint(1, 7), len(data) - len(got))
            got += await c.pop_rx(dst, n, quad=random.random() < 0.5)
        assert [rx_byte(w) for w, _ in got] == data
        assert await c.rd1(0x4c, eng=dst) == 0
        await c.no_error(0)
        await c.no_error(1)
