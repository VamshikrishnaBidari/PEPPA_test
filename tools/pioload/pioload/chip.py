"""Register-level driver for the Phase 4 chip."""
import struct, time
from .spi_codec import write_frame, read_frame, unpack_read

IMEM, IRQ_MASK, IRQ_CLEAR = 0x00, 0x21, 0x23
RX_FIXED, TX_FIXED, FIFO_STAT, ENABLE, STATUS = 0x40, 0x44, 0x47, 0x48, 0x49
PADS, TX_COUNT, RX_COUNT, ERROR, CMD, ID = 0x4A, 0x4B, 0x4C, 0x4D, 0x4E, 0x4F
CSR, DESC, RESULT = 0x50, 0x66, 0x6C
CHIP_ID = 0x0402
TX_DEPTH, RX_DEPTH = 128, 64        # per engine
BAD_ADDR = 0x7F                      # unmapped
START, RESTART, RX_START, ACK, SUBMIT, FLUSH_TX, FLUSH_RX, PHY_CLEAR = (1 << i for i in range(8))
# native CSR numbers (address = CSR + n)
LINK, DIV, DIV_FRAC, FRAME_CTL, WRAP, ROUTE = 13, 14, 15, 16, 20, 21

class ChipError(RuntimeError):
    pass

class Chip:
    def __init__(self, link, quad=False):
        self.link, self.quad, self.engine = link, quad, 0

    def select(self, project):
        self.link.call(2, struct.pack('<H', project))

    def reset(self):
        self.link.call(3)

    def run_frame(self, tx=b'', ncap=0, div=1):
        """One SPI frame with optional pad capture. Returns (rx, pins, capture)."""
        if self.quad and len(tx) >= 4:          # header bit 21: data phase on four lines
            tx = bytes([tx[0], tx[1] | 0x20]) + tx[2:]
        if self.engine and len(tx) >= 4:        # header bit 20: engine select
            tx = bytes([tx[0], tx[1] | 0x10]) + tx[2:]
        r = self.link.call(4, struct.pack('<HHH', div, len(tx), ncap) + tx)
        cap = bytes(s >> 4 * self.engine & 0xF for s in r[len(tx) + 1:])
        return r[:len(tx)], r[len(tx)], cap

    def pins(self, mask=0, value=0):
        """Drive/read the selected engine's four pads. Returns (pads, IRQ_ANY)."""
        shift = 4 * self.engine
        v, irq = self.link.call(5, bytes([mask << shift, value << shift]))
        return v >> shift & 0xF, irq & 1

    def irq1(self):
        return self.link.call(5, bytes(2))[1] >> 1 & 1

    def write(self, addr, *words, fixed=False):
        self.run_frame(write_frame(addr, words, fixed))

    def read(self, addr, n=1, fixed=False):
        return unpack_read(self.run_frame(read_frame(addr, n, fixed))[0], n)

    def reg(self, addr):
        return self.read(addr)[0]

    def csr(self, n, value):
        self.write(CSR + n, value)

    def error(self, clear=True):
        e = self.reg(ERROR)
        if e and clear:
            self.write(ERROR, 1)
        return e

    def check_firmware(self):
        if self.link.call(1) != b'PIO3':
            raise ChipError('old board firmware: flash the dual-engine pio_board.uf2')

    def check_id(self):
        v = self.reg(ID)
        if v != CHIP_ID:
            raise ChipError(f'chip ID is {v:#06x}, expected {CHIP_ID:#06x} (wrong project, clock or wiring)')

    def load(self, words):
        self.write(IMEM, *words)

    def go(self):
        self.write(ENABLE, 1)
        self.write(CMD, START)

    def tx_push(self, words):
        for i in range(0, len(words), 256):
            half = [h for w in words[i:i + 256] for h in (w & 0xFFFF, w >> 16)]
            self.write(TX_FIXED, *half, fixed=True)

    def rx_pop(self, n):
        """Return n entries as (word, valid_bits, last)."""
        out = []
        while len(out) < n:
            k = min(n - len(out), 32)
            r = self.read(RX_FIXED, 3 * k, fixed=True)
            out += [(r[i] | r[i + 1] << 16, r[i + 2] & 0x3F, r[i + 2] >> 6 & 1) for i in range(0, 3 * k, 3)]
        return out

    def wait_rx(self, n, timeout=1.0):
        end = time.monotonic() + timeout
        while True:
            c = self.reg(RX_COUNT)
            if c >= n or time.monotonic() > end:
                return c
