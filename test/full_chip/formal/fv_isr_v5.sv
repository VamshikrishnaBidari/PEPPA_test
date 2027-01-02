`default_nettype none
module fv_isr_v5 (
    input wire        clk, rst_n, clear_en, preflush_en, autopush_clear, autopush_restart,
    input wire        load_en,
    input wire [31:0] load_data,
    input wire [5:0]  load_width,
    input wire        shift_en, dir_lsb, dir_msb, bit_in,
    input wire        multi_shift_en,
    input wire [5:0]  multi_shift_cnt,
    input wire [31:0] multi_shift_data
);
    wire [5:0]  bits_pushed;
    wire        isr_full;
    wire [31:0] isr_value, isr_shift_base, isr_next_value;

    isr_v5 #(.WIDTH(32)) dut (
        .clk(clk), .rst_n(rst_n), .clear_en(clear_en), .preflush_en(preflush_en),
        .autopush_clear(autopush_clear), .autopush_restart(autopush_restart),
        .load_en(load_en), .load_data(load_data), .load_width(load_width),
        .shift_en(shift_en), .dir_lsb(dir_lsb), .dir_msb(dir_msb), .bit_in(bit_in),
        .multi_shift_en(multi_shift_en), .multi_shift_cnt(multi_shift_cnt),
        .multi_shift_data(multi_shift_data),
        .bits_pushed(bits_pushed), .isr_full(isr_full), .isr_value(isr_value),
        .isr_shift_base(isr_shift_base), .isr_next_value(isr_next_value)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n);
            if (clk) assume($stable(rst_n) && $stable(clear_en) && $stable(preflush_en) &&
                            $stable(autopush_clear) && $stable(autopush_restart) &&
                            $stable(load_en) && $stable(load_data) && $stable(load_width) &&
                            $stable(shift_en) && $stable(dir_lsb) && $stable(dir_msb) &&
                            $stable(bit_in) && $stable(multi_shift_en) &&
                            $stable(multi_shift_cnt) && $stable(multi_shift_data));
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && rst_n) begin
            // Count saturation & full flag exactness
            assert(bits_pushed <= 6'd32);
            assert(isr_full == (bits_pushed == 6'd32));
            // Preview port holds current value when neither multi nor single shift active
            if (!multi_shift_en && !shift_en)
                assert(isr_next_value == isr_value);
            cover(isr_full);
            cover(multi_shift_en && bits_pushed == 6'd32);
            cover(clear_en && !autopush_restart);
            cover(load_en && load_width > 6'd32);
        end
    end
endmodule
