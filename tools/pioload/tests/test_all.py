"""Needs: verilator, gcc.  CHIP_REPO=<chip repo root> python -m pytest -q tests"""
import io, os, random, shutil, subprocess
from pathlib import Path
import pytest
from pioload import bist, chip as R
from pioload.spi_codec import write_frame
from pioload.asm import assemble, AsmError
from pioload.chip import Chip
from pioload.link import Link, cobs_decode, cobs_encode
from pioload.session import Session, SessionError

ROOT = Path(__file__).parents[1]
REPO = Path(os.environ.get('CHIP_REPO', ROOT.parents[1]))

def build(repo, out):
    subprocess.run([ROOT / 'sim/build.sh', repo], check=True, env={**os.environ, 'OUT': str(out)},
                   capture_output=True)
    return out / 'virtual_board'

@pytest.fixture(scope='module')
def board(tmp_path_factory):
    return build(REPO, tmp_path_factory.mktemp('good'))

def test_assembler_matches_testbench_encodings():
    enc = lambda op, sub, arg, d=0, side=0: d << 13 | side << 11 | op << 8 | sub << 5 | arg
    src = 'pull block, 8\n set pins, 0 [7]\n out pins.rpt, 8 [7]\n set pins, 1 [7]\n irq 0\n jmp 5'
    want = [enc(4, 1, 8), enc(7, 0, 0, 7), enc(3, 7, 8, 7), enc(7, 0, 1, 7), enc(6, 0, 0), enc(0, 0, 5)]
    assert assemble(src)[0][:6] == want

@pytest.mark.parametrize('bad', ['jmp nowhere', 'set x, 99', 'foo', 'out pins, 8', 'nop [9]', 'nop\n' * 33])
def test_assembler_rejects(bad):
    with pytest.raises(AsmError):
        assemble(bad)

def test_framing_round_trip():
    for n in (0, 1, 253, 254, 255, 700):
        for data in (bytes(n), bytes([7]) * n, random.randbytes(n)):
            f = cobs_encode(data)
            assert f.count(0) == 1 and cobs_decode(f[:-1]) == data

def test_clean_rtl_passes(board):
    c = Chip(Link(sim=board))
    for seed in (1, 2, 3):
        rep = bist.run(c, seed)
        assert rep['status'] == 'PASS', rep

PLANTED = {
    'imem_bit_stuck': ('src/tt_um_protocol_emulator.v', '.imem_wdata(wd),', ".imem_wdata(wd | {12'd0,addr[4:0]==5'd9,3'd0}),"),
    'fifo_data_bit':  ('src/tt_um_protocol_emulator.v', '.tx_wdata0(txwd0),', ".tx_wdata0(txwd0 & 32'hffdfffff),"),
    'mov_reverse':    ('src/scratch_xy.v', 'mov_src_val[31 - b]', "mov_src_val[(31 - b) ^ 1]"),
    'crc_feedback':   ('src/crc_engine.v', 'bit_in ^ (reflected', "bit_in ^ value[7] ^ (reflected"),
    'open_drain':     ('src/tt_um_protocol_emulator.v', 'pout0 & ~odmask0};', 'pout0};'),
    'irq_pin_dead':   ('src/tt_um_protocol_emulator.v', '(irq0_out | irq1_out) & ena & reset_n', "1'b0"),
    'engine1_fifo':   ('src/tt_um_protocol_emulator.v', '.tx_wdata1(txwd1),', ".tx_wdata1(txwd1 ^ 32'd4),"),
}

@pytest.mark.parametrize('name', PLANTED)
def test_planted_bug_is_caught(name, tmp_path):
    repo = tmp_path / 'repo'
    shutil.copytree(REPO, repo, ignore=shutil.ignore_patterns('sim_build'))
    path, old, new = PLANTED[name]
    s = (repo / path).read_text()
    assert old in s
    s = s.replace(old, new)
    (repo / path).write_text(s)
    if name == 'open_drain':                        # also break the output-enable half
        s = (repo / path).read_text().replace('(~odmask0 | (~pout0 & pwrit0))', "4'hf")
        (repo / path).write_text(s)
    rep = bist.run(Chip(Link(sim=build(repo, tmp_path / 'obj'))), 1)
    assert rep['status'] == 'CHIP FAILED', rep

def workspace(tmp_path):
    shutil.copytree(ROOT / 'workspace', tmp_path / 'ws', ignore=shutil.ignore_patterns('reports'))
    return tmp_path / 'ws'

def test_session_upload_run_stop(board, tmp_path):
    s = Session(workspace(tmp_path), sim=board, out=io.StringIO())
    with pytest.raises(SessionError):
        s.upload()                                  # nothing before session start
    s.start()
    assert s.state == 'ready' and s.badge == ''
    for _ in range(2):
        s.upload(); s.run(); s.chip.tx_push([0x41]); s.stop()
    s.upload(); s.run()
    s.close()

def test_both_engines_transmit_from_one_session(board, tmp_path):
    s = Session(workspace(tmp_path), sim=board, out=io.StringIO())
    s.start()
    for n in (0, 1):
        s.select_engine(n)
        s.upload(); s.run()
    for n, byte in ((0, 0x41), (1, 0xA6), (0, 0x5C)):       # each engine stays loaded
        s.select_engine(n)
        cap = s.chip.run_frame(write_frame(R.TX_FIXED, [byte, 0], fixed=True), ncap=8192)[2]
        want = [0] + [byte >> k & 1 for k in range(8)] + [1]
        assert bist.symbols(cap, 0, want, len(want), 347), f'engine {n} did not send {byte:#x}'
    s.close()

def test_watchdog_releases_the_prompt(board, tmp_path, monkeypatch):
    assert bist.WATCHDOG_S == 60
    def hang(c, ctx):
        while True:
            c.reg(0x4F)
    monkeypatch.setattr(bist, 'WATCHDOG_S', 1)
    monkeypatch.setattr(bist, 'TESTS', [('Link', 'hang', hang, 1)])
    s = Session(workspace(tmp_path), sim=board, out=io.StringIO())
    s.start()
    assert s.state == 'ready' and s.badge == 'UNTESTED'
    s.upload()
