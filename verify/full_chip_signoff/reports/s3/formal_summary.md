# Stage S3 Formal Verification Summary (`c4e9cda`)

- **Tool:** SymbiYosys v0.72 + Yices-SMT2 / Bitwuzla (per-task timeout: `90s`; `async2sync` for single-clock modules, `multiclock on` + `clk2fflogic` for modules with `src/cg_cell.v`).
- **Result:** **39/39 tasks PASS**.

| Suite | Task | Depth | Result | Runtime | Scope |
| --- | --- | ---: | :---: | ---: | --- |
| `clk_divider` | prove | 6 | PASS | 0.57s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `clk_divider` | bmc | 12 | PASS | 6.43s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `clk_divider` | cover | 14 | PASS | 0.50s | Period/fractional NCO accuracy, div=0 silence, glitch-free tick |
| `frame_config_v4` | prove | 6 | PASS | 6.36s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `frame_config_v4` | bmc | 16 | PASS | 9.40s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `frame_config_v4` | cover | 12 | PASS | 0.64s | 24-CSR symbolic no-lost/dup write & readback, 1-hot dir |
| `pc_control_v3` | prove | 8 | PASS | 0.65s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `pc_control_v3` | bmc | 20 | PASS | 0.80s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `pc_control_v3` | cover | 20 | PASS | 0.72s | No stuck PC, wrap correctness, stall freeze, trap/JMP priority |
| `host_spi_ctrl_v2` | prove | 8 | PASS | 0.64s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `host_spi_ctrl_v2` | bmc | 20 | PASS | 1.11s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `host_spi_ctrl_v2` | cover | 84 | PASS | 67.02s | FSM legality, OE/strobe mutex, fixed-addr guard, CS/err abort |
| `osr_v6` | prove | 10 | PASS | 0.69s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `osr_v6` | bmc | 24 | PASS | 1.32s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `osr_v6` | cover | 20 | PASS | 0.68s | Shift count bounds, empty/bit_out, golden model + real cg_cell |
| `isr_v5` | prove | 10 | PASS | 0.68s | Saturating count <=32, full flag, preview port + real cg_cell |
| `isr_v5` | bmc | 24 | PASS | 1.06s | Saturating count <=32, full flag, preview port + real cg_cell |
| `isr_v5` | cover | 24 | PASS | 0.77s | Saturating count <=32, full flag, preview port + real cg_cell |
| `p4_fifo_dual` | bmc | 22 | PASS | 6.74s | USE_SRAM=1 bank iso, rollback, 2-item ordering, no starvation |
| `p4_fifo_dual` | cover | 22 | PASS | 4.71s | USE_SRAM=1 bank iso, rollback, 2-item ordering, no starvation |
| `irq_la_dual` | bmc | 20 | PASS | 4.82s | Bidirectional E0/E1 isolation, csr_ready=1, dual IRQ/LA reachability |
| `irq_la_dual` | cover | 24 | PASS | 9.04s | Bidirectional E0/E1 isolation, csr_ready=1, dual IRQ/LA reachability |
| `la_capture` | prove | 12 | PASS | 0.69s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `la_capture` | bmc | 24 | PASS | 0.97s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `la_capture` | cover | 24 | PASS | 0.96s | c4e9cda cg_cell ring buffer bounds, armed/done mutex, trig_idx |
| `irq_watchdog` | prove | 12 | PASS | 0.55s | Delta re-verification on c4e9cda |
| `irq_watchdog` | bmc | 20 | PASS | 0.60s | Delta re-verification on c4e9cda |
| `irq_watchdog` | cover | 20 | PASS | 0.46s | Delta re-verification on c4e9cda |
| `la_trigger` | prove | 8 | PASS | 0.56s | Delta re-verification on c4e9cda |
| `la_trigger` | bmc | 16 | PASS | 0.67s | Delta re-verification on c4e9cda |
| `la_trigger` | cover | 16 | PASS | 0.53s | Delta re-verification on c4e9cda |
| `irq_event_capture` | prove | 10 | PASS | 0.85s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_event_capture` | bmc | 20 | PASS | 1.50s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_event_capture` | cover | 20 | PASS | 0.76s | Delta re-verification on c4e9cda (incl. la_fault_now) |
| `irq_recovery_fsm` | prove | 16 | PASS | 0.96s | Delta re-verification on c4e9cda |
| `irq_recovery_fsm` | bmc | 28 | PASS | 1.36s | Delta re-verification on c4e9cda |
| `irq_recovery_fsm` | cover | 28 | PASS | 0.58s | Delta re-verification on c4e9cda |
| `top_reset_iso` | bmc | 16 | PASS | 12.28s | Top-level reset/ena pin safety, QSPI gate, public-pin SPI cover |
| `top_reset_iso` | cover | 20 | PASS | 13.91s | Top-level reset/ena pin safety, QSPI gate, public-pin SPI cover |
