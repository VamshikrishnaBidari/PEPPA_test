# Stage S1 Verilator & Inline Pragma Waivers (Frozen Commit `c4e9cda`)

All 30 synthesizable module tops are linted independently under `verilator --lint-only -Wall`. Only the 11 strictly scoped rules in `lint.vlt` (covering 14 diagnostics) are waived; any other warning fails `make lint`.

## A. `lint.vlt` Waivers

| # | Rule | File:Line | Signal / Match | Reason |
| --- | --- | --- | --- | --- |
| 1 | `DECLFILENAME` | `src/sram_bb.v:6` | `RM_IHPSG13_1P_512x32_c2_bm_bist` | Blackbox wrapper file for IHP SG13CMOS5L SRAM macro. |
| 2-4 | `PINCONNECTEMPTY` | `src/tt_um_protocol_emulator.v:271,297` | `gpio_pin`, `gpio_pindir`, `sideset_pin` | Legacy single-pin aliases on `u_engine0/1`; pads are driven via 4-bit `gpio_pads_out`/`gpio_pads_oe`. |
| 5 | `UNUSEDSIGNAL` | `src/irq_controller.v:66` | `tx_thr[11:9]` | Retained in `irq_regs` for readback; control uses 9-bit count + `[15:12]` hysteresis (carried over from `5079866`). |
| 6 | `UNUSEDSIGNAL` | `src/irq_controller.v:66` | `rx_thr[11:9]` | Retained in `irq_regs` for readback; same layout as `tx_thr` (carried over from `5079866`). |
| 7 | `UNUSEDSIGNAL` | `src/irq_controller.v:66` | `retry_cfg[7:5]` | Retained in `irq_regs` for readback; control uses `[4:0]` and `[15:8]` (carried over from `5079866`). |
| 8 | `UNUSEDSIGNAL` | `src/irq_event_capture.v:48` | `clr_pending[13:12,8:0]` | Module clears sticky bits `[15:14,11:9]` only; `[7:0]` pulses `irq_ext_clear` in `irq_controller`, `[8]` uses ACK, `[13:12]` are live watermarks. |
| 9 | `UNUSEDSIGNAL` | `src/p4_fifo_dual.v:206` | `rr_mod[3]` | 4-bit mod-6 arithmetic (`rr_sum` 0..10 minus 6) guarantees `rr_mod` in 0..5 (`rr_mod[3]==0`) before slicing `idx = rr_mod[2:0]`. |
| 10 | `UNUSEDSIGNAL` | `src/phy_accel.v:86` | `adjust[5]` | Signed 6-bit phase adjustment in `[-4..+4]` subtracted mod-32 from 5-bit `advanced`; bit `[5]` has zero effect on 5-bit wrap result. |
| 11 | `SYNCASYNCNET` | `src/tt_um_protocol_emulator.v:18` | `tt_um_protocol_emulator.rs` | Intentional 2-FF async-assert, sync-release reset synchronizer (`ASYNC_REG="TRUE"`). |

## B. Inline RTL Pragmas Audited (0 Hidden Defects)

| File:Lines | Pragma | Audit Finding |
| --- | --- | --- |
| `src/cg_cell.v:27-33` | `PINMISSING` | Omits `VDD`/`VSS` power pins on `sg13cmos5l_lgcp_1` in RTL (connected by PDN/LVS). |
| `src/cg_cell.v:35-40` | `LATCH` | Sim/formal-only negative-level ICG latch (`if (!clk) en_q = en;`); maps to `sg13cmos5l_lgcp_1` in synth. |
| `src/sram_bb.v:3-4,18-19` | `UNDRIVEN`, `UNUSEDSIGNAL` | Empty synthesis blackbox module declaration. |
| `src/la_capture.v:42-44` | `MULTIDRIVEN` | Disjoint array entries `mem[li]` driven by separate `gclk_m` instances in generate loop (`lines 91-101`). |
| `src/p4_fifo_dual.v:153-155` | `MULTIDRIVEN` | Disjoint bit slices of `rsecond0/1`: `[31:0]` clocked on `gc_rd0/1`, `[38:32]` on `clk` (`lines 328-337`). Verified in STA/GLS. |
| `src/sequencer_phase3_12.v:134-136,145-147` | `MULTIDRIVEN` | Disjoint 16-bit halves of 32-bit config wires; Yosys `check -assert` reports 0 driver conflicts. |


## C. Stage S2 & S5 Sign-Off Waivers & Methodology Notes

| # | Stage | Item | Disposition / Justification |
| --- | :---: | --- | --- |
| 12 | S2 | Toggle coverage `78.3%` (`17,182 / 21,930`) vs `90%` target | **Waived.** Line (`96.1%`), Branch (`95.5%`), and Expr (`93.0%`) exceed targets; S4 combined mutation kill is **100.0% (`56/56`)**. Un-toggled bits are concentrated in wide datapath/config upper bit positions (`frame_config_v4` `56.6%`, `frame_lifecycle_v5` `46.2%`, `clk_divider` `77.3%`) and high address/counter bits, further mitigated by 2.5M-cycle randomized soak and 100% formal RTL-vs-netlist LEC. |
| 13 | S5 | LEC combinational FF-boundary proof (`-nofsm`, 28 macro cutpoints) | **Accepted.** All `4,684` synthesized FFs matched 1:1 with RTL (`0` unmatched gold/gate, `21` inductively proven constant-folded FFs, `246` dead gold FFs); `1` SRAM (`RM_IHPSG13_1P_512x32_c2_bm_bist`) and `27` ICG (`sg13cmos5l_lgcp_1`) boundaries promoted identically; full `131,186`-node miter proven `UNSATISFIABLE` (`0` AND nodes after `fraig`). |
| 14 | S5 | `BUG-005`, `BUG-006`, `BUG-007`, `BUG-008` | **Tracked in `bug_log.csv` & `SIGNOFF.md`.** `BUG-005` requires owner decision (1-line RTL fix vs software waiver); `BUG-007` requires PD all-corner async recovery/removal STA sign-off on `local_rst_n`. |
