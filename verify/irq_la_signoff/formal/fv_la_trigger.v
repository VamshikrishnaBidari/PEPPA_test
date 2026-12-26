`timescale 1ns/1ps
`default_nettype none
module fv_la_trigger (
    input wire        clk,
    input wire        rst_n,
    input wire        armed,
    input wire        arm,
    input wire        sample_tick,
    input wire [31:0] vec,
    input wire [15:0] mask,
    input wire [15:0] value,
    input wire        half_sel,
    input wire        edge_mode,
    input wire        force_trig,
    input wire        fault_en,
    input wire        fault_trigger
);
    wire hit;

    la_trigger dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .armed         (armed),
        .arm           (arm),
        .sample_tick   (sample_tick),
        .vec           (vec),
        .mask          (mask),
        .value         (value),
        .half_sel      (half_sel),
        .edge_mode     (edge_mode),
        .force_trig    (force_trig),
        .fault_en      (fault_en),
        .fault_trigger (fault_trigger),
        .hit           (hit)
    );

    wire [15:0] w_sel   = half_sel ? vec[31:16] : vec[15:0];
    wire        w_match = (mask != 16'd0) && (((w_sel ^ value) & mask) == 16'd0);

    reg f_past_valid;
    initial f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end

`ifdef BMC
    reg f_match_d;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) f_match_d <= 1'b0;
        else if (!armed) f_match_d <= 1'b0;
        else if (sample_tick) f_match_d <= w_match;
    end
    wire f_cond = edge_mode ? (w_match & ~f_match_d) : w_match;
    wire f_hit  = (armed && sample_tick && f_cond) ||
                  ((armed || arm) && (force_trig || (fault_en && fault_trigger)));
`endif

    always @(posedge clk) begin
        if (f_past_valid) begin
`ifdef BMC
            assert(hit == f_hit);
`endif
            // Zero mask never triggers comparator.
            if ((mask == 16'd0) && !force_trig && !(fault_en && fault_trigger))
                assert(!hit);
            // Disarmed gating.
            if (!armed && !arm) assert(!hit);
            if (!armed && arm && !force_trig && !(fault_en && fault_trigger))
                assert(!hit);
            // Async force or enabled fault triggers regardless of sample_tick.
            if ((armed || arm) && (force_trig || (fault_en && fault_trigger)))
                assert(hit);
            // Disabled fault_en cannot fire outside comparator.
            if (!fault_en && !force_trig && !(armed && sample_tick))
                assert(!hit);
            // Level-mode half-select masked compare exactness.
            if (armed && sample_tick && !edge_mode && !force_trig && !(fault_en && fault_trigger))
                assert(hit == w_match);

            if (rst_n) begin
                // Reset or !armed clears edge history so next sampled match fires.
                if ((!$past(rst_n) || !$past(armed)) && armed && sample_tick &&
                    edge_mode && !force_trig && !(fault_en && fault_trigger))
                    assert(hit == w_match);
                // Consecutive sampled match suppressed in edge mode.
                if ($past(rst_n) && $past(armed) && $past(sample_tick) && $past(w_match) &&
                    armed && edge_mode && !force_trig && !(fault_en && fault_trigger))
                    assert(!hit);
                // Rising edge after sampled non-match fires in edge mode.
                if ($past(rst_n) && $past(armed) && $past(sample_tick) && !$past(w_match) &&
                    armed && sample_tick && edge_mode && !force_trig && !(fault_en && fault_trigger))
                    assert(hit == w_match);

                cover(armed && sample_tick && !half_sel && !edge_mode &&
                      !force_trig && !(fault_en && fault_trigger) && hit);
                cover(armed && sample_tick && half_sel && edge_mode &&
                      !force_trig && !(fault_en && fault_trigger) && hit);
                cover(armed && !sample_tick && !force_trig && fault_en && fault_trigger && hit);
                cover(!armed && arm && force_trig && hit);
            end
        end
    end
endmodule
`default_nettype wire
