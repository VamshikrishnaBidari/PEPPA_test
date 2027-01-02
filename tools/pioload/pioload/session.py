import json, random, sys, time, tomllib
from contextlib import contextmanager
from pathlib import Path
from . import bist, chip as R
from .asm import assemble
from .chip import Chip, ChipError
from .link import Link, LinkError

class SessionError(RuntimeError):
    pass

@contextmanager
def input_blocked(stream):
    """While the self-test runs, keys are not echoed and are discarded afterwards (Ctrl-C still works)."""
    old = None
    try:
        if stream.isatty():
            try:
                import termios
                old = termios.tcgetattr(stream)
                new = termios.tcgetattr(stream)
                new[3] &= ~(termios.ECHO | termios.ICANON)
                termios.tcsetattr(stream, termios.TCSANOW, new)
            except ImportError:
                pass
        yield
    finally:
        if stream.isatty():
            try:
                import termios
                termios.tcflush(stream, termios.TCIFLUSH)
                termios.tcsetattr(stream, termios.TCSANOW, old)
            except ImportError:
                import msvcrt
                while msvcrt.kbhit():
                    msvcrt.getwch()

class Session:
    def __init__(self, workspace, port=None, sim=None, out=sys.stdout):
        self.ws, self.out, self.sim = Path(workspace), out, sim
        p = self.ws / 'session.toml'
        if not p.exists():
            raise SessionError(f'{p} not found')
        self.cfg = tomllib.loads(p.read_text())
        self.port = port or self.cfg.get('port', '/dev/ttyACM0')
        self.chip, self.state, self.badge, self.engine = None, 'idle', '', 0

    def say(self, *a):
        print(*a, file=self.out, flush=True)

    def need(self, *states):
        if self.state not in states:
            raise SessionError(f"not allowed in state '{self.state}' (need: {', '.join(states)})")

    def _bar(self, frac, name):
        k = int(20 * frac)
        key = (int(100 * frac), name)
        if key == getattr(self, '_shown', None):
            return
        self._shown = key
        print(f'\rSelf-test [{"#" * k}{"-" * (20 - k)}] {int(100 * frac):3d}%  {name:<28}', end='',
              file=self.out, flush=True)

    def start(self):
        self.close()
        self.chip = Chip(Link(port=self.port, sim=self.sim), bool(self.cfg.get('quad', False)))
        self.chip.check_firmware()
        self.chip.select(int(self.cfg.get('project', 0)))
        self.chip.reset()
        self.say('Board connected, project selected, 40 MHz clock, chip reset')
        self.selftest(full=False, watchdog=True)

    def selftest(self, full, watchdog, seed=None):
        self.loaded = set()
        with input_blocked(sys.stdin):
            try:
                rep = bist.run(self.chip, seed or random.randrange(1, 1 << 30), full, self._bar, watchdog)
            except KeyboardInterrupt:
                self.chip.link.deadline = None
                rep = {'status': 'UNTESTED', 'note': 'aborted with Ctrl-C', 'tests': [], 'seconds': 0, 'seed': 0}
        self.say()
        for r in rep['tests']:
            if r['verdict'] in ('FAIL', 'INTERMITTENT'):
                self.say(f"  {r['verdict']}  {r['test']}: {r['detail']}")
        (self.ws / 'reports').mkdir(exist_ok=True)
        path = self.ws / 'reports' / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
        path.write_text(json.dumps(rep, indent=2))
        passed = sum(r['verdict'] == 'PASS' for r in rep['tests'])
        self.say(f"{rep['status']}: {passed}/{len(rep['tests'])} tests passed in {rep['seconds']} s"
                 f"{' (' + rep['note'] + ')' if rep['note'] else ''}. Report: {path}")
        self.badge = '' if rep['status'] == 'PASS' else rep['status']
        self.state = 'ready'
        try:
            self.chip.reset()
            self.chip.engine = self.engine
        except LinkError as e:
            self.say(f'warning: could not reset the chip: {e}')
        return rep

    def upload(self):
        self.need('ready', 'loaded', 'running')
        n = self.engine
        src, section = f'core{n}.asm', 'engine' if n == 0 else f'engine{n}'
        words, used = assemble((self.ws / src).read_text(), src)
        c, e = self.chip, self.cfg.get(section, {})
        c.write(R.ENABLE, 0)                       # this engine only, the other keeps running
        c.write(R.CMD, R.RESTART)
        c.write(R.CMD, R.FLUSH_TX | R.FLUSH_RX)
        c.error()
        c.load(words)
        csrs = {R.LINK: e.get('link', 0), R.DIV: e.get('div', 1), R.DIV_FRAC: e.get('div_frac', 0),
                R.FRAME_CTL: e.get('frame_control', 0), R.ROUTE: e.get('route', 0x10)}
        for num, v in csrs.items():
            c.csr(num, v)
        c.write(R.PADS, e.get('drive_mask', 0) | e.get('open_drain', 0) << 4)
        if c.read(R.IMEM, 32) != words:
            raise ChipError('instruction memory readback differs')
        for num, v in csrs.items():
            if c.reg(R.CSR + num) != v:
                raise ChipError(f'CSR {num} readback differs')
        if err := c.error():
            raise ChipError(f'chip reported error code {err}')
        self.state = 'loaded'
        self.loaded.add(n)
        self.say(f'engine {n}: {src}: {used}/32 words, verified')

    def run(self):
        self.need('loaded')
        self.chip.go()
        if not self.chip.reg(R.STATUS) & 0x1000:       # run_armed
            raise ChipError(f'engine did not start (error code {self.chip.error()})')
        self.state = 'running'
        self.say('running')

    def stop(self):
        self.need('running', 'loaded')
        self.chip.write(R.ENABLE, 0)
        self.chip.write(R.CMD, R.RESTART)
        self.state = 'loaded'
        self.say('stopped')

    def select_engine(self, n):
        if n not in (0, 1):
            raise SessionError('engine must be 0 or 1')
        self.engine = n
        if self.chip:
            self.chip.engine = n
            running = self.chip.reg(R.STATUS) & 0x1000
            if self.state != 'idle':
                self.state = 'running' if running else 'loaded' if n in self.loaded else 'ready'
        self.say(f'engine {n} selected')

    def close(self):
        if self.chip:
            self.chip.link.close()
        self.chip, self.state, self.badge = None, 'idle', ''
