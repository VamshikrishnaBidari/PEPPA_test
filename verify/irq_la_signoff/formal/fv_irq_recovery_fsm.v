`timescale 1ns/1ps
`default_nettype none
module fv_irq_recovery_fsm (
    input wire         clk,
    input wire         rst_n,
    input wire         ev_result,
    input wire [1:0]   ev_action,
    input wire         ev_cfg,
    input wire         ev_wd,
    input wire         ev_good,
    input wire         cmd_recover,
    input wire         cmd_release,
    input wire [15:12] actions,
    input wire [3:0]   max_retries,
    input wire         auto_rearm,
    input wire [7:0]   step_timeout,
    input wire         tick64,
    input wire         eng_frame_busy,
    input wire         eng_result_valid,
    input wire         eng_restart_ready,
    input wire         eng_run_armed,
    input wire         eng_frame_fault,
    input wire         eng_config_fault,
    input wire         host_seq_en,
    input wire         cmd_grant
);
    localparam [3:0] S_IDLE=4'd0, S_T1_ACK=4'd1, S_T1_RB=4'd2, S_DISARM=4'd3, S_QUIESCE=4'd4,
                     S_FL_RB=4'd5, S_FL_TX=4'd6, S_WAITRDY=4'd7, S_RESTART=4'd8, S_RSTWAIT=4'd9,
                     S_REARM1=4'd10, S_REARM2=4'd11, S_HOLD=4'd12;
    localparam [1:0] M_RESTART=2'd0, M_HOLD=2'd1, M_LOCK=2'd2;
    localparam [2:0] OP_ACK=3'd1, OP_FLUSH=3'd2, OP_RESTART=3'd3, OP_REARM=3'd4, OP_RB=3'd5;

    wire        decision_busy;
    wire        cmd_valid;
    wire [2:0]  cmd_opcode;
    wire [1:0]  cmd_flush_mask;
    wire        disarm, lockout, step_fail;
    wire [3:0]  retry_cnt, state;
    wire        ev_t1drop;

    irq_recovery_fsm #(.RX_ROLLBACK_EN(1)) dut (
        .clk               (clk),
        .rst_n             (rst_n),
        .ev_result         (ev_result),
        .ev_action         (ev_action),
        .ev_cfg            (ev_cfg),
        .ev_wd             (ev_wd),
        .ev_good           (ev_good),
        .cmd_recover       (cmd_recover),
        .cmd_release       (cmd_release),
        .actions           (actions),
        .decision_busy     (decision_busy),
        .max_retries       (max_retries),
        .auto_rearm        (auto_rearm),
        .step_timeout      (step_timeout),
        .tick64            (tick64),
        .eng_frame_busy    (eng_frame_busy),
        .eng_result_valid  (eng_result_valid),
        .eng_restart_ready (eng_restart_ready),
        .eng_run_armed     (eng_run_armed),
        .eng_frame_fault   (eng_frame_fault),
        .eng_config_fault  (eng_config_fault),
        .host_seq_en       (host_seq_en),
        .cmd_valid         (cmd_valid),
        .cmd_opcode        (cmd_opcode),
        .cmd_flush_mask    (cmd_flush_mask),
        .cmd_grant         (cmd_grant),
        .disarm            (disarm),
        .lockout           (lockout),
        .step_fail         (step_fail),
        .retry_cnt         (retry_cnt),
        .state             (state),
        .ev_t1drop         (ev_t1drop)
    );

    wire w_granted    = cmd_valid && cmd_grant;
    wire w_quiesce    = !eng_frame_busy && !eng_result_valid && !cmd_valid;
    wire w_wait_state = (state == S_T1_ACK) || (state == S_T1_RB) || (state == S_QUIESCE) ||
                        (state == S_FL_RB)  || (state == S_FL_TX) || (state == S_WAITRDY) ||
                        (state == S_RESTART) || (state == S_RSTWAIT) || (state == S_REARM2);

    reg f_past_valid;
    initial f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end

