# Stage 0: Discovery

## Scope and evidence

Inspected the ten IRQ/LA RTL modules under `src/`, plus their hierarchy instantiation in `src/tt_um_protocol_emulator.v`. The independent specification is present at `docs/INTERFACE.md`; its IRQ/LA clauses are compared with implementation in `verify/irq_la_signoff/reports/spec_vs_rtl.md`. This inventory records implementation structure and is not a substitute for the requirement-by-requirement comparison.

Configured chip-level instance: `irq_interface` uses `LA_DEPTH=4`, `LA_PTR_W=2`, `ENABLE_HOLDOFF=0`, and `RX_ROLLBACK_EN=1`. The standalone interface defaults are depth 8, pointer width 3, holdoff enabled, rollback enabled. Analyzer constraints in comments: depth is a power of two no greater than 32, with `PTR_W=log2(DEPTH)`.

## Hierarchy

```text
tt_um_protocol_emulator
└── irq_interface (u_irq)
    ├── irq_controller (u_irq)
    │   ├── irq_event_capture (u_cap)
    │   ├── irq_recovery_fsm (u_fsm)
    │   ├── irq_watchdog (u_wd)
    │   └── irq_regs (u_regs)
    └── la_top (u_la)
        ├── la_trigger (u_trig)
        ├── la_capture (u_cap)
        └── la_regs (u_regs)
```

`irq_interface` decodes `csr_addr[4]`: low half to IRQ offsets 0x0-0xF (chip addresses 0x20-0x2F), high half to LA offsets 0x0-0xF (chip addresses 0x30-0x3F). Its common read-data register updates on a selected read at a rising edge; `csr_ready` is tied high. `csr_err` is registered and qualifies selected writes with the selected child write-error signal.

## Port inventory

Widths are RTL declaration widths. `in` and `out` are from each module's perspective.

