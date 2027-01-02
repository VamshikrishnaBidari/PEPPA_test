# pioload: laptop -> USB -> RP2350 -> SPI -> chip

| Path | What it is |
|---|---|
| `pioload/asm.py` | assembler for the engine instruction set |
| `pioload/bist.py` | self-test (DFT). Runs on the laptop; the board only moves frames and pads |
| `pioload/cli.py` | shell: session, engine, upload, run, send, recv, selftest |
| `firmware/`, `pio_board.uf2` | board firmware (RP2350B, Tiny Tapeout demo board v3) |
| `sim/` | virtual board: the same firmware protocol driving your RTL in Verilator |
| `workspace/` | example programs `core0.asm`, `core1.asm` and `session.toml` |

## Use (from this folder, Python 3.11+)
    sim/build.sh && python3 -m pioload --sim          # no hardware, needs verilator
    pip install pyserial && python3 -m pioload -p /dev/ttyACM0     # real board
Then: `session start`, `engine 0`, `upload`, `run`, `send 0x41`, `engine 1`, `upload`, `run`.
Flash `pio_board.uf2` by holding BOOTSEL while plugging in, then copying the file to the drive.
Set `project` in `workspace/session.toml` to your design's mux address. Turn the input DIP switches off.

## Wiring
| Chip | Board GPIO |
|---|---|
| ui[0..2] CS_N, SCLK, MOSI | 17-19 |
| ui[3..6] quad write | 20-23 |
| uo[1], uo[2] IRQ_ANY, IRQ1 | 34, 35 |
| uo[3] MISO | 36 |
| uo[4..7] quad read | 37-40 |
| uio[0..3] engine 0, uio[4..7] engine 1 | 25-28, 29-32 |

SCLK is 2 MHz. Header bit 21 selects quad data, bit 20 selects engine 1.

## Tests
    python3 -m pytest -q tests        # needs verilator, about 10 minutes
Not covered by the self-test: LA_TRIG / logic analyzer, a wire between the two engines.
