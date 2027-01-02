`timescale 1ns/1ps
`default_nettype none
module tb_fifo_sram (
    input  wire        clk, rst_n,
    input  wire        flush_tx0, flush_rx0,
    input  wire        tx_push0, input wire [31:0] tx_wdata0,
    output wire        tx_full0, output wire [8:0] tx_count0,
    input  wire        tx_pop0,  output wire [31:0] tx_head0, output wire tx_empty0,
    input  wire        rx_push0, input wire [38:0] rx_wdata0,
    output wire        rx_full0, output wire [8:0] rx_count0,
    input  wire        rx_pop0,  output wire [38:0] rx_head0, output wire rx_empty0,
    input  wire        rx_mark0, rx_commit0, rx_rollback0, output wire rx_pending0,
    output wire        rx_capacity_full0, rx_input_busy0,
    input  wire        flush_tx1, flush_rx1,
    input  wire        tx_push1, input wire [31:0] tx_wdata1,
    output wire        tx_full1, output wire [8:0] tx_count1,
    input  wire        tx_pop1,  output wire [31:0] tx_head1, output wire tx_empty1,
    input  wire        rx_push1, input wire [38:0] rx_wdata1,
    output wire        rx_full1, output wire [8:0] rx_count1,
    input  wire        rx_pop1,  output wire [38:0] rx_head1, output wire rx_empty1,
    input  wire        rx_mark1, rx_commit1, rx_rollback1, output wire rx_pending1,
    output wire        rx_capacity_full1, rx_input_busy1,
    output wire        obs_mem_en, obs_mem_we,
    output wire [8:0]  obs_mem_addr
);
    wire        mem_en, mem_we;
    wire [8:0]  mem_addr;
    wire [31:0] mem_wdata, mem_rdata;
    assign obs_mem_en   = mem_en;
    assign obs_mem_we   = mem_we;
    assign obs_mem_addr = mem_addr;

    p4_fifo_dual #(.USE_SRAM(1)) u_dut (
        .clk(clk), .rst_n(rst_n),
        .flush_tx0(flush_tx0), .flush_rx0(flush_rx0),
        .tx_push0(tx_push0), .tx_wdata0(tx_wdata0), .tx_full0(tx_full0), .tx_count0(tx_count0),
        .tx_pop0(tx_pop0), .tx_head0(tx_head0), .tx_empty0(tx_empty0),
        .rx_push0(rx_push0), .rx_wdata0(rx_wdata0), .rx_full0(rx_full0), .rx_count0(rx_count0),
        .rx_pop0(rx_pop0), .rx_head0(rx_head0), .rx_empty0(rx_empty0),
        .rx_mark0(rx_mark0), .rx_commit0(rx_commit0), .rx_rollback0(rx_rollback0), .rx_pending0(rx_pending0),
        .rx_capacity_full0(rx_capacity_full0), .rx_input_busy0(rx_input_busy0),
        .flush_tx1(flush_tx1), .flush_rx1(flush_rx1),
        .tx_push1(tx_push1), .tx_wdata1(tx_wdata1), .tx_full1(tx_full1), .tx_count1(tx_count1),
        .tx_pop1(tx_pop1), .tx_head1(tx_head1), .tx_empty1(tx_empty1),
        .rx_push1(rx_push1), .rx_wdata1(rx_wdata1), .rx_full1(rx_full1), .rx_count1(rx_count1),
        .rx_pop1(rx_pop1), .rx_head1(rx_head1), .rx_empty1(rx_empty1),
        .rx_mark1(rx_mark1), .rx_commit1(rx_commit1), .rx_rollback1(rx_rollback1), .rx_pending1(rx_pending1),
        .rx_capacity_full1(rx_capacity_full1), .rx_input_busy1(rx_input_busy1),
        .mem_en(mem_en), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_rdata(mem_rdata)
    );

    RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
        .A_CLK(clk), .A_MEN(mem_en), .A_WEN(mem_en & mem_we), .A_REN(mem_en & ~mem_we),
        .A_ADDR(mem_addr), .A_DIN(mem_wdata), .A_DLY(1'b1), .A_DOUT(mem_rdata), .A_BM(32'hFFFFFFFF),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
        .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
    );
endmodule
`default_nettype wire
