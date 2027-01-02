# Repository guide

Dual-engine protocol emulator for Tiny Tapeout (IHP `ihp-sg13cmos5l`, 8x4 tiles, 40 MHz), driven over SPI or quad SPI.
Every command here is run **from the repo root** unless it says otherwise.

## 1. Layout

| Path | What belongs there |
|---|---|
| `src/` | only the RTL listed in `info.yaml`, plus flow config (`config.json`, `pdn_cfg.tcl`) |
| `test/` | all verification |
| `tools/pioload/` | laptop-side software, board firmware, assembler |
| `scripts/` | `run_all.sh`, flow checks, and `physical/` (GDS flow plugins) |
| `docs/` | documentation and reports |
| `extra/rtl/` | old RTL that is not built into the chip |
| `librelane_plugin_project.py` | loader for `scripts/physical/`. **It must stay in the root** |

## 2. What moved

| Before | Now | Why it matters to you |
|---|---|---|
| `verify/system/` | `test/system/` | `make -C test/system ...` |
| `verify/irq_la_signoff/` | `test/irq_la/` | `make -C test/irq_la ...` |
| `test/test_geometry.py` and its results | `test/physical/` | run it from the new path |
| flow `.py` and `.tcl` files in the root | `scripts/physical/` | loaded through the root loader |
| `reports/` | `docs/reports/` | `s0` reads from here |
| `README_MAGIC_GUARD.md`, `README_PDN_FIX.md` | `docs/` | |
| `SRAM_EXAMPLE_*` | `docs/third_party/` | license and hashes of borrowed files |
| unused RTL in `src/` | `extra/rtl/` | the old IRQ/LA benches still read two of these |

New: `tools/pioload/`, `test/system/`, `scripts/run_all.sh`, `scripts/check_flow.py`.
`scripts/fix_layout.sh` was a one-time move of three flow files; running it again does nothing.

## 3. Setup

| Need | For |
|---|---|
| Python 3.11+, `pip install -r test/requirements.txt` | all simulations |
| Icarus Verilog | `test/` |
| Verilator | `tools/pioload` virtual board |
| `pip install pyserial` | a real board |
| `librelane==3.1.0.dev8` (optional) | `check_flow.py` also loads the flow steps |

## 4. Day-to-day commands

| I want to | Command |
|---|---|
| check everything | `bash scripts/run_all.sh` (output in `run_all.log`) |
| quick sanity check after an RTL edit | `cd test && make -B` |
| system tests, all | `make -C test/system all` |
| one group | `make -C test/system integration` (or `data`, `fifo`, `speed`) |
| check the RTL file lists agree | `make -C test/system sources` |
| check the GDS flow files | `python3 scripts/check_flow.py` |
| delete system test output | `make -C test/system clean` |

### One test, waveforms, same random data
    make -C test/system SUITE=integration COCOTB_TEST_FILTER=engine0_uart_tx WAVES=1 COCOTB_RANDOM_SEED=7
- `SUITE=` picks the group. Use this form when passing extra variables.
- `COCOTB_TEST_FILTER=` is a pattern matched against test names.
- `WAVES=1` writes `test/system/sim_build/<suite>/tb_system.fst` (`tb_fifo.fst` for `fifo`).
- `COCOTB_RANDOM_SEED=` replays a failure. The seed is printed at the top of each run.
- With `SUITE=`, `make` can exit successfully even when a test fails. Read the `TESTS= PASS= FAIL=` line.

## 5. `test/` versus `test/system/`

| | `test/` | `test/system/` |
|---|---|---|
| Purpose | Tiny Tapeout CI smoke test | functional, data and speed tests |
| RTL list | typed into `test/Makefile` (`PROJECT_SOURCES`) | read from `info.yaml` |
| Top | `tb.v` | `tb_system.v` (adds engine-to-engine wires) |
| Fails the `make` command on a test failure | no | yes, for the named targets |
| Gate level | `GATES=yes` | RTL only |

**Adding an RTL file:** add it to `info.yaml` and to `test/Makefile`. The IRQ/LA Makefiles keep their own lists too.

