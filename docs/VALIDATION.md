# Verification results and release gates

This is a CMOS5L **trial candidate**. No actual CMOS5L PDK timing/library views, OpenROAD/LibreLane physical execution or Pico target hardware were available locally. User should run the physical workflow. Generic Yosys checks include no timing constraints and cannot demonstrate 40 MHz physical closure.

| Area | Local evidence |
|---|---|
| Phase 3.12 baseline | Reproduced source/model audits, leaf equivalence, OSR field formal check and legacy pin smoke before integration. Baseline log copied in reports. |
| SPI | 272 transaction frames, 77,483 checks including phase offsets, late/partial/invalid headers, addresses, data and read completion. |
| Register FIFO | 62,830 scoreboard cycles, 33,974 TX and 29,650 RX accepted writes; commits/rollbacks, wraps, flush, simultaneous traffic. |
| SRAM FIFO | 82,598 scoreboard cycles, 12,810 TX and 14,754 RX accepted writes; same independent reference queue under contention and one-cycle return model. |
| IRQ/LA | 321 total bench checks (140 system, 30 each at depths 4/8/16, 29 real-engine integration, 62 targeted real-engine fault/read-retirement checks). 0 failures. Includes recovery timeouts, retries, watchdog, stale W1C, rollback ordering, late HI reads. |
| Integrated public pins | Both SRAM and flop builds pass descriptor TX recovery + successful frame afterward, atomic RX CRC rollback with preceding good word preserved, SPI errors/IRQ, full FIFO rejection, partial transfer, LA read abort, UART TX/RX, full-duplex 1 MHz SPI, I2C open-drain byte/ACK, deselect and reload. The stimulus uses 2 MHz host SPI and 40 MHz clk. |
| Core preservation | 130 continuous descriptor frames plus 60 TX frames with divider one, 127 firmware-owned autonomous frame cases, invalid config/descriptor, fixed frames, 1/65535-bit boundaries, legacy ISA, JTAG endpoints at 16 and 32 instruction words. These direct-engine tests use external ideal FIFO fixtures, **not** proof of full frame capacity or bandwidth with production SRAM. |
| Core endpoint monitors | 6/6 independent UART, SPI and I2C waveform tests including fractional UART, I2C ACK/NACK/stretching and repeated transactions. Direct-engine adapters. |
| Host | 4 Python unit tests for exact vectors, boot, FIFO and IRQ/trace; cocotb public-pin smoke uses the identical host codec. |
| Physical packaging | Installer fixture passed for both versions. This checks staging and config rewrite, not real PDK or geometry. |
| Generic synthesis | Both variants elaborate, flatten and synthesize with Yosys 0.52, check -assert passes. 19,474 generic cells including 1 SRAM blackbox and 28 scope info records; 19,245 including 28 scope info records for flop version. Not real std-cell counts/area. |
| Lint | No Verilator errors. Warnings recorded, mainly intentionally unused reserved fields, unused model BIST pins and disconnected legacy/debug output aliases. |

## Changes and explicit limitations

- Early I2C pad push-pull exposure found during real pin simulation and corrected with 4-bit open-drain board mask. Also gate OE with run_armed.
- Corrected IRQ cause capture on new result only and recovery rollback before ACK. Sticky faulty result and watchdog notification persists after auto-ACK. Host must consume result or allow configured automatic recovery.
- RX atomic rollback cannot recover already published/consumed streaming data. Choose atomic mode for complete bounded RX frames; metadata shares one macro port.
- Single SRAM macro and initial placement chosen provisionally, not proven least-area architecture. Dual-port, 4 KiB, banked alternatives not implemented. Neither macro access timing nor all-corner PPA is verified. Longer frames such as 1500-byte Ethernet do not fit the TX/RX partitions.
- Host model is deliberately transaction-level, not cycle-exact. MicroPython code not flashed or tested on real Pico. Binary USB support experimental, DMA, event push, sustained host service gap and faster SCLK not validated. Monitor prints changed state and does not automatically ACK or clear. TT demoboard board-specific firmware still needs adapting to its revision.
- Logic analyzer is 4×32 samples; holdoff optimization disabled, trigger pad omitted. Read frozen samples only. No attempt to certify every physical-layer/protocol timing standard or exhaustion scenario.
- Remaining from roadmap: actual independent baseline full prior formal suite not all rerun on integration; selected existing core suites and new pin/IRQ/FIFO suites run instead. Full 4.8 benchmarking and 4.9 physical STA/gate-level simulation/power/DRC/LVS/precheck pending. Phase 5 not started.

The archive contains checks and raw logs (not just a pass claim). See reports/ for evidence. A failing check, missing PDK view or missing pass marker must be investigated before signoff.
