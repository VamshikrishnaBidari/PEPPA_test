"""Same SPI smoke test against RTL or generated gate netlist."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Timer
from spi_codec import write_frame, read_frame, unpack_read

async def delay(ns): await Timer(ns, unit="ns")

class SPI:
    def __init__(self,dut): self.d=dut
    async def transfer(self, data):
        self.d.ui_in.value=1
        await delay(300)
        self.d.ui_in.value=0
        await delay(300)
        out=[]
        for v in data:
            q=0
            for bit in range(7,-1,-1):
                m=((v>>bit)&1)<<2
                self.d.ui_in.value=m
                await delay(250)
                # Sample settled MISO immediately before external rising edge.
                q=(q<<1)|((int(self.d.uo_out.value)>>3)&1)
                self.d.ui_in.value=m|2
                await delay(250)
            out.append(q)
        self.d.ui_in.value=0
        await delay(300)
        self.d.ui_in.value=1
        await delay(300)
        return bytes(out)
    async def write(self,a,*w,fixed=False):
        await self.transfer(write_frame(a,w,fixed))
    async def read(self,a,n=1):
        return unpack_read(await self.transfer(read_frame(a,n)),n)

@cocotb.test()
async def spi_to_engine(dut):
    cocotb.start_soon(Clock(dut.clk,25,unit="ns").start())
    dut.ena.value=1; dut.rst_n.value=0; dut.ui_in.value=1; dut.uio_in.value=255
    await delay(500); dut.rst_n.value=1; await delay(500)
    assert int(dut.uio_oe.value)==0
    s=SPI(dut)
    assert await s.read(0x4f)==[0x402]
    words=[0x0428,0x0700,0x03e8,0x0701]+[0x07c0]*28
    await s.write(0,*words)
    assert await s.read(0,32)==words
    await s.write(0x4a,1)
    await s.write(0x5d,0x201)
    await s.write(0x5e,348)
    await s.write(0x60,4)
    await s.write(0x64,3<<5)
    await s.write(0x65,0x50)
    await s.write(0x44,0xa6,0,fixed=True)
    assert await s.read(0x4b)==[1]
    await s.write(0x48,1)
    await s.write(0x4e,1)
    await delay(120000)
    assert await s.read(0x4b)==[0]
    assert await s.read(0x4d)==[0]
    await s.write(0x48,0)
    assert int(dut.uio_oe.value)==0
    await s.write(0x4e,2)
    await s.write(0x73,1)
    assert await s.read(0x4d)==[2]
    await s.write(0x21,0x4000)
    assert (int(dut.uo_out.value)>>1)&1
    await s.write(0x23,0x4000)
    assert not (int(dut.uo_out.value)>>1)&1
