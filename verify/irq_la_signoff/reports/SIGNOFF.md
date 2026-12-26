# IRQ/LA Verification Sign-Off Report

## Result

**RTL verification sign-off (S0–S4) is COMPLETE and PASSING.**

* **S0 (Static Spec Review):** Independent `docs/INTERFACE.md` validated across 33 unique IRQ/LA clauses: **27 `MATCH`**, **6 `SPEC-SILENT`**, **0 confirmed `MISMATCH`**. Both traceability matrices match 1-to-1 and include S2, S3, and S4 evidence.
* **S1 (Lint & Synthesis Check):** All 10 IRQ/LA tops pass Verilator 5.055 `-Wall` (with 5 scoped `UNUSEDSIGNAL` waivers in `reports/waivers.md`) and Yosys `synth -flatten; check -assert` (`Found and reported 0 problems.` per module).
* **S2 (Directed & Integration Simulation):** **21/21 PASS** under OSS Icarus Verilog 14.0 + Cocotb 2.1.0 (17 direct `irq_interface` + 2 `p4_fifo` atomic-RX + 1 RTL-only full-chip `sim/top` + 1 GLS-safe `test/test.py` `spi_to_engine`). `test/test.py` remains strictly public-pin-only. Following S4 survivor analysis, 3 assertions were added to `test_irq_la.py` (masked-off `IRQ_PENDING`/`irq_out` check, TX/RX hysteresis boundary hold, and `la_trig_out == 0` on `DONE`).
* **S3 (Formal Verification):** **15/15 PASS** under SymbiYosys v0.72 (`smtbmc yices`) running `prove` (unbounded k-induction), `bmc` (bounded reference-model equivalence), and `cover` (non-vacuity reachability) across the 5 core logic modules (`irq_watchdog`, `la_trigger`, `la_capture`, `irq_event_capture`, `irq_recovery_fsm`). Wrappers use `` `default_nettype none ``, public ports only, zero `src/` edits, and only a single cycle-0 reset assumption (`!rst_n`).
* **S4 (Mutation Testing):** **33/33 (100.0%) combined kill score** (0 survivors, 0 harness errors) across all 10 IRQ/LA modules in isolated temporary workspaces (`src/` untouched; unmutated baseline `M00` verified 17/17 PASS). Closing the 3 initial S2 survivors (`M04`, `M07`, `M25`) and 1 S3 `la_capture` `post_left` survivor (`M33`) raised S2 kill rate from 20/33 (60.6%) to **23/33 (69.7%)**, S3 formal kill rate from 18/19 (94.7%) to **19/19 (100.0%)**, and combined kill rate from 30/33 (90.9%) to **33/33 (100.0%)**.
* **GDS Baseline Audit (`5079866`):** Zero edits were made to any of the 10 IRQ/LA RTL files. Two declaration-order-only net hoists in `src/sequencer_phase3_12.v` and `src/tt_um_protocol_emulator.v` (for Icarus Verilog 14.0 elaboration) were audited via Yosys `prep -top <mod> -flatten; opt -full; clean -purge; stat` against commit `5079866` (`reports/lec_5079866.log`), producing an empty `stat` diff (identical wire, bit, flip-flop, and cell counts).

## Evidence

| Stage / Claim | Reproduction Command | Evidence Artifacts | Verified Result |
|---|---|---|---|
| Tool capture & preflight | OSS CAD Suite + `.venv` activation | `reports/tool_versions.txt`, `reports/preflight.log` | `CAPTURE: OK`; `PREFLIGHT: OK` |
| S0 static spec-to-RTL review | `make -C verify/irq_la_signoff s0` | `reports/spec_vs_rtl.md`, `reports/traceability.csv`, `reports/s0_validation.log` | 33 rows: 27 MATCH, 6 SPEC-SILENT, 0 MISMATCH |
| S1 lint & synthesis check | `make -C verify/irq_la_signoff lint` | `reports/s1/lint.log`, `reports/waivers.md` | 10/10 Verilator `-Wall` OK; 10/10 Yosys `0 problems` |
| S2 directed + integration sim | `make -C verify/irq_la_signoff sim` | `reports/s2/sim.log`, `results.xml`, `fifo_results.xml`, `top_results.xml`, `test/results.xml`, `reports/s2/coverage.md` | **21/21 PASS** (17 direct + 2 FIFO + 1 RTL top + 1 GLS-safe top) |
| S3 formal verification | `make -C verify/irq_la_signoff formal` | `reports/s3/formal.log`, `reports/s3/formal_summary.md`, `reports/s3/assumptions.md`, `reports/s3/*_{prove,bmc,cover}.log` | **15/15 PASS** (5 `prove` + 5 `bmc` + 5 `cover`) |
| S4 mutation testing | `make -C verify/irq_la_signoff mutate` | `reports/s4/mutate.log`, `reports/s4/mutations.csv`, `reports/s4/mutation_summary.md` | **33/33 KILLED (100.0%)** (S2: 23/33; S3: 19/19; 0 survivors) |
| GDS baseline `5079866` hoist audit | Yosys flattened `opt -full; stat` diff vs `5079866` | `reports/lec_5079866.log` | Empty `stat` diff on `sequencer_phase3_12` & `tt_um_protocol_emulator` |
| Final artifact gate | `make -C verify/irq_la_signoff report` | All S0–S4 reports & logs above | All required sign-off artifacts present and non-empty |

## NOT VERIFIED (Explicit Residual Scope)

| Item | Reason / Mitigation |
|---|---|
| Full-chip SPI integration for 4 partial clauses | `REQ-IRQ-017` verified on `p4_fifo` (`USE_SRAM=0`); `REQ-LA-005` aux capture and `REQ-LA-007` `0x37` auto-increment verified on `irq_interface`; `REQ-IRQ-019` `0x2B` layout is `SPEC-SILENT` in `docs/INTERFACE.md`. |
| Constrained-random simulation & code coverage instrumentation | S2 is directed without Verilator line/branch/toggle instrumentation; mitigated by unbounded S3 formal proofs (`15/15`) and S4 mutation testing (`33/33`, 100.0% kill score). |
| Full-chip formal verification | S3 formal covers the 5 core IRQ/LA control/capture/trigger modules (`irq_watchdog`, `la_trigger`, `la_capture`, `irq_event_capture`, `irq_recovery_fsm`), not the SPI-to-engine top-level wrapper. |
| Post-synthesis Gate-Level Simulation (`GATES=yes`) | Not run in this local RTL verification pass; `test/test.py` (`spi_to_engine`) is preserved strictly public-pin-only for CI/GDS gate-level execution. |

## Waivers

Five scoped `UNUSEDSIGNAL` waivers are documented in `reports/waivers.md`. No other lint, synthesis, simulation, formal, or mutation warning/failure is waived.