| Module | Inputs | Outputs |
|---|---|---|
| `irq_interface` | `clk:1`, `rst_n:1`, `csr_sel:1`, `csr_addr:5`, `csr_wr_en:1`, `csr_rd_en:1`, `csr_wdata:16`; `irq_flags:8`, `phy_error:1`, `config_fault:1`, `frame_fault:1`, `instr_commit:1`, `frame_active:1`, `frame_busy:1`, `frame_result_valid:1`, `frame_result_status:6`, `frame_result_bits:16`, `engine_restart_ready:1`, `run_armed:1`, `engine_tick:1`, `stall_flags:8`, `host_seq_en:1`; `la_hi_done:1`; `rec_cmd_grant:1`; `tx_fifo_count:9`, `rx_fifo_count:9`, `tx_underrun:1`, `rx_overflow:1`, `host_tx_push_full:1`, `host_rx_pop_empty:1`, `bridge_err_pulse:1`, `bridge_err_code:3`; `gpio_in:8`, `gpio_out:8`, `gpio_oe:8`, `desc_accepted:1`, `fifo_tx_pop:1`, `fifo_rx_push:1`, `pc:5`, `instr:16` | `csr_rdata:16`, `csr_ready:1`, `csr_err:1`, `irq_ext_clear:8`, `phy_error_clear:1`, `seq_en_gated:1`, `recovery_busy:1`, `recovery_hold:1`, `result_action:2`, `rec_cmd_valid:1`, `rec_cmd_opcode:3`, `rec_cmd_flush_mask:2`, `irq_out:1`, `la_trig_out:1` |
| `irq_controller` | `clk:1`, `rst_n:1`; `csr_wr_en:1`, `csr_wr_addr:4`, `csr_wdata:16`, `csr_rd_addr:4`; `irq_flags:8`, `phy_error:1`, `config_fault:1`, `frame_fault:1`, `instr_commit:1`, `frame_active:1`, `frame_busy:1`, `frame_result_valid:1`, `frame_result_status:6`, `frame_result_bits:16`, `engine_restart_ready:1`, `run_armed:1`, `engine_tick:1`, `stall_flags:8`, `host_seq_en:1`; `rec_cmd_grant:1`; `tx_fifo_count:9`, `rx_fifo_count:9`, `tx_underrun:1`, `rx_overflow:1`, `host_tx_push_full:1`, `host_rx_pop_empty:1`, `bridge_err_pulse:1`, `bridge_err_code:3`; `la_event:1` | `csr_rd_data:16`, `csr_wr_err:1`, `irq_ext_clear:8`, `phy_error_clear:1`, `seq_en_gated:1`, `recovery_busy:1`, `recovery_hold:1`, `result_action:2`, `rec_cmd_valid:1`, `rec_cmd_opcode:3`, `rec_cmd_flush_mask:2`, `la_fault_trig_out:1`, `irq_out:1` |
| `irq_regs` | `clk:1`, `rst_n:1`, `wr_en:1`, `wr_addr:4`, `wr_data:16`, `rd_addr:4`; `raw:16`, `pending:16`, `cause:8`, `detail:16`, `drop_cnt:8`, `stall_snap:8`, `recov_status:16` | `rd_data:16`, `wr_err:1`; `mask:16`, `actions:16`, `tx_thr:16`, `rx_thr:16`, `retry_cfg:16`, `holdoff:8`, `wd_limit:12`, `wd_enable:1`, `wd_ignore:8`, `manual_disarm:1`; `clr_pending:16`, `clr_cause:8`, `clr_drop:1`, `cmd_release:1`, `cmd_recover:1` |
| `irq_event_capture` | `clk:1`, `rst_n:1`, `irq_flags:8`, `phy_error:1`, `config_fault:1`, `frame_fault:1`, `result_valid:1`, `result_status:6`, `actions:12`, `result_bits:16`, `stall_flags:8`; `wd_timeout:1`, `host_err_ev:1`, `host_err_code:3`, `la_event:1`, `tx_low:1`, `rx_high:1`; `fsm_disarm:1`, `ev_t1drop:1`; `clr_pending:16`, `clr_cause:8`, `clr_drop:1` | `result_action:2`, `capture_busy:1`, `raw:16`, `cause:8`, `detail:16`, `stall_snap:8`, `drop_cnt:8`, `err_code:3`, `ev_result_q:1`, `ev_action_q:2`, `ev_cfg_q:1`, `ev_wd_q:1`, `ev_good_q:1`, `fault_event:1` |
| `irq_recovery_fsm` | `clk:1`, `rst_n:1`, `ev_result:1`, `ev_action:2`, `ev_cfg:1`, `ev_wd:1`, `ev_good:1`, `cmd_recover:1`, `cmd_release:1`, `actions:4`, `max_retries:4`, `auto_rearm:1`, `step_timeout:8`, `tick64:1`, `eng_frame_busy:1`, `eng_result_valid:1`, `eng_restart_ready:1`, `eng_run_armed:1`, `eng_frame_fault:1`, `eng_config_fault:1`, `host_seq_en:1`, `cmd_grant:1` | `decision_busy:1`, `cmd_valid:1`, `cmd_opcode:3`, `cmd_flush_mask:2`, `disarm:1`, `lockout:1`, `step_fail:1`, `retry_cnt:4`, `state:4`, `ev_t1drop:1` |
| `irq_watchdog` | `clk:1`, `rst_n:1`, `enable:1`, `limit:12`, `ignore_mask:8`, `running:1`, `tick:1`, `commit:1`, `stall_flags:8` | `timeout:1` |
| `la_top` | `clk:1`, `rst_n:1`, `bus_wr_en:1`, `bus_wr_addr:4`, `bus_wr_data:16`, `bus_rd_addr:4`, `bus_hi_done:1`; `gpio_in:4`, `gpio_out:4`, `gpio_oe:4`, `irq_flags:8`, `seq_en:1`, `run_armed:1`, `frame_active:1`, `frame_busy:1`, `frame_fault:1`, `config_fault:1`, `phy_error:1`, `result_valid:1`; `p_commit:1`, `p_tx_pop:1`, `p_rx_push:1`, `p_desc_accept:1`, `aux_in:32`, `fault_trigger:1` | `bus_rd_data:16`, `bus_wr_err:1`, `la_event:1`, `la_trig_out:1` |
| `la_regs` | `clk:1`, `rst_n:1`, `wr_en:1`, `wr_addr:4`, `wr_data:16`, `rd_addr:4`, `hi_done:1`; `armed:1`, `triggered:1`, `done:1`, `n_valid:6`, `trig_idx:6`, `sample_rd:32` | `rd_data:16`, `wr_err:1`, `trig_mask:16`, `trig_value:16`, `cap_cfg:16`, `rd_index:6`, `arm:1`, `force_trig:1`, `clear:1` |
| `la_capture` | `clk:1`, `rst_n:1`, `vec:32`, `pulse_mask_hi:4`, `use_raw:1`, `prescale:4`, `post_count:8`, `arm:1`, `clear:1`, `trig_hit:1`, `rd_index:6` | `rd_data:32`, `armed:1`, `triggered:1`, `done:1`, `n_valid:6`, `trig_idx:6`, `la_event:1`, `sample_tick:1`, `sample:32` |
| `la_trigger` | `clk:1`, `rst_n:1`, `armed:1`, `arm:1`, `sample_tick:1`, `vec:32`, `mask:16`, `value:16`, `half_sel:1`, `edge_mode:1`, `force_trig:1`, `fault_en:1`, `fault_trigger:1` | `hit:1` |

