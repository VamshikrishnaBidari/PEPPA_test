`default_nettype none
module fv_top_reset_iso (
    input wire       clk, rst_n, ena,
    input wire [7:0] ui_in, uio_in
);
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_protocol_emulator dut (
        .ui_in(ui_in), .uo_out(uo_out),
        .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
        .ena(ena), .clk(clk), .rst_n(rst_n)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n && ena);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n && ena);
            if (clk) assume($stable(rst_n) && $stable(ena) && $stable(ui_in) && $stable(uio_in));
        end
    end

    // Mirror top-level 2-FF reset synchronizer & track whether CS_N ever fell after reset release
    wire ref_rst_req_n = rst_n && ena;
    reg [1:0] ref_rs;
    always @(posedge clk or negedge ref_rst_req_n) begin
        if (!ref_rst_req_n) ref_rs <= 2'd0;
        else                ref_rs <= {ref_rs[0], 1'b1};
    end
    wire ref_reset_n = ref_rs[1];

    reg cs_ever_low;
    always @(posedge clk or negedge ref_reset_n) begin
        if (!ref_reset_n)       cs_ever_low <= 1'b0;
        else if (!ui_in[0])     cs_ever_low <= 1'b1;
    end

    always @($global_clock) begin
        if (f_step >= 2'd1) begin
            // 1. Immediate pin safety during reset, !ena, or synchronizer release window
            if (!rst_n || !ena || !ref_reset_n) begin
                assert(uo_out == 8'h00);
                assert(uio_oe == 8'h00);
            end
            // 2. QSPI DO gated off whenever CS_N is high
            if (ui_in[0]) assert(uo_out[7:4] == 4'h0);
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && ref_reset_n) begin
            // 3. Before any host SPI selection, chip remains completely quiescent & Hi-Z on GPIO
            if (!cs_ever_low && ui_in[0]) begin
                assert(uio_oe == 8'h00);
                assert(uo_out == 8'h00);
            end
            // 4. Public-pin cover traces: clean reset release, SPI frame entry, mid-run reset recovery
            cover(ref_reset_n && uo_out == 8'h00 && uio_oe == 8'h00);
            cover(ref_reset_n && cs_ever_low && !ui_in[0] && ui_in[1]);
        end
    end
endmodule
