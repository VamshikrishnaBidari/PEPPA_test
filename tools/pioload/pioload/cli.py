import argparse, cmd, shlex, sys
from pathlib import Path
from . import chip as R
from .asm import AsmError
from .chip import ChipError
from .link import LinkError, Watchdog
from .session import Session, SessionError

ERRORS = (SessionError, ChipError, AsmError, LinkError, ValueError, OSError, IndexError)

class Shell(cmd.Cmd):
    intro = "pioload v3 (dual engine). Start with: session start"

    def __init__(self, s, **kw):
        super().__init__(**kw)
        self.s, self.failed = s, False
        self.prompt = 'pioload> '

    def postcmd(self, stop, line):
        self.prompt = f'pioload [{self.s.badge}]> ' if self.s.badge else 'pioload> '
        return stop

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except ERRORS as e:
            self.failed = True
            self.s.say(f'error: {e}')
        except KeyboardInterrupt:
            self.s.say('interrupted')

    def emptyline(self):
        pass

    def chip(self):
        self.s.need('ready', 'loaded', 'running')
        return self.s.chip

    def do_session(self, arg):
        """session start | session end"""
        if arg.strip() == 'start':
            self.s.start()
        elif arg.strip() == 'end':
            self.s.close()
        else:
            raise ValueError('usage: session start|end')

    def do_engine(self, arg):
        """engine 0|1  -- which engine upload/run/stop/send/recv act on"""
        self.s.select_engine(int(arg))

    def do_selftest(self, arg):
        """selftest [full|soak]  -- longer runs, no watchdog; Ctrl-C ends a soak"""
        self.chip()
        if arg.strip() == 'soak':
            n = 0
            while True:
                rep = self.s.selftest(full=False, watchdog=False)
                n += 1
                self.s.say(f'soak pass {n}')
                if rep['status'] != 'PASS':
                    break
        else:
            self.s.selftest(full=arg.strip() == 'full', watchdog=False)

    def do_upload(self, arg):
        """upload  -- assemble core0.asm / core1.asm for the selected engine, load and verify"""
        self.s.upload()

    def do_run(self, arg):
        """run"""
        self.s.run()

    def do_stop(self, arg):
        """stop"""
        self.s.stop()

    def do_send(self, arg):
        """send <word> [word...]  -- push 32-bit words into the TX FIFO"""
        words = [int(x, 0) for x in shlex.split(arg)]
        if not words or any(not 0 <= w <= 0xFFFFFFFF for w in words):
            raise ValueError('usage: send <word> [word...]')
        c = self.chip()
        if c.reg(R.TX_COUNT) + len(words) > R.TX_DEPTH:
            raise ValueError('TX FIFO does not have room')
        c.tx_push(words)

    def do_recv(self, arg):
        """recv [count] [timeout_s]"""
        p = shlex.split(arg)
        c, n = self.chip(), int(p[0]) if p else 1
        have = min(c.wait_rx(n, float(p[1]) if len(p) > 1 else 1.0), n)
        got = c.rx_pop(have) if have else []
        self.s.say(' '.join(f'{w:08X}/{v}' for w, v, _ in got) or '(timeout, nothing received)')

    def do_status(self, arg):
        """status"""
        if self.s.state == 'idle':
            return self.s.say('state: idle')
        c = self.s.chip
        self.s.say(f'engine {self.s.engine}  state: {self.s.state} {self.s.badge}\nstatus={c.reg(R.STATUS):#06x} tx={c.reg(R.TX_COUNT)} '
                   f'rx={c.reg(R.RX_COUNT)} error={c.reg(R.ERROR)} pads={c.pins()[0]:04b} irq={c.pins()[1]}')

    def do_irq(self, arg):
        """irq  -- IRQ pin level"""
        c = self.chip()
        self.s.say(f'IRQ_ANY={c.pins()[1]} IRQ1={c.irq1()}')

    def do_peek(self, arg):
        """peek <addr> [n]"""
        p = shlex.split(arg)
        self.s.say(' '.join(f'{w:04X}' for w in self.chip().read(int(p[0], 0), int(p[1], 0) if len(p) > 1 else 1)))

    def do_poke(self, arg):
        """poke <addr> <word> [word...]"""
        p = [int(x, 0) for x in shlex.split(arg)]
        self.chip().write(p[0], *p[1:])

    def do_dump(self, arg):
        """dump  -- instruction memory"""
        for i, w in enumerate(self.chip().read(R.IMEM, 32)):
            self.s.say(f'[{i:02d}] {w:04X}')

    def do_quit(self, arg):
        """quit"""
        self.s.close()
        return True

    do_exit = do_quit

    def do_EOF(self, arg):
        return self.do_quit(arg)

def main(argv=None):
    ap = argparse.ArgumentParser(prog='pioload')
    ap.add_argument('-w', '--workspace', default='workspace', type=Path)
    ap.add_argument('-p', '--port')
    ap.add_argument('--sim', nargs='?', const=str(Path(__file__).parents[1] / 'sim/obj/virtual_board'),
                    help='use the virtual board built from your RTL (sim/build.sh)')
    ap.add_argument('-c', '--commands', help='semicolon-separated commands, then exit')
    a = ap.parse_args(argv)
    try:
        sh = Shell(Session(a.workspace, a.port, a.sim))
    except ERRORS as e:
        print(f'error: {e}', file=sys.stderr)
        return 2
    if a.commands:
        for c in a.commands.split(';'):
            sh.onecmd(c.strip())
            if sh.failed:
                return 1
        return 1 if sh.s.badge else 0
    sh.cmdloop()
    return 0
