import pytest
from pioload import bist, chip as R
from pioload.chip import Chip
from pioload.link import Link
from test_all import board

@pytest.mark.parametrize('quad', [True, False])
def test_selftest_in_both_modes(board, quad):
    rep = bist.run(Chip(Link(sim=board), quad), 11)
    assert rep['status'] == 'PASS', rep

@pytest.mark.parametrize('engine', [0, 1])
def test_full_fifo_in_quad(board, engine):
    c = Chip(Link(sim=board), True)
    c.engine = engine
    c.reset()
    data = [(i * 0x9E3779B1) & 0xFFFFFFFF for i in range(R.TX_DEPTH)]
    c.tx_push(data)
    assert c.reg(R.TX_COUNT) == R.TX_DEPTH and c.error() == 0
    bist.boot(c, bist.LOOPBACK)
    c.tx_push(data[:R.RX_DEPTH])
    assert [w for w, _, _ in bist.entries(c, R.RX_DEPTH)] == data[:R.RX_DEPTH]
