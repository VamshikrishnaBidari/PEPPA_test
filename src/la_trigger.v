// =============================================================================
// la_trigger.v -- masked compare on a selectable 16-bit half of the sample,
// plus force and fault-event triggers. Output is a registered one-cycle pulse.
// A zero mask never matches (so "no condition" cannot fire by accident).
// =============================================================================
`timescale 1ns/1ps
module la_trigger (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        armed,
    input  wire [31:0] vec,
    input  wire [15:0] mask,
    input  wire [15:0] value,
    input  wire        half_sel,     // 0 = vec[15:0], 1 = vec[31:16]
    input  wire        edge_mode,    // 1 = fire on the rising edge of the match
    input  wire        force_trig,
    input  wire        fault_en,
    input  wire        fault_trigger,
    output reg         hit
);
    wire [15:0] sel   = half_sel ? vec[31:16] : vec[15:0];
    wire        match = (mask != 16'd0) && (((sel ^ value) & mask) == 16'd0);
    reg         match_d;
    wire        cond  = edge_mode ? (match & ~match_d) : match;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            match_d <= 1'b0; hit <= 1'b0;
        end else if (!armed) begin
            match_d <= 1'b0; hit <= 1'b0;
        end else begin
            match_d <= match;
            hit     <= cond | force_trig | (fault_en & fault_trigger);
        end
    end
endmodule
