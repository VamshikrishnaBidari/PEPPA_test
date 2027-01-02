`timescale 1ns/1ps
`default_nettype none
module fv_irq_event_capture (
    input wire        clk,
    input wire        rst_n,
    input wire [7:0]  irq_flags,
    input wire        phy_error,
    input wire        config_fault,
    input wire        frame_fault,
    input wire        result_valid,
    input wire [5:0]  result_status,
    input wire [11:0] actions,
    input wire [15:0] result_bits,
    input wire [7:0]  stall_flags,
    input wire        wd_timeout,
    input wire        host_err_ev,
    input wire [2:0]  host_err_code,
    input wire        la_event,
    input wire        tx_low,
    input wire        rx_high,
    input wire        fsm_disarm,
    input wire        ev_t1drop,
    input wire [15:0] clr_pending,
    input wire [7:0]  clr_cause,
    input wire        clr_drop
);
    wire [1:0]  result_action;
    wire        capture_busy;
    wire [15:0] raw;
    wire [7:0]  cause;
    wire [15:0] detail;
    wire [7:0]  stall_snap;
    wire [7:0]  drop_cnt;
    wire [2:0]  err_code;
    wire        ev_result_q;
    wire [1:0]  ev_action_q;
    wire        ev_cfg_q;
    wire        ev_wd_q;
    wire        ev_good_q;
    wire        fault_event;

    irq_event_capture dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .irq_flags     (irq_flags),
        .phy_error     (phy_error),
        .config_fault  (config_fault),
        .frame_fault   (frame_fault),
        .result_valid  (result_valid),
        .result_status (result_status),
        .actions       (actions),
        .result_action (result_action),
        .capture_busy  (capture_busy),
        .result_bits   (result_bits),
        .stall_flags   (stall_flags),
        .wd_timeout    (wd_timeout),
        .host_err_ev   (host_err_ev),
        .host_err_code (host_err_code),
        .la_event      (la_event),
        .tx_low        (tx_low),
        .rx_high       (rx_high),
        .fsm_disarm    (fsm_disarm),
        .ev_t1drop     (ev_t1drop),
        .clr_pending   (clr_pending),
        .clr_cause     (clr_cause),
        .clr_drop      (clr_drop),
        .raw           (raw),
        .cause         (cause),
        .detail        (detail),
        .stall_snap    (stall_snap),
        .drop_cnt      (drop_cnt),
        .err_code      (err_code),
        .ev_result_q   (ev_result_q),
        .ev_action_q   (ev_action_q),
        .ev_cfg_q      (ev_cfg_q),
        .ev_wd_q       (ev_wd_q),
        .ev_good_q     (ev_good_q),
        .fault_event   (fault_event)
    );

    reg f_past_valid, f_past2_valid;
    initial begin
        f_past_valid  = 1'b0;
        f_past2_valid = 1'b0;
    end
    always @(posedge clk) begin
        f_past_valid  <= 1'b1;
        f_past2_valid <= f_past_valid;
    end

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end

    reg f_frame_fault_d, f_config_fault_d, f_phy_error_d, f_result_valid_d;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_frame_fault_d  <= 1'b0;
            f_config_fault_d <= 1'b0;
            f_phy_error_d    <= 1'b0;
            f_result_valid_d <= 1'b0;
        end else begin
            f_frame_fault_d  <= frame_fault;
            f_config_fault_d <= config_fault;
            f_phy_error_d    <= phy_error;
            f_result_valid_d <= result_valid;
        end
    end

    wire       w_res_rise   = result_valid & ~f_result_valid_d;
    wire       w_cfg_rise   = config_fault & ~f_config_fault_d;
    wire       w_ff_rise    = frame_fault  & ~f_frame_fault_d;
    wire       w_phy_rise   = phy_error    & ~f_phy_error_d;
    wire       w_abort_bits = |result_status[3:1];
    wire [5:0] w_status_eff = {result_status[5], result_status[4] & ~w_abort_bits, result_status[3:0]};
    wire       w_self_abort = fsm_disarm && (w_status_eff == 6'b001000);
    wire [5:0] w_status_rec = w_self_abort ? 6'd0 : w_status_eff;
    wire       w_res_fault  = w_res_rise && (w_status_rec != 6'd0);

    always @(posedge clk) begin
        if (f_past_valid) begin
            // Level-mapped RAW bits bypass sticky storage.
            assert(raw[7:0] == irq_flags);
            assert(raw[8]   == result_valid);
            assert(raw[12]  == tx_low);
            assert(raw[13]  == rx_high);

            // Tier-1 abort promotion: action 01 never emitted on abort or frame_fault.
            if (!result_valid) assert(result_action == 2'd0);
            if (result_valid && (|result_status[3:1] || frame_fault))
                assert(result_action != 2'd1);

            // Mutual exclusion of fault result and good result pulses.
            assert(!(ev_result_q && ev_good_q));

            if (!$past(rst_n)) begin
                assert(raw[15:14] == 2'd0 && raw[11:9] == 3'd0);
                assert(cause == 8'd0 && drop_cnt == 8'd0);
                assert(!ev_result_q && !ev_cfg_q && !ev_wd_q && !ev_good_q && !fault_event);
            end else if (rst_n) begin
                // capture_busy matches synchronized edge detector.
                assert(capture_busy == (w_res_rise | w_cfg_rise | wd_timeout));

                // Set-over-clear priority & W1C checks.
                if ($past(wd_timeout))  assert(raw[9] && cause[7] && ev_wd_q);
                if ($past(host_err_ev)) assert(raw[14] && (err_code == $past(host_err_code)));
                if ($past(la_event))    assert(raw[15]);
                if ($past(clr_pending[14]) && !$past(host_err_ev)) assert(!raw[14]);
                if ($past(clr_pending[15]) && !$past(la_event))    assert(!raw[15]);

                // Drop counter clear & saturation at 0xFF.
                if ($past(clr_drop)) assert(drop_cnt == 8'd0);
                if (!$past(clr_drop) && $past(ev_t1drop) && ($past(drop_cnt) == 8'hFF))
                    assert(drop_cnt == 8'hFF);
                if (!$past(clr_drop) && $past(ev_t1drop) && ($past(drop_cnt) != 8'hFF))
                    assert(drop_cnt == $past(drop_cnt) + 8'd1);

                // Edge-detected event checks (after f_*_d and dut.*_d are guaranteed aligned).
                if (f_past2_valid) begin
                    if ($past(w_cfg_rise)) assert(raw[10] && cause[6] && ev_cfg_q);
                    if ($past(w_phy_rise)) assert(raw[11]);
                    if ($past(w_ff_rise) || $past(w_res_fault)) assert(raw[9]);

                    if ($past(clr_pending[9]) && !$past(w_ff_rise) &&
                        !$past(w_res_fault) && !$past(wd_timeout)) assert(!raw[9]);
                    if ($past(clr_pending[10]) && !$past(w_cfg_rise)) assert(!raw[10]);
                    if ($past(clr_pending[11]) && !$past(w_phy_rise)) assert(!raw[11]);

                    // CRC bit [4] masked on aborted frames ([3:1] non-zero).
                    if ($past(w_res_rise) && $past(w_abort_bits) && !$past(cause[4]))
                        assert(!cause[4]);

                    // Self-abort during recovery disarm does not raise ev_result_q.
                    if ($past(w_res_rise) && $past(w_self_abort))
                        assert(!ev_result_q);

                    // Fault result captures detail, stall_snap, and latched action.
                    if ($past(w_res_fault)) begin
                        assert(ev_result_q);
                        assert(ev_action_q == $past(result_action));
                        assert(detail == $past(result_bits));
                        assert(stall_snap == $past(stall_flags));
                    end

                    // Good result pulse.
                    if ($past(w_res_rise) && ($past(result_status) == 6'd0))
                        assert(ev_good_q && !ev_result_q);
                end
            end

            if (rst_n && $past(rst_n) && f_past2_valid) begin
                cover($past(clr_pending[9]) && $past(wd_timeout) && raw[9] && cause[7]);
                cover(ev_result_q && (ev_action_q == 2'd2) && ($past(actions) == 12'h555));
                cover($past(w_res_rise) && $past(w_self_abort) && !ev_result_q);
                cover(drop_cnt == 8'd3);
            end
        end
    end
endmodule
`default_nettype wire
