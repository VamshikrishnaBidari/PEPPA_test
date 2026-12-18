// =============================================================================
// irq_watchdog.v -- progress watchdog on the engine tick (12-bit)
//
// A descriptor wait can also assert the FIFO's automatic stall flags.
// RX-start wait also raises the generic stream wait. Normalize these dependent
// flags before applying the ignore mask. Independent blockers still count.
// limit == 0 disables. After a trip it re-arms only when the engine commits
// again or stops running. Size the limit for the longest legal gap between
// commits: up to 4 x (1 + delay) ticks for Manchester with stuffing.
// =============================================================================
`timescale 1ns/1ps
module irq_watchdog (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        enable,
    input  wire [11:0] limit,
    input  wire [7:0]  ignore_mask,
    input  wire        running,
    input  wire        tick,
    input  wire        commit,
    input  wire [7:0]  stall_flags,
    output reg         timeout
);
    reg [11:0] cnt;
    reg        tripped;
    wire [7:0] blockers = {stall_flags[7], stall_flags[6] & ~stall_flags[7],
                           (|stall_flags[7:6]) ? 2'b00 : stall_flags[5:4],
                           stall_flags[3:0]};
    wire legit = (|blockers) && !(|(blockers & ~ignore_mask));
    wire active    = enable && (limit != 12'd0) && running;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cnt <= 12'd0; tripped <= 1'b0; timeout <= 1'b0;
        end else begin
            timeout <= 1'b0;
            if (!active || commit || legit) begin
                cnt <= 12'd0;
                if (!active || commit) tripped <= 1'b0;
            end else if (tick && !tripped) begin
                if (cnt + 12'd1 >= limit) begin
                    timeout <= 1'b1; tripped <= 1'b1; cnt <= 12'd0;
                end else begin
                    cnt <= cnt + 12'd1;
                end
            end
        end
    end
endmodule
