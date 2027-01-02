"""Assembler for the Phase 4 ISA, encodings taken from decoder_v4.v / isa_extension_v4.v."""
import re

class AsmError(ValueError):
    pass

COND = {'': 0, '!x': 1, 'x--': 2, '!y': 3, 'y--': 4, 'x!=y': 5, 'pin': 6, '!osre': 7}
WAIT = {'low': 0, 'high': 1, 'fall': 2, 'rise': 3, 'irq': 4}
IN_SRC = {'pins': 0, 'x': 1, 'y': 2, 'null': 3, 'isr': 4, 'pins.rpt': 7}
OUT_DST = {'pins': 0, 'pindirs': 1, 'x': 2, 'y': 3, 'pc': 4, 'null': 5, 'isr': 6, 'pins.rpt': 7}
MOV_DST = {'pins': 0, 'x': 1, 'y': 2, 'pc': 3, 'isr': 4, 'osr': 5, 'crc': 6, 'pindirs': 7}
MOV_SRC = {'pins': 0, 'x': 1, 'y': 2, 'null': 3, 'isr': 4, 'osr': 5, 'crc': 6, 'status': 7}
SET_DST = {'pins': 0, 'pindirs': 1, 'x': 2, 'y': 3, 'mode': 4}
IRQ = {'set': 0, 'wait': 1, 'clear': 2}
JMP_SELF_NOP = 0x07C0        # SET 6: reserved, no effect

def _num(t, lo, hi):
    try:
        v = int(t, 0)
    except ValueError:
        raise AsmError(f'not a number: {t!r}')
    if not lo <= v <= hi:
        raise AsmError(f'{v} outside {lo}..{hi}')
    return v

def _key(table, t):
    if t not in table:
        raise AsmError(f'unknown operand {t!r} (one of {", ".join(k for k in table if k)})')
    return table[t]

def _encode(op, a, labels):
    n = len(a)
    def need(k):
        if n != k:
            raise AsmError(f'{op} takes {k} operand(s)')
    if op == 'nop':
        need(0); return 7, 6, 0
    if op == 'jmp':
        if n not in (1, 2):
            raise AsmError('jmp [cond,] target')
        t = a[-1]
        return 0, _key(COND, a[0] if n == 2 else ''), labels[t] if t in labels else _num(t, 0, 31)
    if op == 'wait':
        if n == 1:
            a = a[0].split(); n = len(a)
        need(2); e = _key(WAIT, a[0]); return 1, e, _num(a[1], 0, 7 if e == 4 else 3)
    if op in ('in', 'out'):
        need(2)
        dst = _key(IN_SRC if op == 'in' else OUT_DST, a[0])
        cnt = _num(a[1], 1, 32)
        if a[0] in ('pins', 'pindirs') and cnt != 1:
            raise AsmError(f'{op.upper()} {a[0].upper()} shifts one bit; use .RPT for more')
        return (2 if op == 'in' else 3), dst, cnt & 31
    if op in ('push', 'pull'):
        words = a[0].split() if n else []
        block = 'noblock' not in words
        iff = ('iffull' if op == 'push' else 'ifempty') in words
        if iff and not block:
            raise AsmError('ifempty/iffull is only supported with block')
        sub = (4 if op == 'push' else 0) + int(block) + 2 * int(iff)
        return 4, sub, (_num(a[1], 1, 32) & 31) if n > 1 else 0
    if op == 'mov':
        need(2)
        m = re.match(r'^(~|::|bswap\s+)?(\w+)$', a[1])
        if not m:
            raise AsmError(f'bad MOV source {a[1]!r}')
        mop = {None: 0, '~': 1, '::': 2}.get(m[1], 3)
        return 5, _key(MOV_DST, a[0]), mop << 3 | _key(MOV_SRC, m[2])
    if op == 'irq':
        if n == 1:
            words = a[0].split()
            mode = _key(IRQ, words[0]) if len(words) == 2 else 0
            return 6, mode, _num(words[-1], 0, 7)
        raise AsmError('irq [set|wait|clear] n')
    if op == 'set':
        need(2); d = _key(SET_DST, a[0])
        return 7, d, _num(a[1], 0, 1 if d < 2 else 31)
    raise AsmError(f'unknown instruction {op!r}')

def assemble(text, name='<asm>'):
    """Return 32 words. Unused slots are jumps-to-self."""
    lines, labels = [], {}
    for no, raw in enumerate(text.splitlines(), 1):
        s = raw.split(';')[0].strip().lower()
        m = re.match(r'^(\w+):\s*(.*)$', s)
        if m:
            labels[m[1]] = len(lines); s = m[2]
        if s and not s.startswith('.program'):
            lines.append((no, s))
    if len(lines) > 32:
        raise AsmError(f'{name}: {len(lines)} words, limit is 32')
    out = []
    for no, s in lines:
        try:
            if s.startswith('.word'):
                out.append(_num(s.split()[1], 0, 0xFFFF)); continue
            delay = side = 0
            m = re.search(r'\[(\w+)\]', s)
            if m:
                delay = _num(m[1], 0, 7); s = s[:m.start()] + s[m.end():]
            m = re.search(r'\bside\s+([01])\b', s)
            if m:
                side = 2 | int(m[1]); s = s[:m.start()] + s[m.end():]
            op, _, rest = s.strip().partition(' ')
            opc, sub, arg = _encode(op, [x.strip() for x in rest.split(',') if x.strip()], labels)
            out.append(delay << 13 | side << 11 | opc << 8 | sub << 5 | arg)
        except AsmError as e:
            raise AsmError(f'{name}:{no}: {e}')
    used = len(out)
    out += [i for i in range(used, 32)]          # JMP i (to itself)
    return out, used
