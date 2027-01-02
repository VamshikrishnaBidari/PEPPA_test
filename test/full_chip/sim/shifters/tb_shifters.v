`timescale 1ns/1ps
`default_nettype none
module tb_shifters (
    input  wire        clk, rst_n,
    // osr_v6
    input  wire        osr_frame_clear, osr_load_en, osr_shift_en, osr_dir_lsb, osr_dir_msb,
    input  wire [31:0] osr_load_data,
    input  wire [5:0]  osr_load_width,
    output wire        osr_bit_out, osr_shift_empty,
    output wire [5:0]  osr_bits_remaining,
    output wire [31:0] osr_value,
    // osr_field_v5
    input  wire [31:0] fld_osr_value,
    input  wire [5:0]  fld_bits_left, fld_bit_count,
    input  wire        fld_dir_lsb, fld_dir_msb,
    output wire [31:0] fld_extracted, fld_rem_data,
    output wire [5:0]  fld_rem_width,
    // isr_v5
    input  wire        isr_clear_en, isr_preflush_en, isr_autopush_clear, isr_autopush_restart,
    input  wire        isr_load_en, isr_shift_en, isr_dir_lsb, isr_dir_msb, isr_bit_in, isr_multi_en,
    input  wire [31:0] isr_load_data, isr_multi_data,
    input  wire [5:0]  isr_load_width, isr_multi_cnt,
    output wire [5:0]  isr_bits_pushed,
    output wire        isr_full,
    output wire [31:0] isr_value, isr_shift_base, isr_next_value
);
    osr_v6 u_osr (
        .clk(clk), .rst_n(rst_n), .frame_clear(osr_frame_clear),
        .load_data(osr_load_data), .load_en(osr_load_en), .load_width(osr_load_width),
        .shift_en(osr_shift_en), .dir_lsb(osr_dir_lsb), .dir_msb(osr_dir_msb),
        .bit_out(osr_bit_out), .bits_remaining(osr_bits_remaining),
        .shift_empty(osr_shift_empty), .osr_value(osr_value)
    );
    osr_field_v5 u_fld (
        .osr_value(fld_osr_value), .bits_left(fld_bits_left), .bit_count(fld_bit_count),
        .dir_lsb(fld_dir_lsb), .dir_msb(fld_dir_msb),
        .extracted_field(fld_extracted), .rem_data(fld_rem_data), .rem_width(fld_rem_width)
    );
    isr_v5 u_isr (
        .clk(clk), .rst_n(rst_n), .clear_en(isr_clear_en), .preflush_en(isr_preflush_en),
        .autopush_clear(isr_autopush_clear), .autopush_restart(isr_autopush_restart),
        .load_en(isr_load_en), .load_data(isr_load_data), .load_width(isr_load_width),
        .shift_en(isr_shift_en), .dir_lsb(isr_dir_lsb), .dir_msb(isr_dir_msb), .bit_in(isr_bit_in),
        .multi_shift_en(isr_multi_en), .multi_shift_cnt(isr_multi_cnt), .multi_shift_data(isr_multi_data),
        .bits_pushed(isr_bits_pushed), .isr_full(isr_full),
        .isr_value(isr_value), .isr_shift_base(isr_shift_base), .isr_next_value(isr_next_value)
    );
endmodule
`default_nettype wire
