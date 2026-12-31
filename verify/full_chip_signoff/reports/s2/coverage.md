# Stage S2 Code Coverage Report (`c4e9cda`)

- **Tool:** Verilator 5.055 `--coverage` merged across all 10 S2 cocotb suites via `verilator_coverage --write` + `--annotate`.
- **Aggregation:** Deduplicated by unique RTL source point `(file, line, col, type, object)` across instances (`30` active modules in `src/`; `sram_bb.v`, `test/sram_model.v`, `tb_*.v`, and unused legacy files excluded).
- **Targets:** Line ≥95%, Branch ≥90%, Toggle ≥90%.

## Overall Summary

| Metric | Covered | Total | % | Target | Status |
| --- | ---: | ---: | ---: | :---: | :---: |
| line | 1129 | 1175 | 96.1% | ≥95% | PASS |
| branch | 1362 | 1426 | 95.5% | ≥90% | PASS |
| expr | 2315 | 2490 | 93.0% | ≥90% | PASS |
| toggle | 17182 | 21930 | 78.3% | ≥90% | BELOW TARGET |

## Per-File Coverage (`30` Active `src/` Modules)

| File | Line | Branch | Expr | Toggle |
| --- | ---: | ---: | ---: | ---: |
| `cg_cell.v` | 100.0% (3/3) | 100.0% (2/2) | 100.0% (5/5) | 100.0% (8/8) |
| `clk_divider.v` | 100.0% (5/5) | 100.0% (4/4) | 100.0% (7/7) | 77.3% (365/472) |
| `crc_engine.v` | 100.0% (4/4) | 100.0% (7/7) | 100.0% (6/6) | 99.8% (499/500) |
| `decoder_v4.v` | 100.0% (36/36) | 100.0% (45/45) | 94.4% (17/18) | 100.0% (248/248) |
| `frame_config_v4.v` | 98.3% (58/59) | 98.3% (57/58) | 100.0% (14/14) | 56.6% (465/822) |
| `frame_lifecycle_v5.v` | 98.5% (64/65) | 98.7% (74/75) | 91.2% (124/136) | 46.2% (481/1042) |
| `frame_stream_v5.v` | 100.0% (5/5) | 100.0% (8/8) | 88.6% (39/44) | 59.8% (299/500) |
| `gpio_pad_mux_v4.v` | 97.1% (33/34) | 98.0% (50/51) | 95.1% (39/41) | 96.8% (271/280) |
| `host_spi_ctrl_v2.v` | 97.4% (75/77) | 97.6% (80/82) | 93.2% (136/146) | 92.3% (288/312) |
| `instr_mem_v4.v` | 83.3% (10/12) | 84.6% (11/13) | 86.7% (13/15) | 98.3% (169/172) |
| `irq_controller.v` | 82.6% (19/23) | 80.8% (21/26) | 89.2% (58/65) | 64.9% (572/882) |
| `irq_event_capture.v` | 96.9% (31/32) | 93.9% (31/33) | 92.9% (91/98) | 64.1% (264/412) |
| `irq_la_dual.v` | 100.0% (5/5) | 100.0% (8/8) | 100.0% (18/18) | 78.8% (588/746) |
| `irq_recovery_fsm.v` | 92.0% (69/75) | 92.0% (80/87) | 95.1% (78/82) | 85.0% (170/200) |
| `irq_regs.v` | 94.3% (33/35) | 93.9% (31/33) | 100.0% (3/3) | 60.0% (323/538) |
| `irq_watchdog.v` | 100.0% (10/10) | 100.0% (9/9) | 81.2% (26/32) | 44.8% (52/116) |
| `isa_extension_v4.v` | 100.0% (12/12) | 100.0% (17/17) | 100.0% (50/50) | 77.3% (136/176) |
| `isr_v5.v` | 100.0% (14/14) | 100.0% (20/20) | 100.0% (44/44) | 100.0% (1268/1268) |
| `la_capture.v` | 100.0% (29/29) | 100.0% (37/37) | 100.0% (32/32) | 74.0% (499/674) |
| `la_regs.v` | 100.0% (23/23) | 100.0% (21/21) | 100.0% (7/7) | 68.3% (205/300) |
| `la_top.v` | 100.0% (6/6) | 100.0% (6/6) | 100.0% (9/9) | 77.8% (493/634) |
| `la_trigger.v` | 100.0% (5/5) | 100.0% (8/8) | 91.7% (22/24) | 71.3% (134/188) |
| `osr_field_v5.v` | N/A | 100.0% (10/10) | 100.0% (18/18) | 99.9% (767/768) |
| `osr_v6.v` | 100.0% (10/10) | 100.0% (10/10) | 100.0% (31/31) | 100.0% (540/540) |
| `p4_fifo_dual.v` | 99.3% (149/150) | 99.4% (163/164) | 98.6% (286/290) | 96.4% (2156/2236) |
| `pc_control_v3.v` | 100.0% (39/39) | 100.0% (40/40) | 96.9% (63/65) | 97.4% (222/228) |
| `phy_accel.v` | 100.0% (52/52) | 95.5% (85/89) | 93.9% (108/115) | 90.7% (234/258) |
| `scratch_xy.v` | 100.0% (45/45) | 100.0% (40/40) | 100.0% (5/5) | 83.1% (741/892) |
| `sequencer_phase3_12.v` | 95.7% (45/47) | 95.7% (110/115) | 93.0% (307/330) | 74.2% (2737/3690) |
| `tt_um_protocol_emulator.v` | 91.3% (240/263) | 89.9% (277/308) | 89.1% (659/740) | 70.3% (1988/2828) |

## Suite Run Summary (Verilator `--coverage`)

| Suite | rc | Result | Coverage File |
| --- | ---: | --- | --- |
| `crc` | 0 | TESTS=3 PASS=3 FAIL=0 SKIP=0 | dat=OK |
| `spi` | 0 | TESTS=3 PASS=3 FAIL=0 SKIP=0 | dat=OK |
| `fifo` | 0 | TESTS=3 PASS=3 FAIL=0 SKIP=0 | dat=OK |
| `clkdiv` | 0 | TESTS=2 PASS=2 FAIL=0 SKIP=0 | dat=OK |
| `shifters` | 0 | TESTS=2 PASS=2 FAIL=0 SKIP=0 | dat=OK |
| `gpio` | 0 | TESTS=2 PASS=2 FAIL=0 SKIP=0 | dat=OK |
| `irq_la_dual` | 0 | TESTS=6 PASS=6 FAIL=0 SKIP=0 | dat=OK |
| `csr_bridge` | 2 | TESTS=3 PASS=2 FAIL=1 SKIP=0 | dat=OK |
| `proto` | 0 | TESTS=4 PASS=4 FAIL=0 SKIP=0 | dat=OK |
| `isa` | 0 | TESTS=5 PASS=5 FAIL=0 SKIP=0 | dat=OK |
| `top_integ` | 0 | TESTS=2 PASS=2 FAIL=0 SKIP=0 | dat=OK |
