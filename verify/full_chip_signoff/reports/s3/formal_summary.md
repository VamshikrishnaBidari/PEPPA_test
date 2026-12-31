# Stage S3 Formal Verification Summary (`c4e9cda`)

- **Tool:** SymbiYosys v0.72 + Yices-SMT2 / Bitwuzla (per-task timeout: `90s`; `async2sync` for single-clock modules, `multiclock on` + `clk2fflogic` for modules with `src/cg_cell.v`).
- **Result:** **39/39 tasks PASS**.

| Suite | Task | Depth | Result | Runtime | Scope |
| --- | --- | ---: | :---: | ---: | --- |
| `clk_divider` | prove | 6 | PASS | 0.29s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `clk_divider` | bmc | 12 | PASS | 4.97s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `clk_divider` | cover | 14 | PASS | 0.29s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `frame_config_v4` | prove | 6 | PASS | 5.34s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `frame_config_v4` | bmc | 16 | PASS | 6.75s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `frame_config_v4` | cover | 12 | PASS | 0.36s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `pc_control_v3` | prove | 8 | PASS | 0.35s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `pc_control_v3` | bmc | 20 | PASS | 0.44s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `pc_control_v3` | cover | 20 | PASS | 0.40s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `host_spi_ctrl_v2` | prove | 8 | PASS | 0.39s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `host_spi_ctrl_v2` | bmc | 20 | PASS | 0.64s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `host_spi_ctrl_v2` | cover | 84 | PASS | 41.09s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `osr_v6` | prove | 10 | PASS | 0.44s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `osr_v6` | bmc | 24 | PASS | 0.77s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `osr_v6` | cover | 20 | PASS | 0.40s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `isr_v5` | prove | 10 | PASS | 0.41s | Saturating count <=32, full flag, preview port + real cg_cell |
| `isr_v5` | bmc | 24 | PASS | 0.58s | Saturating count <=32, full flag, preview port + real cg_cell |
| `isr_v5` | cover | 24 | PASS | 0.46s | Saturating count <=32, full flag, preview port + real cg_cell |
| `p4_fifo_dual` | bmc | 22 | PASS | 4.32s | USE_SRAM=1 bank iso, rollback, 2-item ordering, no starvation |
| `p4_fifo_dual` | cover | 22 | PASS | 2.88s | USE_SRAM=1 bank iso, rollback, 2-item ordering, no starvation |
| `irq_la_dual` | bmc | 20 | PASS | 2.99s | Bidirectional E0/E1 isolation, csr_ready=1, dual IRQ/LA reachability |
| `irq_la_dual` | cover | 24 | PASS | 5.52s | Bidirectional E0/E1 isolation, csr_ready=1, dual IRQ/LA reachability |
| `la_capture` | prove | 12 | PASS | 0.43s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `la_capture` | bmc | 24 | PASS | 0.59s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `la_capture` | cover | 24 | PASS | 0.58s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `irq_watchdog` | prove | 12 | PASS | 0.35s | Delta re-verification on c4e9cda |
| `irq_watchdog` | bmc | 20 | PASS | 0.38s | Delta re-verification on c4e9cda |
| `irq_watchdog` | cover | 20 | PASS | 0.28s | Delta re-verification on c4e9cda |
| `la_trigger` | prove | 8 | PASS | 0.33s | Delta re-verification on c4e9cda |
| `la_trigger` | bmc | 16 | PASS | 0.41s | Delta re-verification on c4e9cda |
| `la_trigger` | cover | 16 | PASS | 0.32s | Delta re-verification on c4e9cda |
| `irq_event_capture` | prove | 10 | PASS | 0.53s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_event_capture` | bmc | 20 | PASS | 1.03s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_event_capture` | cover | 20 | PASS | 0.49s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_recovery_fsm` | prove | 16 | PASS | 0.60s | Delta re-verification on c4e9cda |
| `irq_recovery_fsm` | bmc | 28 | PASS | 0.90s | Delta re-verification on c4e9cda |
| `irq_recovery_fsm` | cover | 28 | PASS | 0.36s | Delta re-verification on c4e9cda |
| `top_reset_iso` | bmc | 16 | PASS | 8.95s | Top-level reset/ena pin safety, QSPI gate, public-pin SPI cover |
| `top_reset_iso` | cover | 20 | PASS | 10.35s | Top-level reset/ena pin safety, QSPI gate, public-pin SPI cover |
