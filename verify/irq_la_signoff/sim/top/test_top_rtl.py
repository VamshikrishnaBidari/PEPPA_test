"""RTL-only full-chip white-box checks (uses internal signal Force/Release; not for GLS)."""
import cocotb
from cocotb.clock import Clock
from cocotb.handle import Force, Release
from cocotb.triggers import Timer
from spi_codec import read_frame, unpack_read, write_frame


async def delay(ns):
    await Timer(ns, unit="ns")


class SPI:
    def __init__(self, dut):
        self.d = dut

    async def transfer(self, data):
        self.d.ui_in.value = 1
        await delay(300)
        self.d.ui_in.value = 0
        await delay(300)
        out = []
        for v in data:
            q = 0
            for bit in range(7, -1, -1):
                m = ((v >> bit) & 1) << 2
                self.d.ui_in.value = m
                await delay(250)
                q = (q << 1) | ((int(self.d.uo_out.value) >> 3) & 1)
                self.d.ui_in.value = m | 2
                await delay(250)
            out.append(q)
        self.d.ui_in.value = 0
        await delay(300)
        self.d.ui_in.value = 1
        await delay(300)
        return bytes(out)

    async def write(self, a, *w, fixed=False):
        await self.transfer(write_frame(a, w, fixed))

    async def read(self, a, n=1):
        return unpack_read(await self.transfer(read_frame(a, n)), n)


@cocotb.test()
async def recovery_busy_mux_and_policy_write_gate(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 1
    dut.uio_in.value = 255
    await delay(500)
    dut.rst_n.value = 1
    await delay(500)

    s = SPI(dut)
    assert await s.read(0x24) == [0]
    assert await s.read(0x49) == [0x083C]

    recovery_busy = dut.user_project.recovery_busy
    recovery_hold = dut.user_project.recovery_hold
    recovery_busy.value = Force(1)
    recovery_hold.value = Force(1)
    await delay(100)
    assert await s.read(0x49) == [0xC83C]
    await s.write(0x24, 0x0001)
    assert await s.read(0x24) == [0]

    recovery_busy.value = Release()
    recovery_hold.value = Release()
    await delay(100)
    await s.write(0x24, 0x0001)
    assert await s.read(0x24) == [0x0001]
