`default_nettype none
module fv_osr_v6 (
    input wire        clk, rst_n, frame_clear,
    input wire [31:0] load_data,
    input wire        load_en,
    input wire [5:0]  load_width,
    input wire        shift_en,
    input wire        dir_lsb, dir_msb
);
    wire        bit_out, shift_empty;
    wire [5:0]  bits_remaining;
    wire [31:0] osr_value;

    osr_v6 #(.WIDTH(32)) dut (
        .clk(clk), .rst_n(rst_n), .frame_clear(frame_clear),
        .load_data(load_data), .load_en(load_en), .load_width(load_width),
        .shift_en(shift_en), .dir_lsb(dir_lsb), .dir_msb(dir_msb),
        .bit_out(bit_out), .bits_remaining(bits_remaining),
        .shift_empty(shift_empty), .osr_value(osr_value)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n);
            // Synchronous inputs change only when clk==0, held stable across posedge clk
            if (clk) assume($stable(rst_n) && $stable(frame_clear) && $stable(load_data) &&
                            $stable(load_en) && $stable(load_width) && $stable(shift_en) &&
                            $stable(dir_lsb) && $stable(dir_msb));
        end
    end

    // Golden reference model (clocked on same clk/rst_n so clk2fflogic matches cycle-for-cycle)
    reg [5:0]  ref_left;
    reg [31:0] ref_reg;
    wire [5:0] v_w = (load_width > 6'd32) ? 6'd32 : load_width;
    wire [31:0] mask = (v_w == 6'd32) ? 32'hffff_ffff : ((32'd1 << v_w) - 32'd1);
    wire d_load  = !frame_clear && load_en;
    wire d_shift = !frame_clear && !load_en && shift_en && (ref_left != 6'd0);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ref_left <= 6'd0;
            ref_reg  <= 32'd0;
        end else begin
            if (frame_clear) begin
                ref_left <= 6'd0;
                ref_reg  <= 32'd0;
            end else if (d_load) begin
                ref_left <= v_w;
                ref_reg  <= ({32{dir_lsb}} & (load_data & mask)) |
                            ({32{dir_msb}} & (load_data << (6'd32 - v_w)));
            end else if (d_shift) begin
                ref_left <= ref_left - 6'd1;
                ref_reg  <= ({32{dir_lsb}} & (ref_reg >> 1)) |
                            ({32{dir_msb}} & (ref_reg << 1));
            end
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && rst_n) begin
            assert(bits_remaining <= 6'd32);
            assert(shift_empty == (bits_remaining == 6'd0));
            if (shift_empty) assert(bit_out == 1'b0);
            assert(bits_remaining == ref_left);
            assert(osr_value == ref_reg);
            assert(bit_out == ((ref_left != 6'd0) && ((dir_lsb && ref_reg[0]) || (dir_msb && ref_reg[31]))));
            cover(bits_remaining == 6'd32 && dir_msb && bit_out);
            cover(bits_remaining == 6'd32 && dir_lsb && bit_out);
            cover(load_en && load_width > 6'd32);
            cover(shift_en && shift_empty);
        end
    end
endmodule
