# Stage S4 Adversarial Mutation Testing Summary (`c4e9cda`)

- **Total Mutants:** 56 single-fault mutants across 14 modules (incl. arbiter & dual-engine isolation).
- **S2 Simulation Kill Score:** **51/56 (91.1%)**
- **S3 Formal Kill Score (in-scope modules):** **24/39 (61.5%)**
- **Combined S2 + S3 Kill Score:** **56/56 (100.0%)**
- **Total Elapsed Time:** 80.3s (`S4_JOBS=4`)

| ID | File | Category | S2 | S3 | Combined | Description |
| --- | --- | --- | :---: | :---: | :---: | --- |
| M01 | `crc_engine.v` | bit-order | KILLED (`3/3_fail(test_standard_known_vectors)`) | N/A (`not_in_s3`) | **KILLED** | Swap reflected/non-reflected feedback tap |
| M02 | `crc_engine.v` | inverted | KILLED (`3/3_fail(test_standard_known_vectors)`) | N/A (`not_in_s3`) | **KILLED** | Invert polynomial XOR feedback polarity |
| M03 | `crc_engine.v` | bypass | KILLED (`1/3_fail(test_constrained_random_crc)`) | N/A (`not_in_s3`) | **KILLED** | Bypass width mask on residue match_ok |
| M04 | `crc_engine.v` | priority | KILLED (`2/3_fail(test_edge_cases_and_icg_reset)`) | N/A (`not_in_s3`) | **KILLED** | Lose seed_en priority on coincident step_en |
| M05 | `clk_divider.v` | bypass | KILLED (`2/2_fail(test_directed_divisors_and_live_chan)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass div_int==0 silence guard |
| M06 | `clk_divider.v` | boundary | KILLED (`1/2_fail(test_directed_divisors_and_live_chan)`) | KILLED (`bmc_cex`) | **KILLED** | Suppress fire when acc==0 (breaks div=1) |
| M07 | `clk_divider.v` | arith | KILLED (`2/2_fail(test_directed_divisors_and_live_chan)`) | KILLED (`bmc_cex`) | **KILLED** | Drop fractional remainder on tick fire |
| M08 | `clk_divider.v` | reset | SURVIVED (`0/2_failed`) | KILLED (`bmc_cex`) | **KILLED** | Reset tick to 1 instead of 0 |
| M09 | `osr_v6.v` | boundary | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Off-by-one width clamp (31 instead of 32) |
| M10 | `osr_v6.v` | bypass | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass bits_left!=0 underflow guard on shift |
| M11 | `osr_v6.v` | bypass | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass empty-zeroing of bit_out |
| M12 | `osr_v6.v` | off-by-one | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Decrement bits_left by 2 instead of 1 |
| M13 | `isr_v5.v` | bypass | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass >32 saturation on load_width |
| M14 | `isr_v5.v` | bypass | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass >=32 saturation on multi_shift |
| M15 | `isr_v5.v` | bypass | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Bypass <32 saturation on serial shift count |
| M16 | `isr_v5.v` | off-by-one | KILLED (`1/2_fail(test_osr_v6_and_isr_v5_directed_and_)`) | KILLED (`bmc_cex`) | **KILLED** | Off-by-one isr_full threshold at 31 |
| M17 | `frame_config_v4.v` | bypass | SURVIVED (`0/6_failed`) | KILLED (`bmc_cex`) | **KILLED** | Bypass 0xFFFF append_start fallback to crc_end |
| M18 | `frame_config_v4.v` | inverted | KILLED (`3/6_fail(test_all_opcodes_boundaries_stalls_w)`) | KILLED (`bmc_cex`) | **KILLED** | Invert dir_msb polarity on CSR 13 write |
| M19 | `frame_config_v4.v` | stuck | SURVIVED (`0/6_failed`) | KILLED (`bmc_cex`) | **KILLED** | Stuck div_int write to constant 1 |
| M20 | `frame_config_v4.v` | boundary | KILLED (`1/6_fail(test_coverage_closure_modes_traps_ir)`) | KILLED (`bmc_cex`) | **KILLED** | Drop MSB of bus_trap_pc on CSR 23 write |
| M21 | `pc_control_v3.v` | bypass | SURVIVED (`0/6_failed`) | KILLED (`bmc_cex`) | **KILLED** | Bypass !trap_pending block on instr_execute_en |
| M22 | `pc_control_v3.v` | priority | KILLED (`1/6_fail(test_coverage_closure_modes_traps_ir)`) | KILLED (`bmc_cex`) | **KILLED** | Swap trap_pc0 and trap_pc1 vectors |
| M23 | `pc_control_v3.v` | off-by-one | KILLED (`1/6_fail(test_all_opcodes_boundaries_stalls_w)`) | KILLED (`bmc_cex`) | **KILLED** | Off-by-one wrap_top boundary (wrap_top-1) |
| M24 | `pc_control_v3.v` | inverted | SURVIVED (`0/6_failed`) | KILLED (`bmc_cex`) | **KILLED** | Invert JMP PIN condition |
| M25 | `host_spi_ctrl_v2.v` | bypass | KILLED (`1/3_fail(test_errors_truncation_extra_clks_an)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass fixed-mode FIFO address validation |
| M26 | `host_spi_ctrl_v2.v` | bypass | KILLED (`1/3_fail(test_errors_truncation_extra_clks_an)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass increment-mode address wrap check |
| M27 | `host_spi_ctrl_v2.v` | bypass | KILLED (`1/3_fail(test_errors_truncation_extra_clks_an)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Suppress truncated-frame spi_err code 3 |
| M28 | `host_spi_ctrl_v2.v` | stuck | KILLED (`3/3_fail(test_mode0_1wire_and_split_quad)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Stuck increment burst address (no +1) |
| M29 | `host_spi_ctrl_v2.v` | bypass | KILLED (`1/3_fail(test_errors_truncation_extra_clks_an)`) | KILLED (`prove_cex`) | **KILLED** | Bypass bus_err abort to FAILED state |
| M30 | `gpio_pad_mux_v4.v` | stuck | KILLED (`1/2_fail(test_constrained_random_gpio_mux)`) | N/A (`not_in_s3`) | **KILLED** | Drop preset_strobe high-pin preset |
| M31 | `gpio_pad_mux_v4.v` | bypass | KILLED (`2/2_fail(test_open_drain_a1_tms_deglitch_and_)`) | N/A (`not_in_s3`) | **KILLED** | Bypass open-drain drive-low protection |
| M32 | `gpio_pad_mux_v4.v` | bypass | KILLED (`2/2_fail(test_open_drain_a1_tms_deglitch_and_)`) | N/A (`not_in_s3`) | **KILLED** | Bypass JTAG aux pin conflict check |
| M33 | `gpio_pad_mux_v4.v` | stuck | KILLED (`1/2_fail(test_constrained_random_gpio_mux)`) | N/A (`not_in_s3`) | **KILLED** | Drop Finding A1 pin_written tracking |
| M34 | `decoder_v4.v` | off-by-one | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Off-by-one illegal WAIT IRQ operand (<=8) |
| M35 | `decoder_v4.v` | bypass | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Bypass OUT PINS operand==1 guard |
| M36 | `decoder_v4.v` | stuck | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Drop IN .RPT sub_op decode |
| M37 | `frame_lifecycle_v5.v` | stuck | KILLED (`1/6_fail(test_descriptor_frames_phy_and_all_f)`) | N/A (`not_in_s3`) | **KILLED** | Suppress RX CRC mismatch result_status[4] |
| M38 | `frame_lifecycle_v5.v` | stuck | KILLED (`1/6_fail(test_descriptor_frames_phy_and_all_f)`) | N/A (`not_in_s3`) | **KILLED** | Suppress PHY error result_status[5] |
| M39 | `frame_lifecycle_v5.v` | off-by-one | KILLED (`1/6_fail(test_descriptor_frames_phy_and_all_f)`) | N/A (`not_in_s3`) | **KILLED** | Off-by-one frame_last boundary (length vs length-1) |
| M40 | `phy_accel.v` | off-by-one | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Off-by-one default bit-stuff limit (6 vs 5) |
| M41 | `phy_accel.v` | off-by-one | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Off-by-one needs_stuff trigger (> instead of >=) |
| M42 | `phy_accel.v` | stuck | KILLED (`1/6_fail(test_s4_mutant_killers_decoder_and_p)`) | N/A (`not_in_s3`) | **KILLED** | Drop PHY error_sticky clear strobe |
| M43 | `p4_fifo_dual.v` | arbiter | KILLED (`1/4_fail(test_s4_arbiter_turn_and_rr_wrap)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Stuck urgent arbiter turn on E0 (fairness fault) |
| M44 | `p4_fifo_dual.v` | arbiter | KILLED (`1/4_fail(test_s4_arbiter_turn_and_rr_wrap)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Off-by-one round-robin modulo wrap (>6 vs >=6) |
| M45 | `p4_fifo_dual.v` | isolation | KILLED (`3/4_fail(test_exact_128tx_64rx_boundaries_ove)`) | KILLED (`bmc_cex`) | **KILLED** | E1 RX write clobbers E0 SRAM bank (addr[8]=0) |
| M46 | `p4_fifo_dual.v` | rollback | KILLED (`2/4_fail(test_atomic_rx_rollback_commit_flush)`) | KILLED (`bmc_cex`) | **KILLED** | Drop E0 atomic RX rollback pointer rewind |
| M47 | `p4_fifo_dual.v` | boundary | KILLED (`1/4_fail(test_exact_128tx_64rx_boundaries_ove)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass E0 TX capacity-full overflow guard |
| M48 | `p4_fifo_dual.v` | arbiter | KILLED (`3/4_fail(test_exact_128tx_64rx_boundaries_ove)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Drop E1 RX write grant in arbiter |
| M49 | `irq_la_dual.v` | isolation | KILLED (`2/7_fail(test_dual_csr_defaults_isolation_and)`) | KILLED (`bmc_cex`) | **KILLED** | E1 IRQ CSR writes leak into E0 (drop ~csr_eng) |
| M50 | `irq_la_dual.v` | isolation | KILLED (`1/7_fail(test_s4_la_event_iso_and_wr_allow1)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Shared LA event leaks to E0 when watching E1 |
| M51 | `irq_la_dual.v` | isolation | KILLED (`1/7_fail(test_modified_irq_event_capture_la_d)`) | SURVIVED (`all_formal_pass`) | **KILLED** | LA fault_trigger mux stuck on E0 |
| M52 | `irq_la_dual.v` | bypass | KILLED (`1/7_fail(test_s4_la_event_iso_and_wr_allow1)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass E1 IRQ CSR write-allow gate |
| M53 | `tt_um_protocol_emulator.v` | isolation | KILLED (`1/3_fail(test_s4_armed1_oe_and_qspi_cs_squelc)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass armed1 gate on E1 GPIO OE |
| M54 | `tt_um_protocol_emulator.v` | stuck | KILLED (`1/3_fail(test_sync_irq_live_dual_recovery_and)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Break E0->E1 Sync-IRQ cross-trigger |
| M55 | `tt_um_protocol_emulator.v` | pin-safety | KILLED (`1/3_fail(test_s4_armed1_oe_and_qspi_cs_squelc)`) | SURVIVED (`all_formal_pass`) | **KILLED** | Bypass ~ui_in[0] CS_N gate on QSPI DO |
| M56 | `tt_um_protocol_emulator.v` | isolation | KILLED (`1/3_fail(test_sync_irq_live_dual_recovery_and)`) | SURVIVED (`all_formal_pass`) | **KILLED** | E0 CSR writes leak into E1 at top level |
