# Interrupt Controller + Logic Analyzer, Merged Design (v2.1)

Area-trimmed merge of two implementations: the friend's `irq_interface` package (wrapper, arbitrated command interface, analyzer features) and the first `irq_la` package (recovery logic, watchdog, analyzer core). Everything passes its own tests, including a bench against the real `sequencer_phase3_12` and the rest of the engine (section 8). The remaining open items are in section 9.

## 1. Files

| File | Role |
|---|---|
| `irq_interface.v` | Top. Register port for 0x20-0x3F, registered read, `csr_ready`/`csr_err`, wires both blocks |
| `irq_controller.v` | Interrupt controller: prescaler, watermarks with hysteresis, pin and holdoff, wiring |
| `irq_regs.v` | 16 registers (0x20-0x2F) |
| `irq_event_capture.v` | Raw vector, sticky bits, fault history, event pulses |
| `irq_recovery_fsm.v` | Per-cause policy, bounded recovery with timeouts, command handshake |
| `irq_watchdog.v` | Tick-based, stall-aware progress watchdog |
| `la_top.v`, `la_regs.v`, `la_capture.v`, `la_trigger.v` | Analyzer: 16 registers (0x30-0x3F), ring buffer, trigger |
| `tb/tb_system.v`, `tb/tb_la.v`, `tb/engine_model.v` | Self-checking benches on a stand-in engine (136 + 30 + 30 checks) |
| `tb_full/tb_integration.v`, `tb_full/engine/` | Bench against the **real engine** (22 checks); `engine/` holds copies of the uploaded engine RTL |
| `run_all.sh`, `run_mutations.py`, `lint.vlt` | Regression, mutation check (37 injected bugs), lint waivers |

Run: `bash run_all.sh` (needs Icarus Verilog), `python3 run_mutations.py` (or `run_mutations.py START END` in batches), or `verilator --lint-only -Wall --top-module irq_interface lint.vlt rtl/*.v`.

## 2. What came from where

| Feature | Source |
|---|---|
| Single wrapper, one register port, `csr_ready`/`csr_err`, registered read | friend |
| Arbitrated recovery commands (`valid`/`opcode`/`grant`, host can win) | friend |
| Watermark-only holdoff (faults are never delayed) | friend |
| Analyzer `{pc, instr}` capture, trigger output pin, build-info register | friend (as an aux source, build info, `la_trig_out`) |
| Per-cause actions (4 choices x 8 causes), forced promotion of ack-only on aborts | mine |
| Retry limit, lockout, config fault goes straight to lockout, `max_retries = 0` means never | mine |
| Step timeout on **every** wait, including waiting for a grant, then lockout | mine |
| Re-arm after restart (new opcode) | mine |
| Tick-based watchdog with a legitimate-wait ignore mask (rule changed after the real-engine test: any ignored flag, see section 5) | mine |
| Sticky fault bits, self-inflicted abort not recorded, CRC ignored on aborted frames | mine |
| Watermark hysteresis | mine |
| RX rollback to the frame mark (new opcode) | mine |
| Analyzer core: prescaled ring buffer, pulse accumulation, pre/post trigger window | mine |

Dropped to save area: the 12 event counters (only the Tier-1 drop count remains), `IRQ_FORCE`, pin polarity, the config-fault kind bits, run-length compression, the 64-bit sample, the 32 x 32 geometry, dual-core ports (Phase 5), the second analyzer trigger mask.

## 3. Ports the integration team must provide

**From the engine (all already internal wires of `sequencer_phase3_12`):** `run_armed`, `engine_tick` (the divider `tick`), `stall_flags[7:0]`, `frame_result_bits`, plus `instr_commit`, `frame_active`, `frame_busy`, `frame_fault`, `config_fault`, `phy_error`, `irq_flags`, `frame_result_valid`, `frame_result_status`, `engine_restart_ready`.

`stall_flags` bit order, confirmed against `sequencer_phase3_12.v`: `[0] wait_stall`, `[1] pull_stall`, `[2] push_stall`, `[3] irq_stall`, `[4] autopull_stall`, `[5] autopush_stall`, `[6] frame_stream_wait`, `[7] frame_wait_rx`. Optional and better: also count `phy_symbol_step` as progress.

The integration bench taps these by hierarchical name, which is the port mapping to implement:

