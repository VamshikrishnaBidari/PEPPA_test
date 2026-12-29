`timescale 1ns/1ps
module osr_field_v5 (
    input wire [31:0] osr_value,
    input wire [5:0] bits_left, bit_count,
    input wire dir_lsb, dir_msb,
    output wire [31:0] extracted_field, rem_data,
    output wire [5:0] rem_width
);
    wire [31:0] field_mask, valid_mask, msb_mask;
    genvar k;
    generate for(k=0;k<32;k=k+1) begin : g_masks
        assign field_mask[k] = bit_count > k;
        assign valid_mask[k] = bits_left > k;
        assign msb_mask[k] = bits_left <= 6'd32 && valid_mask[31-k];
    end endgenerate
    wire [31:0] lsb_field = osr_value & valid_mask & field_mask;
    wire [4:0] msb_shift = 5'd0 - bit_count[4:0];
    wire [31:0] msb_field = (bit_count == 6'd0) ? 32'd0
                                                : ((osr_value & msb_mask) >> msb_shift);
    assign extracted_field = ({32{dir_lsb}} & lsb_field) |
                             ({32{dir_msb}} & msb_field);
    wire has_rem = bits_left > bit_count;
    assign rem_width = has_rem ? (bits_left - bit_count) : 6'd0;
    wire [31:0] rem_l_mask;
    generate for(k=0;k<32;k=k+1) begin : g_rem_l_mask
        if (k == 0) begin : g_k0
            assign rem_l_mask[k] = 1'b1;
        end else begin : g_kn
            assign rem_l_mask[k] = !(bit_count[4:0] > (31-k));
        end
    end endgenerate
    // Share one 32-bit right barrel shifter between rem_r and rem_l
    // (dir_lsb and dir_msb are mutually exclusive from frame_config_v4).
    wire [31:0] rem_in    = dir_msb ? (osr_value & rem_l_mask) : osr_value;
    wire [4:0]  rem_shamt = dir_msb ? (5'd0 - bits_left[4:0]) : bit_count[4:0];
    wire [31:0] rem_shift = rem_in >> rem_shamt;
    wire rem_en = has_rem && ((dir_lsb && (bit_count < 6'd32)) ||
                              (dir_msb && (bits_left <= 6'd32)));
    assign rem_data = rem_en ? rem_shift : 32'd0;
endmodule
