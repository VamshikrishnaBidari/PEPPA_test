# S3 Formal Verification Summary

SymbiYosys (`sby` v0.72, `smtbmc yices`) unbounded k-induction (`prove`), bounded reference-model equivalence (`bmc`), and reachability (`cover`) across five IRQ/LA core modules (15 tasks total). All wrappers use `` `default_nettype none `` and public module ports only (zero `src/` edits, zero hierarchical references).

| Module | Task | Status | Engine Result | Runtime (s) | Mapped S0 Requirements | Verified Properties |
|---|---|---|---|---:|---|---|
| `irq_watchdog` | `prove` | **PASS** | `pass` | 0.32 | REQ-IRQ-009, REQ-IRQ-010, REQ-IRQ-011 | Reset, tick-only counting, commit/inactive clear, stall-flag normalization before ignore mask, one-shot trip, re-arm lockout, full 20-cycle shadow-model equivalence. |
| `irq_watchdog` | `bmc` | **PASS** | `pass` | 0.89 | REQ-IRQ-009, REQ-IRQ-010, REQ-IRQ-011 | Reset, tick-only counting, commit/inactive clear, stall-flag normalization before ignore mask, one-shot trip, re-arm lockout, full 20-cycle shadow-model equivalence. |
| `irq_watchdog` | `cover` | **PASS** | `pass` | 0.33 | REQ-IRQ-009, REQ-IRQ-010, REQ-IRQ-011 | Reset, tick-only counting, commit/inactive clear, stall-flag normalization before ignore mask, one-shot trip, re-arm lockout, full 20-cycle shadow-model equivalence. |
| `la_trigger` | `prove` | **PASS** | `pass` | 0.31 | REQ-LA-002, REQ-LA-008, REQ-LA-010 | Zero-mask non-match, disarmed gating, half-select masked compare, edge-mode single-fire, async force/fault trigger, full 16-cycle shadow-model equivalence. |
| `la_trigger` | `bmc` | **PASS** | `pass` | 0.32 | REQ-LA-002, REQ-LA-008, REQ-LA-010 | Zero-mask non-match, disarmed gating, half-select masked compare, edge-mode single-fire, async force/fault trigger, full 16-cycle shadow-model equivalence. |
| `la_trigger` | `cover` | **PASS** | `pass` | 0.32 | REQ-LA-002, REQ-LA-008, REQ-LA-010 | Zero-mask non-match, disarmed gating, half-select masked compare, edge-mode single-fire, async force/fault trigger, full 16-cycle shadow-model equivalence. |
| `la_capture` | `prove` | **PASS** | `pass` | 0.60 | REQ-LA-001, REQ-LA-004, REQ-LA-006, REQ-LA-008 | DEPTH=4 invariants, clear reset, DONE buffer/readout freeze, aux raw bypass, pulse accumulation, bounded trig_idx < n_valid. |
| `la_capture` | `bmc` | **PASS** | `pass` | 2.92 | REQ-LA-001, REQ-LA-004, REQ-LA-006, REQ-LA-008 | DEPTH=4 invariants, clear reset, DONE buffer/readout freeze, aux raw bypass, pulse accumulation, bounded trig_idx < n_valid. |
| `la_capture` | `cover` | **PASS** | `pass` | 0.43 | REQ-LA-001, REQ-LA-004, REQ-LA-006, REQ-LA-008 | DEPTH=4 invariants, clear reset, DONE buffer/readout freeze, aux raw bypass, pulse accumulation, bounded trig_idx < n_valid. |
| `irq_event_capture` | `prove` | **PASS** | `pass` | 0.61 | REQ-IRQ-003, REQ-IRQ-004, REQ-IRQ-006, REQ-IRQ-013 | Level vs sticky RAW bits, set-over-clear W1C priority, CRC masking on aborts, self-abort suppression, Tier-1 abort promotion, drop_cnt saturation. |
| `irq_event_capture` | `bmc` | **PASS** | `pass` | 0.61 | REQ-IRQ-003, REQ-IRQ-004, REQ-IRQ-006, REQ-IRQ-013 | Level vs sticky RAW bits, set-over-clear W1C priority, CRC masking on aborts, self-abort suppression, Tier-1 abort promotion, drop_cnt saturation. |
| `irq_event_capture` | `cover` | **PASS** | `pass` | 0.41 | REQ-IRQ-003, REQ-IRQ-004, REQ-IRQ-006, REQ-IRQ-013 | Level vs sticky RAW bits, set-over-clear W1C priority, CRC masking on aborts, self-abort suppression, Tier-1 abort promotion, drop_cnt saturation. |
| `irq_recovery_fsm` | `prove` | **PASS** | `pass` | 0.53 | REQ-IRQ-007, REQ-IRQ-012, REQ-IRQ-013, REQ-IRQ-014, REQ-IRQ-015, REQ-IRQ-020 | Exact disarm partition, command opcode legality, Tier-1/Tier-2 command graph, hold persistence until cmd_release, config-fault & retry-exhaustion M_LOCK isolation, step-timeout lockout, grant-wins-tie. |
| `irq_recovery_fsm` | `bmc` | **PASS** | `pass` | 3.67 | REQ-IRQ-007, REQ-IRQ-012, REQ-IRQ-013, REQ-IRQ-014, REQ-IRQ-015, REQ-IRQ-020 | Exact disarm partition, command opcode legality, Tier-1/Tier-2 command graph, hold persistence until cmd_release, config-fault & retry-exhaustion M_LOCK isolation, step-timeout lockout, grant-wins-tie. |
| `irq_recovery_fsm` | `cover` | **PASS** | `pass` | 0.79 | REQ-IRQ-007, REQ-IRQ-012, REQ-IRQ-013, REQ-IRQ-014, REQ-IRQ-015, REQ-IRQ-020 | Exact disarm partition, command opcode legality, Tier-1/Tier-2 command graph, hold persistence until cmd_release, config-fault & retry-exhaustion M_LOCK isolation, step-timeout lockout, grant-wins-tie. |

Totals: **15/15 PASS**, 0 FAIL.
