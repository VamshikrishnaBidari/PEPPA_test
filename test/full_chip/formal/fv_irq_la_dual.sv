`default_nettype none
module fv_irq_la_dual (
    input wire        clk, rst_n,
    input wire        iso_mode, // anyconst: 0=isolate E0 from E1, 1=isolate E1 from E0
    input wire        csr_sel, csr_eng, csr_wr_en, csr_wr_allow0, csr_wr_allow1, csr_rd_en,
    input wire [4:0]  csr_addr,
    input wire [15:0] csr_wdata,
    input wire        la_hi_done, la_eng_sel,
    // Engine 0 inputs
    input wire [7:0]  irq_flags0, stall_flags0,
    input wire        phy_error0, config_fault0, frame_fault0, instr_commit0, frame_active0, frame_busy0,
    input wire        frame_result_valid0, engine_restart_ready0, run_armed0, engine_tick0, host_seq_en0,
    input wire [5:0]  frame_result_status0,
    input wire [15:0] frame_result_bits0, instr0,
    input wire        rec_cmd_grant0, tx_underrun0, rx_overflow0, host_tx_push_full0, host_rx_pop_empty0,
    input wire        bridge_err_pulse0, desc_accepted0, fifo_tx_pop0, fifo_rx_push0,
    input wire [8:0]  tx_fifo_count0, rx_fifo_count0,
    input wire [2:0]  bridge_err_code0,
    input wire [3:0]  gpio_in0, gpio_out0, gpio_oe0,
    input wire [4:0]  pc0,
    // Engine 1 inputs
    input wire [7:0]  irq_flags1, stall_flags1,
    input wire        phy_error1, config_fault1, frame_fault1, instr_commit1, frame_active1, frame_busy1,
    input wire        frame_result_valid1, engine_restart_ready1, run_armed1, engine_tick1, host_seq_en1,
    input wire [5:0]  frame_result_status1,
    input wire [15:0] frame_result_bits1, instr1,
    input wire        rec_cmd_grant1, tx_underrun1, rx_overflow1, host_tx_push_full1, host_rx_pop_empty1,
    input wire        bridge_err_pulse1, desc_accepted1, fifo_tx_pop1, fifo_rx_push1,
    input wire [8:0]  tx_fifo_count1, rx_fifo_count1,
    input wire [2:0]  bridge_err_code1,
    input wire [3:0]  gpio_in1, gpio_out1, gpio_oe1,
    input wire [4:0]  pc1
);
    wire [15:0] csr_rdata;
    wire        csr_ready, csr_err, la_trig_out;
    wire [7:0]  irq_ext_clear0, irq_ext_clear1;
    wire        phy_error_clear0, phy_error_clear1, seq_en_gated0, seq_en_gated1;
    wire        recovery_busy0, recovery_hold0, recovery_busy1, recovery_hold1;
    wire [1:0]  result_action0, result_action1, rec_cmd_flush_mask0, rec_cmd_flush_mask1;
    wire        rec_cmd_valid0, rec_cmd_valid1, irq_out0, irq_out1;
    wire [2:0]  rec_cmd_opcode0, rec_cmd_opcode1;

    irq_la_dual #(.LA_DEPTH(4), .LA_PTR_W(2), .ENABLE_HOLDOFF(0), .RX_ROLLBACK_EN(1)) dut (
        .clk(clk), .rst_n(rst_n),
        .csr_sel(csr_sel), .csr_eng(csr_eng), .csr_addr(csr_addr),
        .csr_wr_en(csr_wr_en), .csr_wr_allow0(csr_wr_allow0), .csr_wr_allow1(csr_wr_allow1),
        .csr_rd_en(csr_rd_en), .csr_wdata(csr_wdata),
        .csr_rdata(csr_rdata), .csr_ready(csr_ready), .csr_err(csr_err),
        .la_hi_done(la_hi_done), .la_eng_sel(la_eng_sel),
        .irq_flags0(irq_flags0), .irq_ext_clear0(irq_ext_clear0),
        .phy_error0(phy_error0), .phy_error_clear0(phy_error_clear0),
        .config_fault0(config_fault0), .frame_fault0(frame_fault0), .instr_commit0(instr_commit0),
        .frame_active0(frame_active0), .frame_busy0(frame_busy0),
        .frame_result_valid0(frame_result_valid0), .frame_result_status0(frame_result_status0),
        .frame_result_bits0(frame_result_bits0), .engine_restart_ready0(engine_restart_ready0),
        .run_armed0(run_armed0), .engine_tick0(engine_tick0), .stall_flags0(stall_flags0),
        .host_seq_en0(host_seq_en0), .seq_en_gated0(seq_en_gated0),
        .recovery_busy0(recovery_busy0), .recovery_hold0(recovery_hold0),
        .result_action0(result_action0), .rec_cmd_valid0(rec_cmd_valid0),
        .rec_cmd_opcode0(rec_cmd_opcode0), .rec_cmd_flush_mask0(rec_cmd_flush_mask0),
        .rec_cmd_grant0(rec_cmd_grant0), .tx_fifo_count0(tx_fifo_count0), .rx_fifo_count0(rx_fifo_count0),
        .tx_underrun0(tx_underrun0), .rx_overflow0(rx_overflow0),
        .host_tx_push_full0(host_tx_push_full0), .host_rx_pop_empty0(host_rx_pop_empty0),
        .bridge_err_pulse0(bridge_err_pulse0), .bridge_err_code0(bridge_err_code0),
        .gpio_in0(gpio_in0), .gpio_out0(gpio_out0), .gpio_oe0(gpio_oe0),
        .desc_accepted0(desc_accepted0), .fifo_tx_pop0(fifo_tx_pop0), .fifo_rx_push0(fifo_rx_push0),
        .pc0(pc0), .instr0(instr0), .irq_out0(irq_out0),
        .irq_flags1(irq_flags1), .irq_ext_clear1(irq_ext_clear1),
        .phy_error1(phy_error1), .phy_error_clear1(phy_error_clear1),
        .config_fault1(config_fault1), .frame_fault1(frame_fault1), .instr_commit1(instr_commit1),
        .frame_active1(frame_active1), .frame_busy1(frame_busy1),
        .frame_result_valid1(frame_result_valid1), .frame_result_status1(frame_result_status1),
        .frame_result_bits1(frame_result_bits1), .engine_restart_ready1(engine_restart_ready1),
        .run_armed1(run_armed1), .engine_tick1(engine_tick1), .stall_flags1(stall_flags1),
        .host_seq_en1(host_seq_en1), .seq_en_gated1(seq_en_gated1),
        .recovery_busy1(recovery_busy1), .recovery_hold1(recovery_hold1),
        .result_action1(result_action1), .rec_cmd_valid1(rec_cmd_valid1),
        .rec_cmd_opcode1(rec_cmd_opcode1), .rec_cmd_flush_mask1(rec_cmd_flush_mask1),
        .rec_cmd_grant1(rec_cmd_grant1), .tx_fifo_count1(tx_fifo_count1), .rx_fifo_count1(rx_fifo_count1),
        .tx_underrun1(tx_underrun1), .rx_overflow1(rx_overflow1),
        .host_tx_push_full1(host_tx_push_full1), .host_rx_pop_empty1(host_rx_pop_empty1),
        .bridge_err_pulse1(bridge_err_pulse1), .bridge_err_code1(bridge_err_code1),
        .gpio_in1(gpio_in1), .gpio_out1(gpio_out1), .gpio_oe1(gpio_oe1),
        .desc_accepted1(desc_accepted1), .fifo_tx_pop1(fifo_tx_pop1), .fifo_rx_push1(fifo_rx_push1),
        .pc1(pc1), .instr1(instr1), .irq_out1(irq_out1),
        .la_trig_out(la_trig_out)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n);
            if (clk) assume($stable(rst_n) && $stable(csr_sel) && $stable(csr_eng) && $stable(csr_addr) &&
                            $stable(csr_wr_en) && $stable(csr_rd_en) && $stable(csr_wdata) &&
                            $stable(csr_wr_allow0) && $stable(csr_wr_allow1) && $stable(la_eng_sel));
        end
    end

    // Track whether Engine 0 or Engine 1 has ever been touched since reset
    reg e0_quiet, e1_quiet;
    wire e0_act = (csr_sel && !csr_addr[4] && !csr_eng && csr_wr_en) ||
                  (|irq_flags0) || phy_error0 || config_fault0 || frame_fault0 ||
                  frame_result_valid0 || run_armed0 || host_seq_en0 || tx_underrun0 ||
                  rx_overflow0 || host_tx_push_full0 || host_rx_pop_empty0 || bridge_err_pulse0;
    wire e1_act = (csr_sel && !csr_addr[4] && csr_eng && csr_wr_en) ||
                  (|irq_flags1) || phy_error1 || config_fault1 || frame_fault1 ||
                  frame_result_valid1 || run_armed1 || host_seq_en1 || tx_underrun1 ||
                  rx_overflow1 || host_tx_push_full1 || host_rx_pop_empty1 || bridge_err_pulse1;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            e0_quiet <= 1'b1;
            e1_quiet <= 1'b1;
        end else begin
            if (e0_act) e0_quiet <= 1'b0;
            if (e1_act) e1_quiet <= 1'b0;
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && rst_n) begin
            assert(csr_ready == 1'b1);
            // Complete bidirectional engine isolation:
            // Arbitrary faults, IRQs, recovery, and CSR writes on E1 NEVER alter untouched E0 (and vice versa)
            if (e0_quiet && !e0_act) begin
                assert(!irq_out0 && !recovery_busy0 && !recovery_hold0 && !rec_cmd_valid0);
                assert(irq_ext_clear0 == 8'd0 && !phy_error_clear0 && !seq_en_gated0);
            end
            if (e1_quiet && !e1_act) begin
                assert(!irq_out1 && !recovery_busy1 && !recovery_hold1 && !rec_cmd_valid1);
                assert(irq_ext_clear1 == 8'd0 && !phy_error_clear1 && !seq_en_gated1);
            end
            // Covers: simultaneous IRQs, simultaneous recovery, LA trigger on both engines
            cover(irq_out0 && irq_out1);
            cover(rec_cmd_valid0 && rec_cmd_valid1);
            cover(la_trig_out && !la_eng_sel);
            cover(la_trig_out && la_eng_sel);
        end
    end
endmodule
