# Spec vs RTL

Scope: IRQ/LA clauses in `docs/INTERFACE.md`; RTL behavior is from the inspected block sources and production wrapper integration. `MATCH` means documented external behavior agrees. `SPEC-SILENT` means the document does not specify that detail; it is not an RTL defect finding. No RTL was changed.

## S0 result

The independent source `docs/INTERFACE.md` is present and was used for this comparison. Static review covers 33 atomic IRQ/LA requirements: 27 `MATCH`, 6 `SPEC-SILENT`, and 0 confirmed `MISMATCH`. `SPEC-SILENT` items are implementation choices, not confirmed defects. This is a document-to-source review only and does not demonstrate runtime behavior.

The three questioned behavior changes are not mismatches against this interface: the spec requires rollback before ACK; requires qualified dependent stall flags to be normalized before applying the watchdog ignore mask; and does not prescribe the shared prescaler's exact enable condition. The first two match the RTL; the last is spec-silent.

| REQ id | Spec location | Spec statement | RTL behavior | Classification |
|---|---|---|---|---|
| REQ-IRQ-001 | Register map | Word addresses 0x20-0x2F are IRQ; 0x30-0x3F are LA. | `irq_interface` splits on `csr_addr[4]` across the two 16-word windows. | MATCH |
| REQ-IRQ-002 | IRQ and LA, IRQ register map | IRQ 0x20-0x23 are RAW, mask, pending, W1C pending. | `irq_regs` implements raw read, mask read/write, `raw & mask` pending, and clear-write pulse. | MATCH |
| REQ-IRQ-003 | IRQ and LA, RAW and W1C paragraph | RAW bits [7:0] are native levels, [8] result-valid, [9] sticky fault, [10] config, [11] PHY, [13:12] watermarks, [14] bridge/FIFO, [15] LA; edge-latched events are W1C and levels clear at source. | `irq_event_capture` forms those bits; sticky bits use clear masks and event-set terms, while native flags and watermarks are not internally W1C-cleared. | MATCH |
| REQ-IRQ-004 | IRQ register map | 0x24 has a 2-bit action per cause for eight causes; 0x25 is W1C fault cause. | `irq_regs` stores actions and emits the cause-clear mask. | MATCH |
| REQ-IRQ-005 | IRQ register map | 0x26/0x27 are TX-low/RX-high thresholds with 9-bit counts and hysteresis in [15:12]. | `irq_controller` uses count bits [8:0] and hysteresis [15:12]; threshold state is hysteretic. | MATCH |
| REQ-IRQ-006 | IRQ register map | 0x28 is last fault bit index; 0x29 is drop count/stall flags and writing clears drops. | Fault result bits feed detail; the drop/stall word reads `{drop_cnt, stall_snap}` and any write pulses drop clear. | MATCH |
| REQ-IRQ-007 | IRQ register map | 0x2A/0x2B provide retry limits/timeouts and recovery status including last FIFO error. | `irq_regs` exposes retry config and recovery status; `irq_event_capture` supplies the last host/FIFO error code into status. | MATCH |
| REQ-IRQ-008 | IRQ register map | 0x2C is holdoff, but holdoff is disabled in this build for area. | Production top sets `ENABLE_HOLDOFF=0`; holdoff register remains readable/writable. | MATCH |
| REQ-IRQ-009 | IRQ register map; RAW/watchdog paragraph | 0x2D/0x2E configure watchdog limit, enable, and ignore mask; watchdog is initially disabled and ignore default is C0. | Reset values are limit 0, enable 0, ignore C0; counter advances on engine ticks. | MATCH |
| REQ-IRQ-010 | RAW/watchdog paragraph | C0 ignores descriptor and RX-gate waits; qualified overlapping dependent flags are removed before applying ignore mask. | RTL removes flag 6 under flag 7 and flags 5:4 under either 7:6 before testing the ignore mask. | MATCH |
| REQ-IRQ-011 | RAW/watchdog paragraph | Watchdog counts execution ticks, not wall-clock time; configure above longest legitimate delay. | The 12-bit watchdog counter increments only on `engine_tick` and resets on commit, inactive, or legitimate ignored wait. | MATCH |
| REQ-IRQ-012 | IRQ register map | 0x2F bit 2 is manual disarm, bit 4 release hold, bit 5 recover now. | `irq_regs` stores manual disarm as a level and emits release/recover one-cycle pulses. | MATCH |
| REQ-IRQ-013 | Actions paragraph | Per-cause actions are 0 report, 1 rollback+ACK (abort promotes to restart), 2 bounded recovery, 3 hold; config fault does not auto-restart. | `irq_event_capture` prioritizes/latches result action; FSM sequences tier-1 and tier-2 paths and treats nonzero config action as lock mode. | MATCH |
| REQ-IRQ-014 | Recovery paragraph | Hold/lockout requires release. | FSM remains in `S_HOLD` until `cmd_release`; lockout/disarm clear on release. | MATCH |
| REQ-IRQ-015 | Recovery paragraph | Recovery prevents conflicting writes, aborts/disarms before rollback, then ACK, TX flush, restart, optional re-arm. | Production top blocks action-policy writes while recovery busy; FSM tier-2 ordering is disarm, rollback, ACK/quiesce, TX flush, restart, optional re-arm. | MATCH |
| REQ-IRQ-016 | Recovery paragraph | Recovery policy changes while busy are rejected. | Production top suppresses writes to IRQ_FAULT_ACTIONS while `recovery_busy`; event capture also stores the decoded action for an event. | MATCH |
| REQ-IRQ-017 | Recovery / atomic RX paragraph | Atomic RX is needed for rollback; streaming data already published/read cannot be undone, and the tentative frame must fit available slots. | This is an integration/FIFO contract; IRQ/LA RTL issues rollback commands but does not reconstruct published streaming entries. | MATCH |
| REQ-IRQ-018 | Register map, 0x49 | 0x49[14] is recovery busy and [15] recovery hold. | Production top read mux maps `recovery_busy` to bit 14 and `recovery_hold` to bit 15. | MATCH |
| REQ-IRQ-019 | Register map, 0x2B | Recovery status includes last FIFO error; exact status bit positions and complete busy predicate are not defined. | RTL maps busy to status bit 1 and error code to [14:12]; busy ORs capture/event/decision/FSM activity. | SPEC-SILENT |
| REQ-IRQ-020 | Recovery paragraph | No tie-break is stated for a command grant arriving on the exact step-timeout edge. | RTL gives a simultaneous grant priority; timeout failure requires no grant on that edge. | SPEC-SILENT |
| REQ-IRQ-021 | Recovery paragraph | Busy policy writes are rejected, but action decode-at-capture/latching is not required as an implementation. | Event capture decodes and stores action at event detection; production top rejects policy writes while busy. | SPEC-SILENT |
| REQ-IRQ-022 | IRQ holdoff/watchdog/recovery paragraphs | No exact shared-prescaler enable or FSM wait-state enumeration is specified. | Prescaler runs while FSM busy or hold count nonzero; this build disables holdoff. Step counter advances only in named wait states. | SPEC-SILENT |
| REQ-IRQ-023 | Control/recovery paragraphs | Release is required for hold/lockout; release interaction with a pending decision is unspecified. | In IDLE, release clears retry/lock/fail only when no nonzero policy is pending; report-only pending events can satisfy that guard. | SPEC-SILENT |
| REQ-LA-001 | IRQ and LA register map | 0x30/0x31 provide arm, force, clear and armed/triggered/done/count/trigger-position status. | `la_regs` emits one-cycle controls and reads corresponding `la_capture` status. | MATCH |
| REQ-LA-002 | IRQ and LA register map | 0x32-0x34 are trigger mask/value/config; fields are post count [7:0], prescale [11:8], upper half [12], PC+instr [13], fault trigger [14], edge [15]. | `la_regs` stores these fields; `la_top` routes them to trigger/capture logic. | MATCH |
| REQ-LA-003 | IRQ and LA register map | 0x35-0x38 are read index, data LO, data HI, build info. | `la_regs` provides indexed 32-bit sample halves and a build constant. | MATCH |
| REQ-LA-004 | LA description | Capture depth is 4, width 32, with the listed GPIO/IRQ/engine/pulse vector layout. | Production `irq_interface` instantiates depth 4; `la_top` assembles the documented 32-bit vector. | MATCH |
| REQ-LA-005 | LA description | Auxiliary vector is `{11'b0, PC[4:0], instr[15:0]}`. | Production top assembles `{11'd0, pc, instr}` and selects it in aux mode. | MATCH |
| REQ-LA-006 | LA description | Read after DONE for coherent samples; pre-DONE reads may be live and are not frozen. | Capture memory is readable before DONE and freezes only in DONE; interface does not block early reads. | MATCH |
| REQ-LA-007 | LA description | Auto-increment occurs on completed HI read, not address request. | Production top qualifies `bus_hi_done` with completed read and address 0x37; register increments on that pulse. | MATCH |
| REQ-LA-008 | LA description | Interrupt fault trigger freezes capture with configured post count. | Fault trigger enters trigger path; capture stores trigger sample plus configured post samples, then enters DONE. | MATCH |
| REQ-LA-009 | LA description | Reserved IRQ/LA reads return zero; writes to read-only/reserved offsets are errors. | Register read defaults are zero; write-error decoders flag read-only and LA reserved offsets. | MATCH |
| REQ-LA-010 | LA register map/description | Build-info encoding, zero-mask comparator behavior, and exact edge-trigger sampling timing are not specified. | RTL returns a fixed capability encoding; zero mask never matches; edge history updates on sample ticks. | SPEC-SILENT |

