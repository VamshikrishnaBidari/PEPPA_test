`timescale 1ns/1ps
`default_nettype none
module tt_um_protocol_emulator (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena, clk, rst_n
);
`ifdef P4_FLOPS
    localparam USE_SRAM = 0;
`else
    localparam USE_SRAM = 1;
`endif
    // Asynchronous assertion, synchronized release.
    wire reset_req_n = rst_n && ena;
    (* ASYNC_REG="TRUE" *) reg [1:0] rs;
    always @(posedge clk or negedge reset_req_n)
        if (!reset_req_n) rs <= 0;
        else rs <= {rs[0], 1'b1};
    wire reset_n = rs[1];

    // SPI + Split-Quad host interface
    wire spi_miso, miso_oe, spi_io_oe;
    wire [3:0] spi_io_out;
    wire wr, rd, rd_done, fixed_burst, frame_end, spi_err, bus_eng;
    wire [2:0] spi_code;
    wire [6:0] addr;
    wire [15:0] wd;
    reg [15:0] rdata;
    reg rvalid, bus_err;

    host_spi_ctrl_v2 u_spi (
        .clk(clk), .rst_n(reset_n),
        .spi_cs_n(ui_in[0]), .spi_sclk(ui_in[1]), .spi_mosi(ui_in[2]),
        .spi_miso(spi_miso), .spi_miso_oe(miso_oe),
        .spi_io_in(ui_in[6:3]), .spi_io_out(spi_io_out), .spi_io_oe(spi_io_oe),
        .bus_wr_en(wr), .bus_rd_en(rd), .bus_addr(addr), .bus_eng(bus_eng),
        .bus_wdata(wd), .bus_rdata(rdata), .bus_rvalid(rvalid), .bus_err(bus_err),
        .bus_fixed(fixed_burst), .bus_rd_done(rd_done), .frame_end(frame_end),
        .spi_err(spi_err), .spi_err_code(spi_code)
    );

    // Global control register (0x72)
    reg sync_irq_en, la_eng_sel;
    wire irq0_out, irq1_out, la_trig_out;

    assign uo_out = {
        spi_io_out & {4{spi_io_oe & ~ui_in[0] & ena & reset_n}},
        spi_miso & miso_oe & ena & reset_n,
        irq1_out & ena & reset_n,
        (irq0_out | irq1_out) & ena & reset_n,
        la_trig_out & ena & reset_n
    };

    // Address decoding
    wire imem_sel   = addr < 7'h20;
    wire irq_sel    = addr >= 7'h20 && addr <= 7'h2f;
    wire la_sel     = addr >= 7'h30 && addr <= 7'h3f;
    wire irq_la_sel = irq_sel || la_sel;
    wire native_sel = (addr >= 7'h50 && addr <= 7'h65) || addr == 7'h70 || addr == 7'h71;
    wire desc_sel   = addr >= 7'h66 && addr <= 7'h6b;
    wire global_sel = addr == 7'h4f || addr == 7'h72;
    wire [4:0] native_addr = (addr == 7'h70) ? 5'd22 : (addr == 7'h71) ? 5'd23 : (addr[4:0] - 5'h10);

    wire wr0 = wr && !bus_eng && !la_sel && !global_sel;
    wire wr1 = wr &&  bus_eng && !la_sel && !global_sel;

    // -------------------------------------------------------------------------
    // Per-engine state & wires (Engine 0 and Engine 1)
    // -------------------------------------------------------------------------
    reg host_en0, atomic_rx0, host_en1, atomic_rx1;
    reg [3:0] bmask0, odmask0, bmask1, odmask1;
    /* verilator lint_off MULTIDRIVEN */
    reg [15:0] desc0 [0:5], desc1 [0:5];
    /* verilator lint_on MULTIDRIVEN */
    reg desc_valid0, desc_valid1;
    reg [15:0] tx_lo0, tx_hi0, tx_lo1, tx_hi1;
    reg tx_lo_v0, tx_hi_v0, tx_lo_v1, tx_hi_v1;
    reg fixed_tx_half0, fixed_tx_half1;
    reg [1:0] fixed_rx_part0, fixed_rx_part1;
    reg frame_bus_fail0, frame_bus_fail1;
    reg rx_fcap0, rx_fsvc0, rx_stalled0, rx_fcap1, rx_fsvc1, rx_stalled1;
    reg [2:0] last_err0, last_err1;
    reg ev_valid0, ev_valid1;
    reg [2:0] ev_code0, ev_code1;

    wire eng_en0, armed0, rstrdy0, csrrdy0, imemrdy0, csrerr0, descdy0, rxstrdy0;
    wire eng_en1, armed1, rstrdy1, csrrdy1, imemrdy1, csrerr1, descdy1, rxstrdy1;
    wire [3:0] pout0, poe0, psync0, pwrit0, irq_pulse0;
    wire [3:0] pout1, poe1, psync1, pwrit1, irq_pulse1;
    wire phyerr0, cfgflt0, frmflt0, frmbsy0, resv0, rxlast0, epush0, epop0;
    wire phyerr1, cfgflt1, frmflt1, frmbsy1, resv1, rxlast1, epush1, epop1;
    wire [5:0] rstat0, rxbits0, rstat1, rxbits1;
    wire [15:0] rbits0, csrrd0, imemrd0, instr0, rbits1, csrrd1, imemrd1, instr1;
    wire [31:0] rcrc0, erx0, rcrc1, erx1;
    wire tick0, cmt0, fact0, facc0, racc0, dmode0, tstrv0, rxovf0;
    wire tick1, cmt1, fact1, facc1, racc1, dmode1, tstrv1, rxovf1;
    wire [7:0] stalls0, iflags0, iclr0, stalls1, iflags1, iclr1;
    wire [4:0] pc0, umode0, pc1, umode1;
    wire recbsy0, rechold0, recv0, recbsy1, rechold1, recv1;
    wire [1:0] ract0, recm0, ract1, recm1;
    wire [2:0] reco0, reco1;
    wire iphy0, iphy1;

    // A1 open-drain + board_mask + host_enable pad gating
    assign uio_out = {pout1 & ~odmask1, pout0 & ~odmask0};
    assign uio_oe  = {
        poe1 & (~odmask1 | (~pout1 & pwrit1)) & {4{ena & rst_n & reset_n & armed1}},
        poe0 & (~odmask0 | (~pout0 & pwrit0)) & {4{ena & rst_n & reset_n & armed0}}
    };

    // Global sync_start / sync_stop (0x72)
    wire g_wr_72_ok = wr && addr == 7'h72 && !(wd[15:5] != 0 || wd[3] || wd[1:0] == 2'b11);
    wire sync_start  = g_wr_72_ok && wd[0];
    wire sync_stop   = g_wr_72_ok && wd[1];

    // Config / FIFO safety per engine
    wire cfg_ok0 = csrrdy0 && !recbsy0 && !rechold0 && !host_en0;
    wire cfg_ok1 = csrrdy1 && !recbsy1 && !rechold1 && !host_en1;
    wire fsafe0  = !eng_en0 && !frmbsy0 && !recbsy0;
    wire fsafe1  = !eng_en1 && !frmbsy1 && !recbsy1;

    // Host commands (0x4E) per engine
    wire cmd0 = wr0 && addr == 7'h4e;
    wire hs0 = cmd0 && wd == 16'h0001 && eng_en0 && !armed0 && !recbsy0 && !rechold0 && !frmflt0 && !cfgflt0;
    wire hr0 = cmd0 && wd == 16'h0002 && rstrdy0 && !host_en0 && !recbsy0;
    wire hx0 = cmd0 && wd == 16'h0004 && rxstrdy0 && !recbsy0;
    wire ha0 = cmd0 && wd == 16'h0008 && resv0 && !recbsy0;
    wire hd0 = cmd0 && wd == 16'h0010 && !desc_valid0 && !recbsy0 && !rechold0;
    wire hft0 = cmd0 && wd == 16'h0020 && fsafe0;
    wire hfr0 = cmd0 && wd == 16'h0040 && fsafe0;
    wire hp0 = cmd0 && wd == 16'h0080 && !fact0;
    wire hexec0 = hs0|hr0|hx0|ha0|hd0|hft0|hfr0|hp0;

    wire cmd1 = wr1 && addr == 7'h4e;
    wire hs1 = cmd1 && wd == 16'h0001 && eng_en1 && !armed1 && !recbsy1 && !rechold1 && !frmflt1 && !cfgflt1;
    wire hr1 = cmd1 && wd == 16'h0002 && rstrdy1 && !host_en1 && !recbsy1;
    wire hx1 = cmd1 && wd == 16'h0004 && rxstrdy1 && !recbsy1;
    wire ha1 = cmd1 && wd == 16'h0008 && resv1 && !recbsy1;
    wire hd1 = cmd1 && wd == 16'h0010 && !desc_valid1 && !recbsy1 && !rechold1;
    wire hft1 = cmd1 && wd == 16'h0020 && fsafe1;
    wire hfr1 = cmd1 && wd == 16'h0040 && fsafe1;
    wire hp1 = cmd1 && wd == 16'h0080 && !fact1;
    wire hexec1 = hs1|hr1|hx1|ha1|hd1|hft1|hfr1|hp1;

    // Recovery command grants
    wire rgrant0 = recv0 && !hexec0 && !sync_start &&
        ((reco0==1 && resv0) || (reco0==2 && !frmbsy0 && !eng_en0) ||
         (reco0==3 && rstrdy0) || (reco0==4 && eng_en0 && host_en0 && !armed0) || (reco0==5 && !frmbsy0));
    wire rgrant1 = recv1 && !hexec1 && !sync_start &&
        ((reco1==1 && resv1) || (reco1==2 && !frmbsy1 && !eng_en1) ||
         (reco1==3 && rstrdy1) || (reco1==4 && eng_en1 && host_en1 && !armed1) || (reco1==5 && !frmbsy1));

    wire restart0 = hr0 || (rgrant0 && reco0==3);
    wire start0   = hs0 || (sync_start && eng_en0 && !armed0 && !recbsy0 && !rechold0 && !frmflt0 && !cfgflt0) || (rgrant0 && reco0==4);
    wire ack0     = ha0 || (rgrant0 && reco0==1);
    wire flush_t0 = hft0 || (rgrant0 && reco0==2 && recm0[0]);
    wire flush_r0 = hfr0 || (rgrant0 && reco0==2 && recm0[1]);

    wire restart1 = hr1 || (rgrant1 && reco1==3);
    wire start1   = hs1 || (sync_start && eng_en1 && !armed1 && !recbsy1 && !rechold1 && !frmflt1 && !cfgflt1) || (rgrant1 && reco1==4);
    wire ack1     = ha1 || (rgrant1 && reco1==1);
    wire flush_t1 = hft1 || (rgrant1 && reco1==2 && recm1[0]);
    wire flush_r1 = hfr1 || (rgrant1 && reco1==2 && recm1[1]);

    // Shared dual-engine SRAM FIFO
    wire [31:0] txh0, txh1;
    wire [38:0] rxh0, rxh1;
    wire txf0, txe0, rxf0, rxe0, rxp0, rxcf0, rxib0;
    wire txf1, txe1, rxf1, rxe1, rxp1, rxcf1, rxib1;
    wire [8:0] txc0, rxc0, txc1, rxc1;

    wire afin0 = atomic_rx0 && resv0 && rxp0;
    wire rb0   = (rgrant0 && reco0==5) || restart0 || (afin0 && ((|rstat0) || rechold0));
    wire pub0  = afin0 && rstat0==0 && !rechold0;
    wire afin1 = atomic_rx1 && resv1 && rxp1;
    wire rb1   = (rgrant1 && reco1==5) || restart1 || (afin1 && ((|rstat1) || rechold1));
    wire pub1  = afin1 && rstat1==0 && !rechold1;

    wire txok0 = !recbsy0 && !rechold0;
    wire txok1 = !recbsy1 && !rechold1;
    wire txs0  = wr0 && fixed_burst && addr==7'h44 && fixed_tx_half0 && txok0 && !txf0;
    wire txm0  = wr0 && !fixed_burst && addr==7'h46 && wd==1 && tx_lo_v0 && tx_hi_v0 && txok0 && !txf0;
    wire txp0  = txs0 || txm0;
    wire [31:0] txwd0 = {txs0 ? wd : tx_hi0, tx_lo0};
    wire rxs0  = rd_done && !bus_eng && fixed_burst && addr==7'h40 && fixed_rx_part0==2 && !rxe0;
    wire rxm0  = wr0 && !fixed_burst && addr==7'h43 && wd==1 && !rxe0;
    wire rxpop0 = rxs0 || rxm0;

    wire txs1  = wr1 && fixed_burst && addr==7'h44 && fixed_tx_half1 && txok1 && !txf1;
    wire txm1  = wr1 && !fixed_burst && addr==7'h46 && wd==1 && tx_lo_v1 && tx_hi_v1 && txok1 && !txf1;
    wire txp1  = txs1 || txm1;
    wire [31:0] txwd1 = {txs1 ? wd : tx_hi1, tx_lo1};
    wire rxs1  = rd_done &&  bus_eng && fixed_burst && addr==7'h40 && fixed_rx_part1==2 && !rxe1;
    wire rxm1  = wr1 && !fixed_burst && addr==7'h43 && wd==1 && !rxe1;
    wire rxpop1 = rxs1 || rxm1;

    wire mem_en, mem_we;
    wire [8:0] mem_addr;
    wire [31:0] mem_wdata, mem_rdata;

    p4_fifo_dual #(.USE_SRAM(USE_SRAM)) u_fifo (
        .clk(clk), .rst_n(reset_n),
        .flush_tx0(flush_t0), .flush_rx0(flush_r0),
        .tx_push0(txp0), .tx_wdata0(txwd0), .tx_full0(txf0), .tx_count0(txc0),
        .tx_pop0(epop0), .tx_head0(txh0), .tx_empty0(txe0),
        .rx_push0(epush0), .rx_wdata0({rxlast0, rxbits0, erx0}), .rx_full0(rxf0), .rx_count0(rxc0),
        .rx_pop0(rxpop0), .rx_head0(rxh0), .rx_empty0(rxe0),
        .rx_mark0(racc0 && atomic_rx0), .rx_commit0(pub0), .rx_rollback0(rb0), .rx_pending0(rxp0),
        .rx_capacity_full0(rxcf0), .rx_input_busy0(rxib0),
        .flush_tx1(flush_t1), .flush_rx1(flush_r1),
        .tx_push1(txp1), .tx_wdata1(txwd1), .tx_full1(txf1), .tx_count1(txc1),
        .tx_pop1(epop1), .tx_head1(txh1), .tx_empty1(txe1),
        .rx_push1(epush1), .rx_wdata1({rxlast1, rxbits1, erx1}), .rx_full1(rxf1), .rx_count1(rxc1),
        .rx_pop1(rxpop1), .rx_head1(rxh1), .rx_empty1(rxe1),
        .rx_mark1(racc1 && atomic_rx1), .rx_commit1(pub1), .rx_rollback1(rb1), .rx_pending1(rxp1),
        .rx_capacity_full1(rxcf1), .rx_input_busy1(rxib1),
        .mem_en(mem_en), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_rdata(mem_rdata)
    );

`ifndef P4_FLOPS
    RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
        .A_CLK(clk), .A_MEN(mem_en), .A_WEN(mem_en & mem_we), .A_REN(mem_en & ~mem_we),
        .A_ADDR(mem_addr), .A_DIN(mem_wdata), .A_DLY(1'b1), .A_DOUT(mem_rdata), .A_BM(32'hFFFFFFFF),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
        .A_BIST_ADDR(9'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
    );
