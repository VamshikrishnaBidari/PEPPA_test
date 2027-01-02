`timescale 1ns/1ps
// Full chip with pull-ups on all pads and switchable engine-to-engine wires.
module tb_system;
    reg clk, rst_n, ena;
    reg [7:0] ui_in;
    reg loop01, loop10;               // E0.GPIO0 -> E1.GPIO0 and reverse
    wire [7:0] uo_out, uio_out, uio_oe;
    wire [7:0] pad = (uio_oe & uio_out) | ~uio_oe;   // undriven pad reads 1
    wire [7:0] uio_in = {pad[7:5], loop01 ? pad[0] : pad[4],
                         pad[3:1], loop10 ? pad[4] : pad[0]};
    tt_um_protocol_emulator dut (
        .clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
endmodule

// FIFO + SRAM model on their own, for high-volume random traffic.
module tb_fifo;
    reg clk, rst_n;
    reg flush_tx0, flush_rx0, tx_push0, tx_pop0, rx_push0, rx_pop0, rx_mark0, rx_commit0, rx_rollback0;
    reg flush_tx1, flush_rx1, tx_push1, tx_pop1, rx_push1, rx_pop1, rx_mark1, rx_commit1, rx_rollback1;
    reg [31:0] tx_wdata0, tx_wdata1;
    reg [38:0] rx_wdata0, rx_wdata1;
    wire tx_full0, tx_empty0, rx_full0, rx_empty0, tx_full1, tx_empty1, rx_full1, rx_empty1;
    wire [31:0] tx_head0, tx_head1;
    wire [38:0] rx_head0, rx_head1;
    wire [8:0] tx_count0, rx_count0, tx_count1, rx_count1;
    wire mem_en, mem_we;
    wire [8:0] mem_addr;
    wire [31:0] mem_wdata, mem_rdata;
    p4_fifo_dual #(.USE_SRAM(1)) f (.*,
        .rx_pending0(), .rx_pending1(), .rx_capacity_full0(), .rx_capacity_full1(),
        .rx_input_busy0(), .rx_input_busy1());
    RM_IHPSG13_1P_512x32_c2_bm_bist m (
        .A_CLK(clk), .A_MEN(mem_en), .A_WEN(mem_en & mem_we), .A_REN(mem_en & ~mem_we),
        .A_ADDR(mem_addr), .A_DIN(mem_wdata), .A_DLY(1'b1), .A_DOUT(mem_rdata), .A_BM(32'hFFFFFFFF),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
        .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
endmodule
