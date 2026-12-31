"""Stage S2 unit bench for crc_engine (+ cg_cell) against independent Python CRC model."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, ReadOnly

def ref_crc_step(val, bit_in, poly, width, reflected):
    n = 32 if (width == 0 or width > 32) else width
    mask = (1 << n) - 1
    if reflected:
        fb = bit_in ^ (val & 1)
        nxt = (val >> 1) ^ (poly if fb else 0)
    else:
        fb = bit_in ^ ((val >> (n - 1)) & 1)
        nxt = (val << 1) ^ (poly if fb else 0)
    return nxt & mask

def bytes_to_bits(data, lsb_first):
    bits = []
    for b in data:
        rng = range(8) if lsb_first else range(7, -1, -1)
        for i in rng:
            bits.append((b >> i) & 1)
    return bits

async def reset_dut(dut):
    dut.rst_n.value = 0
    dut.polynomial.value = 0
    dut.width.value = 32
    dut.reflected.value = 0
    dut.residue.value = 0
    dut.seed_en.value = 0
    dut.seed.value = 0
    dut.step_en.value = 0
    dut.bit_in.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.value.value) == 0

async def seed_and_run(dut, poly, width, reflected, seed, residue, bits):
    n = 32 if (width == 0 or width > 32) else width
    mask = (1 << n) - 1
    await FallingEdge(dut.clk)
    dut.polynomial.value = poly
    dut.width.value = width
    dut.reflected.value = int(reflected)
    dut.residue.value = residue
    dut.seed.value = seed
    dut.seed_en.value = 1
    dut.step_en.value = 0
    await RisingEdge(dut.clk)
    ref = seed & mask
    await ReadOnly()
    assert int(dut.value.value) == ref, f"Seed mismatch: got=0x{int(dut.value.value):08x} ref=0x{ref:08x}"

    for idx, b in enumerate(bits):
        await FallingEdge(dut.clk)
        dut.seed_en.value = 0
        dut.step_en.value = 1
        dut.bit_in.value = b
        await RisingEdge(dut.clk)
        ref = ref_crc_step(ref, b, poly, width, reflected)
        await ReadOnly()
        got = int(dut.value.value)
        assert got == ref, f"CRC step {idx} mismatch: got=0x{got:08x} ref=0x{ref:08x}"

    await FallingEdge(dut.clk)
    dut.seed_en.value = 0
    dut.step_en.value = 0
    await RisingEdge(dut.clk)
    await ReadOnly()
    return int(dut.value.value), int(dut.match_ok.value)

@cocotb.test()
async def test_standard_known_vectors(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)
    msg = b"123456789"

    # 1. CRC-32 / ISO-HDLC (Ethernet) + residue check
    val, _ = await seed_and_run(dut, 0xEDB88320, 32, True, 0xFFFFFFFF, 0xDEBB20E3, bytes_to_bits(msg, True))
    crc32 = val ^ 0xFFFFFFFF
    assert crc32 == 0xCBF43926, f"CRC-32 mismatch: 0x{crc32:08x}"
    crc_bytes = crc32.to_bytes(4, "little")
    val_res, match = await seed_and_run(dut, 0xEDB88320, 32, True, 0xFFFFFFFF, 0xDEBB20E3, bytes_to_bits(msg + crc_bytes, True))
    assert val_res == 0xDEBB20E3 and match == 1

    # 2. CRC-16 / CCITT-FALSE + residue 0x0000
    val, _ = await seed_and_run(dut, 0x1021, 16, False, 0xFFFF, 0x0000, bytes_to_bits(msg, False))
    assert val == 0x29B1, f"CRC-16/CCITT-FALSE mismatch: 0x{val:04x}"
    val_res, match = await seed_and_run(dut, 0x1021, 16, False, 0xFFFF, 0x0000, bytes_to_bits(msg + val.to_bytes(2, "big"), False))
    assert val_res == 0x0000 and match == 1

    # 3. CRC-16 / USB + residue 0xB001
    val, _ = await seed_and_run(dut, 0xA001, 16, True, 0xFFFF, 0xB001, bytes_to_bits(msg, True))
    crc16u = val ^ 0xFFFF
    assert crc16u == 0xB4C8, f"CRC-16/USB mismatch: 0x{crc16u:04x}"
    val_res, match = await seed_and_run(dut, 0xA001, 16, True, 0xFFFF, 0xB001, bytes_to_bits(msg + crc16u.to_bytes(2, "little"), True))
    assert val_res == 0xB001 and match == 1

    # 4. CRC-8 / SMBUS
    val, _ = await seed_and_run(dut, 0x07, 8, False, 0x00, 0x00, bytes_to_bits(msg, False))
    assert val == 0xF4, f"CRC-8/SMBUS mismatch: 0x{val:02x}"

    # 5. CRC-5 / USB
    tok_bits = [(0x295 >> i) & 1 for i in range(11)]
    val, _ = await seed_and_run(dut, 0x14, 5, True, 0x1F, 0x06, tok_bits)
    crc5 = val ^ 0x1F
    chk_bits = tok_bits + [(crc5 >> i) & 1 for i in range(5)]
    val_res, match = await seed_and_run(dut, 0x14, 5, True, 0x1F, 0x06, chk_bits)
    assert val_res == 0x06 and match == 1

@cocotb.test()
async def test_edge_cases_and_icg_reset(dut):
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)

    # Zero-length message (seed only, 0 steps)
    val, match = await seed_and_run(dut, 0x1021, 16, False, 0xABCD, 0xABCD, [])
    assert val == 0xABCD and match == 1

    # Coincident seed_en + step_en: seed must win
    await FallingEdge(dut.clk)
    dut.width.value = 16
    dut.polynomial.value = 0x1021
    dut.reflected.value = 0
    dut.seed.value = 0x1234
    dut.seed_en.value = 1
    dut.step_en.value = 1
    dut.bit_in.value = 1
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.value.value) == 0x1234

    # Abort mid-message and back-to-back re-seed
    await FallingEdge(dut.clk)
    dut.seed_en.value = 0
    dut.step_en.value = 1
    dut.bit_in.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.seed.value = 0x55AA
    dut.seed_en.value = 1
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.value.value) == 0x55AA

    # Width=0 and width=33 clamp to 32-bit
    for w in (0, 33):
        val, _ = await seed_and_run(dut, 0xEDB88320, w, True, 0xFFFFFFFF, 0, bytes_to_bits(b"123456789", True))
        assert (val ^ 0xFFFFFFFF) == 0xCBF43926

    # Async reset clears value even when ICG clock is gated off (seed_en=0, step_en=0)
    await FallingEdge(dut.clk)
    dut.seed_en.value = 0
    dut.step_en.value = 0
    dut.rst_n.value = 0
    await RisingEdge(dut.clk)
    await ReadOnly()
    assert int(dut.value.value) == 0
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1

@cocotb.test()
async def test_constrained_random_crc(dut):
    SEED = 0x52C0C1
    rng = random.Random(SEED)
    cocotb.log.info(f"Running constrained-random CRC test with seed=0x{SEED:x}")
    cocotb.start_soon(Clock(dut.clk, 25, unit="ns").start())
    await reset_dut(dut)
    ref = 0
    for cyc in range(500):
        w = rng.choice([0, 1, 5, 7, 8, 12, 16, 24, 31, 32, 33])
        poly = rng.getrandbits(32)
        refl = rng.randint(0, 1)
        sd = rng.getrandbits(32)
        res = rng.getrandbits(32)
        seed_en = 1 if (cyc == 0 or rng.random() < 0.15) else 0
        step_en = 1 if rng.random() < 0.65 else 0
        bit_in = rng.randint(0, 1)

        await FallingEdge(dut.clk)
        dut.width.value = w
        dut.polynomial.value = poly
        dut.reflected.value = refl
        dut.seed.value = sd
        dut.residue.value = res
        dut.seed_en.value = seed_en
        dut.step_en.value = step_en
        dut.bit_in.value = bit_in

        n = 32 if (w == 0 or w > 32) else w
        mask = (1 << n) - 1
        if seed_en:
            ref = sd & mask
        elif step_en:
            ref = ref_crc_step(ref, bit_in, poly, w, bool(refl))

        await RisingEdge(dut.clk)
        await ReadOnly()
        got = int(dut.value.value)
        got_m = int(dut.match_ok.value)
        exp_m = 1 if ((ref & mask) == (res & mask)) else 0
        assert got == ref, f"cyc={cyc}: val got=0x{got:08x} ref=0x{ref:08x}"
        assert got_m == exp_m, f"cyc={cyc}: match_ok got={got_m} exp={exp_m}"
