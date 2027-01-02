`timescale 1ns/1ps
`default_nettype none
module fv_la_capture (
    input wire        clk,
    input wire        rst_n,
    input wire [31:0] vec,
    input wire [3:0]  pulse_mask_hi,
    input wire        use_raw,
    input wire [3:0]  prescale,
    input wire [7:0]  post_count,
    input wire        arm,
    input wire        clear,
    input wire        trig_hit,
    input wire [5:0]  rd_index
);
    localparam DEPTH = 4;
    localparam PTR_W = 2;
    localparam [1:0] S_IDLE = 2'd0, S_ARMED = 2'd1, S_POST = 2'd2, S_DONE = 2'd3;

    wire [31:0] rd_data;
    wire        armed, triggered, done;
    wire [5:0]  n_valid, trig_idx;
    wire        la_event, sample_tick;
    wire [31:0] sample;

    la_capture #(.DEPTH(DEPTH), .PTR_W(PTR_W)) dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .vec           (vec),
        .pulse_mask_hi (pulse_mask_hi),
        .use_raw       (use_raw),
        .prescale      (prescale),
        .post_count    (post_count),
        .arm           (arm),
        .clear         (clear),
        .trig_hit      (trig_hit),
        .rd_index      (rd_index),
        .rd_data       (rd_data),
        .armed         (armed),
        .triggered     (triggered),
        .done          (done),
        .n_valid       (n_valid),
        .trig_idx      (trig_idx),
        .la_event      (la_event),
        .sample_tick   (sample_tick),
        .sample        (sample)
    );

    reg f_past_valid;
    initial f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end

`ifdef BMC
    reg  [1:0] f_state;
    reg  [7:0] f_post_eff;
    reg  [7:0] f_post_left;
    reg        f_trig_seen;
    reg        f_la_event;
    wire [7:0] w_post_clamped = (post_count > 8'd3) ? 8'd3 : post_count;
    wire       w_trig_now     = f_trig_seen | trig_hit;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_state     <= S_IDLE;
            f_post_eff  <= 8'd0;
            f_post_left <= 8'd0;
            f_trig_seen <= 1'b0;
            f_la_event  <= 1'b0;
        end else begin
            f_la_event <= 1'b0;
            if (clear) begin
                f_state     <= S_IDLE;
                f_trig_seen <= 1'b0;
            end else begin
                case (f_state)
                S_IDLE: begin
                    if (arm) begin
                        f_state     <= S_ARMED;
                        f_trig_seen <= trig_hit;
                        f_post_eff  <= w_post_clamped;
                    end
                end
                S_ARMED: begin
                    if (trig_hit) f_trig_seen <= 1'b1;
                    if (sample_tick && w_trig_now) begin
                        f_trig_seen <= 1'b0;
                        if (f_post_eff == 8'd0) begin
                            f_state    <= S_DONE;
                            f_la_event <= 1'b1;
                        end else begin
                            f_state     <= S_POST;
                            f_post_left <= f_post_eff;
                        end
                    end
                end
                S_POST: begin
                    if (sample_tick) begin
                        f_post_left <= f_post_left - 8'd1;
                        if (f_post_left == 8'd1) begin
                            f_state    <= S_DONE;
                            f_la_event <= 1'b1;
                        end
                    end
                end
                default: begin
                    if (arm) begin
                        f_state     <= S_ARMED;
                        f_trig_seen <= trig_hit;
                        f_post_eff  <= w_post_clamped;
                    end
                end
                endcase
            end
        end
    end
`endif

    always @(posedge clk) begin
        if (f_past_valid) begin
            // Port-level inductive invariants
            assert(!(armed && done));
            assert(!done || triggered);
            assert(n_valid <= 6'd4);
            if (!armed && !triggered) assert(n_valid == 6'd0);
            if (!done) assert(trig_idx == 6'd0);
            if (la_event) assert(done);
            if (rd_index >= n_valid) assert(rd_data == 32'd0);
            if (use_raw) assert(sample == vec);

`ifdef BMC
            assert(armed     == ((f_state == S_ARMED) || (f_state == S_POST)));
            assert(triggered == ((f_state == S_POST)  || (f_state == S_DONE)));
            assert(done      == (f_state == S_DONE));
            assert(la_event  == f_la_event);
            if (done) begin
                assert(n_valid >= 6'd1 + f_post_eff[5:0]);
                assert(trig_idx == n_valid - 6'd1 - f_post_eff[5:0]);
                assert(trig_idx < n_valid);
            end
`endif

            if (!$past(rst_n)) begin
                assert(!armed && !triggered && !done);
                assert(n_valid == 6'd0 && !la_event);
            end else if (rst_n) begin
                // Clear returns to IDLE immediately.
                if ($past(clear)) begin
                    assert(!armed && !triggered && !done);
                    assert(n_valid == 6'd0 && !la_event);
                end
                // DONE freezes capture buffer & metadata until clear or re-arm.
                if ($past(done) && !$past(clear) && !$past(arm)) begin
                    assert(done);
                    assert(!la_event);
                    assert(n_valid == $past(n_valid));
                    assert(trig_idx == $past(trig_idx));
                    if (rd_index == $past(rd_index)) assert(rd_data == $past(rd_data));
                end
                // Pulse bits accumulate across non-tick cycles while armed.
                if ($past(armed) && !$past(clear) && !$past(sample_tick) && !use_raw) begin
                    assert((sample[31:28] & $past(vec[31:28] & pulse_mask_hi)) ==
                           $past(vec[31:28] & pulse_mask_hi));
                end
            end

            if (rst_n) begin
                cover(la_event && (n_valid == 6'd1) && (trig_idx == 6'd0));
                cover(la_event && (n_valid == 6'd4) && (trig_idx == 6'd1));
                cover($past(rst_n) && done && $past(done) && !$past(clear) && !$past(arm));
                cover(armed && !use_raw && sample_tick && ((sample[31:28] & ~vec[31:28]) != 4'd0));
            end
        end
    end
endmodule
`default_nettype wire