## Requested behavior details

| Topic | Spec statement or omission | RTL observation |
|---|---|---|
| Watchdog flag normalization | Says qualified overlapping dependent flags are removed before mask; exact bit equations are unstated. | Bit 6 is suppressed by bit 7; bits 5:4 are suppressed under either 7:6, then ignore mask applies. Consistent with the stated rule. |
| Grant on timeout edge | No tie-break specified. | Grant wins; timeout failure requires no grant on that edge. |
| Tier ordering | Tier 1 says rollback then ACK. Recovery says disarm/abort, rollback, ACK, TX flush, restart, optional re-arm. | RTL order matches both sequences. |
| Action decode/latch | Busy policy changes rejected; decode/latch mechanism not prescribed. | Result action is decoded and latched at event capture; top rejects writes while busy. |
| RAW bit 9 | Sticky faulty result/watchdog/frame fault. | Sticky bit sets on faulty result, watchdog timeout, and frame-fault rising edge. |
| Recovery busy | 0x49[14] explicitly recovery busy; 0x2B includes last FIFO error but exact layout/predicate is unstated. | 0x49[14] and 0x2B[1] use `recovery_busy`; predicate includes capture/event/decision/FSM activity. |
| Prescaler / timeout counter | Exact shared-prescaler enable and wait-state enumeration are unspecified. | 6-bit prescaler runs while busy or hold count nonzero; configured build disables holdoff. Step timeout counts only named wait states. |
| Release during pending decision | Release required for hold/lockout; pending-decision behavior is unspecified. | Release is conditional on no nonzero policy being pending; report-only pending events can meet that guard. |

## Separate S1 lint observations

The no-waiver baseline used Verilator `--lint-only -Wall` and reported only `UNUSEDSIGNAL`. The current `make lint` run still uses `-Wall`, with five narrowly scoped rules in `lint.vlt`; it reports no remaining warnings. No broad `-Wno-*` option is used:

| Classification | Signals | RTL interpretation |
|---|---|---|
| Interface width | `gpio_in/out/oe[7:4]` | The analyzer receives only the lower four GPIO bits. |
| Unconsumed stored fields | `tx_thr[11:9]`, `rx_thr[11:9]`, `retry_cfg[7:5]` | The interface does not explicitly label these bits reserved. RTL control logic does not consume them; the register words retain writes and read them back. |
| Source-owned/non-sticky clear bits | `clr_pending[13:12,8:0]` in `irq_event_capture` | Watermarks are live levels; `[7:0]` goes to external IRQ sources; result-valid uses a separate ACK command. In particular, `clr_pending[8]` is unused. |

Without the VLT file, these warnings are fatal. With the five documented waivers, all ten Verilator top-level checks pass; other warning classes remain enabled. Per-module Yosys native logs are under `reports/s1/yosys/`.