## Register map and reset behavior

Access types and field descriptions below follow the register-file header comments. Implementation notes are included where the exact side effect is visible in RTL. IRQ offsets are relative to 0x20; LA offsets are relative to 0x30.

| Block offset | Register | Access / fields | Reset | Side effect / implementation |
|---|---|---|---|---|
| IRQ 0x0 | IRQ_RAW_STATUS | R; `[7:0]` engine IRQ, `[8]` result-valid, `[9]` frame/result/watchdog sticky fault, `[10]` config sticky, `[11]` PHY sticky, `[12]` TX-low level, `[13]` RX-high level, `[14]` host/FIFO sticky, `[15]` LA-event sticky | Sticky state 0; engine and level inputs external | Sticky status clears via IRQ_PENDING_CLEAR; native engine bits are cleared at source. |
| IRQ 0x1 | IRQ_ENABLE_MASK | RW, all bits | 0x0000 | `pending = raw & mask`. |
| IRQ 0x2 | IRQ_PENDING | R, `raw & mask` | 0x0000 absent live raw inputs | Combinational derived status. |
| IRQ 0x3 | IRQ_PENDING_CLEAR | W1C; `[7:0]` source clear, `[9,10,11,14,15]` sticky clear, bit 11 also PHY clear | pulse 0 | Write data is emitted as one-cycle `clr_pending`; other bits have no described consumer. |
| IRQ 0x4 | IRQ_FAULT_ACTIONS | RW, two bits per result cause | 0x0000 | Policy input to event capture/FSM. |
| IRQ 0x5 | IRQ_FAULT_CAUSE | R/W1C; `[5:0]` result status, `[6]` config, `[7]` watchdog | 0x00 | Write emits one-cycle clear mask. |
| IRQ 0x6 | IRQ_TX_THRESHOLD | RW; `[8:0]` assert level, `[15:12]` hysteresis | 0x1000 | Low threshold asserts when TX count is `<=`; release logic is in `irq_controller`. |
| IRQ 0x7 | IRQ_RX_THRESHOLD | RW; `[8:0]` assert level, `[15:12]` hysteresis | 0x1000 | Zero threshold disables RX-high; nonzero asserts when RX count is `>=`. |
| IRQ 0x8 | IRQ_FAULT_DETAIL | R, last faulty-frame result bits | 0x0000 | Updated on classified faulty result. |
| IRQ 0x9 | IRQ_DROP_STALL | R/W; `[15:8]` tier-1 drop count, `[7:0]` stall snapshot | 0x0000 | Any write clears drop count; count saturates at 0xFF. |
| IRQ 0xA | IRQ_RETRY_CFG | RW; `[3:0]` max retries, `[4]` auto-rearm, `[15:8]` timeout in 64-clock units | 0xFF13 | Timeout field 0 is treated by FSM as 255 units. |
| IRQ 0xB | IRQ_RECOVERY_STATUS | R; `[0]` disarmed, `[1]` busy, `[2]` lockout, `[3]` step-failed, `[7:4]` FSM state, `[11:8]` retry count, `[14:12]` error code | 0x0000 initially | Combinational concatenation of controller state. |
| IRQ 0xC | IRQ_HOLDOFF | RW, `[7:0]` 64-clock units | 0x00 | Watermark-only coalescing; used only when `ENABLE_HOLDOFF != 0`. |
| IRQ 0xD | IRQ_WDOG_LIMIT | RW, `[11:0]` engine ticks | 0x000 | Zero disables watchdog. |
| IRQ 0xE | IRQ_WDOG_CTRL | RW; bit 0 enable, `[15:8]` wait-ignore mask | enable 0, ignore 0xC0 | Bits `[7:1]` read zero and have no stored effect. |
| IRQ 0xF | IRQ_CONTROL | R/W; write bit 2 manual disarm level, bit 4 release pulse, bit 5 recover pulse; read `[15:8]=0x21`, bit 2 manual disarm | manual disarm 0 | Command bits are one-cycle pulses. |
| LA 0x0 | LA_CONTROL | W bits 0 arm, 1 force, 2 clear; R bit 0 armed | pulses 0 | Write bits become one-cycle controls. |
| LA 0x1 | LA_STATUS | R; bit 0 armed, 1 triggered, 2 done, 3 aux source, `[9:4]` stored count, `[15:10]` trigger index | count/state 0 | Read-only status. |
| LA 0x2 | LA_TRIGGER_MASK | RW, 16-bit compare mask | 0x0000 | Zero mask cannot match. |
| LA 0x3 | LA_TRIGGER_VALUE | RW, 16-bit compare value | 0x0000 | Compared only under selected mask. |
| LA 0x4 | LA_CAPTURE_CONFIG | RW; `[7:0]` post count, `[11:8]` prescale, bit 12 upper-half select, bit 13 aux source, bit 14 fault trigger enable, bit 15 rising-edge mode | 0x0000 | Post count clamps to `DEPTH-1`. |
| LA 0x5 | LA_READ_INDEX | RW; `[5:0]` index, bit 6 auto-increment | index 0, auto-increment 0 | Index increments after `hi_done` when auto-increment is enabled and no write occurs that cycle. |
| LA 0x6 | LA_DATA_LO | R, sample low 16 bits | memory not reset | Index outside valid count returns zero. |
| LA 0x7 | LA_DATA_HI | R, sample high 16 bits | memory not reset | `hi_done` is provided by the bus integration as auto-increment qualifier. |
| LA 0x8 | LA_BUILD_INFO | R constant; version 2, capability bits, depth | constant | Encoded from `DEPTH_INFO`; current chip depth is 4. |
| LA 0x9-0xF | Reserved | R returns zero; writes are errors | n/a | Write error asserted for offsets 8 and above. |

