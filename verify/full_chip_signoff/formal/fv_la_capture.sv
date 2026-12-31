`default_nettype none
module fv_la_capture (
    input wire        clk, rst_n,
    input wire [31:0] vec,
    input wire [3:0]  pulse_mask_hi,
    input wire        use_raw,
    input wire [3:0]  prescale,
    input wire [7:0]  post_count,
    input wire        arm, clear, trig_hit,
    input wire [5:0]  rd_index
);
    localparam DEPTH = 4;
    localparam PTR_W = 2;
    wire [31:0] rd_data, sample;
    wire        armed, triggered, done, la_event, sample_tick;
    wire [5:0]  n_valid, trig_idx;

    la_capture #(.DEPTH(DEPTH), .PTR_W(PTR_W)) dut (
        .clk(clk), .rst_n(rst_n), .vec(vec), .pulse_mask_hi(pulse_mask_hi),
        .use_raw(use_raw), .prescale(prescale), .post_count(post_count),
        .arm(arm), .clear(clear), .trig_hit(trig_hit), .rd_index(rd_index),
        .rd_data(rd_data), .armed(armed), .triggered(triggered), .done(done),
        .n_valid(n_valid), .trig_idx(trig_idx), .la_event(la_event),
        .sample_tick(sample_tick), .sample(sample)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n);
            if (clk) assume($stable(rst_n) && $stable(vec) && $stable(pulse_mask_hi) &&
                            $stable(use_raw) && $stable(prescale) && $stable(post_count) &&
                            $stable(arm) && $stable(clear) && $stable(trig_hit) && $stable(rd_index));
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && rst_n) begin
            assert(n_valid <= 6'd4);
            assert(!(armed && done));
            if (done) assert(triggered);
`ifndef PROVE_ONLY
            if (done) assert(trig_idx < n_valid);
`endif
            if (rd_index >= n_valid) assert(rd_data == 32'd0);
            if (use_raw) assert(sample == vec);
            cover(done && n_valid == 6'd4);
            cover(done && trig_idx == 6'd1);
            cover(la_event);
        end
    end
endmodule
