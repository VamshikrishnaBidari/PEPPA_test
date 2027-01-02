"""Shared SPI host driver and engine programs."""
from cocotb.clock import Clock
from cocotb.triggers import Timer

CLK_NS = 25          # 40 MHz
UART_DIV = 348       # ~115200 baud at 1 tick per bit

async def ns(t):
    await Timer(t, unit='ns')

def pad_program(words):
    return words + [0x0000] * (32 - len(words))       # 0x0000 = jump to 0

# pull; start bit; 8 data bits; stop bit; 2 idle ticks
UART_TX = pad_program([0x0428, 0x0700, 0x03e8, 0x0701, 0x47c0])
# wait start (+5 ticks = mid bit0); 8 bits, 4 ticks each; wait stop; push
UART_RX = pad_program([0xA100, 0x62e8, 0x0120, 0x04a0])

class Chip:
    def __init__(self, dut, half=250):
        self.d, self.half = dut, half

    async def start(self):
        import cocotb
        cocotb.start_soon(Clock(self.d.clk, CLK_NS, unit='ns').start())
        await self.reset()

    async def reset(self):
        d = self.d
        d.ena.value, d.rst_n.value, d.ui_in.value = 1, 0, 1
        d.loop01.value, d.loop10.value = 0, 0
        await ns(500)
        d.rst_n.value = 1
        await ns(500)

    async def xfer(self, addr, words=(), n=0, read=False, fixed=False, eng=0, quad=False, cut=None):
        """One CS-low frame. cut=N aborts after N data bits."""
        d, h = self.d, self.half
        count = n if read else len(words)
        mode = 1 if fixed else (2 if count > 1 else 0)
        hdr = (int(read) << 31) | (addr << 24) | (mode << 22) | (int(quad) << 21) | (eng << 20) | (count - 1)
        d.ui_in.value = 0
        await ns(max(h, 100))

        async def bit(v):                      # single-wire clock, returns MISO
            d.ui_in.value = v << 2
            await ns(h)
            q = (int(d.uo_out.value) >> 3) & 1
            d.ui_in.value = (v << 2) | 2
            await ns(h)
            return q

        async def nib(v):                      # quad clock, returns 4 bits
            d.ui_in.value = v << 3
            await ns(h)
            q = int(d.uo_out.value) >> 4
            d.ui_in.value = (v << 3) | 2
            await ns(h)
            return q

        for i in range(31, -1, -1):
            await bit((hdr >> i) & 1)
        if read:
            for _ in range(8):
                await bit(0)
        out, sent = [], 0
        width = 4 if quad else 1
        for w in (range(count) if read else words):
            value, got = (0 if read else w), 0
            for i in range(16 - width, -1, -width):
                if cut is not None and sent >= cut:
                    break
                v = (value >> i) & ((1 << width) - 1)
                got = (got << width) | await (nib(v) if quad else bit(v))
                sent += width
            out.append(got)
        d.ui_in.value = 0
        await ns(h)
        d.ui_in.value = 1
        await ns(max(h, 200))
        return out

    async def wr(self, addr, *words, **kw):
        await self.xfer(addr, list(words), **kw)

    async def rd(self, addr, n=1, **kw):
        return await self.xfer(addr, n=n, read=True, **kw)

    async def rd1(self, addr, **kw):
        return (await self.rd(addr, **kw))[0]

    async def no_error(self, eng=0):
        err = await self.rd1(0x4d, eng=eng)
        assert err == 0, f'engine {eng} bridge error code {err}'

    async def setup(self, eng, program, div, mask):
        """Load program, LSB-first 8-bit link, GPIO mask; leaves engine disabled."""
        await self.wr(0, *program, eng=eng)
        assert await self.rd(0, 32, eng=eng) == program, f'engine {eng} IMEM readback'
        await self.wr(0x4a, mask, eng=eng)
        await self.wr(0x5d, 0x201, eng=eng)
        await self.wr(0x5e, div, eng=eng)
        await self.wr(0x60, 4, eng=eng)
        await self.wr(0x64, 31 << 5, eng=eng)       # wrap 0..31
        await self.wr(0x65, mask << 6, eng=eng)
        await self.no_error(eng)

    async def run(self, eng):
        await self.wr(0x48, 1, eng=eng)
        await self.wr(0x4e, 1, eng=eng)

    async def push_tx(self, eng, values, **kw):
        words = [x for v in values for x in (v & 0xffff, v >> 16)]
        await self.wr(0x44, *words, fixed=True, eng=eng, **kw)

    async def pop_rx(self, eng, n, **kw):
        w = await self.rd(0x40, 3 * n, fixed=True, eng=eng, **kw)
        return [(w[i] | (w[i+1] << 16), w[i+2]) for i in range(0, len(w), 3)]

def rx_byte(word32):
    """LSB-first 8-bit reception lands in the top byte of the ISR."""
    return word32 >> 24

async def uart_decode(dut, pin, count, bit_ns):
    """Independent monitor: decode `count` bytes from pad `pin`."""
    from cocotb.triggers import Timer
    level = lambda: (int(dut.pad.value) >> pin) & 1
    out = []
    for _ in range(count):
        while level():
            await Timer(CLK_NS, unit='ns')
        await ns(bit_ns * 3 // 2)
        v = 0
        for i in range(8):
            v |= level() << i
            await ns(bit_ns)
        assert level() == 1, 'framing error: stop bit low'
        out.append(v)
    return out