`else
    assign mem_rdata = 32'd0;
`endif

    // Sticky rx_stalled (0x47[12]) + IRQ[14] pulse per engine (per all_protocols_update)
    wire rx_stall_now0 = (stalls0[5] || stalls0[2]) && rxcf0 && armed0 && eng_en0;
    wire rx_stall_ev0  = rx_stall_now0 && !rx_stalled0;
    wire rx_stall_now1 = (stalls1[5] || stalls1[2]) && rxcf1 && armed1 && eng_en1;
    wire rx_stall_ev1  = rx_stall_now1 && !rx_stalled1;
    always @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            rx_fcap0 <= 0; rx_fsvc0 <= 0; rx_stalled0 <= 0;
            rx_fcap1 <= 0; rx_fsvc1 <= 0; rx_stalled1 <= 0;
        end else begin
            if (rxovf0) begin rx_fcap0 <= rxcf0; rx_fsvc0 <= !rxcf0 && rxib0; end
            else if (facc0) begin rx_fcap0 <= 0; rx_fsvc0 <= 0; end
            if (rx_stall_now0) rx_stalled0 <= 1;
            else if (flush_r0 || (wr0 && addr==7'h4d && wd==16'd1)) rx_stalled0 <= 0;

            if (rxovf1) begin rx_fcap1 <= rxcf1; rx_fsvc1 <= !rxcf1 && rxib1; end
            else if (facc1) begin rx_fcap1 <= 0; rx_fsvc1 <= 0; end
            if (rx_stall_now1) rx_stalled1 <= 1;
            else if (flush_r1 || (wr1 && addr==7'h4d && wd==16'd1)) rx_stalled1 <= 0;
        end
    end

    // Two full sequencer_phase3_12 instances
    sequencer_phase3_12 #(.IMEM_DEPTH(5), .JTAG_TMS_ENABLE(1)) u_engine0 (
        .clk(clk), .rst_n(reset_n),
        .csr_valid(wr0 && native_sel && cfg_ok0), .csr_ready(csrrdy0), .csr_error(csrerr0),
        .csr_address(native_addr), .csr_read_address(native_addr), .csr_wdata(wd), .csr_rdata(csrrd0),
        .imem_valid(wr0 && imem_sel && cfg_ok0), .imem_ready(imemrdy0), .imem_address(addr[4:0]),
        .imem_wdata(wd), .imem_rdata(imemrd0), .engine_restart(restart0), .engine_restart_ready(rstrdy0),
        .desc_valid(desc_valid0), .desc_ready(descdy0), .desc_length(desc0[0]), .desc_crc_start(desc0[1]),
        .desc_crc_end(desc0[2]), .desc_stuff_end(desc0[3]), .desc_encode_end(desc0[4]), .desc_append_start(desc0[5]),
        .rx_start(hx0), .rx_start_ready(rxstrdy0), .frame_busy(frmbsy0), .frame_fault(frmflt0),
        .frame_result_valid(resv0), .frame_result_ready(ack0), .frame_result_status(rstat0),
        .frame_result_bits(rbits0), .frame_result_crc(rcrc0), .rx_fifo_last(rxlast0), .rx_fifo_valid_bits(rxbits0),
        .seq_start(start0), .seq_en(eng_en0), .wrap_bottom(5'd0), .wrap_top(5'd31),
        .out_pin_idx(2'd0), .in_pin_idx(2'd0), .sideset_pin_b0(1'b1), .sideset_pin_b1(1'b0),
        .gpio_output_mask(bmask0), .phy_error_clear(hp0 | iphy0), .phy_error(phyerr0), .config_fault(cfgflt0),
        .tx_fifo_data(txh0[7:0]), .tx_fifo_data_hi(txh0[31:8]), .tx_fifo_empty(txe0), .tx_fifo_ren(epop0),
        .rx_fifo_data(erx0), .rx_fifo_full(rxf0), .rx_fifo_wen(epush0),
        .gpio_pin_in(uio_in[0]), .gpio_pin(), .gpio_pindir(), .sideset_pin(), .gpio_pads_in_hi(uio_in[3:1]),
        .gpio_pads_out(pout0), .gpio_pads_oe(poe0), .gpio_pin_written(pwrit0),
        .irq_ext_clear(iclr0), .irq_flags(iflags0),
        .irq_set_pulse(irq_pulse0), .irq_ext_set(sync_irq_en ? irq_pulse1 : 4'd0),
        .mode_flags(umode0),
        .obs_tick(tick0), .obs_commit(cmt0), .obs_armed(armed0), .obs_frame_active(fact0), .obs_frame_accept(facc0),
        .obs_rx_accept(racc0), .obs_descriptor_mode(dmode0), .obs_tx_starve(tstrv0), .obs_rx_overflow(rxovf0),
        .obs_stalls(stalls0), .obs_pc(pc0), .obs_instr(instr0), .obs_gpio_in(psync0)
    );

    sequencer_phase3_12 #(.IMEM_DEPTH(5), .JTAG_TMS_ENABLE(1)) u_engine1 (
        .clk(clk), .rst_n(reset_n),
        .csr_valid(wr1 && native_sel && cfg_ok1), .csr_ready(csrrdy1), .csr_error(csrerr1),
        .csr_address(native_addr), .csr_read_address(native_addr), .csr_wdata(wd), .csr_rdata(csrrd1),
        .imem_valid(wr1 && imem_sel && cfg_ok1), .imem_ready(imemrdy1), .imem_address(addr[4:0]),
        .imem_wdata(wd), .imem_rdata(imemrd1), .engine_restart(restart1), .engine_restart_ready(rstrdy1),
        .desc_valid(desc_valid1), .desc_ready(descdy1), .desc_length(desc1[0]), .desc_crc_start(desc1[1]),
        .desc_crc_end(desc1[2]), .desc_stuff_end(desc1[3]), .desc_encode_end(desc1[4]), .desc_append_start(desc1[5]),
        .rx_start(hx1), .rx_start_ready(rxstrdy1), .frame_busy(frmbsy1), .frame_fault(frmflt1),
        .frame_result_valid(resv1), .frame_result_ready(ack1), .frame_result_status(rstat1),
        .frame_result_bits(rbits1), .frame_result_crc(rcrc1), .rx_fifo_last(rxlast1), .rx_fifo_valid_bits(rxbits1),
        .seq_start(start1), .seq_en(eng_en1), .wrap_bottom(5'd0), .wrap_top(5'd31),
        .out_pin_idx(2'd0), .in_pin_idx(2'd0), .sideset_pin_b0(1'b1), .sideset_pin_b1(1'b0),
        .gpio_output_mask(bmask1), .phy_error_clear(hp1 | iphy1), .phy_error(phyerr1), .config_fault(cfgflt1),
        .tx_fifo_data(txh1[7:0]), .tx_fifo_data_hi(txh1[31:8]), .tx_fifo_empty(txe1), .tx_fifo_ren(epop1),
        .rx_fifo_data(erx1), .rx_fifo_full(rxf1), .rx_fifo_wen(epush1),
        .gpio_pin_in(uio_in[4]), .gpio_pin(), .gpio_pindir(), .sideset_pin(), .gpio_pads_in_hi(uio_in[7:5]),
        .gpio_pads_out(pout1), .gpio_pads_oe(poe1), .gpio_pin_written(pwrit1),
        .irq_ext_clear(iclr1), .irq_flags(iflags1),
        .irq_set_pulse(irq_pulse1), .irq_ext_set(sync_irq_en ? irq_pulse0 : 4'd0),
        .mode_flags(umode1),
        .obs_tick(tick1), .obs_commit(cmt1), .obs_armed(armed1), .obs_frame_active(fact1), .obs_frame_accept(facc1),
        .obs_rx_accept(racc1), .obs_descriptor_mode(dmode1), .obs_tx_starve(tstrv1), .obs_rx_overflow(rxovf1),
        .obs_stalls(stalls1), .obs_pc(pc1), .obs_instr(instr1), .obs_gpio_in(psync1)
    );

    // Dual IRQ controllers + shared Logic Analyzer
    wire irq_wr_allow0 = !(addr == 7'h24 && recbsy0);
    wire irq_wr_allow1 = !(addr == 7'h24 && recbsy1);
    wire [15:0] irq_la_rdata;
    wire irq_la_csr_ready, irq_la_csr_err;
    reg irq_rd_p1, irq_rd_p2, irq_wr_pending;

    irq_la_dual #(.LA_DEPTH(4), .LA_PTR_W(2), .ENABLE_HOLDOFF(0), .RX_ROLLBACK_EN(1)) u_irq_la (
        .clk(clk), .rst_n(reset_n),
        .csr_sel(irq_la_sel), .csr_eng(bus_eng), .csr_addr(addr[4:0]),
        .csr_wr_en(wr), .csr_wr_allow0(irq_wr_allow0), .csr_wr_allow1(irq_wr_allow1),
        .csr_rd_en(rd), .csr_wdata(wd),
        .csr_rdata(irq_la_rdata), .csr_ready(irq_la_csr_ready), .csr_err(irq_la_csr_err),
        .la_hi_done(rd_done && addr == 7'h37), .la_eng_sel(la_eng_sel),
        // E0
        .irq_flags0(iflags0), .irq_ext_clear0(iclr0), .phy_error0(phyerr0), .phy_error_clear0(iphy0),
        .config_fault0(cfgflt0), .frame_fault0(frmflt0), .instr_commit0(cmt0),
        .frame_active0(fact0), .frame_busy0(frmbsy0),
        .frame_result_valid0(resv0), .frame_result_status0(rstat0), .frame_result_bits0(rbits0),
        .engine_restart_ready0(rstrdy0), .run_armed0(armed0), .engine_tick0(tick0),
        .stall_flags0(stalls0), .host_seq_en0(host_en0), .seq_en_gated0(eng_en0),
        .recovery_busy0(recbsy0), .recovery_hold0(rechold0), .result_action0(ract0),
        .rec_cmd_valid0(recv0), .rec_cmd_opcode0(reco0), .rec_cmd_flush_mask0(recm0), .rec_cmd_grant0(rgrant0),
        .tx_fifo_count0(txc0), .rx_fifo_count0(rxc0), .tx_underrun0(tstrv0), .rx_overflow0(rxovf0 | rx_stall_ev0),
        .host_tx_push_full0(ev_valid0 && ev_code0 == 3'd5), .host_rx_pop_empty0(ev_valid0 && ev_code0 == 3'd6),
        .bridge_err_pulse0(ev_valid0), .bridge_err_code0(ev_code0),
        .gpio_in0(psync0), .gpio_out0(uio_out[3:0]), .gpio_oe0(uio_oe[3:0]),
        .desc_accepted0(facc0), .fifo_tx_pop0(epop0 && !txe0), .fifo_rx_push0(epush0 && !rxf0),
        .pc0(pc0), .instr0(instr0), .irq_out0(irq0_out),
        // E1
        .irq_flags1(iflags1), .irq_ext_clear1(iclr1), .phy_error1(phyerr1), .phy_error_clear1(iphy1),
        .config_fault1(cfgflt1), .frame_fault1(frmflt1), .instr_commit1(cmt1),
        .frame_active1(fact1), .frame_busy1(frmbsy1),
        .frame_result_valid1(resv1), .frame_result_status1(rstat1), .frame_result_bits1(rbits1),
        .engine_restart_ready1(rstrdy1), .run_armed1(armed1), .engine_tick1(tick1),
        .stall_flags1(stalls1), .host_seq_en1(host_en1), .seq_en_gated1(eng_en1),
        .recovery_busy1(recbsy1), .recovery_hold1(rechold1), .result_action1(ract1),
        .rec_cmd_valid1(recv1), .rec_cmd_opcode1(reco1), .rec_cmd_flush_mask1(recm1), .rec_cmd_grant1(rgrant1),
        .tx_fifo_count1(txc1), .rx_fifo_count1(rxc1), .tx_underrun1(tstrv1), .rx_overflow1(rxovf1 | rx_stall_ev1),
        .host_tx_push_full1(ev_valid1 && ev_code1 == 3'd5), .host_rx_pop_empty1(ev_valid1 && ev_code1 == 3'd6),
        .bridge_err_pulse1(ev_valid1), .bridge_err_code1(ev_code1),
        .gpio_in1(psync1), .gpio_out1(uio_out[7:4]), .gpio_oe1(uio_oe[7:4]),
        .desc_accepted1(facc1), .fifo_tx_pop1(epop1 && !txe1), .fifo_rx_push1(epush1 && !rxf1),
        .pc1(pc1), .instr1(instr1), .irq_out1(irq1_out),
        .la_trig_out(la_trig_out)
    );

    // -------------------------------------------------------------------------
    // Readback (per-engine comb -> 2-cycle pipelined stage for 40 MHz timing)
    // -------------------------------------------------------------------------
    reg [15:0] rv0, rv1, rv_g;
    reg [2:0]  re0, re1, re_g;
    reg        rxh0_hold, rxh1_hold;

    always @* begin
        rv0 = 0; re0 = 0; rxh0_hold = 0;
        if (imem_sel) begin if (!imemrdy0) re0 = 4; else rv0 = imemrd0; end
        else if (native_sel) rv0 = csrrd0;
        else if (desc_sel) begin
            case (addr[2:0])
                6: rv0=desc0[0]; 7: rv0=desc0[1]; 0: rv0=desc0[2];
                1: rv0=desc0[3]; 2: rv0=desc0[4]; 3: rv0=desc0[5];
                default: rv0=0;
            endcase
        end else if (!irq_la_sel && !global_sel) begin
            case (addr)
                7'h40, 7'h41, 7'h42: begin
                    if (rxe0) begin if (rxc0==0) re0 = 3'd6; else rxh0_hold = 1; end
                    else if ((fixed_burst && fixed_rx_part0==0) || (!fixed_burst && addr==7'h40)) rv0 = rxh0[15:0];
                    else if ((fixed_burst && fixed_rx_part0==1) || (!fixed_burst && addr==7'h41)) rv0 = rxh0[31:16];
                    else rv0 = {9'b0, rxh0[38:32]};
                end
                7'h47: rv0 = {3'd0, rx_stalled0, rx_fsvc0, rx_fcap0, rxcf0, rxib0, (USE_SRAM!=0), rxp0, tx_hi_v0, tx_lo_v0, rxf0, txe0, rxe0, txf0};
                7'h48: rv0 = {14'd0, atomic_rx0, host_en0};
                7'h49: rv0 = {rechold0, recbsy0, eng_en0, armed0, rxe0, txf0, frmflt0, frmbsy0, resv0, rxstrdy0, !desc_valid0, rstrdy0, imemrdy0, csrrdy0, cfgflt0, phyerr0};
                7'h4a: rv0 = {8'd0, odmask0, bmask0};
                7'h4b: rv0 = {7'd0, txc0};
                7'h4c: rv0 = {7'd0, rxc0};
                7'h4d: rv0 = {13'd0, last_err0};
                7'h6c: rv0 = {resv0, 9'd0, rstat0};
                7'h6d: rv0 = rbits0;
                7'h6e: rv0 = rcrc0[15:0];
                7'h6f: rv0 = rcrc0[31:16];
                default: re0 = 2;
            endcase
        end
    end

    always @* begin
        rv1 = 0; re1 = 0; rxh1_hold = 0;
        if (imem_sel) begin if (!imemrdy1) re1 = 4; else rv1 = imemrd1; end
        else if (native_sel) rv1 = csrrd1;
        else if (desc_sel) begin
            case (addr[2:0])
                6: rv1=desc1[0]; 7: rv1=desc1[1]; 0: rv1=desc1[2];
                1: rv1=desc1[3]; 2: rv1=desc1[4]; 3: rv1=desc1[5];
                default: rv1=0;
            endcase
        end else if (!irq_la_sel && !global_sel) begin
            case (addr)
                7'h40, 7'h41, 7'h42: begin
                    if (rxe1) begin if (rxc1==0) re1 = 3'd6; else rxh1_hold = 1; end
                    else if ((fixed_burst && fixed_rx_part1==0) || (!fixed_burst && addr==7'h40)) rv1 = rxh1[15:0];
                    else if ((fixed_burst && fixed_rx_part1==1) || (!fixed_burst && addr==7'h41)) rv1 = rxh1[31:16];
                    else rv1 = {9'b0, rxh1[38:32]};
                end
                7'h47: rv1 = {3'd0, rx_stalled1, rx_fsvc1, rx_fcap1, rxcf1, rxib1, (USE_SRAM!=0), rxp1, tx_hi_v1, tx_lo_v1, rxf1, txe1, rxe1, txf1};
                7'h48: rv1 = {14'd0, atomic_rx1, host_en1};
                7'h49: rv1 = {rechold1, recbsy1, eng_en1, armed1, rxe1, txf1, frmflt1, frmbsy1, resv1, rxstrdy1, !desc_valid1, rstrdy1, imemrdy1, csrrdy1, cfgflt1, phyerr1};
                7'h4a: rv1 = {8'd0, odmask1, bmask1};
                7'h4b: rv1 = {7'd0, txc1};
                7'h4c: rv1 = {7'd0, rxc1};
                7'h4d: rv1 = {13'd0, last_err1};
                7'h6c: rv1 = {resv1, 9'd0, rstat1};
                7'h6d: rv1 = rbits1;
                7'h6e: rv1 = rcrc1[15:0];
                7'h6f: rv1 = rcrc1[31:16];
                default: re1 = 2;
            endcase
        end
    end

    always @* begin
        rv_g = 0; re_g = 0;
        case (addr)
            7'h4f: rv_g = 16'h0402;
            7'h72: rv_g = {11'd0, la_eng_sel, 1'b0, sync_irq_en, irq1_out, irq0_out};
            default: re_g = 2;
        endcase
    end

    // Write error decode
    reg [2:0] we0, we1, we_g;
    always @* begin
        we0 = 0;
        if (imem_sel || native_sel) begin
            if (!cfg_ok0) we0 = 4; else if (native_sel && csrerr0) we0 = 2;
        end else if (desc_sel) begin
            if (desc_valid0 || recbsy0 || rechold0) we0 = 1;
        end else if (irq_sel) begin
            if (!irq_wr_allow0) we0 = 1;
        end else case (addr)
            7'h43: if (wd!=1) we0=2; else if (rxe0) we0=(rxc0==0)?3'd6:3'd1;
            7'h44, 7'h45: if (!txok0) we0=1; else if (fixed_burst && fixed_tx_half0 && txf0) we0=5;
            7'h46: if (wd!=1) we0=2; else if (!txok0) we0=1; else if (!(tx_lo_v0 && tx_hi_v0)) we0=3; else if (txf0) we0=5;
            7'h48: if (|wd[15:2]) we0=2; else if ((wd[1]!=atomic_rx0 && !cfg_ok0) || (wd[0] && !host_en0 && (recbsy0 || rechold0 || frmflt0 || cfgflt0))) we0=4;
            7'h4a: if (|wd[15:8] || !cfg_ok0) we0=4;
            7'h4d: if (wd!=1) we0=2;
            7'h4e: if (!hexec0) we0=4;
            default: we0=2;
        endcase
    end
    always @* begin
        we1 = 0;
        if (imem_sel || native_sel) begin
            if (!cfg_ok1) we1 = 4; else if (native_sel && csrerr1) we1 = 2;
        end else if (desc_sel) begin
            if (desc_valid1 || recbsy1 || rechold1) we1 = 1;
        end else if (irq_sel) begin
            if (!irq_wr_allow1) we1 = 1;
        end else case (addr)
            7'h43: if (wd!=1) we1=2; else if (rxe1) we1=(rxc1==0)?3'd6:3'd1;
            7'h44, 7'h45: if (!txok1) we1=1; else if (fixed_burst && fixed_tx_half1 && txf1) we1=5;
            7'h46: if (wd!=1) we1=2; else if (!txok1) we1=1; else if (!(tx_lo_v1 && tx_hi_v1)) we1=3; else if (txf1) we1=5;
            7'h48: if (|wd[15:2]) we1=2; else if ((wd[1]!=atomic_rx1 && !cfg_ok1) || (wd[0] && !host_en1 && (recbsy1 || rechold1 || frmflt1 || cfgflt1))) we1=4;
            7'h4a: if (|wd[15:8] || !cfg_ok1) we1=4;
            7'h4d: if (wd!=1) we1=2;
            7'h4e: if (!hexec1) we1=4;
            default: we1=2;
        endcase
    end
    always @* begin
        we_g = 0;
        case (addr)
            7'h72: if (wd[15:5]!=0 || wd[3] || wd[1:0]==2'b11) we_g = 2;
            default: we_g = 2; // 0x4F read-only, everything else unmapped
        endcase
    end

    wire [2:0] wr_err_mux = global_sel ? we_g : la_sel ? 3'd0 : (bus_eng ? we1 : we0);
    wire [2:0] rd_err_mux = global_sel ? re_g : irq_la_sel ? 3'd0 : (bus_eng ? re1 : re0);
    wire       rx_hold    = !global_sel && !irq_la_sel && (bus_eng ? rxh1_hold : rxh0_hold);
    wire       cur_flush_r = bus_eng ? flush_r1 : flush_r0;

    // 2-cycle pipelined readback stage
    reg rx_rd_wait;
    reg [15:0] rd_stage_val;
    reg rd_stage_valid;
    wire rd_go = (rd || rx_rd_wait) && !frame_end && !spi_err;

    wire partial0 = frame_end && !bus_eng && fixed_burst && ((addr==7'h44 && fixed_tx_half0) || (addr==7'h40 && fixed_rx_part0!=0));
    wire partial1 = frame_end &&  bus_eng && fixed_burst && ((addr==7'h44 && fixed_tx_half1) || (addr==7'h40 && fixed_rx_part1!=0));
    wire [2:0] new_err0 = (spi_err && !bus_eng) ? spi_code :
        (wr0 && we0!=0) ? we0 :
        (wr && addr==7'h72 && !bus_eng && we_g!=0) ? we_g :
        (rd_go && !bus_eng && !irq_la_sel && rd_err_mux!=0) ? rd_err_mux :
        (irq_wr_pending && !bus_eng && irq_la_csr_err) ? 3'd2 :
        (partial0 && !frame_bus_fail0) ? 3'd3 : 3'd0;
    wire [2:0] new_err1 = (spi_err && bus_eng) ? spi_code :
        (wr1 && we1!=0) ? we1 :
        (wr && addr==7'h72 && bus_eng && we_g!=0) ? we_g :
        (rd_go && bus_eng && !irq_la_sel && rd_err_mux!=0) ? rd_err_mux :
        (irq_wr_pending && bus_eng && irq_la_csr_err) ? 3'd2 :
        (partial1 && !frame_bus_fail1) ? 3'd3 : 3'd0;

    always @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            sync_irq_en <= 0; la_eng_sel <= 0;
            host_en0 <= 0; atomic_rx0 <= 0; bmask0 <= 0; odmask0 <= 0; desc_valid0 <= 0;
            host_en1 <= 0; atomic_rx1 <= 0; bmask1 <= 0; odmask1 <= 0; desc_valid1 <= 0;
            tx_lo_v0 <= 0; tx_hi_v0 <= 0;
            tx_lo_v1 <= 0; tx_hi_v1 <= 0;
            fixed_tx_half0 <= 0; fixed_rx_part0 <= 0; frame_bus_fail0 <= 0;
            fixed_tx_half1 <= 0; fixed_rx_part1 <= 0; frame_bus_fail1 <= 0;
            last_err0 <= 0; ev_valid0 <= 0; ev_code0 <= 0;
            last_err1 <= 0; ev_valid1 <= 0; ev_code1 <= 0;
            rvalid <= 0; bus_err <= 0; rx_rd_wait <= 0;
            rd_stage_valid <= 0;
            irq_rd_p1 <= 0; irq_rd_p2 <= 0; irq_wr_pending <= 0;
        end else begin
            // Stage 1 -> Stage 2 readback pipeline
            rvalid <= 0;
            rd_stage_valid <= 0;
            irq_rd_p1 <= rd && irq_la_sel;
            irq_rd_p2 <= irq_rd_p1;
            irq_wr_pending <= wr && (la_sel || (irq_sel && (bus_eng ? irq_wr_allow1 : irq_wr_allow0)));

            bus_err <= (wr && wr_err_mux != 0) || (rd_go && rd_err_mux != 0) || (irq_wr_pending && irq_la_csr_err);
            rx_rd_wait <= rd_go && rx_hold && !cur_flush_r;

            if (rd_go && !irq_la_sel && rd_err_mux == 0 && !rx_hold && !(rx_rd_wait && cur_flush_r)) begin
                rd_stage_valid <= 1'b1;
            end
            if (rd_stage_valid && !frame_end && !spi_err) begin
                rvalid <= 1'b1;
            end else if (irq_rd_p2 && !frame_end && !spi_err) begin
                rvalid <= 1'b1;
            end

            // Error latches
            ev_valid0 <= new_err0 != 0; ev_code0 <= new_err0;
            ev_valid1 <= new_err1 != 0; ev_code1 <= new_err1;
            if (wr0 && addr == 7'h4d && wd == 1) last_err0 <= 0;
            if (new_err0 != 0) last_err0 <= new_err0;
            if (wr1 && addr == 7'h4d && wd == 1) last_err1 <= 0;
            if (new_err1 != 0) last_err1 <= new_err1;

            // Global control register (0x72)
            if (g_wr_72_ok) begin
                sync_irq_en <= wd[2];
                la_eng_sel  <= wd[4];
            end
            if (sync_stop) begin host_en0 <= 0; host_en1 <= 0; end

            // Engine 0 descriptors & registers
            if (desc_valid0 && descdy0) desc_valid0 <= 0;
            if (restart0) desc_valid0 <= 0; else if (hd0) desc_valid0 <= 1;
            if (wr0 && we0 == 0) begin
                case (addr)
                    7'h48: begin host_en0 <= wd[0]; atomic_rx0 <= wd[1]; end
                    7'h4a: begin bmask0 <= wd[3:0]; odmask0 <= wd[7:4]; end
                    7'h44: if (fixed_burst) begin
                        fixed_tx_half0 <= !fixed_tx_half0;
                        tx_lo_v0 <= 0; tx_hi_v0 <= 0;
                    end else begin tx_lo_v0 <= 1; end
                    7'h45: begin tx_hi_v0 <= 1; end
                    default: begin end
                endcase
            end
            if (rd_done && !bus_eng && fixed_burst && addr == 7'h40)
                fixed_rx_part0 <= (fixed_rx_part0 == 2) ? 0 : fixed_rx_part0 + 1'b1;
            if (txm0 || flush_t0 || restart0) begin tx_lo_v0 <= 0; tx_hi_v0 <= 0; end
            if (bus_err || spi_err) begin
                if (!bus_eng) frame_bus_fail0 <= 1;
                else frame_bus_fail1 <= 1;
            end

            // Engine 1 descriptors & registers
            if (desc_valid1 && descdy1) desc_valid1 <= 0;
            if (restart1) desc_valid1 <= 0; else if (hd1) desc_valid1 <= 1;
            if (wr1 && we1 == 0) begin
                case (addr)
                    7'h48: begin host_en1 <= wd[0]; atomic_rx1 <= wd[1]; end
                    7'h4a: begin bmask1 <= wd[3:0]; odmask1 <= wd[7:4]; end
                    7'h44: if (fixed_burst) begin
                        fixed_tx_half1 <= !fixed_tx_half1;
                        tx_lo_v1 <= 0; tx_hi_v1 <= 0;
                    end else begin tx_lo_v1 <= 1; end
                    7'h45: begin tx_hi_v1 <= 1; end
                    default: begin end
                endcase
            end
            if (rd_done && bus_eng && fixed_burst && addr == 7'h40)
                fixed_rx_part1 <= (fixed_rx_part1 == 2) ? 0 : fixed_rx_part1 + 1'b1;
            if (txm1 || flush_t1 || restart1) begin tx_lo_v1 <= 0; tx_hi_v1 <= 0; end

            if (frame_end) begin
                if (!bus_eng) begin
                    frame_bus_fail0 <= 0; fixed_tx_half0 <= 0; fixed_rx_part0 <= 0;
                    if (partial0 || spi_err) begin tx_lo_v0 <= 0; tx_hi_v0 <= 0; end
                end else begin
                    frame_bus_fail1 <= 0; fixed_tx_half1 <= 0; fixed_rx_part1 <= 0;
                    if (partial1 || spi_err) begin tx_lo_v1 <= 0; tx_hi_v1 <= 0; end
                end
            end
        end
    end

    // Clock-gated descriptor, TX staging, and readback registers
    genvar di;
    generate
        for (di = 0; di < 6; di = di + 1) begin : g_desc_cg
            wire g_d0, g_d1;
            wire [6:0] d_addr = 7'h66 + di[6:0];
            cg_cell u_cg_d0 (.clk(clk), .en(wr0 && we0 == 0 && addr == d_addr), .gclk(g_d0));
            cg_cell u_cg_d1 (.clk(clk), .en(wr1 && we1 == 0 && addr == d_addr), .gclk(g_d1));
            always @(posedge g_d0 or negedge reset_n) if (!reset_n) desc0[di] <= 16'd0; else desc0[di] <= wd;
            always @(posedge g_d1 or negedge reset_n) if (!reset_n) desc1[di] <= 16'd0; else desc1[di] <= wd;
        end
    endgenerate
    wire g_txl0, g_txh0, g_txl1, g_txh1, g_rds, g_rd;
    wire rds_en = rd_go && !irq_la_sel && rd_err_mux == 0 && !rx_hold && !(rx_rd_wait && cur_flush_r);
    wire rd_en  = (rd_stage_valid || irq_rd_p2) && !frame_end && !spi_err;
    cg_cell u_cg_txl0 (.clk(clk), .en(wr0 && we0 == 0 && addr == 7'h44 && (!fixed_burst || !fixed_tx_half0)), .gclk(g_txl0));
    cg_cell u_cg_txh0 (.clk(clk), .en(wr0 && we0 == 0 && addr == 7'h45), .gclk(g_txh0));
    cg_cell u_cg_txl1 (.clk(clk), .en(wr1 && we1 == 0 && addr == 7'h44 && (!fixed_burst || !fixed_tx_half1)), .gclk(g_txl1));
    cg_cell u_cg_txh1 (.clk(clk), .en(wr1 && we1 == 0 && addr == 7'h45), .gclk(g_txh1));
    cg_cell u_cg_rds  (.clk(clk), .en(rds_en), .gclk(g_rds));
    cg_cell u_cg_rd   (.clk(clk), .en(rd_en),  .gclk(g_rd));
    always @(posedge g_txl0 or negedge reset_n) if (!reset_n) tx_lo0 <= 16'd0; else tx_lo0 <= wd;
    always @(posedge g_txh0 or negedge reset_n) if (!reset_n) tx_hi0 <= 16'd0; else tx_hi0 <= wd;
    always @(posedge g_txl1 or negedge reset_n) if (!reset_n) tx_lo1 <= 16'd0; else tx_lo1 <= wd;
    always @(posedge g_txh1 or negedge reset_n) if (!reset_n) tx_hi1 <= 16'd0; else tx_hi1 <= wd;
    always @(posedge g_rds  or negedge reset_n) if (!reset_n) rd_stage_val <= 16'd0; else rd_stage_val <= global_sel ? rv_g : (bus_eng ? rv1 : rv0);
    always @(posedge g_rd   or negedge reset_n) if (!reset_n) rdata <= 16'd0; else rdata <= rd_stage_valid ? rd_stage_val : irq_la_rdata;

    wire _unused = &{1'b0, ui_in[7], umode0, umode1, dmode0, dmode1,
                     irq_la_csr_ready, ract0, ract1, mem_en, mem_we, mem_addr, mem_wdata};
endmodule
`default_nettype wire
