`timescale 1ns/1ps
`ifndef SIM
/* verilator lint_off UNDRIVEN */
/* verilator lint_off UNUSEDSIGNAL */
(* blackbox *)
module RM_IHPSG13_1P_512x32_c2_bm_bist (
    input wire A_CLK,A_MEN,A_WEN,A_REN,
    input wire [8:0] A_ADDR,
    input wire [31:0] A_DIN,
    input wire A_DLY,
    output wire [31:0] A_DOUT,
    input wire [31:0] A_BM,
    input wire A_BIST_CLK,A_BIST_EN,A_BIST_MEN,A_BIST_WEN,A_BIST_REN,
    input wire [8:0] A_BIST_ADDR,
    input wire [31:0] A_BIST_DIN,A_BIST_BM
);
endmodule
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on UNDRIVEN */
`endif