IRQ register-file write errors are asserted for offsets 0, 2, 8, and B; all other offsets accept a write, with unassigned effects determined by the write case. LA write errors are asserted at offsets 1, 6, 7, and 8-F.

## FSMs and transition conditions

### Recovery FSM (`irq_recovery_fsm`)

State encoding and implemented transitions:

| State | Encoding | Transition |
|---|---:|---|
| `S_IDLE` | 0 | release with no pending policy clears retry/lock/fail and stays; config action nonzero -> `S_DISARM` in lock mode; action 3 -> `S_DISARM` hold mode; action 2 -> `S_DISARM` restart or lock mode based on retry exhaustion; action 1 -> `S_T1_RB`; good result clears retry count. |
| `S_T1_ACK` | 1 | If result-valid, issue ACK and on grant emit tier-1-drop pulse then IDLE; if not result-valid -> IDLE. |
| `S_T1_RB` | 2 | Issue rollback (or RX flush fallback); grant -> `S_T1_ACK`. |
| `S_DISARM` | 3 | Unconditionally -> `S_FL_RB`. |
| `S_QUIESCE` | 4 | ACK a valid result; `quiesce_done` (`!frame_busy && !result_valid && !cmd_valid`) -> `S_FL_TX`. |
| `S_FL_RB` | 5 | When frame not busy, issue rollback; grant -> `S_QUIESCE`. |
| `S_FL_TX` | 6 | Issue TX flush; grant -> `S_WAITRDY` in restart mode, else set lockout for lock mode and -> `S_HOLD`. |
| `S_WAITRDY` | 7 | `eng_restart_ready` -> `S_RESTART`. |
| `S_RESTART` | 8 | Issue restart; grant increments retry counter and -> `S_RSTWAIT`. |
| `S_RSTWAIT` | 9 | When three-cycle counter reaches 3 and engine fault/run/config signals are all clear, -> `S_REARM1` if auto-rearm, otherwise `S_HOLD`. |
| `S_REARM1` | 10 | Clear disarm and -> `S_REARM2`. |
| `S_REARM2` | 11 | With host sequence enabled, issue rearm and grant -> IDLE; otherwise -> IDLE. |
| `S_HOLD` | 12 | Release command clears disarm/lock/fail/retry and -> IDLE. |

