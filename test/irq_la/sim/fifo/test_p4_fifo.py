import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer


async def cycles(dut, count=1):
    for _ in range(count):
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")


async def drive(dut, **values):
    await FallingEdge(dut.clk)
    for name, value in values.items():
        getattr(dut, name).value = value
    await Timer(1, unit="ns")


def rx_word(data, meta=0):
    return (data << 7) | (meta & 0x7F)


@cocotb.test()
async def atomic_rx_commit_and_rollback(dut):
    dut.rst_n.value = 0
    for name in (
        "flush_tx", "flush_rx", "tx_push", "tx_wdata", "tx_pop", "rx_push",
        "rx_wdata", "rx_pop", "rx_mark", "rx_commit", "rx_rollback", "mem_rdata",
    ):
        getattr(dut, name).value = 0
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await cycles(dut, 3)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await cycles(dut, 2)

    first = rx_word(0x12345678, 0x41)
    second = rx_word(0x89ABCDEF, 0x03)
    published = rx_word(0x0BADF00D, 0x42)

    await drive(dut, rx_mark=1, rx_push=1, rx_wdata=first)
    await cycles(dut)
    assert int(dut.rx_pending.value) == 1
    assert int(dut.rx_empty.value) == 1
    assert int(dut.rx_count.value) == 0

    await drive(dut, rx_mark=0, rx_push=0, rx_rollback=1)
    await cycles(dut)
    assert int(dut.rx_pending.value) == 0
    assert int(dut.rx_empty.value) == 1
    assert int(dut.rx_count.value) == 0

    await drive(dut, rx_rollback=0, rx_mark=1, rx_push=1, rx_wdata=first)
    await cycles(dut)
    await drive(dut, rx_mark=0, rx_push=1, rx_wdata=second)
    await cycles(dut)
    assert int(dut.rx_pending.value) == 1
    assert int(dut.rx_empty.value) == 1
    assert int(dut.rx_count.value) == 0

    await drive(dut, rx_push=0, rx_commit=1)
    await cycles(dut)
    assert int(dut.rx_pending.value) == 0
    assert int(dut.rx_count.value) == 2
    assert int(dut.rx_head.value) == first

    await drive(dut, rx_commit=0, rx_pop=1)
    await cycles(dut)
    assert int(dut.rx_count.value) == 1
    assert int(dut.rx_head.value) == second


@cocotb.test()
async def atomic_rx_capacity_commit_and_order(dut):
    dut.rst_n.value = 0
    for name in (
        "flush_tx", "flush_rx", "tx_push", "tx_wdata", "tx_pop", "rx_push",
        "rx_wdata", "rx_pop", "rx_mark", "rx_commit", "rx_rollback", "mem_rdata",
    ):
        getattr(dut, name).value = 0
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    await cycles(dut, 3)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await cycles(dut, 2)

    entries = [rx_word(index * 0x11111111, index) for index in range(1, 5)]
    for index, entry in enumerate(entries):
        await drive(dut, rx_mark=int(index == 0), rx_push=1, rx_wdata=entry)
        await cycles(dut)
    assert int(dut.rx_pending.value) == 1
    assert int(dut.rx_capacity_full.value) == 1
    assert int(dut.rx_count.value) == 0

    await drive(dut, rx_push=0, rx_mark=0, rx_commit=1)
    await cycles(dut)
    assert int(dut.rx_pending.value) == 0
    assert int(dut.rx_count.value) == 4
    assert int(dut.rx_full.value) == 1
    assert int(dut.rx_head.value) == entries[0]

    await drive(dut, rx_commit=0, rx_push=1, rx_wdata=rx_word(0xFFFFFFFF, 0x7F))
    await cycles(dut)
    assert int(dut.rx_count.value) == 4

    for entry in entries:
        assert int(dut.rx_head.value) == entry
        await drive(dut, rx_push=0, rx_pop=1)
        await cycles(dut)
    await drive(dut, rx_pop=0)
    assert int(dut.rx_empty.value) == 1