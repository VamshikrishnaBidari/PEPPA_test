"""Binary link to the board (real serial port, or the virtual board process) with the watchdog deadline."""
import os, select, struct, subprocess, time

class LinkError(RuntimeError):
    pass

class Watchdog(Exception):
    pass

def crc16(data):
    c = 0xFFFF
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    return c

def cobs_encode(data):
    out, block = bytearray(), bytearray()
    for b in data:
        if b:
            block.append(b)
        if not b or len(block) == 254:
            out.append(len(block) + 1); out += block; block.clear()
    out.append(len(block) + 1); out += block
    return bytes(out) + b'\0'

def cobs_decode(data):
    out, i = bytearray(), 0
    while i < len(data):
        code = data[i]; out += data[i + 1:i + code]; i += code
        if code != 255 and i < len(data):
            out.append(0)
    return bytes(out)

class Link:
    TIMEOUT = 2.0                                   # per command

    def __init__(self, port=None, sim=None):
        self.deadline, self.seq, self.buf = None, 0, b''
        if sim:
            self.proc = subprocess.Popen([str(sim)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            self.ser = None
        else:
            import serial
            self.ser = serial.Serial(port, 115200, timeout=0.05, write_timeout=2)
            self.proc = None

    def _read_some(self):
        if self.ser:
            return self.ser.read(self.ser.in_waiting or 1)
        if select.select([self.proc.stdout], [], [], 0.05)[0]:
            d = os.read(self.proc.stdout.fileno(), 65536)
            if not d:
                raise LinkError('virtual board exited')
            return d
        return b''

    def call(self, cmd, body=b''):
        if self.deadline and time.monotonic() > self.deadline:
            raise Watchdog()
        self.seq = (self.seq + 1) & 0xFF
        msg = bytes([cmd, self.seq]) + body
        frame = cobs_encode(msg + struct.pack('<H', crc16(msg)))
        if self.ser:
            self.ser.write(frame)
        else:
            self.proc.stdin.write(frame)
        end = time.monotonic() + self.TIMEOUT
        while time.monotonic() < end:
            if b'\0' in self.buf:
                raw, self.buf = self.buf.split(b'\0', 1)
                r = cobs_decode(raw)
                if len(r) < 5 or crc16(r[:-2]) != struct.unpack('<H', r[-2:])[0]:
                    raise LinkError('corrupted reply from board')
                if r[0] != cmd | 0x80 or r[1] != self.seq:
                    continue                         # stale reply
                if r[2]:
                    raise LinkError(f'board rejected command (status {r[2]})')
                return r[3:-2]
            self.buf += self._read_some()
        raise LinkError('board did not answer within 2 s')

    def close(self):
        if self.ser:
            self.ser.close()
        else:
            self.proc.stdin.close(); self.proc.wait(timeout=5)
