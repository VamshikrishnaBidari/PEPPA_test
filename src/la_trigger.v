// =============================================================================
// la_trigger.v -- masked compare on a selectable 16-bit half of the sample,
// plus force and fault-event triggers. Compare on the actual stored sample
// and update edge history only at sample ticks. Force/fault can arrive between
// ticks (including ARM); the capture stores a pending trigger until next tick.
// A zero mask never matches (so "no condition" cannot fire by accident).
// =============================================================================
`timescale 1ns/1ps
module la_trigger (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        armed,
    input  wire        arm,
    input  wire        sample_tick,
    input  wire [31:0] vec,
    input  wire [15:0] mask,
    input  wire [15:0] value,
    input  wire        half_sel,     // 0 = vec[15:0], 1 = vec[31:16]
    input  wire        edge_mode,    // 1 = fire on the rising edge of the match
    input  wire        force_trig,
    input  wire        fault_en,
    input  wire        fault_trigger,
    output wire        hit
);
    wire [15:0] sel   = half_sel ? vec[31:16] : vec[15:0];
    wire        match = (mask != 16'd0) && (((sel ^ value) & mask) == 16'd0);
    reg         match_d;
    wire        cond  = edge_mode ? (match & ~match_d) : match;
    assign hit = (armed && sample_tick && cond) ||
                 ((armed || arm) && (force_trig || (fault_en && fault_trigger)));
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) match_d <= 1'b0;
        else if (!armed) match_d <= 1'b0;
        else if (sample_tick) match_d <= match;
    end
endmodule