| Interface port | Engine signal |
|---|---|
| `instr_commit` | `instr_execute_en` |
| `engine_tick` | `tick` |
| `run_armed`, `frame_active` | `run_armed`, `frame_active` |
| `stall_flags` | `{frame_wait_rx, frame_stream_wait, autopush_stall, autopull_stall, irq_stall, push_stall, pull_stall, wait_stall}` |
| `desc_accepted` | `frame_accept` |

**Recovery command arbiter** (`rec_cmd_valid`, `opcode[2:0]`, `flush_mask[1:0]`, `grant`). The command is held until granted. Opcodes:

| Op | Meaning | Status |
|---|---|---|
| 1 | RESULT_ACK | in the friend's interface |
| 2 | FLUSH_FIFO, mask [0] TX, [1] RX | in the friend's interface |
| 3 | ENGINE_RESTART | in the friend's interface |
| 4 | ENGINE_REARM (one `seq_start` pulse) | **new** |
| 5 | RX_ROLLBACK (discard RX words since the last `frame_accept`) | **new** |

If the FIFO cannot do a rollback, set `RX_ROLLBACK_EN = 0`; the controller then uses a full RX flush, which also drops unread good frames. A truncated RX frame never gets a `last` flag, so "flush to last" is not an option.

**FIFO and bridge:** `tx_fifo_count[8:0]`, `rx_fifo_count[8:0]`, `tx_underrun`, `rx_overflow`, `host_tx_push_full`, `host_rx_pop_empty`, `bridge_err_pulse` with `bridge_err_code[2:0]` (1 busy or write while running, 2 bad address, 3 partial transaction). Underrun and overflow here are informational only (error code 7); recovery decisions come from the engine's result status.

**Observation taps:** `gpio_in/out/oe` (the analyzer uses the low 4 bits, matching the four protocol pins), `desc_accepted`, `fifo_tx_pop`, `fifo_rx_push`, `pc[4:0]`, `instr[15:0]`.

**Pads:** `irq_out` (active high, registered) and `la_trig_out`.

`seq_en_gated = host_seq_en & ~disarm` is the only engine control driven directly. Everything else goes through the arbiter. Because the engine's restart needs `seq_en` low, `seq_en` must come from this signal.

## 4. Register port

`csr_sel`, `csr_addr[4:0]`, `csr_wr_en`, `csr_rd_en`, `csr_wdata[15:0]`, `csr_rdata[15:0]`, `csr_ready` (always 1), `csr_err`.
* Offsets 0x00-0x0F (`csr_addr[4]` = 0) go to the interrupt controller, 0x10-0x1F to the analyzer.
* Writes are single-cycle. Reads are registered: `csr_rdata` is valid one clock after the `csr_rd_en` pulse. A written value is visible to a read two clocks later.
* `csr_err` pulses for a write to a read-only or undefined register.
* The analyzer's auto-increment uses `csr_rd_en` as the "word consumed" strobe, once per `LA_DATA_HI` read.

## 5. Interrupt controller registers (0x20-0x2F)

