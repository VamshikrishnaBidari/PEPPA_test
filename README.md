![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Dual-engine protocol emulator (Tiny Tapeout, IHP sg13cmos5l)

Two programmable protocol engines with shared FIFO memory, IRQs and a logic analyzer, driven over SPI or quad SPI.

**Full explanation: [docs/GUIDE.md](docs/GUIDE.md)**

## Layout
| Path | Contents |
|---|---|
| `src/` | chip RTL (the files in `info.yaml`) and flow config |
| `test/` | smoke test, `system/`, `irq_la/`, `physical/` |
| `tools/pioload/` | assembler, host shell, self-test, board firmware |
| `scripts/` | `run_all.sh` and GDS flow plugins |
| `docs/`, `extra/` | documentation, unused RTL |

## Common commands (from the repo root)
    pip install -r test/requirements.txt     # also needs Icarus; Verilator for the host tests
    bash scripts/run_all.sh                  # everything
    cd test && make -B                       # quick smoke test
    make -C test/system all                  # system tests
    cd tools/pioload && sim/build.sh && python3 -m pioload --sim

## Status
Checked in simulation. Not yet tried on real hardware.
