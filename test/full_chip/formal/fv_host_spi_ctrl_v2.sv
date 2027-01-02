`default_nettype none
module fv_host_spi_ctrl_v2 (
    input wire        clk, rst_n,
    input wire        spi_cs_n, spi_sclk, spi_mosi,
    input wire [3:0]  spi_io_in,
    input wire [15:0] bus_rdata,
    input wire        bus_rvalid, bus_err
);
    wire        spi_miso, spi_miso_oe, spi_io_oe;
    wire [3:0]  spi_io_out;
    wire        bus_wr_en, bus_rd_en, bus_eng, bus_fixed, bus_rd_done, frame_end, spi_err;
    wire [6:0]  bus_addr;
    wire [15:0] bus_wdata;
    wire [2:0]  spi_err_code;

    host_spi_ctrl_v2 dut (
        .clk(clk), .rst_n(rst_n),
        .spi_cs_n(spi_cs_n), .spi_sclk(spi_sclk), .spi_mosi(spi_mosi),
        .spi_miso(spi_miso), .spi_miso_oe(spi_miso_oe),
        .spi_io_in(spi_io_in), .spi_io_out(spi_io_out), .spi_io_oe(spi_io_oe),
        .bus_wr_en(bus_wr_en), .bus_rd_en(bus_rd_en),
        .bus_addr(bus_addr), .bus_eng(bus_eng), .bus_wdata(bus_wdata),
        .bus_rdata(bus_rdata), .bus_rvalid(bus_rvalid), .bus_err(bus_err),
        .bus_fixed(bus_fixed), .bus_rd_done(bus_rd_done), .frame_end(frame_end),
        .spi_err(spi_err), .spi_err_code(spi_err_code)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;
    always @(*) if (!f_past_valid) assume(!rst_n);

    // Local mirror of cs_sync (pure shift register of spi_cs_n)
    reg [2:0] ref_cs;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) ref_cs <= 3'd0;
        else        ref_cs <= {ref_cs[1:0], spi_cs_n};
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            // Output-enable & bus-strobe mutual exclusion
`ifndef PROVE_ONLY
            assert(!(spi_miso_oe && spi_io_oe));
`endif
            assert(!(bus_wr_en && bus_rd_en));
            assert(!(bus_wr_en && bus_rd_done));
            // On frame_end, outputs are always silenced
            if (frame_end)
                assert(!spi_miso_oe && !spi_io_oe && !bus_wr_en && !bus_rd_en && !bus_rd_done);
`ifndef PROVE_ONLY
            // Fixed-mode write/read address guard (proved in BMC from reset)
            if (bus_wr_en && bus_fixed) assert(bus_addr == 7'h44);
            if (bus_rd_en && bus_fixed) assert(bus_addr == 7'h40);
`endif
            if (!$past(rst_n)) begin
                assert(!bus_wr_en && !bus_rd_en && !bus_rd_done && !frame_end && !spi_err);
                assert(!spi_miso_oe && !spi_io_oe);
            end else begin
                // bus_err & CS-high block new bus strobes (and silence OEs from reset in BMC)
                if ($past(bus_err)) begin
                    assert(!bus_wr_en && !bus_rd_en && !bus_rd_done);
`ifndef PROVE_ONLY
                    assert(!spi_miso_oe && !spi_io_oe);
`endif
                end
                if ($past(ref_cs[1])) begin
                    assert(!bus_wr_en && !bus_rd_en && !bus_rd_done);
`ifndef PROVE_ONLY
                    assert(!spi_miso_oe && !spi_io_oe);
`endif
                end
            end
            cover(frame_end && spi_err && spi_err_code == 3'd3);
            cover(spi_err && spi_err_code == 3'd2);
            cover(bus_wr_en);
            cover(bus_rd_en);
        end
    end
endmodule
