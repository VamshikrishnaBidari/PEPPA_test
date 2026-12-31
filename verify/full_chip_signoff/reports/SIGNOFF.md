# Full-Chip Verification Sign-Off Report: `tt_um_protocol_emulator`

- **Verdict:** **CONDITIONAL PASS** (RTL functionally verified & formally equivalent to post-synthesis netlist; 5 tracked pre-tapeout / PD hand-off items listed in Section 3)
- **Target:** Tiny Tapeout IHP SG13CMOS5L (`8x4` tiles, `31` active RTL files under `src/`, `src/` unmodified during verification)
- **Baseline:** Git HEAD `cf562ba` (tag `gds-baseline-1230`; frozen S0 RTL baseline `c4e9cda`; secondary baseline stat-diff `5079866..HEAD`: 27 files, `+2037 / -589` lines)
- **Date:** 2026-12-31

---

## 1. Stage-by-Stage Verification Scoreboard (S0–S5)

| Stage | Scope | Key Metrics | Status | Evidence |
| :---: | --- | --- | :---: | --- |
| **S0** | Discovery, Hierarchy & Spec Freeze | 31 active `src/` files, 30 module tops, `8x4` tiles confirmed, traceability matrix built | **PASS** | `reports/discovery.md`, `reports/spec_vs_rtl.md`, `reports/s0_validation.log` |
| **S1** | Static Lint, Synthesis, Latch/ICG/CDC/Pin Audit | Verilator 5.055 `-Wall`: 30/30 clean (14 scoped waivers); Yosys `synth -flatten; check -assert`: 30/30 clean, **0 latches**, 27 ICGs, 1 SRAM, 4,690 FFs | **PASS** | `reports/s1/s1_audit_report.md`, `reports/s1/lint.log`, `reports/waivers.md` |
| **S2** | Directed & Constrained-Random Unit/Integration Sim | 11 cocotb suites (`crc`, `spi`, `fifo`, `clkdiv`, `shifters`, `gpio`, `irq_la_dual`, `csr_bridge`, `proto`, `isa`, `top_integ`); Line **96.1%**, Branch **95.5%**, Expr **93.0%**, Toggle **78.3%** (waived) | **PASS*** | `reports/s2/sim.log`, `reports/s2/coverage.md` (`*BUG-005` reproducer fails as expected) |
| **S3** | Formal Property Verification (BMC / Prove / Cover) | SymbiYosys v0.72 + Yices/Bitwuzla: **39/39 tasks PASS** across 13 harnesses (incl. real `cg_cell` multiclock proofs & top reset isolation) | **PASS** | `reports/s3/formal_summary.md`, `reports/s3/assumptions.md` |
| **S4** | Adversarial Mutation Testing | 56 single-fault mutants across 14 modules: S2 kill **51/56 (91.1%)**, S3 kill **24/39 (61.5%)**, Combined kill **56/56 (100.0%)** | **PASS** | `reports/s4/mutation_summary.md`, `reports/s4/mutations.csv` |
| **S5** | Full-Chip Torture, White-Box, Soak, GLS & Formal LEC | RTL Torture **6/6**, White-Box **2/2**, C++ Soak **2,501,468 cycles**, 4-State GLS **6/6**, Formal LEC **100% UNSAT** (`4,684/4,684` FFs, 28 macros) | **PASS** | `reports/s5/{torture,whitebox,soak,gls,lec,synth}.log` |

---

## 2. Stage S5 Full-Chip Sign-Off Evidence

