// =============================================================================
// irq_interface.v -- Phase 4 interrupt controller + logic analyzer subsystem
// (merged design). One register-slave port for 0x20-0x3F:
//   csr_addr[4] = 0 -> interrupt controller (0x20-0x2F)
//   csr_addr[4] = 1 -> logic analyzer       (0x30-0x3F)
// Reads are registered (one-cycle latency after csr_rd_en); there is no
// combinational path from the SPI side. Writes are single-cycle and accepted.
// csr_err pulses for a write to a read-only/undefined register.
//
// New ports compared with the first proposal (all internal wires of the
// sequencer): run_armed, engine_tick, stall_flags[7:0], frame_result_bits.
// New recovery opcodes: 4 ENGINE_REARM, 5 RX_ROLLBACK (see irq_recovery_fsm).
// =============================================================================
`timescale 1ns/1ps
module irq_interface #(
    parameter integer LA_DEPTH       = 8,
    parameter integer LA_PTR_W       = 3,
    parameter integer ENABLE_HOLDOFF = 1,
    parameter integer RX_ROLLBACK_EN = 1
)(
    input  wire        clk,
    input  wire        rst_n,

    // unified register-slave port
    input  wire        csr_sel,
    input  wire [4:0]  csr_addr,
    input  wire        csr_wr_en,
    input  wire        csr_rd_en,
    input  wire [15:0] csr_wdata,
    output reg  [15:0] csr_rdata,
    output wire        csr_ready,
    output reg         csr_err,

    // engine (sequencer_phase3_12)
    input  wire [7:0]  irq_flags,
    output wire [7:0]  irq_ext_clear,
    input  wire        phy_error,
    output wire        phy_error_clear,
    input  wire        config_fault,
    input  wire        frame_fault,
    input  wire        instr_commit,
    input  wire        frame_active,
    input  wire        frame_busy,
    input  wire        frame_result_valid,
    input  wire [5:0]  frame_result_status,
    input  wire [15:0] frame_result_bits,
    input  wire        engine_restart_ready,
    input  wire        run_armed,
    input  wire        engine_tick,
    input  wire [7:0]  stall_flags,
    input  wire        host_seq_en,
    output wire        seq_en_gated,

    // Completion, independent of the address of the next speculative read.
    input  wire        la_hi_done,
    output wire        recovery_busy,
    output wire        recovery_hold,
    output wire [1:0]  result_action,

    // arbitrated recovery commands
    output wire        rec_cmd_valid,
    output wire [2:0]  rec_cmd_opcode,
    output wire [1:0]  rec_cmd_flush_mask,
    input  wire        rec_cmd_grant,

    // FIFO and bridge
    input  wire [8:0]  tx_fifo_count,
    input  wire [8:0]  rx_fifo_count,
    input  wire        tx_underrun,
    input  wire        rx_overflow,
    input  wire        host_tx_push_full,
    input  wire        host_rx_pop_empty,
    input  wire        bridge_err_pulse,
    input  wire [2:0]  bridge_err_code,

    // observation taps for the analyzer
    input  wire [7:0]  gpio_in,
    input  wire [7:0]  gpio_out,
    input  wire [7:0]  gpio_oe,
    input  wire        desc_accepted,
    input  wire        fifo_tx_pop,
    input  wire        fifo_rx_push,
    input  wire [4:0]  pc,
    input  wire [15:0] instr,

    // pads
    output wire        irq_out,
    output wire        la_trig_out
);
    wire irq_sel = csr_sel & ~csr_addr[4];
    wire la_sel  = csr_sel &  csr_addr[4];

    wire [15:0] irq_rd, la_rd;
    wire        irq_werr, la_werr;
    wire        la_event, la_fault_trig;

    irq_controller #(.ENABLE_HOLDOFF(ENABLE_HOLDOFF), .RX_ROLLBACK_EN(RX_ROLLBACK_EN)) u_irq (
        .clk(clk), .rst_n(rst_n),
        .csr_wr_en(irq_sel & csr_wr_en), .csr_wr_addr(csr_addr[3:0]), .csr_wdata(csr_wdata),
        .csr_rd_addr(csr_addr[3:0]), .csr_rd_data(irq_rd), .csr_wr_err(irq_werr),
        .irq_flags(irq_flags), .irq_ext_clear(irq_ext_clear), .phy_error(phy_error),
        .phy_error_clear(phy_error_clear), .config_fault(config_fault), .frame_fault(frame_fault),
        .instr_commit(instr_commit), .frame_active(frame_active), .frame_busy(frame_busy),
        .frame_result_valid(frame_result_valid), .frame_result_status(frame_result_status),
        .frame_result_bits(frame_result_bits), .engine_restart_ready(engine_restart_ready),
        .run_armed(run_armed), .engine_tick(engine_tick), .stall_flags(stall_flags),
        .host_seq_en(host_seq_en), .seq_en_gated(seq_en_gated),
        .recovery_busy(recovery_busy), .recovery_hold(recovery_hold), .result_action(result_action),
        .rec_cmd_valid(rec_cmd_valid), .rec_cmd_opcode(rec_cmd_opcode),
        .rec_cmd_flush_mask(rec_cmd_flush_mask), .rec_cmd_grant(rec_cmd_grant),
        .tx_fifo_count(tx_fifo_count), .rx_fifo_count(rx_fifo_count),
        .tx_underrun(tx_underrun), .rx_overflow(rx_overflow),
        .host_tx_push_full(host_tx_push_full), .host_rx_pop_empty(host_rx_pop_empty),
        .bridge_err_pulse(bridge_err_pulse), .bridge_err_code(bridge_err_code),
        .la_event(la_event), .la_fault_trig_out(la_fault_trig), .irq_out(irq_out)
    );

    la_top #(.DEPTH(LA_DEPTH), .PTR_W(LA_PTR_W)) u_la (
        .clk(clk), .rst_n(rst_n),
        .bus_wr_en(la_sel & csr_wr_en), .bus_wr_addr(csr_addr[3:0]), .bus_wr_data(csr_wdata),
        .bus_rd_addr(csr_addr[3:0]), .bus_hi_done(la_hi_done), .bus_rd_data(la_rd),
        .bus_wr_err(la_werr),
        .gpio_in(gpio_in[3:0]), .gpio_out(gpio_out[3:0]), .gpio_oe(gpio_oe[3:0]),
        .irq_flags(irq_flags), .seq_en(seq_en_gated), .run_armed(run_armed),
        .frame_active(frame_active), .frame_busy(frame_busy), .frame_fault(frame_fault),
        .config_fault(config_fault), .phy_error(phy_error), .result_valid(frame_result_valid),
        .p_commit(instr_commit), .p_tx_pop(fifo_tx_pop), .p_rx_push(fifo_rx_push),
        .p_desc_accept(desc_accepted), .aux_in({11'd0, pc, instr}),
        .fault_trigger(la_fault_trig), .la_event(la_event), .la_trig_out(la_trig_out)
    );

    // one shared registered read path
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            csr_rdata <= 16'd0;
            csr_err   <= 1'b0;
        end else begin
            csr_err <= csr_sel & csr_wr_en & (csr_addr[4] ? la_werr : irq_werr);
            if (csr_sel & csr_rd_en) csr_rdata <= csr_addr[4] ? la_rd : irq_rd;
        end
    end
    assign csr_ready = 1'b1;
endmodule
