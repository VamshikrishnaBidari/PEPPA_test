`timescale 1ns/1ps
module RM_IHPSG13_1P_512x32_c2_bm_bist (
`ifdef USE_POWER_PINS
    inout wire VDD, VSS,
`endif
    input wire A_CLK,A_MEN,A_WEN,A_REN,
    input wire [8:0] A_ADDR,
    input wire [31:0] A_DIN,
    input wire A_DLY,
    output reg [31:0] A_DOUT,
    input wire [31:0] A_BM,
    input wire A_BIST_CLK,A_BIST_EN,A_BIST_MEN,A_BIST_WEN,A_BIST_REN,
    input wire [8:0] A_BIST_ADDR,
    input wire [31:0] A_BIST_DIN,A_BIST_BM
);
    reg [31:0] mem[0:511];
    always @(posedge A_CLK) if(A_MEN) begin
        if (A_WEN) mem[A_ADDR] <= (A_BM == 32'hffffffff) ? A_DIN : (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);
        else if(A_REN) A_DOUT <= mem[A_ADDR];
    end
endmodule
