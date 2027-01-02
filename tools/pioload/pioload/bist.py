"""Built-in test. The laptop judges; the board only runs frames, drives and captures pads."""
import random, time, zlib
from . import chip as R
from .asm import assemble
from .chip import ChipError
from .link import LinkError, Watchdog
from .model import random_program
from .spi_codec import header, write_frame

WATCHDOG_S = 60
M32 = 0xFFFFFFFF

class Fail(Exception):
    pass

def expect(what, got, want):
    if got != want:
        f = lambda v: f'{v:#x}' if isinstance(v, int) else v
        raise Fail(f'{what}: expected {f(want)}, got {f(got)}')

# ---- helpers ------------------------------------------------------------
def boot(c, src, link=0, pads=0, csrs=(), go=True):
    c.reset()
    words = assemble(src)[0] if isinstance(src, str) else list(src) + list(range(len(src), 32))
    c.load(words)
    c.csr(R.LINK, link)
    for n, v in csrs:
        c.csr(n, v)
    if pads:
        c.write(R.PADS, pads)
    if go:
        c.go()

def entries(c, n):
    expect('RX entry count', c.wait_rx(n), n)
    return c.rx_pop(n) if n else []

def symbols(cap, bit, start_hint, nbits, spb):
    """Find an alignment in the captured pad trace that reproduces nbits, sampling mid-symbol."""
    line = [s >> bit & 1 for s in cap]
    for s in range(len(line) - nbits * spb):
        if all(line[s + spb * i + spb // 2] == b for i, b in enumerate(start_hint)):
            return True
    return False

def capture_start(c, ncap, div=1, start=R.START):
    return c.run_frame(write_frame(R.CMD, [start]), ncap=ncap, div=div)[2]

# ---- link and registers -------------------------------------------------
def t_id(c, ctx):
    c.reset(); c.check_id()

def t_defaults(c, ctx):
    c.reset()
    for a, name in ((R.ENABLE, 'enable'), (R.PADS, 'pad masks'), (R.TX_COUNT, 'TX count'),
                    (R.RX_COUNT, 'RX count'), (R.ERROR, 'error')):
        expect(name, c.reg(a), 0)
    expect('pads released, IRQ low', c.pins(), (0xF, 0))

def t_imem(c, ctx):
    c.reset()
    pats = [[0] * 32, [0xFFFF] * 32, [0xAAAA] * 32, [0x5555] * 32, [(i << 8 | 0xFF ^ i) for i in range(32)]]
    pats += [[1 << (i + k) % 16 for i in range(32)] for k in (0, 8)]
    pats += [[ctx.rng.randrange(65536) for _ in range(32)] for _ in range(ctx.n(4, 200))]
    for k, p in enumerate(pats):
        c.load(p)
        expect(f'instruction memory, pattern {k}', c.read(R.IMEM, 32), p)

def t_csr(c, ctx):
    c.reset()
    masks = {R.DIV_FRAC: 0xFFFF, 17: 0xFFFF, 18: 0xFFFF, 19: 0xFFFF, 0: 0xFFFF, 6: 0xFFFF, R.ROUTE: 0x3FF, R.LINK: 0x3FF}
    for _ in range(ctx.n(2, 50)):
        for n, m in masks.items():
            v = ctx.rng.randrange(65536) & m
            c.csr(n, v)
            expect(f'CSR {n}', c.reg(R.CSR + n), v)
    expect('error flags', c.error(), 0)

def t_bursts(c, ctx):
    c.reset()
    for n in (1, 2, 3, 15, 16, 31, 32):
        a = ctx.rng.randrange(33 - n)
        w = [ctx.rng.randrange(65536) for _ in range(n)]
        c.write(a, *w)
        expect(f'burst of {n}', c.read(a, n), w)

def t_bad_frames(c, ctx):
    c.reset()
    c.write(0, 0x1234)
    c.run_frame(write_frame(0, [0xBEEF])[:-1])
    expect('error after CS abort', c.error(), 3)
    expect('word after CS abort', c.reg(0), 0x1234)
    bad = bytearray(write_frame(0, [0])); bad[1] |= 1
    c.run_frame(bytes(bad))
    expect('error for reserved header bits', c.error(), 2)
    c.run_frame(header(R.TX_FIXED, 2, fixed=True) + b'\x11\x22')
    expect('error for half a FIFO entry', c.error(), 3)
    expect('TX count after half entry', c.reg(R.TX_COUNT), 0)
    c.write(R.BAD_ADDR, 1)
    expect('error for bad address', c.error(), 2)

# ---- FIFO and SRAM ------------------------------------------------------
def t_tx_capacity(c, ctx):
    c.reset()
    c.tx_push(list(range(R.TX_DEPTH)))
    expect('TX count', c.reg(R.TX_COUNT), R.TX_DEPTH)
    c.tx_push([1])
    expect('error on push past full', c.error(), 5)
    expect('TX count after overflow', c.reg(R.TX_COUNT), R.TX_DEPTH)
    c.write(R.CMD, R.FLUSH_TX)
    expect('TX count after flush', c.reg(R.TX_COUNT), 0)

LOOPBACK = 'l:\n pull block, 32\n out isr, 32\n push block\n jmp l'

def t_sram(c, ctx):
    pats = [lambda i: 0, lambda i: M32, lambda i: 0xAAAAAAAA, lambda i: 0x55555555,
            lambda i: 1 << i % 32, lambda i: M32 ^ 1 << i % 32, lambda i: (i * 0x01000193 ^ 0x5A5A5A5A) & M32,
            lambda i: ctx.rng.getrandbits(32)]
    boot(c, LOOPBACK)
    n = 0
    for k, p in enumerate(pats):          # one RX depth per pass, pointers walk both FIFOs
        data = [p(n + i) for i in range(R.RX_DEPTH)]
        n += R.RX_DEPTH
        c.tx_push(data)
        got = entries(c, R.RX_DEPTH)
        expect(f'FIFO data, pattern {k}', [w for w, _, _ in got], data)
        expect('valid bits', {v for _, v, _ in got}, {32})
    expect('error flags', c.error(), 0)

def t_rx_pressure(c, ctx):
    boot(c, LOOPBACK)
    data = [ctx.rng.getrandbits(32) for _ in range(R.RX_DEPTH + 40)]
    c.tx_push(data)
    expect('RX fills to capacity', c.wait_rx(R.RX_DEPTH), R.RX_DEPTH)
    got = c.rx_pop(R.RX_DEPTH) + entries(c, 40)
    expect('order kept through back-pressure', [w for w, _, _ in got], data)

# ---- instruction engine -------------------------------------------------
def t_mov(c, ctx):
    src = 'set x, 21\n' + ''.join(f'mov isr, {o}x\n push block\n' for o in ('', '~', '::', 'bswap ')) + 'd:\n jmp d'
    boot(c, src)
    expect('MOV operators', [w for w, _, _ in entries(c, 4)], [21, M32 ^ 21, 0xA8000000, 0x15000000])

def t_branches(c, ctx):
    conds = ['', '!x', 'x--', '!y', 'y--', 'x!=y', 'pin', '!osre']
    cases = [(cd, x, y, p, o) for cd in range(8) for x in (0, 2) for y in (0, 2) for p in (0, 1) for o in (0, 1)]
    for cd, x, y, p, o in ctx.rng.sample(cases, ctx.n(24, len(cases))):
        taken = [1, x == 0, x != 0, y == 0, y != 0, x != y, p, o][cd]
        fill = 'mov osr, x' if o else 'nop'
        jmp = f'jmp {conds[cd]}, t' if cd else 'jmp t'
        boot(c, f'set x, {x}\nset y, {y}\n{fill}\n{jmp}\nset y, 1\njmp e\nt:\nset y, 2\ne:\nmov isr, y\npush block\nd:\njmp d',
             go=False)
        c.pins(1, p); c.go()
        got = entries(c, 1)[0][0]
        c.pins(1, 1)
        expect(f'JMP {conds[cd] or "always"} x={x} y={y} pin={p} osr={o}', got, 2 if taken else 1)

def t_computed_jump(c, ctx):
    for target in ctx.rng.sample(range(2, 28), ctx.n(5, 26)):
        words = [7 << 8 | 2 << 5 | target, 5 << 8 | 3 << 5 | 1] + [0x07C0] * 30
        words[target:target + 4] = [7 << 8 | 3 << 5 | 9, 5 << 8 | 4 << 5 | 2, 4 << 8 | 5 << 5, target + 3]
        boot(c, words)
        expect(f'MOV PC to {target}', entries(c, 1)[0][0], 9)

def t_random(c, ctx):
    total = ctx.n(500, 50000)
    for i in range(total):
        seed = ctx.rng.randrange(1 << 30)
        words, link, pin, want = random_program(random.Random(seed))
        boot(c, words, link=link, go=False)
        c.pins(1, pin); c.go()
        got = c.wait_rx(len(want), 0.2)
        data = [(w, v) for w, v, _ in c.rx_pop(min(got, len(want)))] if got and want else []
        if got != len(want) or data != want:
            raise Fail(f'random program seed {seed}: {got} entries {data[:3]}, model says {len(want)} {want[:3]}')
        ctx.tick((i + 1) / total)
    c.pins(1, 1)

def t_divider(c, ctx):
    for d in (2, 5, 17):
        boot(c, 'l:\n set pins, 1\n set pins, 0\n jmp l', link=0x200, pads=1, csrs=[(R.DIV, d)])
        _, _, cap = c.run_frame(ncap=2000)
        runs, n = [], 1
        for a, b in zip(cap, cap[1:]):
            if (a ^ b) & 1:
                runs.append((a & 1, n)); n = 1
            else:
                n += 1
        runs = runs[1:]
        if len(runs) < 4 or any(k != d * (1 if lv else 2) for lv, k in runs):
            raise Fail(f'divider {d}: pulse widths {runs[:4]}')

def t_wait(c, ctx):
    for pin in range(4):
        boot(c, f'wait low {pin}\n set x, {pin + 1}\n mov isr, x\n push block\nd:\n jmp d', go=False)
        c.pins(0xF, 0xF); c.go()
        expect(f'WAIT on pin {pin} holds', c.reg(R.RX_COUNT), 0)
        c.pins(0xF, 0xF ^ 1 << pin)
        expect(f'WAIT on pin {pin} releases', entries(c, 1)[0][0], pin + 1)
    c.pins(0xF, 0xF)

# ---- frame engine -------------------------------------------------------
def frame_tx(c, msg, sym=40):
    body = msg + zlib.crc32(msg).to_bytes(4, 'little')
    nbits = 8 * len(body)
    boot(c, [7 << 8 | 4 << 5 | 1, 0x0300], link=0x0203, pads=1, go=False, csrs=[
        (R.DIV, sym), (R.FRAME_CTL, 5), (R.WRAP, 0x21), (R.ROUTE, 0x50), (6, 0x8320), (7, 0xEDB8),
        (8, 0xFFFF), (9, 0xFFFF), (18, 0xFFFF), (19, 0xFFFF), (12, 0x4000 | 0x40 | 32)])
    c.tx_push([int.from_bytes(msg[i:i + 4], 'little') for i in range(0, len(msg), 4)])
    c.write(R.DESC, nbits, 0, 8 * len(msg), 0xFFFF, 0xFFFF, 0xFFFF)
    c.write(R.CMD, R.SUBMIT)
    c.write(R.ENABLE, 1)
    cap = capture_start(c, 8192)
    expect('frame status', c.reg(R.RESULT), 0x8000)
    expect('frame bit count', c.reg(R.RESULT + 1), nbits)
    want = [b >> k & 1 for b in body for k in range(8)]
    if not symbols(cap, 0, want, nbits, sym):
        raise Fail(f'pad stream does not match {msg!r} + CRC-32')
    crc = c.reg(R.RESULT + 2) | c.reg(R.RESULT + 3) << 16
    expect('CRC register', crc ^ M32, zlib.crc32(msg))

def t_frame_known(c, ctx):
    frame_tx(c, b'123456789')

def t_frame_random(c, ctx):
    for _ in range(ctx.n(4, 100)):
        frame_tx(c, ctx.rng.randbytes(ctx.rng.randint(1, 12)))

def t_frame_rx(c, ctx):
    for level, n in ((1, 96), (0, 33), (1, 64)):
        boot(c, [0x0200], link=0x0005, go=False,
             csrs=[(R.DIV, 40), (R.FRAME_CTL, 7), (R.WRAP, 0), (R.ROUTE, 0x50)])
        c.pins(1, level)
        c.write(R.DESC, n, 0, 0, 0, 0, 0xFFFF); c.write(R.CMD, R.SUBMIT); c.go()
        c.write(R.CMD, R.RX_START)
        got = entries(c, (n + 31) // 32)
        for i, (word, valid, last) in enumerate(got):
            k = min(32, n - 32 * i)
            expect(f'RX frame word {i}', (word, valid, last),
                   ((M32 << (32 - k)) & M32 if level else 0, k, int(i == len(got) - 1)))
        expect('frame status', c.reg(R.RESULT), 0x8000)
    c.pins(1, 1)

# ---- IRQ, recovery, pads ------------------------------------------------
def t_irq_pin(c, ctx):
    c.reset()
    c.write(R.IRQ_MASK, 0x4000)
    expect('IRQ before', c.pins()[1], 0)
    c.write(R.BAD_ADDR, 1)
    expect('IRQ1 pin follows the engine', c.irq1(), c.engine)
    expect('IRQ after a bad access', c.pins()[1], 1)
    c.write(R.IRQ_CLEAR, 0x4000)
    expect('IRQ after clear', c.pins()[1], 0)

def t_abort(c, ctx):
    boot(c, 'set pindirs, 1\n set pins, 0\nd:\n jmp d', link=0x200, pads=1)
    expect('pad driven while running', c.pins()[0] & 1, 0)
    c.write(R.ENABLE, 0)
    expect('pad released on disable', c.pins()[0] & 1, 1)
    c.write(R.CMD, R.RESTART)
    c.write(0, 0x1234)
    expect('memory writable after restart', c.reg(0), 0x1234)
    c.reset()
    expect('pads after reset', c.pins(), (0xF, 0))

def pad_program(c, pin, src, od=0):
    route = pin | pin << 2 | (pin + 1) % 4 << 4 | 1 << pin << 6
    boot(c, src, link=0x200, pads=1 << pin | od << 4, csrs=[(R.FRAME_CTL, 4), (R.WRAP, 0x3E0), (R.ROUTE, route)])

def t_pads(c, ctx):
    for pin in range(4):
        for level in (1, 0):
            pad_program(c, pin, f'set pindirs, 1\n set pins, {level}\nd:\n jmp d')
            expect(f'pad {pin} driving {level}', c.pins()[0], 0xF if level else 0xF ^ 1 << pin)
        pad_program(c, pin, 'set pindirs, 0\nd:\n jmp d')
        expect(f'pad {pin} released follows the board', c.pins(0xF, 0xF ^ 1 << pin)[0], 0xF ^ 1 << pin)
        c.pins(0xF, 0xF)
        pad_program(c, pin, 'set pindirs, 1\n set pins, 1\nd:\n jmp d', od=1 << pin)
        expect(f'pad {pin} open-drain high is released', c.pins(0xF, 0xF ^ 1 << pin)[0], 0xF ^ 1 << pin)
        c.pins(0xF, 0xF)

UART_TX = 'l:\n pull block, 8\n set pins, 0 [7]\n out pins.rpt, 8 [7]\n set pins, 1 [7]\n jmp l'

def t_uart(c, ctx):
    for byte in (0x55, 0xA3, ctx.rng.randrange(256)):
        boot(c, UART_TX, link=0x0241, pads=1, csrs=[(R.DIV, 40)], go=False)
        c.tx_push([byte])
        c.write(R.ENABLE, 1)
        cap = capture_start(c, 8192)
        want = [0] + [byte >> k & 1 for k in range(8)] + [1]
        if not symbols(cap, 0, want, len(want), 320):
            raise Fail(f'UART frame for {byte:#04x} not seen on pad 0')

# ---- both engines -------------------------------------------------------
def both(c, fn):
    keep, out = c.engine, []
    try:
        for c.engine in (0, 1):
            out.append(fn(c.engine))
    finally:
        c.engine = keep
    return out

def t_isolation(c, ctx):
    c.reset()
    progs = [[ctx.rng.randrange(65536) for _ in range(32)] for _ in range(2)]
    both(c, lambda e: c.load(progs[e]))
    expect('each engine keeps its own program', both(c, lambda e: c.read(R.IMEM, 32)), progs)
    both(c, lambda e: c.tx_push([e + 1] * (3 + e)))
    expect('TX counts are separate', both(c, lambda e: c.reg(R.TX_COUNT)), [3, 4])

def t_dual_loopback(c, ctx):
    c.reset()
    words = assemble(LOOPBACK)[0]
    data = [[ctx.rng.getrandbits(32) for _ in range(40)] for _ in range(2)]
    def start(e):
        c.load(words); c.go()
    both(c, start)
    both(c, lambda e: c.tx_push(data[e]))
    expect('both engines share the SRAM without mixing', both(c, lambda e: [w for w, _, _ in entries(c, 40)]), data)
    expect('error flags', both(c, lambda e: c.error()), [0, 0])

# (group, id, function, weight)
TESTS = [
    ('Link', 'T0 chip ID', t_id, 1), ('Link', 'T0 reset state', t_defaults, 1),
    ('Link', 'T1 instruction memory', t_imem, 3), ('Link', 'T1 registers', t_csr, 2),
    ('Link', 'T1 bursts', t_bursts, 1), ('Link', 'T1 bad frames', t_bad_frames, 1),
    ('FIFO', 'T2 TX capacity', t_tx_capacity, 2), ('FIFO', 'T2 SRAM data', t_sram, 6),
    ('FIFO', 'T2 back-pressure', t_rx_pressure, 2),
    ('Engine', 'T3 MOV operators', t_mov, 1), ('Engine', 'T3 branches', t_branches, 4),
    ('Engine', 'T3 computed jumps', t_computed_jump, 1), ('Engine', 'T3 clock divider', t_divider, 1),
    ('Engine', 'T3 wait on pins', t_wait, 1), ('Engine', 'T3 random programs', t_random, 30),
    ('Frames', 'T4 CRC-32 known answer', t_frame_known, 2), ('Frames', 'T4 random TX frames', t_frame_random, 4),
    ('Frames', 'T4 RX frames', t_frame_rx, 2),
    ('IRQ', 'T5 IRQ pin', t_irq_pin, 1), ('IRQ', 'T5 abort and reset', t_abort, 1),
    ('Pads', 'T6 four pads', t_pads, 3), ('Pads', 'T6 UART transmit', t_uart, 2),
]
# run once, after both engines pass through TESTS
DUAL = [('Dual', 'T7 engine isolation', t_isolation, 1), ('Dual', 'T7 shared SRAM loopback', t_dual_loopback, 3)]

class Ctx:
    def __init__(self, seed, full, tick):
        self.rng, self.full, self.tick = random.Random(seed), full, tick

    def n(self, quick, full):
        return full if self.full else quick

def run(chip, seed, full=False, progress=lambda frac, name: None, watchdog=True):
    """Returns a report dict. status is PASS, CHIP FAILED or UNTESTED."""
    plan = [(e, g, f'E{e} {n}', f, w) for e in (0, 1) for g, n, f, w in TESTS]
    plan += [(0, g, n, f, w) for g, n, f, w in DUAL]
    total, done = sum(t[4] for t in plan), 0
    t0 = time.monotonic()
    chip.link.deadline = t0 + 2 * WATCHDOG_S if watchdog else None   # two engines
    results, note, dead = [], '', False
    try:
        for i, (engine, group, name, fn, weight) in enumerate(plan):
            chip.engine = engine
            if dead:
                results.append({'test': name, 'verdict': 'SKIP'}); continue
            tick = lambda f: progress((done + weight * f) / total, name)
            progress(done / total, name)
            fails, runs, detail = 0, 0, ''
            while runs < 3:                     # same seed each time
                ctx = Ctx(seed + i % len(TESTS), full, tick)
                runs += 1
                try:
                    fn(chip, ctx)
                except (Fail, ChipError, ValueError) as e:
                    fails += 1; detail = str(e)
                    results_so_far = {'test': name, 'verdict': 'FAIL', 'detail': detail}
                    try:
                        chip.reset()
                    except Watchdog:
                        results.append(results_so_far); raise
                    continue
                break
            verdict = 'PASS' if not fails else 'FAIL' if fails == runs else 'INTERMITTENT'
            results.append({'test': name, 'verdict': verdict, **({'detail': detail} if fails else {})})
            done += weight
            dead = group == 'Link' and verdict == 'FAIL'
    except Watchdog:
        note = f'watchdog: not finished after {2 * WATCHDOG_S} s'
    except LinkError as e:
        note = f'harness error: {e}'
    finally:
        chip.link.deadline, chip.engine = None, 0
    progress(done / total, 'done')
    bad = any(r['verdict'] in ('FAIL', 'INTERMITTENT') for r in results)
    status = 'CHIP FAILED' if bad else 'UNTESTED' if note else 'PASS'
    return {'status': status, 'note': note, 'seed': seed, 'seconds': round(time.monotonic() - t0, 1),
            'tests': results}
