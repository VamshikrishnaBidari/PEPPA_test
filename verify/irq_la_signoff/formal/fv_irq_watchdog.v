`timescale 1ns/1ps
`default_nettype none
module fv_irq_watchdog (
    input wire        clk,
    input wire        rst_n,
    input wire        enable,
    input wire [11:0] limit,
    input wire [7:0]  ignore_mask,
    input wire        running,
    input wire        tick,
    input wire        commit,
    input wire [7:0]  stall_flags
);
    wire timeout;

    irq_watchdog dut (
        .clk         (clk),
        .rst_n       (rst_n),
        .enable      (enable),
        .limit       (limit),
        .ignore_mask (ignore_mask),
        .running     (running),
        .tick        (tick),
        .commit      (commit),
        .stall_flags (stall_flags),
        .timeout     (timeout)
    );

    wire [7:0] w_blockers = {
        stall_flags[7],
        stall_flags[6] & ~stall_flags[7],
        (|stall_flags[7:6]) ? 2'b00 : stall_flags[5:4],
        stall_flags[3:0]
    };
    wire w_legit  = (|w_blockers) && !(|(w_blockers & ~ignore_mask));
    wire w_active = enable && (limit != 12'd0) && running;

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

`ifdef BMC
    reg [11:0] f_cnt;
    reg        f_tripped;
    reg        f_timeout;
    reg        f_saw_timeout;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_cnt <= 12'd0; f_tripped <= 1'b0; f_timeout <= 1'b0; f_saw_timeout <= 1'b0;
        end else begin
            f_timeout <= 1'b0;
            if (timeout) f_saw_timeout <= 1'b1;
            if (!w_active || commit || w_legit) begin
                f_cnt <= 12'd0;
                if (!w_active || commit) f_tripped <= 1'b0;
            end else if (tick && !f_tripped) begin
                if (f_cnt + 12'd1 >= limit) begin
                    f_timeout <= 1'b1; f_tripped <= 1'b1; f_cnt <= 12'd0;
                end else begin
                    f_cnt <= f_cnt + 12'd1;
                end
            end
        end
    end
`endif

    always @(posedge clk) begin
        if (f_past_valid) begin
`ifdef BMC
            assert(timeout == f_timeout);
`endif
            if (!$past(rst_n)) begin
                assert(!timeout);
            end else if (rst_n) begin
                // Disabled, limit==0, not running, or commit never trips.
                if (!$past(w_active) || $past(commit)) assert(!timeout);
                // Ignored stall never trips.
                if ($past(w_legit)) assert(!timeout);
                // Tick-only counting: no trip when tick==0.
                if (!$past(tick)) assert(!timeout);
                // Stall normalization: bit 7 suppresses dependent bits 6:4.
                if ($past(stall_flags[7]) && $past(ignore_mask[7]) &&
                    ($past(stall_flags[3:0]) == 4'd0))
                    assert(!timeout);
                // Stall normalization: bit 6 suppresses dependent bits 5:4.
                if (!$past(stall_flags[7]) && $past(stall_flags[6]) &&
                    $past(ignore_mask[6]) && ($past(stall_flags[3:0]) == 4'd0))
                    assert(!timeout);
                // One-shot pulse: cannot fire on consecutive cycles.
                if ($past(timeout)) assert(!timeout);
                // Lockout persists when active and uncommitted across both t-2 and t-1.
                if (f_past2_valid && $past(rst_n, 2) && $past(timeout, 2) &&
                    $past(w_active, 2) && !$past(commit, 2) &&
                    $past(w_active, 1) && !$past(commit, 1))
                    assert(!timeout);
            end

`ifdef BMC
            if (rst_n && $past(rst_n)) begin
                cover(timeout && ($past(limit) == 12'd4));
                cover(f_saw_timeout && timeout);
                cover($past(w_active) && $past(tick) &&
                      ($past(stall_flags) == 8'hF0) && ($past(ignore_mask) == 8'h80) &&
                      !timeout && (f_cnt == 12'd0));
                cover(timeout && ($past(stall_flags) == 8'h81) && ($past(ignore_mask) == 8'hC0));
            end
`endif
        end
    end
endmodule
`default_nettype wire
