"""Reference model of ISR appends and RX publishing, ported from tb_isr_scoreboard.sv."""
M32 = 0xFFFFFFFF
SET_X, SET_Y, MOV, IN, PUSH = 'setx', 'sety', 'mov', 'in', 'push'

def mov_op(v, op):
    if op == 0: return v
    if op == 1: return ~v & M32
    if op == 2: return int(f'{v:032b}'[::-1], 2)
    return int.from_bytes(v.to_bytes(4, 'little'), 'big')

def enc(opc, sub, arg):
    return opc << 8 | sub << 5 | arg

def random_program(rng):
    """Return (words, link_csr, pin_level, expected[(word, valid_bits)])."""
    lsb, autopush = rng.randrange(2), rng.randrange(8) != 0
    thr = rng.choice([1, 2, 8, 16, 31, 32, rng.randint(1, 32)])
    pin = rng.randrange(2)
    isr = cnt = x = y = 0
    out, words = [], []

    def publish():
        nonlocal isr, cnt
        out.append((isr, cnt)); isr = cnt = 0

    def append(d, n):
        nonlocal isr, cnt
        if autopush and cnt + n > 32:
            publish()
        mask = (1 << n) - 1
        if n == 32: isr = d
        elif lsb:   isr = (isr >> n | (d & mask) << (32 - n)) & M32
        else:       isr = (isr << n | (d & mask)) & M32
        cnt = min(32, cnt + n)
        if autopush and cnt >= thr:
            publish()

    for _ in range(rng.randint(4, 24)):
        r = rng.randrange(100)
        src = lambda s: {1: x, 2: y, 3: 0, 4: isr}[s]
        if r < 12:
            imm, which = rng.randrange(32), rng.randrange(2)
            words.append(enc(7, 2 + which, imm))
            if which: y = imm
            else:     x = imm
        elif r < 30:
            d = 4 if rng.randrange(3) == 0 else rng.randint(1, 2)
            op, s = rng.randrange(4), rng.randint(1, 3 if d == 4 else 4)
            v = mov_op(src(s), op)
            words.append(enc(5, d, op << 3 | s))
            if d == 1:   x = v
            elif d == 2: y = v
            else:        isr, cnt = v, 32
        elif r < 50:
            words.append(enc(2, 0, 1)); append(pin, 1)
        elif r < 86:
            n = 32 if rng.randrange(8) == 0 else rng.randint(1, 31)
            s = rng.randint(1, 3)
            words.append(enc(2, s, n & 31)); append(src(s), n)
        elif cnt:
            words.append(enc(4, 5, 0)); publish()
        if len(out) > 48:           # keep inside the 64-entry RX FIFO
            break
    link = thr << 3 | (4 if autopush else 0) | lsb
    return words, link, pin, out