Wait states have an 8-bit step counter advanced on `tick64`; timeout 0 is interpreted as 255. Timeout without a simultaneous grant forces lockout, disarm, `step_fail`, and `S_HOLD`. State encodings 13-15 are not named and the default transition sends them to IDLE. Pending event bits latch result/config/watchdog/recover requests and clear at IDLE, HOLD, REARM2, or timeout. Mode encodings are restart=0, hold=1, lock=2.

### LA capture FSM (`la_capture`)

| State | Encoding | Transition |
|---|---:|---|
| `S_IDLE` | 0 | arm -> ARMED; clears count/pointer, latches clamped post-count, resets prescale counter, remembers an immediate trigger hit. |
| `S_ARMED` | 1 | On sample tick, store sample. Pending/current trigger -> DONE if post count zero, else POST. Clear input from any state returns to IDLE and resets capture count/pointer. |
| `S_POST` | 2 | Store each scheduled sample and decrement post counter; when it is 1, store final sample, pulse LA event, -> DONE. |
| `S_DONE` | 3 | Frozen; arm restarts capture. |

`la_trigger` compares the selected 16-bit sample half at sample ticks, optionally requiring a rising match edge. A zero mask never compares true. Force or enabled fault triggers can hit while armed or on the arm cycle; capture defers their sampling to its scheduled tick. Sample prescale counter is 16-bit; `sample_tick` is true when its masked low bits equal the mask. High sample pulse bits can OR-accumulate across the interval unless raw auxiliary storage is selected.

## Counters, state, and parameters

| Location | State/counter | Width | Behavior |
|---|---|---:|---|
| `irq_controller` | shared prescaler `pre` | 6 | Counts while FSM busy or holdoff active; `tick64=&pre`; otherwise clears. |
| `irq_controller` | `hold_cnt` | 8 | Loaded from holdoff when pin deasserts; decremented on tick64 when enabled. |
| `irq_controller` | TX/RX watermark state | 1 each | Hysteretic `tx_low` and `rx_high` flags. |
| `irq_recovery_fsm` | `step_cnt` | 8 | Saturates at 255, counts wait-state tick64 pulses. |
| `irq_recovery_fsm` | `w2` | 2 | Advances in reset-wait until 3. |
| `irq_recovery_fsm` | `retry_cnt` | 4 | Incremented on restart grant; reset on release/good result. |
| `irq_event_capture` | cause/drop/error state | 8/8/3 | Cause sticky W1C; drop count saturates; error code captures host/FIFO code. |
| `irq_watchdog` | `cnt` | 12 | Engine ticks without commit or legitimate ignored wait; resets on inactive, commit, or legitimate wait; one timeout per trip until rearm. |
| `la_capture` | `wr_ptr` | `PTR_W` | Circular write pointer. |
| `la_capture` | `count` | 6 | Saturates at `DEPTH`; number of valid samples. |
| `la_capture` | `post_left`, `post_eff` | 8 each | Configured/clamped post-trigger count and remaining samples. |
| `la_capture` | `ps_cnt` | 16 | Prescale clock counter; reset at arm, increments while armed when prescale is nonzero. |
| `la_capture` | `pulse_acc` | 4 | OR-accumulates pulse-designated vector bits between sample ticks. |
| `la_trigger` | `match_d` | 1 | Previous sampled comparator match for edge mode. |
| `irq_event_capture` | source edge history | 1 each | Delayed frame/config/PHY/result-valid levels detect rising edges. |

Parameters: `irq_interface(LA_DEPTH=8, LA_PTR_W=3, ENABLE_HOLDOFF=1, RX_ROLLBACK_EN=1)`; `irq_controller(ENABLE_HOLDOFF=1, RX_ROLLBACK_EN=1)`; `irq_recovery_fsm(RX_ROLLBACK_EN=1)`; `la_top(DEPTH=8, PTR_W=3)`; `la_regs(DEPTH_INFO=8)`; `la_capture(DEPTH=16, PTR_W=4)`. No runtime parameter validation is implemented in these modules. Chip-level effective values are stated above.

## Verification status

This is static discovery and source review, not behavioral verification. No spec-derived tests or properties have been mapped in this inventory. Simulation, formal, and mutation status for this signoff workspace is recorded separately. Tool availability is in `reports/tool_versions.txt`.