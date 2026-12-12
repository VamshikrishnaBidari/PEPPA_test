"""Pin-level smoke test, usable in the template RTL and gate-level jobs."""
import cocotb
from cocotb.triggers import Timer

@cocotb.test()
async def test_trial(dut):
    dut.clk.value = 0
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    async def tick():
        await Timer(50, unit="ns")
        dut.clk.value = 1
        await Timer(50, unit="ns")
        dut.clk.value = 0
        await Timer(50, unit="ns")
    for _ in range(4):
        await tick()
    dut.rst_n.value = 1
    await tick()
    async def put(addr, value):
        dut.ui_in.value = addr
        dut.uio_in.value = 0x10
        await tick()
        dut.ui_in.value = value
        dut.uio_in.value = 0x20
        await tick()
        dut.uio_in.value = 0
    async def issue():
        dut.uio_in.value = 0x40
        await tick()
        dut.uio_in.value = 0
        await tick()
    async def get(addr):
        dut.ui_in.value = addr
        await tick()  # sampled readback at this rising edge
        return int(dut.uo_out.value)
    assert (await get(0)) & 3 == 3  # CSR and IMEM ready.
    await put(0, 18)  # Frame seed low half (writable arbitrary 16 bits).
    await put(1, 18)
    await put(2, 0x5A)
    await put(3, 0xA6)
    await put(7, 1)
    await issue()
    assert await get(4) == 0x5A
    assert await get(5) == 0xA6
    await put(4, 15)
    await put(5, 0xA5)
    await put(6, 0x5A)
    await put(7, 2)
    await issue()
    assert await get(6) == 0xA5
    assert await get(7) == 0x5A
    assert int(dut.uio_oe.value) == 0

    # Real descriptor prepare/launch test on the same public pin adapter.
    # Test the new variable-descriptor contract without hierarchical signals.
    async def csr_write(addr, value):
        await put(0, addr)
        await put(2, value & 255)
        await put(3, value >> 8)
        await put(7, 1)
        await issue()
    async def imem_write(addr, value):
        await put(4, addr)
        await put(5, value & 255)
        await put(6, value >> 8)
        await put(7, 2)
        await issue()
    await csr_write(13, 5)  # LSB-first, RX autopush
    await csr_write(14, 4)
    await csr_write(16, 3)  # variable descriptor, gated RX
    await imem_write(0, 0x0780)  # SET MODE, 0 (frozen raw_rx.hex)
    await imem_write(1, 0x0200)  # IN PINS.STREAM
    await put(20, 1)
    await put(21, 1)
    await put(8, 1)  # descriptor length = 1; other fields reset to zero
    await put(7, 0xC0)
    await issue()  # arm engine
    await put(7, 0x88)
    for _ in range(24):
        await tick()  # reach STREAM with no offered descriptor
    assert not (await get(0)) & 0x38  # no ready, busy, or RX start ready
    dut.ui_in.value = 0  # keep status page selected through the handshake
    dut.uio_in.value = 0x40  # valid held independently of ready
    for _ in range(24):
        await tick()
        flags = int(dut.uo_out.value)
        if flags & 8:
            # Readback reflects the state BEFORE this edge. Ready and valid
            # were high at this edge, so the descriptor has been consumed.
            assert not flags & 0x30
            break
    else:
        raise AssertionError('descriptor preparation timeout')
    dut.uio_in.value = 0  # no extra offered edge after acceptance
    assert (await get(0)) & 0x38 == 0x30
    await put(7, 0x90)  # RX-start event; retain engine enable
    await issue()
    for _ in range(32):
        await tick()
        if (await get(0)) & 0x80:
            break
    else:
        raise AssertionError('RX frame result timeout')
    assert await get(2) == 0
    assert await get(8) == 1 and await get(9) == 0

    # Disabling pad ownership is immediate; readback and engine enable are
    # clocked. Allow a clean idle edge after reselection before commands.
    dut.ena.value = 0
    await Timer(1, unit="ns")
    assert int(dut.uio_oe.value) == 0
    await tick()
    await tick()
    assert int(dut.uo_out.value) == 0
    dut.ena.value = 1
    await tick()
    await get(0)
