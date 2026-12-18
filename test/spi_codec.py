"""Encode one complete CS-low SPI transaction."""
from struct import pack, unpack

def header(addr, n, read=False, fixed=False):
    if not 0 <= addr <= 127 or not 1 <= n <= 65536:
        raise ValueError('invalid address or word count')
    if fixed:
        if addr != (0x40 if read else 0x44) or n % (3 if read else 2):
            raise ValueError('fixed mode requires complete RX triples or TX pairs')
    elif addr + n > 128:
        raise ValueError('address wrap')
    mode = 1 if fixed else (2 if n > 1 else 0)
    return pack('>BBH', addr | (0x80 if read else 0), mode << 6, n - 1)

def write_frame(addr, words, fixed=False):
    words = tuple(words)
    if any(not 0 <= w <= 0xffff for w in words):
        raise ValueError('invalid 16-bit word')
    return header(addr, len(words), False, fixed) + pack('>%dH' % len(words), *words)

def read_frame(addr, n=1, fixed=False):
    return header(addr, n, True, fixed) + bytes(1 + 2*n)

def unpack_read(response, n):
    if len(response) != 5 + 2*n:
        raise ValueError('short or overlong SPI response')
    return list(unpack('>%dH' % n, response[5:]))
