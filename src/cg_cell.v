`timescale 1ns/1ps
// Integrated clock-gating cell wrapper.
// - Simulation / formal: negative-level-sensitive latch + AND gate (glitch-free
//   for enables that are stable before posedge clk).
// - Synthesis: maps directly to the target library ICG cell via define.
//   * SYNTH_SKY130     -> sky130_fd_sc_hd__dlclkp_1 (local measurement lib)
//   * SYNTH_SG13G2     -> sg13g2_lgcp_1
//   * SYNTH_SG13CMOS5L -> sg13cmos5l_lgcp_1
module cg_cell (
    input  wire clk,
    input  wire en,
    output wire gclk
);
`ifdef SYNTH_SKY130
    sky130_fd_sc_hd__dlclkp_1 u_icg (
        .CLK  (clk),
        .GATE (en),
        .GCLK (gclk)
    );
`elsif SYNTH_SG13G2
    sg13g2_lgcp_1 u_icg (
        .CLK  (clk),
        .GATE (en),
        .GCLK (gclk)
    );
`elsif SYNTH_SG13CMOS5L
    /* verilator lint_off PINMISSING */
    sg13cmos5l_lgcp_1 u_icg (
        .CLK  (clk),
        .GATE (en),
        .GCLK (gclk)
    );
    /* verilator lint_on PINMISSING */
`else
    /* verilator lint_off LATCH */
    reg en_q;
    always @(*) begin
        if (!clk) en_q = en;
    end
    /* verilator lint_on LATCH */
    assign gclk = clk & en_q;
`endif
endmodule
