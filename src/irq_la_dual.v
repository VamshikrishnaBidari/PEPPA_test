`timescale 1ns/1ps
// Dual-engine IRQ + shared Logic Analyzer wrapper.
//   0x20..0x2F: per-engine irq_controller (u_irq0 for bus_eng=0, u_irq1 for bus_eng=1)
//   0x30..0x3F: single shared la_top #(.DEPTH(4), .PTR_W(2)) selected by la_eng_sel
module irq_la_dual #(
    parameter integer LA_DEPTH       = 4,
    parameter integer LA_PTR_W       = 2,
    parameter integer ENABLE_HOLDOFF = 0,
    parameter integer RX_ROLLBACK_EN = 1
)(
    input  wire        clk,
    input  wire        rst_n,

    // Register-slave port (0x20..0x3F)
    input  wire        csr_sel,
    input  wire        csr_eng,
    input  wire [4:0]  csr_addr,
    input  wire        csr_wr_en,
    input  wire        csr_wr_allow0,
    input  wire        csr_wr_allow1,
    input  wire        csr_rd_en,
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata,
    output wire        csr_ready,
    output reg         csr_err,
    input  wire        la_hi_done,
    input  wire        la_eng_sel,

    // Engine 0
    input  wire [7:0]  irq_flags0,
    output wire [7:0]  irq_ext_clear0,
    input  wire        phy_error0,
    output wire        phy_error_clear0,
    input  wire        config_fault0, frame_fault0, instr_commit0, frame_active0, frame_busy0,
    input  wire        frame_result_valid0,
    input  wire [5:0]  frame_result_status0,
    input  wire [15:0] frame_result_bits0,
    input  wire        engine_restart_ready0, run_armed0, engine_tick0,
    input  wire [7:0]  stall_flags0,
    input  wire        host_seq_en0,
    output wire        seq_en_gated0,
    output wire        recovery_busy0, recovery_hold0,
    output wire [1:0]  result_action0,
    output wire        rec_cmd_valid0,
    output wire [2:0]  rec_cmd_opcode0,
    output wire [1:0]  rec_cmd_flush_mask0,
    input  wire        rec_cmd_grant0,
    input  wire [8:0]  tx_fifo_count0, rx_fifo_count0,
    input  wire        tx_underrun0, rx_overflow0,
    input  wire        host_tx_push_full0, host_rx_pop_empty0,
    input  wire        bridge_err_pulse0,
    input  wire [2:0]  bridge_err_code0,
    input  wire [3:0]  gpio_in0, gpio_out0, gpio_oe0,
    input  wire        desc_accepted0, fifo_tx_pop0, fifo_rx_push0,
    input  wire [4:0]  pc0,
    input  wire [15:0] instr0,
    output wire        irq_out0,

    // Engine 1
    input  wire [7:0]  irq_flags1,
    output wire [7:0]  irq_ext_clear1,
    input  wire        phy_error1,
    output wire        phy_error_clear1,
    input  wire        config_fault1, frame_fault1, instr_commit1, frame_active1, frame_busy1,
    input  wire        frame_result_valid1,
    input  wire [5:0]  frame_result_status1,
    input  wire [15:0] frame_result_bits1,
    input  wire        engine_restart_ready1, run_armed1, engine_tick1,
    input  wire [7:0]  stall_flags1,
    input  wire        host_seq_en1,
    output wire        seq_en_gated1,
    output wire        recovery_busy1, recovery_hold1,
    output wire [1:0]  result_action1,
    output wire        rec_cmd_valid1,
    output wire [2:0]  rec_cmd_opcode1,
    output wire [1:0]  rec_cmd_flush_mask1,
    input  wire        rec_cmd_grant1,
    input  wire [8:0]  tx_fifo_count1, rx_fifo_count1,
    input  wire        tx_underrun1, rx_overflow1,
    input  wire        host_tx_push_full1, host_rx_pop_empty1,
    input  wire        bridge_err_pulse1,
    input  wire [2:0]  bridge_err_code1,
    input  wire [3:0]  gpio_in1, gpio_out1, gpio_oe1,
    input  wire        desc_accepted1, fifo_tx_pop1, fifo_rx_push1,
    input  wire [4:0]  pc1,
    input  wire [15:0] instr1,
    output wire        irq_out1,

    // Shared LA trigger output pad
    output wire        la_trig_out
);
    wire irq_sel0 = csr_sel & ~csr_addr[4] & ~csr_eng;
    wire irq_sel1 = csr_sel & ~csr_addr[4] &  csr_eng;
    wire la_sel   = csr_sel &  csr_addr[4];

    wire [15:0] irq_rd0, irq_rd1, la_rd;
    wire irq_werr0, irq_werr1, la_werr;
    wire la_event, la_fault_trig0, la_fault_trig1;

    irq_controller #(.ENABLE_HOLDOFF(ENABLE_HOLDOFF), .RX_ROLLBACK_EN(RX_ROLLBACK_EN)) u_irq0 (
        .clk(clk), .rst_n(rst_n),
        .csr_wr_en(irq_sel0 & csr_wr_en & csr_wr_allow0), .csr_wr_addr(csr_addr[3:0]), .csr_wdata(csr_wdata),
        .csr_rd_addr(csr_addr[3:0]), .csr_rd_data(irq_rd0), .csr_wr_err(irq_werr0),
        .irq_flags(irq_flags0), .irq_ext_clear(irq_ext_clear0), .phy_error(phy_error0),
        .phy_error_clear(phy_error_clear0), .config_fault(config_fault0), .frame_fault(frame_fault0),
        .instr_commit(instr_commit0), .frame_active(frame_active0), .frame_busy(frame_busy0),
        .frame_result_valid(frame_result_valid0), .frame_result_status(frame_result_status0),
        .frame_result_bits(frame_result_bits0), .engine_restart_ready(engine_restart_ready0),
        .run_armed(run_armed0), .engine_tick(engine_tick0), .stall_flags(stall_flags0),
        .host_seq_en(host_seq_en0), .seq_en_gated(seq_en_gated0),
        .recovery_busy(recovery_busy0), .recovery_hold(recovery_hold0), .result_action(result_action0),
        .rec_cmd_valid(rec_cmd_valid0), .rec_cmd_opcode(rec_cmd_opcode0),
        .rec_cmd_flush_mask(rec_cmd_flush_mask0), .rec_cmd_grant(rec_cmd_grant0),
        .tx_fifo_count(tx_fifo_count0), .rx_fifo_count(rx_fifo_count0),
        .tx_underrun(tx_underrun0), .rx_overflow(rx_overflow0),
        .host_tx_push_full(host_tx_push_full0), .host_rx_pop_empty(host_rx_pop_empty0),
        .bridge_err_pulse(bridge_err_pulse0), .bridge_err_code(bridge_err_code0),
        .la_event(la_eng_sel ? 1'b0 : la_event), .la_fault_trig_out(la_fault_trig0), .irq_out(irq_out0)
    );

    irq_controller #(.ENABLE_HOLDOFF(ENABLE_HOLDOFF), .RX_ROLLBACK_EN(RX_ROLLBACK_EN)) u_irq1 (
        .clk(clk), .rst_n(rst_n),
        .csr_wr_en(irq_sel1 & csr_wr_en & csr_wr_allow1), .csr_wr_addr(csr_addr[3:0]), .csr_wdata(csr_wdata),
        .csr_rd_addr(csr_addr[3:0]), .csr_rd_data(irq_rd1), .csr_wr_err(irq_werr1),
        .irq_flags(irq_flags1), .irq_ext_clear(irq_ext_clear1), .phy_error(phy_error1),
        .phy_error_clear(phy_error_clear1), .config_fault(config_fault1), .frame_fault(frame_fault1),
        .instr_commit(instr_commit1), .frame_active(frame_active1), .frame_busy(frame_busy1),
        .frame_result_valid(frame_result_valid1), .frame_result_status(frame_result_status1),
        .frame_result_bits(frame_result_bits1), .engine_restart_ready(engine_restart_ready1),
        .run_armed(run_armed1), .engine_tick(engine_tick1), .stall_flags(stall_flags1),
        .host_seq_en(host_seq_en1), .seq_en_gated(seq_en_gated1),
        .recovery_busy(recovery_busy1), .recovery_hold(recovery_hold1), .result_action(result_action1),
        .rec_cmd_valid(rec_cmd_valid1), .rec_cmd_opcode(rec_cmd_opcode1),
        .rec_cmd_flush_mask(rec_cmd_flush_mask1), .rec_cmd_grant(rec_cmd_grant1),
        .tx_fifo_count(tx_fifo_count1), .rx_fifo_count(rx_fifo_count1),
        .tx_underrun(tx_underrun1), .rx_overflow(rx_overflow1),
        .host_tx_push_full(host_tx_push_full1), .host_rx_pop_empty(host_rx_pop_empty1),
        .bridge_err_pulse(bridge_err_pulse1), .bridge_err_code(bridge_err_code1),
        .la_event(la_eng_sel ? la_event : 1'b0), .la_fault_trig_out(la_fault_trig1), .irq_out(irq_out1)
    );

    // Observation tap mux for the shared Logic Analyzer
    la_top #(.DEPTH(LA_DEPTH), .PTR_W(LA_PTR_W)) u_la (
        .clk(clk), .rst_n(rst_n),
        .bus_wr_en(la_sel & csr_wr_en), .bus_wr_addr(csr_addr[3:0]), .bus_wr_data(csr_wdata),
        .bus_rd_addr(csr_addr[3:0]), .bus_hi_done(la_hi_done), .bus_rd_data(la_rd),
        .bus_wr_err(la_werr),
        .gpio_in(la_eng_sel ? gpio_in1 : gpio_in0),
        .gpio_out(la_eng_sel ? gpio_out1 : gpio_out0),
        .gpio_oe(la_eng_sel ? gpio_oe1 : gpio_oe0),
        .irq_flags(la_eng_sel ? irq_flags1 : irq_flags0),
        .seq_en(la_eng_sel ? seq_en_gated1 : seq_en_gated0),
        .run_armed(la_eng_sel ? run_armed1 : run_armed0),
        .frame_active(la_eng_sel ? frame_active1 : frame_active0),
        .frame_busy(la_eng_sel ? frame_busy1 : frame_busy0),
        .frame_fault(la_eng_sel ? frame_fault1 : frame_fault0),
        .config_fault(la_eng_sel ? config_fault1 : config_fault0),
        .phy_error(la_eng_sel ? phy_error1 : phy_error0),
        .result_valid(la_eng_sel ? frame_result_valid1 : frame_result_valid0),
        .p_commit(la_eng_sel ? instr_commit1 : instr_commit0),
        .p_tx_pop(la_eng_sel ? fifo_tx_pop1 : fifo_tx_pop0),
        .p_rx_push(la_eng_sel ? fifo_rx_push1 : fifo_rx_push0),
        .p_desc_accept(la_eng_sel ? desc_accepted1 : desc_accepted0),
        .aux_in({11'd0, la_eng_sel ? pc1 : pc0, la_eng_sel ? instr1 : instr0}),
        .fault_trigger(la_eng_sel ? la_fault_trig1 : la_fault_trig0),
        .la_event(la_event), .la_trig_out(la_trig_out)
    );

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            csr_rdata <= 16'd0;
            csr_err   <= 1'b0;
        end else begin
            csr_err <= (la_sel & csr_wr_en & la_werr) |
                       (irq_sel0 & csr_wr_en & csr_wr_allow0 & irq_werr0) |
                       (irq_sel1 & csr_wr_en & csr_wr_allow1 & irq_werr1);
            if (csr_sel & csr_rd_en)
                csr_rdata <= csr_addr[4] ? la_rd : (csr_eng ? irq_rd1 : irq_rd0);
        end
    end
    assign csr_ready = 1'b1;
endmodule
