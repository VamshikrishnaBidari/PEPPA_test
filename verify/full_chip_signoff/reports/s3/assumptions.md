# Stage S3 Formal Assumptions Review (`c4e9cda`)

All formal harnesses keep functional inputs **unconstrained** (no protocol/timing over-constraints). Only minimal clock/reset well-formedness assumptions are present:

1. **Initial Reset (`f_past_valid == 0` / `f_step <= 1`):** `rst_n == 0` at cycle 0 to model power-on reset; thereafter `rst_n` is completely unconstrained (can re-assert at any cycle).
2. **`clk2fflogic` Synchronous Input Discipline (ICG suites only):** For suites instantiating real `src/cg_cell.v` (`osr_v6`, `isr_v5`, `p4_fifo_dual`, `irq_la_dual`, `la_capture`, `top_reset_iso`), `clk` alternates every `$global_clock` step (`0, 1, 0, 1, ...`) and synchronous inputs are held `$stable` during the high phase (`clk == 1`) so ICG enable inputs do not glitch mid-high-phase (matching the Stage S1 STA/ICG audit).
3. **Top-Level SRAM Macro (`top_reset_iso` only):** Compiled with `-DP4_FLOPS` and `USE_SRAM=0` to keep full-chip BMC tractable; real `USE_SRAM=1` SRAM + dual-engine arbiter verification is proven separately in `p4_fifo_dual` with a 1-cycle behavioral 512x32 SRAM array.
4. **Non-Vacuity:** Every suite includes a dedicated `cover` task proving all key target scenarios (wraps, traps, SPI frames, FIFO rollback/ordering, dual IRQs, LA triggers, top-level reset release & SPI entry) are reachable under the exact same assumptions.