1. **Full-Chip RTL Torture (`reports/s5/torture.log`):** **6/6 PASS** (`4,070,825 ns` in `11.23s`) — covers power-up/reset/`ena` torture, mixed protocols (UART + bit-swap without reset), dual-engine SRAM saturation & isolation, live Engine-0 fault-reset while Engine-1 runs undisturbed, IRQ storm/recovery collisions/busy writes, and malformed SPI bursts with SCLK/CS jitter.
2. **White-Box X & Illegal-FSM Recovery (`reports/s5/whitebox.log`):** **2/2 PASS** (`65,625 ns` in `0.17s`) — verified clean recovery from injected `X` on synchronizer outputs and forced illegal FSM states (e.g., `u_irq0.u_fsm.state = 15 -> 0`).
3. **2.5M-Cycle Verilator C++ Soak (`reports/s5/soak.log`):** **PASS** (`seed=0xc4e9cda5`) — `2,501,468` cycles, `5,107` SPI transfers, `2,172` E0 + `2,223` E1 verified words, `24` ID checks, `43` malformed transactions, `6` flushes, `14` resets, `305,940` jitter toggles, `max_rx_wait_cyc=1472`, zero hangs or mismatches.
4. **4-State Post-Synthesis Gate-Level Simulation (`reports/s5/gls.log`):** **6/6 PASS** (`4,070,825 ns` in `88.88s`) — exact same 6 torture tests executed on Yosys post-synthesis netlist (`tt_um_protocol_emulator_synth.v`) with `sg13cmos5l_icg_sim.v` and `test/sram_model.v` under 4-state Icarus Verilog.
5. **Formal RTL-vs-Post-Synthesis LEC (`reports/s5/lec.log`, `chip/comb_lec_prep.py`, `chip/lec.sh`):** **PASS (`UNSATISFIABLE`)**
   - **Synthesis:** Yosys `0.72+51` (`synth -flatten -nofsm -DSYNTH_SG13CMOS5L`, `check -assert`: 0 problems).
   - **Boundary Cutpoints:** `28` hard macros (`1` SRAM `RM_IHPSG13_1P_512x32_c2_bm_bist` + `27` ICG `sg13cmos5l_lgcp_1`) + `4,684/4,684` matched 1-bit FFs (`1:1`, `0` unmatched gold, `0` unmatched gate; `21` inductively proven constant-folded FFs; `246` dead gold FFs).
   - **Miter Proof:** `4,762` PIs, `4,943` POs (`4,709` FF next-state/ARST/const cones + `234` chip & macro outputs) -> `131,186` AND nodes collapsed by ABC `fraig` to **`0` AND nodes (`UNSATISFIABLE`, `0.00s`)**.

---

## 3. Open Bugs & Pre-Tapeout / PD Hand-Off Checklist

| ID | Severity | Location | Finding & Required Action | Owner |
| --- | :---: | --- | --- | :---: |
| **BUG-005** | **Major (Confirmed)** | `src/tt_um_protocol_emulator.v:499-510` | Writing RO `0x4F` raises `bus_err` (`we_g=2`), but `new_err0/1` omits `global_sel`, so `0x4D` (`LAST_ERR`) and `IRQ[14]` never latch it. **Action:** Decide whether to apply 1-line RTL fix or formally waive in software errata. | RTL / Owner |
| **BUG-007** | **Major (PD Gate)** | `src/sequencer_phase3_12.v:161,295,903,971` | Combinational `local_rst_n = rst_n && !restart_pulse` drives high-fanout async reset trees (13.26 ns PD path). Coincident `rst_n` + `restart` passed RTL+GLS `test_04`. **Action:** Verify all-corner async recovery/removal STA cleanly in final PD sign-off (note `cf562ba` had timing checkers warn-only — re-enable hard fail before GDS freeze). | PD / STA |
| **BUG-001** | Major | `info.yaml:12-42` | `source_files` list items at col 0 under 2-space key. **Action:** Verify acceptance by official Tiny Tapeout precheck YAML parser. | Tapeout |
| **BUG-003** | Major | `test/sram_model.v` vs `verify/manual/sram_model.v` | Behavioral SRAM models diverge on simultaneous `A_WEN && A_REN`, `A_BM` X-masking, and `USE_POWER_PINS`. **Action:** Reconcile against foundry IHP SG13CMOS5L SRAM Verilog before final sign-off GLS. | Verif / PD |
| **BUG-004** | Major | `docs/INTERFACE.md`, `docs/info.md` | Repo docs still describe Phase 4.1 (`0x0401`) single-engine instead of Phase 5 (`0x0402`) dual-engine Split-Quad. **Action:** Sync repo docs to P5 spec pre-tapeout. | Docs |
| **BUG-006** | Major (Triaged) | `src/tt_um_protocol_emulator.v:50,107-110` | Unsynced `~ui_in[0]` squelches `uo_out[7:4]` (0-cycle QSPI_DO) and unsynced `rst_n` gates `uio_oe` Hi-Z; MISO retains a 2–3 clk tail via `cs_sync`. Verified in RTL+GLS. **Action:** Document MISO release tail in host SPI timing guide. | Docs / Host |
| **BUG-008** | Minor (PD Gate) | `src/gpio_pad_mux_v4.v:186-187` | 2-FF synchronizers `sync_ff1/sync_ff2` on async `uio_in` lack `(* ASYNC_REG="TRUE" *)`. **Action:** Add attribute on next RTL spin or verify tight placement proximity in PD. | PD |
| **BUG-009** | Minor | `src/pio_asm_v2.py:62` | Host assembler rejects `PHY_CONFIG[15]` even though Phase 5 RTL uses bit 15 for RX resync. **Action:** Remove bit-15 guard when releasing host tools. | Host SW |

---

## 4. Reproducibility

```bash
make -C verify/full_chip_signoff preflight s0 lint sim formal mutate chip report
```
