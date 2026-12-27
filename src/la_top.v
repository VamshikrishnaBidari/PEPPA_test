// =============================================================================
// la_top.v -- merged logic analyzer (registered taps, ring buffer, trigger)
//
// Sample vector (32 bits):
//   [3:0] gpio_in  [7:4] gpio_out  [11:8] gpio_oe  [19:12] native irq_flags
//   [20] seq_en  [21] run_armed  [22] frame_active  [23] frame_busy
//   [24] frame_fault  [25] config_fault  [26] phy_error  [27] result_valid
//   [28] commit*  [29] TX pop*  [30] RX push*  [31] descriptor accepted*
//   (* pulse bits, OR-accumulated over the sampling interval)
// With LA_CAPTURE_CONFIG[13] the stored word is aux_in = {11'b0, pc, instr}.
// Storage is flops: DEPTH x 32. DEPTH is a power of two <= 32 (PTR_W = log2).
// =============================================================================
`timescale 1ns/1ps
module la_top #(
    parameter DEPTH = 8,
    parameter PTR_W = 3
)(
    input  wire        clk,
    input  wire        rst_n,
    input  wire        bus_wr_en,
    input  wire [3:0]  bus_wr_addr,
    input  wire [15:0] bus_wr_data,
    input  wire [3:0]  bus_rd_addr,
    input  wire        bus_hi_done,
    output wire [15:0] bus_rd_data,
    output wire        bus_wr_err,
    input  wire [3:0]  gpio_in,
    input  wire [3:0]  gpio_out,
    input  wire [3:0]  gpio_oe,
    input  wire [7:0]  irq_flags,
    input  wire        seq_en,
    input  wire        run_armed,
    input  wire        frame_active,
    input  wire        frame_busy,
    input  wire        frame_fault,
    input  wire        config_fault,
    input  wire        phy_error,
    input  wire        result_valid,
    input  wire        p_commit,
    input  wire        p_tx_pop,
    input  wire        p_rx_push,
    input  wire        p_desc_accept,
    input  wire [31:0] aux_in,
    input  wire        fault_trigger,
    output wire        la_event,
    output wire        la_trig_out
);
    wire [31:0] vec_n = {p_desc_accept, p_rx_push, p_tx_pop, p_commit,
                         result_valid, phy_error, config_fault, frame_fault,
                         frame_busy, frame_active, run_armed, seq_en,
                         irq_flags, gpio_oe, gpio_out, gpio_in};
    wire [15:0] trig_mask, trig_value, cap_cfg;
    wire [5:0]  rd_index;
    wire        arm, force_trig, clear;
    wire        use_aux = cap_cfg[13];

    wire        armed, triggered, done;
    reg [31:0] vec_q;
    wire gclk_vec;
    cg_cell u_cg_vec (.clk(clk), .en(arm || armed), .gclk(gclk_vec));
    always @(posedge gclk_vec or negedge rst_n) begin
        if (!rst_n) vec_q <= 32'd0;
        else vec_q <= use_aux ? aux_in : vec_n;
    end

    wire hit, sample_tick;
    wire [31:0] sample;
    la_trigger u_trig (
        .clk(clk), .rst_n(rst_n), .armed(armed), .arm(arm), .sample_tick(sample_tick), .vec(sample), .mask(trig_mask), .value(trig_value),
        .half_sel(cap_cfg[12]), .edge_mode(cap_cfg[15]), .force_trig(force_trig),
        .fault_en(cap_cfg[14]), .fault_trigger(fault_trigger), .hit(hit)
    );

    wire [5:0]  n_valid, trig_idx;
    wire [31:0] rd_data;
    la_capture #(.DEPTH(DEPTH), .PTR_W(PTR_W)) u_cap (
        .clk(clk), .rst_n(rst_n), .vec(vec_q), .pulse_mask_hi(4'hF), .use_raw(use_aux),
        .prescale(cap_cfg[11:8]), .post_count(cap_cfg[7:0]),
        .arm(arm), .clear(clear), .trig_hit(hit), .rd_index(rd_index), .rd_data(rd_data),
        .armed(armed), .triggered(triggered), .done(done),
        .n_valid(n_valid), .trig_idx(trig_idx), .la_event(la_event),
        .sample_tick(sample_tick), .sample(sample)
    );

    la_regs #(.DEPTH_INFO(DEPTH)) u_regs (
        .clk(clk), .rst_n(rst_n),
        .wr_en(bus_wr_en), .wr_addr(bus_wr_addr), .wr_data(bus_wr_data),
        .rd_addr(bus_rd_addr), .hi_done(bus_hi_done), .rd_data(bus_rd_data), .wr_err(bus_wr_err),
        .trig_mask(trig_mask), .trig_value(trig_value), .cap_cfg(cap_cfg),
        .rd_index(rd_index), .arm(arm), .force_trig(force_trig), .clear(clear),
        .armed(armed), .triggered(triggered), .done(done),
        .n_valid(n_valid), .trig_idx(trig_idx), .sample_rd(rd_data)
    );

    reg trig_out_q;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) trig_out_q <= 1'b0; else trig_out_q <= triggered & ~done;
    end
    assign la_trig_out = trig_out_q;
endmodule
