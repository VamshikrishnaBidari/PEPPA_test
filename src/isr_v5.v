// =============================================================================
// isr_v5.v -- Phase 3.12 input shift register
//
// Interface, shift semantics, saturating count, and priority match isr.v.
// The single-bit path is just concatenations; a multi-bit right shift
// extracts a window of {new_bits, old_bits}, eliminating a second barrel
// shift, a variable subtraction and the right-side input mask.
// =============================================================================
`timescale 1ns/1ps

module isr_v5 #(
    parameter WIDTH = 32
)(
    input  wire             clk,
    input  wire             rst_n,
    input  wire             clear_en,
    input  wire             preflush_en,
    input  wire             autopush_clear,
    input  wire             autopush_restart,
    input  wire             load_en,
    input  wire [WIDTH-1:0] load_data,
    input  wire [5:0]       load_width,
    input  wire             shift_en,
    input  wire             dir_lsb, dir_msb,
    input  wire             bit_in,
    input  wire             multi_shift_en,
    input  wire [5:0]       multi_shift_cnt,
    input  wire [WIDTH-1:0] multi_shift_data,
    output wire [5:0]       bits_pushed,
    output wire             isr_full,
    output wire [WIDTH-1:0] isr_value,
    output wire [WIDTH-1:0] isr_shift_base,
    output wire [WIDTH-1:0] isr_next_value
);
    reg [WIDTH-1:0] isr_reg;
    reg [5:0] bit_count;
    reg preflushed;
    localparam [5:0] WIDTH_COUNT = WIDTH[5:0];

    wire [WIDTH-1:0] cnt_mask;
    genvar i;
    generate
        for (i = 0; i < WIDTH; i = i + 1) begin : g_cnt_mask
            // The legacy ISR mask covers at most 32 bits.
            if (i < 32) begin : g_valid_count
                assign cnt_mask[i] = multi_shift_cnt > i;
            end else begin : g_invalid_count
                assign cnt_mask[i] = 1'b0;
            end
        end
    endgenerate

    // On preflush, retain the prior register as an operand for IN ISR,
    // but start the next append with a clean base (no stale padding).
    wire [WIDTH-1:0] shift_base = preflushed ? {WIDTH{1'b0}} : isr_reg;
    assign isr_shift_base = shift_base;
    wire [WIDTH-1:0] masked_multi = multi_shift_data & cnt_mask;
    wire [6:0] count_sum = {1'b0, bit_count} + {1'b0, multi_shift_cnt};

    // For 0 <= count <= WIDTH, right shifting this concatenation and
    // taking its low word is exactly the original pair of variable shifts.
    // The low count bits of multi_shift_data naturally fill the high end.
    wire [2*WIDTH-1:0] right_window =
                        {multi_shift_data, shift_base} >> multi_shift_cnt;
    // Only the low word represents the ISR; the upper shifted-out window
    // is intentionally not consumed.
    wire [WIDTH-1:0] unused_window_high = right_window[2*WIDTH-1:WIDTH];
    wire [WIDTH-1:0] multi_right =
                        multi_shift_cnt > WIDTH_COUNT ?
                        {WIDTH{1'b0}} : right_window[WIDTH-1:0];
    wire [WIDTH-1:0] multi_left =
                        (shift_base << multi_shift_cnt) | masked_multi;

    // Decode priority once, then distribute operation-qualified directions.
    wire clear = clear_en || autopush_clear;
    wire restart = autopush_clear && autopush_restart && !clear_en;
    wire do_load = !clear && load_en;
    wire do_multi = !clear && !load_en && multi_shift_en;
    wire do_serial = !clear && !load_en && !multi_shift_en && shift_en;
    wire full_multi = multi_shift_cnt >= 6'd32;
    wire [WIDTH-1:0] serial_right = {bit_in, shift_base[WIDTH-1:1]};
    wire [WIDTH-1:0] serial_left = {shift_base[WIDTH-2:0], bit_in};
    wire [WIDTH-1:0] next_word =
        ({WIDTH{do_load}} & load_data) |
        ({WIDTH{do_multi && full_multi}} & masked_multi) |
        ({WIDTH{do_multi && !full_multi && dir_lsb}} & multi_right) |
        ({WIDTH{do_multi && !full_multi && dir_msb}} & multi_left) |
        ({WIDTH{do_serial && dir_lsb}} & serial_right) |
        ({WIDTH{do_serial && dir_msb}} & serial_left) |
        ({WIDTH{restart}} & {dir_lsb & bit_in, {(WIDTH-2){1'b0}}, dir_msb & bit_in});

    // This observation port intentionally ignores clear/load, as in v4.
    wire preview_multi = multi_shift_en;
    wire preview_serial = !multi_shift_en && shift_en;
    assign isr_next_value =
        ({WIDTH{preview_multi && full_multi}} & masked_multi) |
        ({WIDTH{preview_multi && !full_multi && dir_lsb}} & multi_right) |
        ({WIDTH{preview_multi && !full_multi && dir_msb}} & multi_left) |
        ({WIDTH{preview_serial && dir_lsb}} & serial_right) |
        ({WIDTH{preview_serial && dir_msb}} & serial_left) |
        ({WIDTH{!preview_multi && !preview_serial}} & isr_reg);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            isr_reg <= {WIDTH{1'b0}};
            bit_count <= 6'd0;
            preflushed <= 1'b0;
        end else begin
            if (clear || do_load || do_multi || do_serial) preflushed <= 1'b0;
            else if (preflush_en) preflushed <= 1'b1;
            if (clear || do_load || do_multi || do_serial) isr_reg <= next_word;
            if (clear || preflush_en) bit_count <= restart ? 6'd1 : 6'd0;
            else if (do_load) bit_count <= load_width > WIDTH_COUNT ? WIDTH_COUNT : load_width;
            else if (do_multi) bit_count <= count_sum >= {1'b0, WIDTH_COUNT} ? WIDTH_COUNT : count_sum[5:0];
            else if (do_serial && bit_count < WIDTH_COUNT) bit_count <= bit_count + 6'd1;
        end
    end
    assign bits_pushed = bit_count;
    assign isr_full = bit_count == WIDTH_COUNT;
    assign isr_value = isr_reg;
endmodule