| Off | Name | Notes |
|---|---|---|
| 00 | `IRQ_RAW_STATUS` | [7:0] native flags (level), [8] result available (level), [9] frame fault, [10] config fault, [11] PHY error, [14] host/FIFO error, [15] analyzer event (all sticky), [12] TX low, [13] RX high (level) |
| 01 | `IRQ_ENABLE_MASK` | reset 0 |
| 02 | `IRQ_PENDING` | raw & mask |
| 03 | `IRQ_PENDING_CLEAR` | W1C. Bits 9, 10, 11, 14, 15 clear the latch. [7:0] also pulse `irq_ext_clear`. [11] also pulses `phy_error_clear` |
| 04 | `IRQ_FAULT_ACTIONS` | 2 bits per cause, below. Reset 0 = report only |
| 05 | `IRQ_FAULT_CAUSE` | W1C. [5:0] result-status bits seen, [6] config fault, [7] watchdog |
| 06 | `IRQ_TX_THRESHOLD` | [8:0] assert when count <= value, [15:12] hysteresis: release when count > value + hysteresis. Reset 0x1000 |
| 07 | `IRQ_RX_THRESHOLD` | [8:0] assert when count >= value (0 = off), [15:12] hysteresis: release when count + hysteresis < value |
| 08 | `IRQ_FAULT_DETAIL` | stream index (`result_bits`) of the last faulty frame |
| 09 | `IRQ_DROP_STALL` | [15:8] Tier-1 frame drops (saturating), [7:0] stall flags at the last fault. Any write clears the drop count |
| 0A | `IRQ_RETRY_CFG` | [3:0] max retries (reset 3, 0 = never restart), [4] auto re-arm (reset 1), [15:8] step timeout in 64-clock units (reset 0xFF, 0 = 0xFF) |
| 0B | `IRQ_RECOVERY_STATUS` | [0] disarmed, [1] busy, [2] lockout, [3] step failed, [7:4] FSM state, [11:8] retry count, [14:12] last host/FIFO error code |
| 0C | `IRQ_HOLDOFF` | [7:0] watermark coalescing window, 64-clock units |
| 0D | `IRQ_WDOG_LIMIT` | [11:0] engine ticks without a commit, 0 = off |
| 0E | `IRQ_WDOG_CTRL` | [0] enable, [15:8] ignore mask for legitimate waits (reset 0xC0) |
| 0F | `IRQ_CONTROL` | W: [2] manual disarm (level), [4] release hold/lockout, [5] recover now. R: [15:8] = 0x21, [2] manual disarm |

**Per-cause actions** (2 bits each, in this order: `[1:0]` invalid descriptor, `[3:2]` TX underrun, `[5:4]` RX overflow, `[7:6]` aborted, `[9:8]` CRC mismatch, `[11:10]` PHY error, `[13:12]` config fault, `[15:14]` watchdog):
`00` report only, `01` Tier 1 (ack and RX rollback, engine untouched), `10` Tier 2 (disarm, ack, rollback, TX flush, restart, re-arm; bounded by max retries, then lockout), `11` disarm and hold until released.

**Forced rules.** An engine abort leaves the engine parked, so `01` on such a cause behaves as `10`. A config fault never retries; any non-zero action disarms and locks out. Every wait, including a command that is never granted, times out into lockout.

**Pin.** `irq_out` is the OR of unmasked pending bits and the lockout flag. Lockout bypasses the mask. Only the two watermark bits are delayed by the holdoff window; faults and lockout never are.

**Watchdog rule.** A stall is treated as legitimate when **any** asserted flag is in the ignore mask. The real engine raises several flags at once while idle at a stream instruction (the descriptor wait `[6]` together with an autopull stall `[4]`), so requiring every asserted flag to be ignored would false-trip an idle engine. This was found by the real-engine bench, not by the stand-in model.

**Watchdog sizing.** The watchdog counts engine ticks with no `instr_commit`. A Manchester bit with a stuff bit takes 4 symbols, each `1 + delay` ticks apart (delay up to 7), so set the limit to at least `4 x (1 + delay) + 2` of the slowest configuration, and 64 or more when unsure. Protocols that legitimately wait on a pin, an IRQ or the FIFO must have the matching bit set in the ignore mask.

## 6. Analyzer registers (0x30-0x3F)

| Off | Name | Notes |
|---|---|---|
| 00 | `LA_CONTROL` | W: [0] arm (also restarts from done), [1] force trigger, [2] clear. R: [0] armed |
| 01 | `LA_STATUS` | [0] armed, [1] triggered, [2] done, [3] aux source, [9:4] samples stored, [15:10] trigger position |
| 02 / 03 | `LA_TRIGGER_MASK` / `_VALUE` | mask 0 = no compare trigger |
| 04 | `LA_CAPTURE_CONFIG` | [7:0] post-trigger samples, [11:8] prescale 2^n clocks, [12] compare upper half, [13] aux source `{pc, instr}`, [14] trigger on interrupt-controller fault, [15] edge mode |
| 05 | `LA_READ_INDEX` | [5:0] index (0 = oldest), [6] auto-increment |
| 06 / 07 | `LA_DATA_LO` / `_HI` | 32-bit sample |
| 08 | `LA_BUILD_INFO` | [15:12] = 2, [10] fault trigger, [9] edge trigger, [8] aux source, [5:0] depth |

