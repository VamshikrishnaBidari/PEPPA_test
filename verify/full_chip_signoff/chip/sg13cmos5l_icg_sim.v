`timescale 1ns/1ps
module sg13cmos5l_lgcp_1 (
    input  wire CLK,
    input  wire GATE,
    output wire GCLK
);
    reg en_q;
    always @(*) begin
        if (!CLK) en_q = GATE;
    end
    assign GCLK = CLK & en_q;
endmodule
