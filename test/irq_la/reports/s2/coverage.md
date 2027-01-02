# S2 Requirement Coverage

The combined S2 target runs 17 direct `irq_interface` tests (`LA_DEPTH=4`, `LA_PTR_W=2`, `ENABLE_HOLDOFF=0`), 2 `p4_fifo` tests (`USE_SRAM=0`), 1 RTL-only white-box full-chip test (`sim/top/test_top_rtl.py`), and 1 GLS-safe public-pin full-chip test (`test/test.py::spi_to_engine`). All 21 tests pass under native OSS Icarus 14.0.

| Requirement | S2 status | Evidence | Scope exercised or remaining limitation |
|---|---|---|---|
| REQ-IRQ-001 | PASS | `csr_register_access_and_readback`, `spi_to_engine` | IRQ (0x20-0x2F) and LA (0x30-0x3F) bank decode and full-chip SPI access. |
| REQ-IRQ-002 | PASS | `csr_register_access_and_readback`, `irq_mask_pending_clear_and_pin` | IRQ 0x20-0x23 RAW, mask, pending (raw & mask), and W1C clear. |
| REQ-IRQ-003 | PASS | `irq_mask_pending_clear_and_pin`, `sticky_irq_sources_clear_at_their_sources`, `la_force_capture_readback_and_auto_increment` | All RAW [15:0] bit roles; W1C sticky bits vs source-cleared levels and separate result ACK. |
| REQ-IRQ-004 | PASS | `csr_register_access_and_readback`, `tier_one_recovery_rolls_back_before_ack` | 0x24 per-cause 2-bit action policy and 0x25 W1C fault cause register. |
| REQ-IRQ-005 | PASS | `csr_register_access_and_readback`, `watermark_hysteresis` | 0x26/0x27 TX-low and RX-high 9-bit thresholds, 4-bit hysteresis [15:12], and threshold-zero disable. |
| REQ-IRQ-006 | PASS | `tier_one_recovery_rolls_back_before_ack` | 0x28 last fault bit index and 0x29 drop count/stall snapshot with write-to-clear drops. |
| REQ-IRQ-007 | PASS | `csr_register_access_and_readback`, `zero_retry_limit_locks_without_restart`, `recovery_wait_timeout_locks_out`, `sticky_irq_sources_clear_at_their_sources` | 0x2A retry/timeout config and 0x2B recovery status including last FIFO error. |
| REQ-IRQ-008 | PASS | `csr_register_access_and_readback`, `watermark_hysteresis` | 0x2C holdoff readable/writable while disabled in production build (ENABLE_HOLDOFF=0). |
| REQ-IRQ-009 | PASS | `csr_register_access_and_readback`, `watchdog_counts_engine_ticks_and_honors_ignore_mask` | 0x2D/0x2E watchdog limit/enable/ignore mask; reset defaults disabled and ignore mask 0xC0. |
| REQ-IRQ-010 | PASS | `watchdog_counts_engine_ticks_and_honors_ignore_mask` | 0xC0 ignores descriptor/RX-gate waits; overlapping dependent stall flags normalized before ignore mask. |
| REQ-IRQ-011 | PASS | `watchdog_counts_engine_ticks_and_honors_ignore_mask` | Watchdog counts engine execution ticks (not wall-clock cycles) and resets on commit/inactive/ignored waits. |
| REQ-IRQ-012 | PASS | `config_fault_locks_without_restart_and_release_clears_hold`, `manual_disarm_action_three_hold_and_recover_now` | 0x2F bit 2 manual disarm, bit 4 release hold, bit 5 recover now. |
| REQ-IRQ-013 | PASS | `report_only_action_does_not_issue_recovery`, `tier_one_recovery_rolls_back_before_ack`, `tier_one_abort_promotes_to_restart`, `tier_two_recovery_command_order`, `config_fault_locks_without_restart_and_release_clears_hold`, `manual_disarm_action_three_hold_and_recover_now` | Actions 0-3, Tier-1 abort promotion to restart, and config-fault lockout without auto-restart. |
| REQ-IRQ-014 | PASS | `config_fault_locks_without_restart_and_release_clears_hold`, `manual_disarm_action_three_hold_and_recover_now` | Hold/lockout persists until explicit cmd_release. |
| REQ-IRQ-015 | PASS | `tier_one_recovery_rolls_back_before_ack`, `tier_two_recovery_command_order`, `recovery_busy_mux_and_policy_write_gate` | Tier-1 rollback->ACK; Tier-2 disarm->rollback->ACK->TX flush->restart->re-arm; busy write blocking. |
| REQ-IRQ-016 | PASS | `recovery_busy_mux_and_policy_write_gate` | Production top rejects writes to 0x24 while recovery_busy (RTL white-box Force in sim/top). |
| REQ-IRQ-017 | PARTIAL | `atomic_rx_commit_and_rollback`, `atomic_rx_capacity_commit_and_order` | FIFO commit/rollback and 4-entry capacity verified at USE_SRAM=0; not yet driven through a live faulty production frame. |
| REQ-IRQ-018 | PASS | `recovery_busy_mux_and_policy_write_gate` | Production top maps recovery_busy to 0x49[14] and recovery_hold to 0x49[15] (RTL white-box Force in sim/top). |
| REQ-IRQ-019 | PARTIAL | `sticky_irq_sources_clear_at_their_sources` | Last FIFO error is observable; exact 0x2B bit layout and full busy predicate are unspecified in docs/INTERFACE.md. |
| REQ-IRQ-020 | SPEC-SILENT | Not applicable | Simultaneous grant on step-timeout edge tie-break is unspecified in docs/INTERFACE.md. |
| REQ-IRQ-021 | PASS | `recovery_busy_mux_and_policy_write_gate` | Busy policy write rejection verified; event-time action-latch implementation detail is non-normative. |
| REQ-IRQ-022 | SPEC-SILENT | Not applicable | Exact shared-prescaler enable equation and wait-state enumeration are unspecified. |
| REQ-IRQ-023 | SPEC-SILENT | Not applicable | cmd_release interaction with a pending decision is unspecified. |
| REQ-LA-001 | PASS | `csr_register_access_and_readback`, `la_force_capture_readback_and_auto_increment`, `la_fault_trigger_waits_for_sample_and_capture_freezes` | 0x30/0x31 arm, force, clear controls and armed/triggered/done/count/trigger-position status. |
| REQ-LA-002 | PASS | `csr_register_access_and_readback`, `la_fault_trigger_waits_for_sample_and_capture_freezes`, `la_masked_compare_selects_low_and_upper_halves` | 0x32-0x34 trigger mask/value/config fields (post count, prescale, upper half, aux mode, fault trigger, edge). |
| REQ-LA-003 | PASS | `csr_register_access_and_readback`, `la_force_capture_readback_and_auto_increment` | 0x35-0x38 read index, data LO, data HI, and build info readback. |
| REQ-LA-004 | PASS | `la_sample_matches_documented_vector_layout`, `la_force_capture_readback_and_auto_increment` | Depth-4, width-32 ring capture with documented GPIO/IRQ/engine/pulse vector layout. |
| REQ-LA-005 | PARTIAL | `la_force_capture_readback_and_auto_increment` | Aux capture path verified on irq_interface; production-top {11'd0, PC, instr} wire-up not yet exercised over SPI. |
| REQ-LA-006 | PASS | `la_force_capture_readback_and_auto_increment`, `la_fault_trigger_waits_for_sample_and_capture_freezes` | Capture freezes at DONE for coherent readout; pre-DONE buffer remains live. |
| REQ-LA-007 | PARTIAL | `la_force_capture_readback_and_auto_increment` | Unit bus_hi_done auto-increment verified; production-top rd_done && addr==0x37 gating not yet exercised over SPI. |
| REQ-LA-008 | PASS | `la_fault_trigger_waits_for_sample_and_capture_freezes` | Interrupt fault trigger captures trigger sample + configured post count and enters DONE. |
| REQ-LA-009 | PASS | `csr_register_access_and_readback` | Reserved IRQ/LA reads return zero; writes to read-only and reserved offsets assert write error. |
| REQ-LA-010 | SPEC-SILENT | Not applicable | Build-info encoding, zero-mask comparator semantics, and exact edge-history timing are unspecified. |

Status totals: 25 `PASS`, 4 `PARTIAL`, 4 `SPEC-SILENT` (33 total, aligned 1-to-1 with `spec_vs_rtl.md`). Raw logs/XML: `sim.log`, `results.xml`, `fifo_results.xml`, `top_results.xml`, and `test/results.xml`.
