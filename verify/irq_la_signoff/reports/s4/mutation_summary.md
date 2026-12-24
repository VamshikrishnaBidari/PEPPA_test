# S4 Mutation Testing Summary

Injected **33 single-fault RTL mutants** across all 10 IRQ/LA modules in isolated temporary workspaces (`src/` untouched; unmutated baseline `M00` verified 17/17 PASS first). Runtime: 44.9s.

## Scoreboard

| Suite | Mutants Tested | Killed | Survived | Score |
|---|---:|---:|---:|---:|
| S2 Directed Simulation (`test_irq_la`, 17 tests) | 33 | 23 | 10 | **69.7%** |
| S3 Formal (`bmc` + `prove`, 5 core modules) | 19 | 19 | 0 | **100.0%** |
| **Combined S2 + S3** | **33** | **33** | **0** | **100.0%** |

## Per-Mutant Results

| ID | Module | Requirement | Mutation | S2 Sim | S3 Formal | Combined |
|---|---|---|---|---|---|---|
| M01 | `irq_interface` | REQ-IRQ-001 | Invert IRQ/LA CSR bank decode bit [4] | KILLED (`13/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M02 | `irq_interface` | REQ-LA-009 | Suppress CSR write-error pulse (stuck 0) | KILLED (`1/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M03 | `irq_interface` | REQ-IRQ-001 | Swap IRQ and LA CSR readback mux | KILLED (`14/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M04 | `irq_controller` | REQ-IRQ-005 | Off-by-one TX watermark hysteresis release (> to >=) | KILLED (`1/17 failed (watermark_hysteresis)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M05 | `irq_controller` | REQ-IRQ-005 | Disable RX threshold==0 disable guard | KILLED (`2/17 failed (irq_mask_pending_clear_and_pin)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M06 | `irq_controller` | REQ-IRQ-012 | Bypass disarm gating on seq_en_gated | KILLED (`1/17 failed (manual_disarm_action_three_hold_and_recover_now)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M07 | `irq_controller` | REQ-IRQ-002 | Bypass IRQ enable mask (pending = raw) | KILLED (`1/17 failed (irq_mask_pending_clear_and_pin)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M08 | `irq_regs` | REQ-LA-009 | Omit read-only write error for 0x28 (IRQ_FAULT_DETAIL) | KILLED (`1/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M09 | `irq_regs` | REQ-IRQ-009 | Corrupt watchdog ignore-mask reset default (0xC0 -> 0x00) | KILLED (`1/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M10 | `irq_regs` | REQ-IRQ-012 | Wrong bit decode for cmd_release (bit 4 -> bit 3) | KILLED (`2/17 failed (config_fault_locks_without_restart_and_release_clears_hold)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M11 | `irq_watchdog` | REQ-IRQ-010 | Drop dependent stall-flag normalization on bits [5:4] | KILLED (`1/17 failed (watchdog_counts_engine_ticks_and_honors_ignore_mask)`) | KILLED (`bmc_cex`) | **KILLED** |
| M12 | `irq_watchdog` | REQ-IRQ-009 | Remove limit==0 watchdog disable check | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M13 | `irq_watchdog` | REQ-IRQ-011 | Count wall-clock cycles instead of engine tick | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M14 | `irq_watchdog` | REQ-IRQ-011 | Off-by-one watchdog trip comparator (>= to >) | KILLED (`1/17 failed (watchdog_counts_engine_ticks_and_honors_ignore_mask)`) | KILLED (`bmc_cex`) | **KILLED** |
| M15 | `irq_event_capture` | REQ-IRQ-003 | Stop masking CRC bit [4] on aborted frames | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M16 | `irq_event_capture` | REQ-IRQ-003 | Disable self-abort suppression during fsm_disarm | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M17 | `irq_event_capture` | REQ-IRQ-013 | Disable Tier-1 abort promotion to Tier-2 | KILLED (`1/17 failed (tier_one_abort_promotes_to_restart)`) | KILLED (`bmc_cex`) | **KILLED** |
| M18 | `irq_event_capture` | REQ-IRQ-003 | Flip W1C priority on st_ff (clear overrides simultaneous fault) | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M19 | `irq_recovery_fsm` | REQ-IRQ-020 | Break grant-wins-over-timeout tie-break on timeout edge | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M20 | `irq_recovery_fsm` | REQ-IRQ-013 | Allow config fault to auto-restart (M_LOCK -> M_RESTART) | KILLED (`1/17 failed (config_fault_locks_without_restart_and_release_clears_hold)`) | KILLED (`bmc_cex`) | **KILLED** |
| M21 | `irq_recovery_fsm` | REQ-IRQ-007 | Ignore retry_exhausted lockout on Tier-2 | KILLED (`1/17 failed (zero_retry_limit_locks_without_restart)`) | KILLED (`bmc_cex`) | **KILLED** |
| M22 | `irq_recovery_fsm` | REQ-IRQ-015 | Skip Tier-1 RX rollback (jump straight to S_T1_ACK) | KILLED (`2/17 failed (tier_one_recovery_rolls_back_before_ack)`) | KILLED (`bmc_cex`) | **KILLED** |
| M23 | `irq_recovery_fsm` | REQ-IRQ-014 | Auto-exit S_HOLD without waiting for cmd_release | KILLED (`4/17 failed (config_fault_locks_without_restart_and_release_clears_hold)`) | KILLED (`bmc_cex`) | **KILLED** |
| M24 | `la_top` | REQ-LA-005 | Bypass aux-source mux in la_top (always vec_n) | KILLED (`1/17 failed (la_force_capture_readback_and_auto_increment)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M25 | `la_top` | REQ-LA-006 | Keep la_trig_out asserted after DONE | KILLED (`1/17 failed (la_force_capture_readback_and_auto_increment)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M26 | `la_regs` | REQ-LA-009 | Omit write error on reserved LA offsets (>= 0x38) | KILLED (`1/17 failed (csr_register_access_and_readback)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M27 | `la_regs` | REQ-LA-007 | Disable LA_DATA_HI read auto-increment | KILLED (`1/17 failed (la_force_capture_readback_and_auto_increment)`) | N/A (`not_in_s3_scope`) | **KILLED** |
| M28 | `la_trigger` | REQ-LA-002 | Ignore half_sel upper-half compare selection | KILLED (`1/17 failed (la_masked_compare_selects_low_and_upper_halves)`) | KILLED (`bmc_cex`) | **KILLED** |
| M29 | `la_trigger` | REQ-LA-010 | Allow zero trigger mask to match | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M30 | `la_trigger` | REQ-LA-002 | Ignore edge_mode (always level-triggered) | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M31 | `la_capture` | REQ-LA-008 | Remove post_count clamp to DEPTH - 1 | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M32 | `la_capture` | REQ-LA-003 | Return raw ring entry instead of 0 when rd_index >= count | SURVIVED (`0/17 failed`) | KILLED (`bmc_cex`) | **KILLED** |
| M33 | `la_capture` | REQ-LA-008 | Off-by-one post-trigger stop condition (post_left == 1 -> 0) | KILLED (`1/17 failed (la_force_capture_readback_and_auto_increment)`) | KILLED (`bmc_cex`) | **KILLED** |

## Survivor & Complementary-Kill Analysis

Mutants that **survived S2 directed simulation** but were **killed by S3 formal**:

- **M12** (`irq_watchdog`, REQ-IRQ-009): Remove limit==0 watchdog disable check — caught by `bmc_cex`.
- **M13** (`irq_watchdog`, REQ-IRQ-011): Count wall-clock cycles instead of engine tick — caught by `bmc_cex`.
- **M15** (`irq_event_capture`, REQ-IRQ-003): Stop masking CRC bit [4] on aborted frames — caught by `bmc_cex`.
- **M16** (`irq_event_capture`, REQ-IRQ-003): Disable self-abort suppression during fsm_disarm — caught by `bmc_cex`.
- **M18** (`irq_event_capture`, REQ-IRQ-003): Flip W1C priority on st_ff (clear overrides simultaneous fault) — caught by `bmc_cex`.
- **M19** (`irq_recovery_fsm`, REQ-IRQ-020): Break grant-wins-over-timeout tie-break on timeout edge — caught by `bmc_cex`.
- **M29** (`la_trigger`, REQ-LA-010): Allow zero trigger mask to match — caught by `bmc_cex`.
- **M30** (`la_trigger`, REQ-LA-002): Ignore edge_mode (always level-triggered) — caught by `bmc_cex`.
- **M31** (`la_capture`, REQ-LA-008): Remove post_count clamp to DEPTH - 1 — caught by `bmc_cex`.
- **M32** (`la_capture`, REQ-LA-003): Return raw ring entry instead of 0 when rd_index >= count — caught by `bmc_cex`.

Zero combined survivors: every injected fault across all 10 modules was detected by S2 simulation and/or S3 formal.
