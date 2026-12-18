// =============================================================================
// irq_controller.v -- merged interrupt / fault controller (area-trimmed)
//
// Combines: per-cause policy + bounded recovery with step timeouts and re-arm,
// stall-aware tick watchdog, sticky fault bits, watermark hysteresis, and a
// watermark-only coalescing holdoff (faults and lockout are never delayed).
// Control of the engine is requested through the arbitrated command interface;
// only seq_en is gated directly: seq_en_gated = host_seq_en & ~disarm.
// =============================================================================
`timescale 1ns/1ps
module irq_controller #(
    parameter ENABLE_HOLDOFF = 1,
    parameter RX_ROLLBACK_EN = 1
)(
    input  wire        clk,
    input  wire        rst_n,
    // register slave (16 registers)
    input  wire        csr_wr_en,
    input  wire [3:0]  csr_wr_addr,
    input  wire [15:0] csr_wdata,
    input  wire [3:0]  csr_rd_addr,
    output wire [15:0] csr_rd_data,
    output wire        csr_wr_err,
    // engine
    input  wire [7:0]  irq_flags,
    output wire [7:0]  irq_ext_clear,
    input  wire        phy_error,
    output wire        phy_error_clear,
    input  wire        config_fault,
    input  wire        frame_fault,
    input  wire        instr_commit,
    input  wire        frame_active,
    input  wire        frame_busy,
    input  wire        frame_result_valid,
    input  wire [5:0]  frame_result_status,
    input  wire [15:0] frame_result_bits,
    input  wire        engine_restart_ready,
    input  wire        run_armed,
    input  wire        engine_tick,
    input  wire [7:0]  stall_flags,
    input  wire        host_seq_en,
    output wire        seq_en_gated,
    output wire        recovery_busy,
    output wire        recovery_hold,
    output wire [1:0]  result_action,
    // arbitrated recovery commands
    output wire        rec_cmd_valid,
    output wire [2:0]  rec_cmd_opcode,
    output wire [1:0]  rec_cmd_flush_mask,
    input  wire        rec_cmd_grant,
    // FIFO / bridge
    input  wire [8:0]  tx_fifo_count,
    input  wire [8:0]  rx_fifo_count,
    input  wire        tx_underrun,
    input  wire        rx_overflow,
    input  wire        host_tx_push_full,
    input  wire        host_rx_pop_empty,
    input  wire        bridge_err_pulse,
    input  wire [2:0]  bridge_err_code,
    // logic analyzer link
    input  wire        la_event,
    output wire        la_fault_trig_out,
    // pin
    output wire        irq_out
);
    wire [15:0] mask, actions, tx_thr, rx_thr, retry_cfg;
    wire [7:0]  holdoff, wd_ignore;
    wire [11:0] wd_limit;
    wire        wd_enable, manual_disarm;
    wire [15:0] clr_pending;
    wire [7:0]  clr_cause;
    wire        clr_drop, cmd_release, cmd_recover;
    wire [15:0] raw, pending, detail, recov_status;
    wire [7:0]  cause, stall_snap, drop_cnt;
    wire [2:0]  err_code;

    // ---- shared 64-clock prescaler -------------------------------------------
    wire busy;
    reg [7:0] hold_cnt;
    reg [5:0] pre;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) pre <= 6'd0;
        else if (busy || hold_cnt != 0) pre <= pre + 6'd1;
        else pre <= 6'd0;
    end
    wire tick64 = &pre;

    // ---- host / FIFO error event ---------------------------------------------
    wire       host_err_ev   = bridge_err_pulse | host_tx_push_full | host_rx_pop_empty | tx_underrun | rx_overflow;
    wire [2:0] host_err_code = bridge_err_pulse ? bridge_err_code :
                               host_tx_push_full ? 3'd5 :
                               host_rx_pop_empty ? 3'd6 : 3'd7;

    // ---- watermarks with hysteresis -------------------------------------------
    wire [9:0] tx_rel = {1'b0, tx_thr[8:0]} + {6'd0, tx_thr[15:12]};
    wire [9:0] rx_rel = {1'b0, rx_fifo_count} + {6'd0, rx_thr[15:12]};
    reg tx_low, rx_high;
    wire engine_live = frame_active | frame_busy | seq_en_gated;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tx_low <= 1'b0; rx_high <= 1'b0;
        end else begin
            if (!engine_live)                                tx_low <= 1'b0;
            else if (tx_fifo_count <= tx_thr[8:0])           tx_low <= 1'b1;
            else if ({1'b0, tx_fifo_count} > tx_rel)         tx_low <= 1'b0;
            if (rx_thr[8:0] == 9'd0)                         rx_high <= 1'b0;
            else if (rx_fifo_count >= rx_thr[8:0])           rx_high <= 1'b1;
            else if (rx_rel < {1'b0, rx_thr[8:0]})           rx_high <= 1'b0;
        end
    end

    // ---- recovery -----------------------------------------------------------------
    wire        fsm_disarm, lockout, step_fail, ev_t1drop;
    wire [3:0]  retry_cnt, fsm_state;
    wire        ev_result, ev_cfg, ev_wd, ev_good, wd_timeout;
    wire [1:0]  ev_action;
    wire capture_busy, decision_busy;

    irq_event_capture u_cap (
        .clk(clk), .rst_n(rst_n), .irq_flags(irq_flags), .phy_error(phy_error),
        .config_fault(config_fault), .frame_fault(frame_fault), .result_valid(frame_result_valid),
        .actions(actions[11:0]), .result_action(result_action), .capture_busy(capture_busy),
        .result_status(frame_result_status), .result_bits(frame_result_bits), .stall_flags(stall_flags),
        .wd_timeout(wd_timeout), .host_err_ev(host_err_ev), .host_err_code(host_err_code),
        .la_event(la_event), .tx_low(tx_low), .rx_high(rx_high),
        .fsm_disarm(fsm_disarm), .ev_t1drop(ev_t1drop),
        .clr_pending(clr_pending), .clr_cause(clr_cause), .clr_drop(clr_drop),
        .raw(raw), .cause(cause), .detail(detail), .stall_snap(stall_snap), .drop_cnt(drop_cnt),
        .err_code(err_code),
        .ev_result_q(ev_result), .ev_action_q(ev_action), .ev_cfg_q(ev_cfg), .ev_wd_q(ev_wd),
        .ev_good_q(ev_good), .fault_event(la_fault_trig_out)
    );

    irq_recovery_fsm #(.RX_ROLLBACK_EN(RX_ROLLBACK_EN)) u_fsm (
        .clk(clk), .rst_n(rst_n),
        .ev_result(ev_result), .ev_action(ev_action), .ev_cfg(ev_cfg), .ev_wd(ev_wd), .ev_good(ev_good),
        .cmd_recover(cmd_recover), .cmd_release(cmd_release),
        .actions(actions[15:12]), .decision_busy(decision_busy), .max_retries(retry_cfg[3:0]), .auto_rearm(retry_cfg[4]),
        .step_timeout(retry_cfg[15:8]), .tick64(tick64),
        .eng_frame_busy(frame_busy), .eng_result_valid(frame_result_valid),
        .eng_restart_ready(engine_restart_ready), .eng_run_armed(run_armed),
        .eng_frame_fault(frame_fault), .eng_config_fault(config_fault), .host_seq_en(host_seq_en),
        .cmd_valid(rec_cmd_valid), .cmd_opcode(rec_cmd_opcode), .cmd_flush_mask(rec_cmd_flush_mask),
        .cmd_grant(rec_cmd_grant),
        .disarm(fsm_disarm), .lockout(lockout), .step_fail(step_fail), .retry_cnt(retry_cnt),
        .state(fsm_state), .ev_t1drop(ev_t1drop)
    );

    wire disarm_any = fsm_disarm | manual_disarm;
    assign seq_en_gated    = host_seq_en & ~disarm_any;
    assign irq_ext_clear   = clr_pending[7:0];
    assign phy_error_clear = clr_pending[11];

    // ---- watchdog -------------------------------------------------------------------
    wire wd_running = run_armed & seq_en_gated & ~frame_fault & ~config_fault;
    irq_watchdog u_wd (
        .clk(clk), .rst_n(rst_n), .enable(wd_enable), .limit(wd_limit), .ignore_mask(wd_ignore),
        .running(wd_running), .tick(engine_tick), .commit(instr_commit), .stall_flags(stall_flags),
        .timeout(wd_timeout)
    );

    // ---- pin: faults and lockout immediate, watermarks coalesced ---------------------
    assign pending = raw & mask;
    wire       wm_pend  = |pending[13:12];
    wire       urgent   = (|(pending & 16'hCFFF)) | lockout;
    reg        pin_q;

    wire       pin_next = urgent | (wm_pend & ((ENABLE_HOLDOFF == 0) | (hold_cnt == 8'd0)));
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pin_q <= 1'b0; hold_cnt <= 8'd0;
        end else begin
            pin_q <= pin_next;
            if (ENABLE_HOLDOFF != 0) begin
                if (pin_q & ~pin_next)                  hold_cnt <= holdoff;
                else if (hold_cnt != 8'd0 && tick64)    hold_cnt <= hold_cnt - 8'd1;
            end
        end
    end
    assign irq_out = pin_q;

    // ---- registers ------------------------------------------------------------------------
    assign busy = (fsm_state != 4'd0) && (fsm_state != 4'd12);
    assign recovery_busy = capture_busy | ev_result | ev_cfg | ev_wd | cmd_recover | decision_busy | busy;
    assign recovery_hold = fsm_disarm;
    assign recov_status = {1'b0, err_code, retry_cnt, fsm_state, step_fail, lockout, recovery_busy, disarm_any};

    irq_regs u_regs (
        .clk(clk), .rst_n(rst_n),
        .wr_en(csr_wr_en), .wr_addr(csr_wr_addr), .wr_data(csr_wdata),
        .rd_addr(csr_rd_addr), .rd_data(csr_rd_data), .wr_err(csr_wr_err),
        .mask(mask), .actions(actions), .tx_thr(tx_thr), .rx_thr(rx_thr), .retry_cfg(retry_cfg),
        .holdoff(holdoff), .wd_limit(wd_limit), .wd_enable(wd_enable), .wd_ignore(wd_ignore),
        .manual_disarm(manual_disarm),
        .clr_pending(clr_pending), .clr_cause(clr_cause), .clr_drop(clr_drop),
        .cmd_release(cmd_release), .cmd_recover(cmd_recover),
        .raw(raw), .pending(pending), .cause(cause), .detail(detail), .drop_cnt(drop_cnt),
        .stall_snap(stall_snap), .recov_status(recov_status)
    );
endmodule
