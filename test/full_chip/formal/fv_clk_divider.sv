`default_nettype none
module fv_clk_divider (
    input wire        clk,
    input wire        rst_n,
    input wire        en,
    input wire [15:0] div_int,
    input wire [15:0] div_frac
);
    wire tick;
    clk_divider #(.FRAC_BITS(16)) dut (
        .clk(clk), .rst_n(rst_n), .en(en),
        .div_int(div_int), .div_frac(div_frac), .tick(tick)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;
    always @(*) if (!f_past_valid) assume(!rst_n);

    // Golden fixed-point NCO reference model (checked in BMC from reset)
    reg [32:0] ref_acc;
    reg        ref_tick;
    wire [32:0] ref_sum  = ref_acc + 33'h0001_0000;
    wire [32:0] ref_div  = {1'b0, div_int, div_frac};
    wire        ref_fire = (ref_sum >= ref_div);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ref_acc  <= 33'd0;
            ref_tick <= 1'b0;
        end else if (!en || div_int == 16'd0) begin
            ref_acc  <= 33'd0;
            ref_tick <= 1'b0;
        end else if (ref_fire) begin
            ref_acc  <= ref_sum - ref_div;
            ref_tick <= 1'b1;
        end else begin
            ref_acc  <= ref_sum;
            ref_tick <= 1'b0;
        end
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
`ifndef PROVE_ONLY
            assert(tick == ref_tick);
`endif
            if (!$past(rst_n))
                assert(tick == 1'b0);
            if ($past(rst_n) && (!$past(en) || $past(div_int) == 16'd0))
                assert(tick == 1'b0);
            if ($past(rst_n) && $past(en) && $past(div_int) == 16'd1 && $past(div_frac) == 16'd0)
                assert(tick == 1'b1);
            cover(div_int == 16'd1 && tick);
            cover(div_int == 16'd3 && div_frac == 16'h8000 && tick);
            cover(div_int == 16'd0 && en && !tick);
        end
    end
endmodule