Sample bits: `[3:0]` gpio_in, `[7:4]` gpio_out, `[11:8]` gpio_oe, `[19:12]` native irq flags, `[20]` seq_en, `[21]` run_armed, `[22]` frame_active, `[23]` frame_busy, `[24]` frame_fault, `[25]` config_fault, `[26]` phy_error, `[27]` result_valid, `[28]` commit, `[29]` TX pop, `[30]` RX push, `[31]` descriptor accepted. Bits 28-31 are pulses, OR-accumulated across each sampling interval. The trigger compares a registered copy of the sample, so the trigger sample is the one captured one clock after the match.

An analyzer event (capture done) sets `IRQ_RAW_STATUS[15]`, so it can raise the interrupt pin.

## 7. Area (Yosys generic cells, technology independent)

| Build | Cells |
|---|---|
| **Default (LA depth 8)** | **3,679** (controller about 1,890, analyzer 1,818) |
| LA depth 4 | about 3,240 |
| LA depth 16 | about 4,510 |
| Default, holdoff off | about 3,635 |
| For comparison: friend's package (depth 16 x 64) | 9,513 |
| For comparison: first `irq_la` package (everything on) | 5,491 |

The analyzer storage is flops (DEPTH x 32). Use `LA_DEPTH` / `LA_PTR_W` to trade samples for area. These are generic-gate counts, not standard-cell area, timing or power; that comes from the physical flow.

## 8. Verification

* `tb_system.v`: 23 scenarios, 136 checks, on the real `frame_lifecycle_v5.v` plus a copy of the sequencer's restart, enable and result glue, with fault injection and a recovery-command arbiter that can delay or refuse grants. The analyzer is exercised through the wrapper (aux capture of `pc`/`instr`, fault trigger, event interrupt).
* `tb_la.v`: 30 checks at depth 8 and at depth 16.
* `tb_integration.v`: 22 checks against the **real engine** (`sequencer_phase3_12` with every engine module, `phy_accel` and `frame_stream_v5`), descriptor mode, program loaded through the engine's own CSR and instruction-memory ports:
  * I1: a TX frame starved of data. The real engine aborts with status TX underrun, the controller runs disarm, ack, rollback, TX flush, restart and re-arm, and a following good frame completes. A clean frame resets the retry count.
  * I2: an RX frame with a CRC mismatch, Tier 1. The result is auto-acked, the RX words are rolled back, the engine is never disarmed and accepts a second frame.
  * I3: a good CRC causes no automatic action.
  * I4: the watchdog on real stall flags. An idle engine waiting for a descriptor is not a hang, a normal frame at a limit of 8 ticks does not trip it, and with nothing ignored the idle wait does trip it (proving flag 6 is the descriptor wait).
* `run_mutations.py` injects 37 single bugs and requires a bench to fail on each. All 37 are caught.
* Verilator `-Wall` is clean (waivers in `lint.vlt` cover only documented reserved bits and the 4-bit GPIO taps).

The FIFOs, the recovery-command arbiter and the host path (ack) are testbench models in all of these.

## 9. Known gaps and open items

1. **Verified against the engine files as uploaded.** The bench uses copies in `tb_full/engine/` (`phy_accel` and `frame_stream_v5` arrived as `.txt`). Re-run `bash run_all.sh` after pointing `tb_full/engine/` at your current files.
2. **Not covered by the integration bench:** non-descriptor (legacy) mode, Manchester or stuffed streams with the watchdog (size the limit as in section 5), a PHY-error frame, simultaneous host and controller commands, and a real SPI front end.
3. **The arbiter and FIFO must implement opcodes 4 and 5** (or set `RX_ROLLBACK_EN = 0` and give up the re-arm, which then needs host action).
4. **The engine taps in section 3 are not ports yet.** The bench reads them by hierarchical name; the team has to export them.
5. **Register map differs from the friend's package** (same windows, different registers). Host software must follow sections 5 and 6.
6. **Pads go Hi-Z on a fault** (the engine already releases output enables). Lines that must idle high need external pull-ups.
7. Auto-ack consumes the result. A host that uses automatic actions should read `IRQ_FAULT_CAUSE`, `IRQ_FAULT_DETAIL` and `IRQ_DROP_STALL` instead of racing the result registers.
8. Host-side work still to do: register definitions and model entries, CLI commands, a `[faults]` / `[la]` section in `session.toml`, and a Pico GPIO input for `irq_out`.
