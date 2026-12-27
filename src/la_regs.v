// =============================================================================
// la_regs.v -- logic analyzer register window, 16 x 16-bit (0x30-0x3F)
//
//  00 LA_CONTROL      W: [0] arm (also restarts from done) [1] force trigger [2] clear
//                     R: [0] armed
//  01 LA_STATUS       R: [0] armed [1] triggered [2] done [3] aux source
//                        [9:4] samples stored [15:10] trigger position in window
//  02 LA_TRIGGER_MASK RW (0 = no compare trigger; compare stored samples only)
//  03 LA_TRIGGER_VALUE RW
//  04 LA_CAPTURE_CONFIG RW [7:0] post-trigger samples, [11:8] prescale (2^n clk),
//                        [12] compare upper half, [13] aux source ({pc, instr}),
//                        [14] trigger on interrupt-controller fault,
//                        [15] edge mode (fire on rising edge of the sampled match)
//  05 LA_READ_INDEX   RW [5:0] index (0 = oldest), [6] auto-increment after DATA_HI read
//  06 LA_DATA_LO      R  sample[15:0]
//  07 LA_DATA_HI      R  sample[31:16]
//  08 LA_BUILD_INFO   R  [15:12]=2 [10] fault trigger [9] edge trigger [8] aux source
//                        [5:0] depth
//  09..0F             read 0, writes flagged as errors
// =============================================================================
`timescale 1ns/1ps
module la_regs #(
    parameter [5:0] DEPTH_INFO = 6'd8
)(
    input  wire        clk,
    input  wire        rst_n,
    input  wire        wr_en,
    input  wire [3:0]  wr_addr,
    input  wire [15:0] wr_data,
    input  wire [3:0]  rd_addr,
    input  wire        hi_done,
    output reg  [15:0] rd_data,
    output wire        wr_err,
    output reg  [15:0] trig_mask,
    output reg  [15:0] trig_value,
    output reg  [15:0] cap_cfg,
    output reg  [5:0]  rd_index,
    output reg         arm,
    output reg         force_trig,
    output reg         clear,
    input  wire        armed,
    input  wire        triggered,
    input  wire        done,
    input  wire [5:0]  n_valid,
    input  wire [5:0]  trig_idx,
    input  wire [31:0] sample_rd
);
    assign wr_err = (wr_addr == 4'h1) || (wr_addr == 4'h6) || (wr_addr == 4'h7) || (wr_addr >= 4'h8);
    reg auto_inc;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rd_index <= 6'd0; auto_inc <= 1'b0;
            arm <= 1'b0; force_trig <= 1'b0; clear <= 1'b0;
        end else begin
            arm <= 1'b0; force_trig <= 1'b0; clear <= 1'b0;
            if (wr_en) begin
                case (wr_addr)
                4'd0: begin arm <= wr_data[0]; force_trig <= wr_data[1]; clear <= wr_data[2]; end
                // clock-gated below
                4'd5: begin rd_index <= wr_data[5:0]; auto_inc <= wr_data[6]; end
                default: begin end
                endcase
            end else if (hi_done && auto_inc) begin
                rd_index <= rd_index + 6'd1;
            end
        end
    end
    wire gclk_la_tm, gclk_la_tv, gclk_la_cc;
    cg_cell u_cg_tm (.clk(clk), .en(wr_en && wr_addr == 4'd2), .gclk(gclk_la_tm));
    cg_cell u_cg_tv (.clk(clk), .en(wr_en && wr_addr == 4'd3), .gclk(gclk_la_tv));
    cg_cell u_cg_cc (.clk(clk), .en(wr_en && wr_addr == 4'd4), .gclk(gclk_la_cc));
    always @(posedge gclk_la_tm or negedge rst_n) if (!rst_n) trig_mask  <= 16'd0; else trig_mask  <= wr_data;
    always @(posedge gclk_la_tv or negedge rst_n) if (!rst_n) trig_value <= 16'd0; else trig_value <= wr_data;
    always @(posedge gclk_la_cc or negedge rst_n) if (!rst_n) cap_cfg    <= 16'd0; else cap_cfg    <= wr_data;

    always @* begin
        case (rd_addr)
        4'd0: rd_data = {15'd0, armed};
        4'd1: rd_data = {trig_idx, n_valid, cap_cfg[13], done, triggered, armed};
        4'd2: rd_data = trig_mask;
        4'd3: rd_data = trig_value;
        4'd4: rd_data = cap_cfg;
        4'd5: rd_data = {9'd0, auto_inc, rd_index};
        4'd6: rd_data = sample_rd[15:0];
        4'd7: rd_data = sample_rd[31:16];
        4'd8: rd_data = {4'h2, 1'b0, 3'b111, 2'b00, DEPTH_INFO};
        default: rd_data = 16'd0;
        endcase
    end
endmodule
