// =============================================================================
// osr_v6.v -- Phase 3.12 output shift register with direct synchronous frame clear
//
// Interface and architectural state match osr.v (Phase 3.9).
// A load has priority over a serial shift. External load data is right
// aligned; the valid field is left aligned internally for MSB-first output.
// The serial feedback is independent of the parallel-load alignment logic.
// =============================================================================
`timescale 1ns/1ps

module osr_v6 #(
    parameter WIDTH = 32
)(
    input  wire             clk,
    input  wire             rst_n,
    input  wire             frame_clear,
    input  wire [WIDTH-1:0] load_data,
    input  wire             load_en,
    input  wire [5:0]       load_width,
    input  wire             shift_en,
    input  wire             dir_lsb, dir_msb,
    output wire             bit_out,
    output wire [5:0]       bits_remaining,
    output wire             shift_empty,
    output wire [WIDTH-1:0] osr_value
);
    reg [WIDTH-1:0] osr_reg;
    reg [5:0] bits_left;

    localparam [5:0] WIDTH_COUNT = WIDTH[5:0];
    wire [5:0] valid_load_width = load_width > WIDTH_COUNT ?
                                  WIDTH_COUNT : load_width;
    wire [5:0] align_count = WIDTH_COUNT - valid_load_width;

    // Generate mask bits independently. This removes the shift-then-subtract
    // dependency of (1 << width)-1. Since the mask is monotonic, bit i is
    // valid iff the valid width exceeds i. It needs no variable subtractor.
    wire [WIDTH-1:0] load_mask;
    genvar i;
    generate
        for (i = 0; i < WIDTH; i = i + 1) begin : g_load_mask
            assign load_mask[i] = valid_load_width > i;
        end
    endgenerate

    wire [WIDTH-1:0] load_lsb = load_data & load_mask;
    // For MSB-first, the left shift itself discards invalid high bits.
    // Shifting by WIDTH also gives zero, so no special zero-width mux.
    wire [WIDTH-1:0] load_msb = load_data << align_count;

    // Combine direction with local operation selects before word-wide logic.
    wire do_load = !frame_clear && load_en;
    wire do_shift = !frame_clear && !load_en && shift_en && bits_left != 0;
    wire load_l = do_load && dir_lsb;
    wire load_m = do_load && dir_msb;
    wire shift_l = do_shift && dir_lsb;
    wire shift_m = do_shift && dir_msb;
    wire [WIDTH-1:0] next_word =
        ({WIDTH{load_l}} & load_lsb) |
        ({WIDTH{load_m}} & load_msb) |
        ({WIDTH{shift_l}} & (osr_reg >> 1)) |
        ({WIDTH{shift_m}} & (osr_reg << 1));
    assign bit_out = bits_left != 0 &&
                     ((dir_lsb && osr_reg[0]) || (dir_msb && osr_reg[WIDTH-1]));
    assign bits_remaining = bits_left;
    assign shift_empty = bits_left == 0;
    assign osr_value = osr_reg;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            osr_reg <= {WIDTH{1'b0}};
            bits_left <= 6'd0;
        end else begin
            // All data terms are zero on frame_clear. No alignment work is
            // on the clear path; hold is retained when no operation is selected.
            if (frame_clear || do_load || do_shift) osr_reg <= next_word;
            if (frame_clear) bits_left <= 6'd0;
            else if (do_load) bits_left <= valid_load_width;
            else if (do_shift) bits_left <= bits_left - 6'd1;
        end
    end
endmodule
