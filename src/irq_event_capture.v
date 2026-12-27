// =============================================================================
// irq_event_capture.v  (merged design, area-trimmed)
//
// Raw interrupt vector, sticky bits, fault history and event pulses.
//
// RAW layout (same bit meaning as the Phase 4 interface proposal)
//   [7:0]  native engine irq_flags            level (clear at source)
//   [8]    frame result available             level (clear by result ack)
//   [9]    frame fault, faulty result or watchdog  sticky
//   [10]   configuration fault                sticky
//   [11]   PHY error                          sticky
//   [12]   TX low watermark                   level (hysteresis in controller)
//   [13]   RX high watermark                  level (hysteresis in controller)
//   [14]   host / FIFO error                  sticky
//   [15]   logic analyzer event               sticky
//
// CAUSE [7:0] (sticky, W1C): [5:0] result-status bits seen, [6] config fault,
// [7] watchdog. DETAIL = result_bits of the last faulty frame (stream index).
// STALL_SNAP = stall flags at the last fault. DROP count = Tier-1 frame drops.
// =============================================================================
`timescale 1ns/1ps
module irq_event_capture (
    input  wire        clk,
    input  wire        rst_n,
    // engine observation
    input  wire [7:0]  irq_flags,
    input  wire        phy_error,
    input  wire        config_fault,
    input  wire        frame_fault,
    input  wire        result_valid,
    input  wire [5:0]  result_status,
    input  wire [11:0] actions,
    output wire [1:0]  result_action,
    output wire        capture_busy,
    input  wire [15:0] result_bits,
    input  wire [7:0]  stall_flags,
    // other events
    input  wire        wd_timeout,
    input  wire        host_err_ev,
    input  wire [2:0]  host_err_code,
    input  wire        la_event,
    input  wire        tx_low,
    input  wire        rx_high,
    // recovery context
    input  wire        fsm_disarm,
    input  wire        ev_t1drop,
    // clears
    input  wire [15:0] clr_pending,
    input  wire [7:0]  clr_cause,
    input  wire        clr_drop,
    // outputs
    output wire [15:0] raw,
    output reg  [7:0]  cause,
    output reg  [15:0] detail,
    output reg  [7:0]  stall_snap,
    output reg  [7:0]  drop_cnt,
    output reg  [2:0]  err_code,
    // pulses to the FSM (registered)
    output reg         ev_result_q,
    output reg  [1:0]  ev_action_q,
    output reg         ev_cfg_q,
    output reg         ev_wd_q,
    output reg         ev_good_q,
    output reg         fault_event
);
    reg frame_fault_d, config_fault_d, phy_error_d, result_valid_d;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            frame_fault_d <= 1'b0; config_fault_d <= 1'b0;
            phy_error_d   <= 1'b0; result_valid_d <= 1'b0;
        end else begin
            frame_fault_d <= frame_fault; config_fault_d <= config_fault;
            phy_error_d   <= phy_error;   result_valid_d <= result_valid;
        end
    end
    wire res_rise = result_valid & ~result_valid_d;
    wire cfg_rise = config_fault & ~config_fault_d;
    wire ff_rise  = frame_fault  & ~frame_fault_d;
    wire phy_rise = phy_error    & ~phy_error_d;

    // CRC mismatch is meaningless on an aborted frame.
    wire        abort_bits = |result_status[3:1];
    wire [5:0]  status_eff = {result_status[5], result_status[4] & ~abort_bits, result_status[3:0]};
    // An abort caused by our own recovery disarm is not an independent fault.
    wire        self_abort = fsm_disarm && (status_eff == 6'b001000);
    wire [5:0]  status_rec = self_abort ? 6'd0 : status_eff;
    wire        res_fault  = res_rise && (status_rec != 6'd0);
    wire        fault_now  = res_fault | cfg_rise | wd_timeout;

    // LA sees the fault at its source even if no frame result will follow.
    // Abort and PHY bits in the later frame result normally describe the same
    // sticky source error. Do not retrigger an LA rearmed between the source
    // edge and its result. Distinct result-only errors still trigger.
    // Recovery's own disable-induced abort is not a new LA fault.
    wire ff_la_rise = ff_rise && !fsm_disarm;
    reg ff_la_seen;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) ff_la_seen <= 1'b0;
        else if (!frame_fault) ff_la_seen <= 1'b0;
        else if (ff_la_rise) ff_la_seen <= 1'b1;
    end
    wire [5:0] la_status = {
        status_rec[5] & ~phy_error_d, status_rec[4],
        status_rec[3] & ~fsm_disarm & ~ff_la_seen,
        status_rec[2:1] & {2{~ff_la_seen}}, status_rec[0]
    };
    wire la_fault_now = cfg_rise | wd_timeout | ff_la_rise | phy_rise |
                        (res_rise && (la_status != 6'd0));


    // Decode policy only once. Latch alongside the event to avoid changing
    // recovery policy after a host rewrites IRQ_FAULT_ACTIONS.
    function [1:0] stronger;
        input [1:0] a,b;
        begin stronger = a > b ? a : b; end
    endfunction
    wire [1:0] a01 = stronger(status_eff[0] ? actions[1:0] : 2'd0,
                              status_eff[1] ? actions[3:2] : 2'd0);
    wire [1:0] a23 = stronger(status_eff[2] ? actions[5:4] : 2'd0,
                              status_eff[3] ? actions[7:6] : 2'd0);
    wire [1:0] a45 = stronger(status_eff[4] ? actions[9:8] : 2'd0,
                              status_eff[5] ? actions[11:10] : 2'd0);
    wire [1:0] policy = stronger(stronger(a01,a23),a45);
    assign result_action = !result_valid ? 2'd0 :
                           (policy == 2'd1 && (abort_bits || frame_fault)) ? 2'd2 : policy;
    assign capture_busy = res_rise | cfg_rise | wd_timeout;
    reg st_ff, st_cfg, st_phy, st_host, st_la;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            st_ff <= 1'b0; st_cfg <= 1'b0; st_phy <= 1'b0; st_host <= 1'b0; st_la <= 1'b0;
        end else begin
            st_ff   <= (st_ff   & ~clr_pending[9])  | ff_rise | res_fault | wd_timeout;
            st_cfg  <= (st_cfg  & ~clr_pending[10]) | cfg_rise;
            st_phy  <= (st_phy  & ~clr_pending[11]) | phy_rise;
            st_host <= (st_host & ~clr_pending[14]) | host_err_ev;
            st_la   <= (st_la   & ~clr_pending[15]) | la_event;
        end
    end
    assign raw = {st_la, st_host, rx_high, tx_low, st_phy, st_cfg, st_ff, result_valid, irq_flags};

    wire g_det, g_ss, g_dc;
    cg_cell u_cg_det (.clk(clk), .en(res_fault), .gclk(g_det));
    cg_cell u_cg_ss  (.clk(clk), .en(fault_now), .gclk(g_ss));
    cg_cell u_cg_dc  (.clk(clk), .en(clr_drop || (ev_t1drop && drop_cnt != 8'hFF)), .gclk(g_dc));
    always @(posedge g_det or negedge rst_n) if (!rst_n) detail     <= 16'd0; else detail     <= result_bits;
    always @(posedge g_ss  or negedge rst_n) if (!rst_n) stall_snap <= 8'd0;  else stall_snap <= stall_flags;
    always @(posedge g_dc  or negedge rst_n) begin
        if (!rst_n) drop_cnt <= 8'd0;
        else if (clr_drop) drop_cnt <= 8'd0;
        else drop_cnt <= drop_cnt + 8'd1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cause <= 8'd0; err_code <= 3'd0;
        end else begin
            cause <= (cause & ~clr_cause) | {wd_timeout, cfg_rise, res_rise ? status_rec : 6'd0};
            if (host_err_ev) err_code <= host_err_code;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ev_result_q <= 1'b0; ev_action_q <= 2'd0; ev_cfg_q <= 1'b0;
            ev_wd_q <= 1'b0; ev_good_q <= 1'b0; fault_event <= 1'b0;
        end else begin
            ev_result_q <= res_fault;
            if (res_fault) ev_action_q <= result_action;
            ev_cfg_q    <= cfg_rise;
            ev_wd_q     <= wd_timeout;
            ev_good_q   <= res_rise && (result_status == 6'd0);
            fault_event <= la_fault_now;
        end
    end
endmodule