`ifdef BMC
    function [1:0] f_max2;
        input [1:0] a, b;
        begin f_max2 = (a > b) ? a : b; end
    endfunction

    reg       f_res_pend, f_cfg_pend, f_wd_pend, f_rec_pend;
    reg [1:0] f_a_res, f_mode;
    reg [7:0] f_step_cnt;
    reg [3:0] f_state_d;

    wire [7:0] w_st_limit  = (step_timeout == 8'd0) ? 8'hFF : step_timeout;
    wire       w_timed_out = (f_step_cnt >= w_st_limit);
    wire       w_fail      = w_wait_state && (state == f_state_d) && w_timed_out && !w_granted;
    wire       w_clr_pend  = (state == S_IDLE) || (state == S_HOLD) || (state == S_REARM2) || w_fail;
    wire       w_lock_cfg  = f_cfg_pend && (actions[13:12] != 2'b00);
    wire [1:0] w_a_wd      = (f_wd_pend && actions[15:14] >= 2'b10) ? actions[15:14] : 2'b00;
    wire [1:0] w_a_rec     = f_rec_pend ? 2'b10 : 2'b00;
    wire [1:0] w_a_all     = f_max2(f_max2(f_res_pend ? f_a_res : 2'b00, w_a_wd), w_a_rec);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_res_pend <= 1'b0; f_cfg_pend <= 1'b0; f_wd_pend <= 1'b0; f_rec_pend <= 1'b0;
            f_a_res <= 2'd0; f_mode <= M_RESTART; f_step_cnt <= 8'd0; f_state_d <= S_IDLE;
        end else begin
            f_state_d <= state;
            if (state != f_state_d) f_step_cnt <= 8'd0;
            else if (w_wait_state && tick64 && f_step_cnt != 8'hFF) f_step_cnt <= f_step_cnt + 8'd1;

            if (state == S_IDLE) begin
                if (cmd_release && !w_lock_cfg && w_a_all == 2'd0) begin
                    // mode unchanged
                end else if (w_lock_cfg) begin
                    f_mode <= M_LOCK;
                end else if (w_a_all == 2'b11) begin
                    f_mode <= M_HOLD;
                end else if (w_a_all == 2'b10) begin
                    f_mode <= (retry_cnt >= max_retries) ? M_LOCK : M_RESTART;
                end
            end
            if (w_fail) f_mode <= M_LOCK;

            if (w_clr_pend) begin
                f_res_pend <= 1'b0; f_cfg_pend <= 1'b0; f_wd_pend <= 1'b0; f_rec_pend <= 1'b0;
                f_a_res <= 2'd0;
            end
            if (ev_result) begin
                f_res_pend <= 1'b1;
                f_a_res <= w_clr_pend ? ev_action : f_max2(f_a_res, ev_action);
            end
            if (ev_cfg)      f_cfg_pend <= 1'b1;
            if (ev_wd)       f_wd_pend  <= 1'b1;
            if (cmd_recover) f_rec_pend <= 1'b1;
        end
    end
`endif

    always @(posedge clk) begin
        if (f_past_valid) begin
            // Inductive invariants on public outputs
            assert(state <= S_HOLD);

            // Disarm exact partition: low in IDLE/Tier-1/REARM2, high in Tier-2/HOLD
            if (state == S_IDLE || state == S_T1_RB || state == S_T1_ACK || state == S_REARM2)
                assert(!disarm);
            else
                assert(disarm);

            // Command legality: cmd_valid and opcode/mask strictly match state
            if (cmd_valid) begin
                assert(state == S_T1_RB || state == S_T1_ACK || state == S_FL_RB ||
                       state == S_QUIESCE || state == S_FL_TX || state == S_RESTART ||
                       state == S_REARM2);
                if (state == S_T1_RB || state == S_FL_RB)
                    assert(cmd_opcode == OP_RB && cmd_flush_mask == 2'b00);
                if (state == S_T1_ACK || state == S_QUIESCE)
                    assert(cmd_opcode == OP_ACK && cmd_flush_mask == 2'b00);
                if (state == S_FL_TX)
                    assert(cmd_opcode == OP_FLUSH && cmd_flush_mask == 2'b01);
                if (state == S_RESTART)
                    assert(cmd_opcode == OP_RESTART && cmd_flush_mask == 2'b00);
                if (state == S_REARM2)
                    assert(cmd_opcode == OP_REARM && cmd_flush_mask == 2'b00);
            end

`ifdef BMC
            assert(decision_busy == (f_res_pend | f_cfg_pend | f_wd_pend | f_rec_pend));
            // Config-fault, action-3, and retry-exhaustion (M_LOCK/M_HOLD) never restart/rearm.
            if (state == S_WAITRDY || state == S_RESTART || state == S_RSTWAIT ||
                state == S_REARM1 || state == S_REARM2)
                assert(f_mode == M_RESTART);
`endif

            if (!$past(rst_n)) begin
                assert(state == S_IDLE && !disarm && !lockout && !step_fail && !cmd_valid);
                assert(retry_cnt == 4'd0 && !ev_t1drop && !decision_busy);
            end else if (rst_n) begin
                // Hold/lockout persists until explicit cmd_release.
                if ($past(state) == S_HOLD && !$past(cmd_release)) begin
                    assert(state == S_HOLD && disarm);
                    assert(lockout == $past(lockout));
                    assert(step_fail == $past(step_fail));
                end
                if ($past(state) == S_HOLD && $past(cmd_release)) begin
                    assert(state == S_IDLE && !disarm && !lockout && !step_fail && retry_cnt == 4'd0);
                end

                // step_fail only asserts upon lockout to S_HOLD.
                if (step_fail && !$past(step_fail)) begin
                    assert(state == S_HOLD && lockout && disarm && !cmd_valid);
                end

                // Strict Tier-1 and Tier-2 command ordering graph.
                if (state == S_T1_ACK && $past(state) != S_T1_ACK)
                    assert($past(state) == S_T1_RB && $past(w_granted));
                if (state == S_FL_RB && $past(state) != S_FL_RB)
                    assert($past(state) == S_DISARM);
                if (state == S_QUIESCE && $past(state) != S_QUIESCE)
                    assert($past(state) == S_FL_RB && $past(w_granted));
                if (state == S_FL_TX && $past(state) != S_FL_TX)
                    assert($past(state) == S_QUIESCE && $past(w_quiesce));
                if (state == S_WAITRDY && $past(state) != S_WAITRDY)
                    assert($past(state) == S_FL_TX && $past(w_granted));
                if (state == S_RESTART && $past(state) != S_RESTART)
                    assert($past(state) == S_WAITRDY && $past(eng_restart_ready));
                if (state == S_RSTWAIT && $past(state) != S_RSTWAIT)
                    assert($past(state) == S_RESTART && $past(w_granted) &&
                           (retry_cnt == $past(retry_cnt) + 4'd1));
                if (state == S_REARM1 && $past(state) != S_REARM1)
                    assert($past(state) == S_RSTWAIT && $past(auto_rearm) &&
                           !$past(eng_frame_fault) && !$past(eng_run_armed) &&
                           !$past(eng_config_fault));
                if (state == S_REARM2 && $past(state) != S_REARM2)
                    assert($past(state) == S_REARM1);
                if (ev_t1drop)
                    assert($past(state) == S_T1_ACK && $past(w_granted) && state == S_IDLE);

`ifdef BMC
                // Policy dispatch & step-timeout checks.
                if ($past(state) == S_IDLE && $past(w_lock_cfg))
                    assert(state == S_DISARM && f_mode == M_LOCK && disarm);
                if ($past(state) == S_IDLE && !$past(w_lock_cfg) && ($past(w_a_all) == 2'b11))
                    assert(state == S_DISARM && f_mode == M_HOLD && disarm);
                if ($past(state) == S_IDLE && !$past(w_lock_cfg) && ($past(w_a_all) == 2'b10) &&
                    ($past(retry_cnt) >= $past(max_retries)))
                    assert(state == S_DISARM && f_mode == M_LOCK && disarm);
                if ($past(w_fail))
                    assert(state == S_HOLD && lockout && step_fail && disarm && !cmd_valid);
                if ($past(w_wait_state && (state == f_state_d) && w_timed_out && w_granted) &&
                    !$past(step_fail))
                    assert(!step_fail);

                // Reachability covers
                cover(ev_t1drop);
                cover($past(state) == S_REARM2 && $past(w_granted) && state == S_IDLE);
                cover(state == S_HOLD && lockout && !step_fail);
                cover($past(w_fail) && state == S_HOLD && step_fail && lockout);
                cover($past(w_wait_state && (state == f_state_d) && w_timed_out && w_granted));
                cover($past(state) == S_HOLD && $past(cmd_release) && state == S_IDLE);
`endif
            end
        end
    end
endmodule
`default_nettype wire
