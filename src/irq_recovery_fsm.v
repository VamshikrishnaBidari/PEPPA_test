// =============================================================================
// irq_recovery_fsm.v  (merged design)
//
// Per-cause fault policy and recovery sequencing. Commands to the engine go
// through the arbitrated rec_cmd interface (valid held until grant), so the
// host can win a conflict. Every wait, including waiting for a grant, has a
// timeout; a timeout locks the controller out and holds the engine disarmed.
//
// Command opcodes (rec_cmd_opcode):
//   1 RESULT_ACK   2 FLUSH_FIFO (mask [0]=TX, [1]=RX, full flush)
//   3 ENGINE_RESTART   4 ENGINE_REARM (seq_start pulse)   5 RX_ROLLBACK
//   With RX_ROLLBACK_EN = 0 the rollback is replaced by FLUSH_FIFO mask 2'b10.
//
// Per-cause action, 2 bits each (IRQ_FAULT_ACTIONS):
//   00 report only   01 Tier 1 (RX rollback then ack, engine untouched)
//   10 Tier 2 (disarm, rollback, ack, TX flush, restart, re-arm, bounded)
//   11 disarm and hold
// Slots: [1:0] invalid descriptor [3:2] TX underrun [5:4] RX overflow
//        [7:6] aborted [9:8] CRC mismatch [11:10] PHY error
//        [13:12] config fault [15:14] watchdog
// Forced rules: an engine abort leaves the engine parked, so action 01 on
// such a cause acts as 10; a config fault never retries (any non-zero action
// disarms and locks out); max_retries = 0 means never restart automatically.
// =============================================================================
`timescale 1ns/1ps
module irq_recovery_fsm #(
    parameter RX_ROLLBACK_EN = 1
)(
    input  wire        clk,
    input  wire        rst_n,
    // fault events (one-cycle pulses)
    input  wire        ev_result,
    input  wire [1:0]  ev_action,
    input  wire        ev_cfg,
    input  wire        ev_wd,
    input  wire        ev_good,
    // commands from the register file
    input  wire        cmd_recover,
    input  wire        cmd_release,
    // configuration
    input  wire [15:12] actions,
    output wire        decision_busy,
    input  wire [3:0]  max_retries,
    input  wire        auto_rearm,
    input  wire [7:0]  step_timeout,     // units of 64 clocks, 0 = 255
    input  wire        tick64,
    // engine state
    input  wire        eng_frame_busy,
    input  wire        eng_result_valid,
    input  wire        eng_restart_ready,
    input  wire        eng_run_armed,
    input  wire        eng_frame_fault,
    input  wire        eng_config_fault,
    input  wire        host_seq_en,
    // arbitrated command interface
    output reg         cmd_valid,
    output reg  [2:0]  cmd_opcode,
    output reg  [1:0]  cmd_flush_mask,
    input  wire        cmd_grant,
    // control / status
    output reg         disarm,
    output reg         lockout,
    output reg         step_fail,
    output reg  [3:0]  retry_cnt,
    output reg  [3:0]  state,
    output reg         ev_t1drop
);
    localparam [3:0] S_IDLE=4'd0, S_T1_ACK=4'd1, S_T1_RB=4'd2, S_DISARM=4'd3, S_QUIESCE=4'd4,
                     S_FL_RB=4'd5, S_FL_TX=4'd6, S_WAITRDY=4'd7, S_RESTART=4'd8, S_RSTWAIT=4'd9,
                     S_REARM1=4'd10, S_REARM2=4'd11, S_HOLD=4'd12;
    localparam [1:0] M_RESTART=2'd0, M_HOLD=2'd1, M_LOCK=2'd2;
    localparam [2:0] OP_ACK=3'd1, OP_FLUSH=3'd2, OP_RESTART=3'd3, OP_REARM=3'd4, OP_RB=3'd5;
    localparam [2:0] RB_OP   = (RX_ROLLBACK_EN != 0) ? OP_RB : OP_FLUSH;
    localparam [1:0] RB_MASK = (RX_ROLLBACK_EN != 0) ? 2'b00 : 2'b10;

    reg        res_pend, cfg_pend, wd_pend, rec_pend;
    reg [1:0]  a_res;
    assign decision_busy = res_pend | cfg_pend | wd_pend | rec_pend;
    reg [1:0]  mode;
    reg [7:0]  step_cnt;
    reg [3:0]  state_d;
    reg [1:0]  w2;

    wire [7:0] st_limit  = (step_timeout == 8'd0) ? 8'hFF : step_timeout;
    wire       timed_out = (step_cnt >= st_limit);
    wire       granted   = cmd_valid && cmd_grant;
    wire       wait_state = (state == S_T1_ACK) || (state == S_T1_RB) || (state == S_QUIESCE) ||
                            (state == S_FL_RB)  || (state == S_FL_TX) || (state == S_WAITRDY) ||
                            (state == S_RESTART) || (state == S_RSTWAIT) || (state == S_REARM2);
    // Discard the previous state's counter on entry. A grant on the
    // timeout edge already took effect at the engine and must win.
    wire       fail      = wait_state && (state == state_d) && timed_out && !granted;
    wire       clr_pend  = (state == S_IDLE) || (state == S_HOLD) || (state == S_REARM2) || fail;

    function [1:0] max2;
        input [1:0] a, b;
        begin max2 = (a > b) ? a : b; end
    endfunction

    // Result action has already been prioritized at event capture.
    wire       lock_cfg = cfg_pend && (actions[13:12] != 2'b00);
    wire [1:0] a_wd     = (wd_pend && actions[15:14] >= 2'b10) ? actions[15:14] : 2'b00;
    wire [1:0] a_rec    = rec_pend ? 2'b10 : 2'b00;
    wire [1:0] a_all    = max2(max2(res_pend ? a_res : 2'b00, a_wd), a_rec);
    wire       retry_exhausted = (retry_cnt >= max_retries);
    wire       restart_done = (w2 == 2'd3) && !eng_frame_fault && !eng_run_armed && !eng_config_fault;
    wire       quiesce_done = !eng_frame_busy && !eng_result_valid && !cmd_valid;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            res_pend <= 1'b0; cfg_pend <= 1'b0; wd_pend <= 1'b0; rec_pend <= 1'b0;
            a_res <= 2'd0; mode <= M_RESTART; step_cnt <= 8'd0; state_d <= S_IDLE; w2 <= 2'd0;
            cmd_valid <= 1'b0; cmd_opcode <= 3'd0; cmd_flush_mask <= 2'd0;
            disarm <= 1'b0; lockout <= 1'b0; step_fail <= 1'b0; retry_cnt <= 4'd0;
            state <= S_IDLE; ev_t1drop <= 1'b0;
        end else begin
            cmd_valid <= 1'b0;
            ev_t1drop <= 1'b0;
            state_d   <= state;
            if (state != state_d) begin step_cnt <= 8'd0; w2 <= 2'd0; end
            else begin
                if (wait_state && tick64 && step_cnt != 8'hFF) step_cnt <= step_cnt + 8'd1;
                if (state == S_RSTWAIT && w2 != 2'd3) w2 <= w2 + 2'd1;
            end

            case (state)
            S_IDLE: begin
                if (cmd_release && !lock_cfg && a_all == 2'd0) begin
                    retry_cnt <= 4'd0; lockout <= 1'b0; step_fail <= 1'b0;
                end else if (lock_cfg) begin
                    mode <= M_LOCK; disarm <= 1'b1; state <= S_DISARM;
                end else if (a_all == 2'b11) begin
                    mode <= M_HOLD; disarm <= 1'b1; state <= S_DISARM;
                end else if (a_all == 2'b10) begin
                    mode <= retry_exhausted ? M_LOCK : M_RESTART;
                    disarm <= 1'b1; state <= S_DISARM;
                end else if (a_all == 2'b01) begin
                    state <= S_T1_RB;
                end else if (ev_good) begin
                    retry_cnt <= 4'd0;
                end
            end
            // Keep result_valid asserted throughout rollback. The sequencer
            // may already have the following descriptor prepared for launch.
            S_T1_RB: begin
                cmd_valid <= !granted; cmd_opcode <= RB_OP; cmd_flush_mask <= RB_MASK;
                if (granted) state <= S_T1_ACK;
            end
            S_T1_ACK: begin
                if (eng_result_valid) begin
                    cmd_valid <= !granted; cmd_opcode <= OP_ACK; cmd_flush_mask <= 2'b00;
                    if (granted) begin ev_t1drop <= 1'b1; state <= S_IDLE; end
                end else begin
                    state <= S_IDLE;
                end
            end
            // ---------------- Tier 2 / hold -------------------------------------
            S_DISARM: state <= S_FL_RB;                 // seq_en is low from here on
            S_QUIESCE: begin
                if (eng_result_valid) begin
                    cmd_valid <= !granted; cmd_opcode <= OP_ACK; cmd_flush_mask <= 2'b00;
                end
                if (quiesce_done) state <= S_FL_TX;
            end
            S_FL_RB: begin
                // Allow abort/result capture to complete before discarding RX.
                // The integrator treats rollback on an unmarked FIFO as a no-op.
                if (!eng_frame_busy) begin
                    cmd_valid <= !granted; cmd_opcode <= RB_OP; cmd_flush_mask <= RB_MASK;
                    if (granted) state <= S_QUIESCE;
                end
            end
            S_FL_TX: begin
                cmd_valid <= !granted; cmd_opcode <= OP_FLUSH; cmd_flush_mask <= 2'b01;
                if (granted) begin
                    if (mode == M_RESTART) state <= S_WAITRDY;
                    else begin
                        if (mode == M_LOCK) lockout <= 1'b1;
                        state <= S_HOLD;
                    end
                end
            end
            S_WAITRDY: if (eng_restart_ready) state <= S_RESTART;
            S_RESTART: begin
                cmd_valid <= !granted; cmd_opcode <= OP_RESTART; cmd_flush_mask <= 2'b00;
                if (granted) begin retry_cnt <= retry_cnt + 4'd1; state <= S_RSTWAIT; end
            end
            S_RSTWAIT: if (restart_done) state <= auto_rearm ? S_REARM1 : S_HOLD;
            S_REARM1: begin disarm <= 1'b0; state <= S_REARM2; end
            S_REARM2: begin
                if (host_seq_en) begin
                    cmd_valid <= !granted; cmd_opcode <= OP_REARM; cmd_flush_mask <= 2'b00;
                    if (granted) state <= S_IDLE;
                end else begin
                    state <= S_IDLE;
                end
            end
            S_HOLD: begin
                if (cmd_release) begin
                    disarm <= 1'b0; lockout <= 1'b0; step_fail <= 1'b0;
                    retry_cnt <= 4'd0; state <= S_IDLE;
                end
            end
            default: state <= S_IDLE;
            endcase

            if (fail) begin
                mode <= M_LOCK; step_fail <= 1'b1; lockout <= 1'b1;
                disarm <= 1'b1; cmd_valid <= 1'b0; state <= S_HOLD;
            end

            if (clr_pend) begin
                res_pend <= 1'b0; cfg_pend <= 1'b0; wd_pend <= 1'b0; rec_pend <= 1'b0;
                a_res <= 2'd0;
            end
            if (ev_result) begin
                res_pend <= 1'b1;
                a_res <= clr_pend ? ev_action : max2(a_res, ev_action);
            end
            if (ev_cfg)    cfg_pend <= 1'b1;
            if (ev_wd)     wd_pend  <= 1'b1;
            if (cmd_recover) rec_pend <= 1'b1;
        end
    end
endmodule
