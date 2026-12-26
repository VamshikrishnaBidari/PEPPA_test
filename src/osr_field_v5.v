// =============================================================================
// osr_field_v5.v -- Phase 3.12 general-purpose OUT field extraction
//
// The serial OUT path does not use this module. Per-bit masks are monotonic
// comparisons, not variable shifts followed by subtractors; direction-specific word shifts are independent.
// Count encodings, invalid-width behavior, and right-aligned results match
// the original Phase 3.9 equations exactly.
// =============================================================================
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
        assign msb_mask[k] = bits_left <= 6'd32 && bits_left > (31-k);
    end endgenerate
    wire [31:0] lsb_field = osr_value & valid_mask & field_mask;
    wire [4:0] msb_shift = 5'd0 - bit_count[4:0];
    wire [31:0] msb_field = (bit_count == 6'd0) ? 32'd0
                                                : ((osr_value & msb_mask) >> msb_shift);
    // Select AFTER the two independent direction-specific barrel paths.
    // This trades some combinational area for removal of the direction
    // select -> barrel -> direction select dependency.
    assign extracted_field = ({32{dir_lsb}} & lsb_field) |
                             ({32{dir_msb}} & msb_field);
    wire has_rem = bits_left > bit_count;
    assign rem_width = has_rem ? (bits_left - bit_count) : 6'd0;
    wire [31:0] rem_r = osr_value >> bit_count[4:0];
    // For all 0 <= bit_count < bits_left <= 32, masking top bit_count bits
    // then right-shifting by (32 - bits_left) equals (osr_value << bit_count)
    // >> (32 - rem_width) using one barrel shifter decoupled from bit_count.
    wire [31:0] rem_l_mask;
    generate for(k=0;k<32;k=k+1) begin : g_rem_l_mask
        assign rem_l_mask[k] = {1'b0, bit_count[4:0]} < (6'd32 - k[5:0]);
    end endgenerate
    wire [4:0] rem_l_shift = 5'd0 - bits_left[4:0];
    wire [31:0] rem_l = (osr_value & rem_l_mask) >> rem_l_shift;
    assign rem_data = ({32{dir_lsb && has_rem && (bit_count < 6'd32)}} & rem_r) |
                      ({32{dir_msb && has_rem && (bits_left <= 6'd32)}} & rem_l);
endmodule