### Flags for `test/`
| Flag | Effect |
|---|---|
| `-B` | rebuild even if nothing looks changed |
| `WAVES=1` | write `test/sim_build/rtl/tb.fst` |
| `GATES=yes` | gate-level run. Needs `PDK_ROOT` and the netlist saved as `test/gate_level_netlist.v` |
| `PDK=` | defaults to `ihp-sg13cmos5l` |
| `SRAM_MODEL=` | use a different SRAM model file |

For a real pass or fail: `python3 -m cocotb_tools.check_results test/results.xml`.

### What the system tests cover
| Group | Tests |
|---|---|
| `integration` | reset, separate registers, UART from each engine, engine-to-engine both ways, sync start, IRQ routing, reset mid-transfer |
| `data` | random single, burst and quad memory traffic, aborted writes, FIFO full and partial accesses, end-to-end bytes |
| `fifo` | both FIFOs alone with random push, pop, flush, commit and rollback, checked against queues |
| `speed` | SPI clock sweep, divider sweep, whole transfer time, single write and read time |

### Measured times (simulation, 40 MHz, 2 MHz SPI)
| Operation | 1-bit | quad |
|---|---|---|
| write 16 bits | 24.75 µs | 18.75 µs |
| read 16 bits | 28.75 µs | 22.75 µs |
| push one 32-bit FIFO entry | 32.75 µs | 20.75 µs |

To print your own after `run_all.sh`:

    sed 's/\x1b\[[0-9;]*m//g' run_all.log | grep -E "write\+read|push one"

## 6. IRQ / logic analyzer sign-off (`test/irq_la/`)

| Command | What it does | State |
|---|---|---|
| `make -C test/irq_la s0` | static traceability check | works |
| `make -C test/irq_la/sim` | IRQ/LA simulation | works, writes to a `reports/` folder in the root |
| `make -C test/irq_la/sim/fifo` | old single-engine FIFO bench | works |
| `make -C test/irq_la lint` / `formal` / `mutate` | Verilator and Yosys, SymbiYosys, mutation | need `~/oss-cad-suite` and `.venv`, not re-run since the move |
| `make -C test/irq_la sim` | all simulations | **broken**: `sim/top` still lists single-engine RTL |

These benches target the older single-engine IRQ interface, not the dual-engine `irq_la_dual.v`.

## 7. Host software (`tools/pioload/`)
Run these from `tools/pioload/`. Details and wiring are in its `README.md`.

| I want to | Command |
|---|---|
| build the virtual board | `sim/build.sh` |
| use it without hardware | `python3 -m pioload --sim` |
| use a real board | `python3 -m pioload -p /dev/ttyACM0` |
| run commands and exit | `python3 -m pioload --sim -c "session start; upload; run"` |
| use another programs folder | add `-w <folder>` |
| run the host test suite | `python3 -m pytest -q tests` (about 10 minutes) |

Inside the shell: `session start|end`, `engine 0|1`, `upload`, `run`, `stop`, `send`, `recv`, `status`,
`irq`, `peek`, `poke`, `dump`, `selftest [full|soak]`, `quit`.
Run `dump` before `run`: instruction memory reads as zero while the engine is running.

## 8. GDS and CI

| Workflow | What it does |
|---|---|
| `test` | runs `test/` only, not `test/system/` |
| `gds` | hardens in two jobs, then precheck, gate-level test and viewer |
| `docs` | publishes `docs/info.md` |
| `fpga` | manual only |

Build logs are in the `GDS_logs` artifact. To resume from part 1 of an earlier run, start `gds` by hand with `resume_run_id`.

## 9. Not verified
- Real hardware, including the board firmware.
- Timing on the current RTL, until the GDS reports are checked.
- Clock gating with real cells: simulation uses the behavioural model in `cg_cell.v`.
- Logic analyzer and IRQ recovery/watchdog on the dual-engine chip.

## 10. Older documents
`docs/info.md`, `INTERFACE.md` and several other notes describe the single-engine design. Where they disagree with
the RTL or this guide, trust the RTL. `FILEMAP.md` explains each RTL file.
