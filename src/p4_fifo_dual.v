`timescale 1ns/1ps
`default_nettype none
// Dual-engine shared SRAM FIFO bridge (one RM_IHPSG13_1P_512x32_c2_bm_bist).
// Hard partition by mem_addr[8] = eng:
//   E0 (0x000..0x0FF): 128 TX words (0x000..0x07F), 64 RX entries (0x080..0x0BF DATA, 0x0C0..0x0FF META)
//   E1 (0x100..0x1FF): 128 TX words (0x100..0x17F), 64 RX entries (0x180..0x1BF DATA, 0x1C0..0x1FF META)
// USE_SRAM=0 uses dual 4-deep flop fallback.
module p4_fifo_dual #(parameter USE_SRAM=1) (
    input  wire        clk, rst_n,
    // Engine 0
    input  wire        flush_tx0, flush_rx0,
    input  wire        tx_push0, input wire [31:0] tx_wdata0,
    output wire        tx_full0, output wire [8:0] tx_count0,
    input  wire        tx_pop0,  output wire [31:0] tx_head0, output wire tx_empty0,
    input  wire        rx_push0, input wire [38:0] rx_wdata0,
    output wire        rx_full0, output wire [8:0] rx_count0,
    input  wire        rx_pop0,  output wire [38:0] rx_head0, output wire rx_empty0,
    input  wire        rx_mark0, rx_commit0, rx_rollback0, output wire rx_pending0,
    output wire        rx_capacity_full0, rx_input_busy0,
    // Engine 1
    input  wire        flush_tx1, flush_rx1,
    input  wire        tx_push1, input wire [31:0] tx_wdata1,
    output wire        tx_full1, output wire [8:0] tx_count1,
    input  wire        tx_pop1,  output wire [31:0] tx_head1, output wire tx_empty1,
    input  wire        rx_push1, input wire [38:0] rx_wdata1,
    output wire        rx_full1, output wire [8:0] rx_count1,
    input  wire        rx_pop1,  output wire [38:0] rx_head1, output wire rx_empty1,
    input  wire        rx_mark1, rx_commit1, rx_rollback1, output wire rx_pending1,
    output wire        rx_capacity_full1, rx_input_busy1,
    // Shared single-port SRAM interface
    output wire        mem_en, mem_we,
    output wire [8:0]  mem_addr,
    output wire [31:0] mem_wdata,
    input  wire [31:0] mem_rdata
);
    localparam TW = USE_SRAM ? 7 : 2; // 128 TX words per engine (SRAM) or 4 (flops)
    localparam RW = USE_SRAM ? 6 : 2; // 64 RX entries per engine (SRAM) or 4 (flops)

    reg [TW:0] tw0, tr0, tw1, tr1;
    reg [RW:0] rw0, rr0, pub0, rw1, rr1, pub1;
    reg marked0, marked1;

    assign tx_count0 = {{(8-TW){1'b0}}, (tw0 - tr0)};
    assign rx_count0 = {{(8-RW){1'b0}}, (pub0 - rr0)};
    assign tx_count1 = {{(8-TW){1'b0}}, (tw1 - tr1)};
    assign rx_count1 = {{(8-RW){1'b0}}, (pub1 - rr1)};
    assign rx_pending0 = marked0;
    assign rx_pending1 = marked1;

    wire t_busy0, r_busy0, t_busy1, r_busy1;
    assign tx_full0 = t_busy0 || (tw0 == {~tr0[TW], tr0[TW-1:0]});
    assign tx_full1 = t_busy1 || (tw1 == {~tr1[TW], tr1[TW-1:0]});
    assign rx_capacity_full0 = (rw0 == {~rr0[RW], rr0[RW-1:0]});
    assign rx_capacity_full1 = (rw1 == {~rr1[RW], rr1[RW-1:0]});
    assign rx_input_busy0 = r_busy0;
    assign rx_input_busy1 = r_busy1;
    assign rx_full0 = r_busy0 || rx_capacity_full0;
    assign rx_full1 = r_busy1 || rx_capacity_full1;

    wire rb0 = rx_rollback0 && marked0;
    wire rb1 = rx_rollback1 && marked1;
    wire tput0 = tx_push0 && !tx_full0 && !flush_tx0;
    wire tget0 = tx_pop0  && !tx_empty0 && !flush_tx0;
    wire rput0 = rx_push0 && !rx_full0 && !flush_rx0 && !rb0;
    wire rget0 = rx_pop0  && !rx_empty0 && !flush_rx0;
    wire [RW:0] rw_next0 = rw0 + {{RW{1'b0}}, rput0};

    wire tput1 = tx_push1 && !tx_full1 && !flush_tx1;
    wire tget1 = tx_pop1  && !tx_empty1 && !flush_tx1;
    wire rput1 = rx_push1 && !rx_full1 && !flush_rx1 && !rb1;
    wire rget1 = rx_pop1  && !rx_empty1 && !flush_rx1;
    wire [RW:0] rw_next1 = rw1 + {{RW{1'b0}}, rput1};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tw0 <= 0; tr0 <= 0; rw0 <= 0; rr0 <= 0; pub0 <= 0; marked0 <= 0;
            tw1 <= 0; tr1 <= 0; rw1 <= 0; rr1 <= 0; pub1 <= 0; marked1 <= 0;
        end else begin
            // E0 pointers
            if (flush_tx0) begin tw0 <= 0; tr0 <= 0; end
            else begin
                if (tput0) tw0 <= tw0 + 1'b1;
                if (tget0) tr0 <= tr0 + 1'b1;
            end
            if (flush_rx0) begin rw0 <= 0; rr0 <= 0; pub0 <= 0; marked0 <= 0; end
            else begin
                if (rget0) rr0 <= rr0 + 1'b1;
                if (rb0) begin rw0 <= pub0; marked0 <= 0; end
                else begin
                    rw0 <= rw_next0;
                    if (rx_commit0 || (!marked0 && !rx_mark0)) pub0 <= rw_next0;
                    if (rx_commit0) marked0 <= 0;
                    else if (rx_mark0) marked0 <= 1;
                end
            end
            // E1 pointers
            if (flush_tx1) begin tw1 <= 0; tr1 <= 0; end
            else begin
                if (tput1) tw1 <= tw1 + 1'b1;
                if (tget1) tr1 <= tr1 + 1'b1;
            end
            if (flush_rx1) begin rw1 <= 0; rr1 <= 0; pub1 <= 0; marked1 <= 0; end
            else begin
                if (rget1) rr1 <= rr1 + 1'b1;
                if (rb1) begin rw1 <= pub1; marked1 <= 0; end
                else begin
                    rw1 <= rw_next1;
                    if (rx_commit1 || (!marked1 && !rx_mark1)) pub1 <= rw_next1;
                    if (rx_commit1) marked1 <= 0;
                    else if (rx_mark1) marked1 <= 1;
                end
            end
        end
    end

    generate if (USE_SRAM == 0) begin : g_reg
        reg [31:0] tm0 [0:3], tm1 [0:3];
        reg [38:0] rm0 [0:3], rm1 [0:3];
        always @(posedge clk) begin
            if (tput0) tm0[tw0[1:0]] <= tx_wdata0;
            if (rput0) rm0[rw0[1:0]] <= rx_wdata0;
            if (tput1) tm1[tw1[1:0]] <= tx_wdata1;
            if (rput1) rm1[rw1[1:0]] <= rx_wdata1;
        end
        assign tx_head0 = tm0[tr0[1:0]];
        assign tx_empty0 = (tw0 == tr0);
        assign rx_head0 = rm0[rr0[1:0]];
        assign rx_empty0 = (pub0 == rr0);
        assign tx_head1 = tm1[tr1[1:0]];
        assign tx_empty1 = (tw1 == tr1);
        assign rx_head1 = rm1[rr1[1:0]];
        assign rx_empty1 = (pub1 == rr1);
        assign t_busy0 = 0; assign r_busy0 = 0;
        assign t_busy1 = 0; assign r_busy1 = 0;
        assign mem_en = 0; assign mem_we = 0;
        assign mem_addr = 0; assign mem_wdata = 0;
        wire _unused_r = &{1'b0, mem_rdata};
    end else begin : g_ram
        // Per-engine staging & 2-entry TX/RX prefetch queues
        reg [31:0] t_stage0, t_stage1;
        reg [38:0] r_stage0, r_stage1;
        reg [7:0]  tstore0, tfetch0, tstore1, tfetch1;
        reg [6:0]  rstore0, rfetch0, rstore1, rfetch1;
        reg t_wait0, r_wait0, w_meta0, r_meta0;
        reg t_wait1, r_wait1, w_meta1, r_meta1;
        assign t_busy0 = t_wait0;
        assign t_busy1 = t_wait1;
        wire discard0 = rb0 && (rw0 != pub0);
        wire discard1 = rb1 && (rw1 != pub1);

        reg [31:0] tfirst0, tsecond0, tfirst1, tsecond1;
        reg [1:0]  tfilled0, tfilled1;
        /* verilator lint_off MULTIDRIVEN */
        reg [38:0] rfirst0, rsecond0, rfirst1, rsecond1;
        /* verilator lint_on MULTIDRIVEN */
        reg [1:0]  rfilled0, rfilled1;

        // 1-cycle registered read-return router
        reg ret_valid, ret_eng, ret_is_tx, ret_is_meta;
        wire t_ret0      = ret_valid && !ret_eng &&  ret_is_tx;
        wire t_ret1      = ret_valid &&  ret_eng &&  ret_is_tx;
        wire r_data_ret0 = ret_valid && !ret_eng && !ret_is_tx && !ret_is_meta;
        wire r_meta_ret0 = ret_valid && !ret_eng && !ret_is_tx &&  ret_is_meta;
        wire r_data_ret1 = ret_valid &&  ret_eng && !ret_is_tx && !ret_is_meta;
        wire r_meta_ret1 = ret_valid &&  ret_eng && !ret_is_tx &&  ret_is_meta;

        wire [1:0] t_res0 = tfilled0 + {1'b0, t_ret0};
        wire [1:0] t_res1 = tfilled1 + {1'b0, t_ret1};
        wire [1:0] r_res0 = rfilled0 + {1'b0, r_meta_ret0};
        wire [1:0] r_res1 = rfilled1 + {1'b0, r_meta_ret1};

        assign tx_head0  = tfirst0;  assign tx_empty0 = (tfilled0 == 0);
        assign rx_head0  = rfirst0;  assign rx_empty0 = (rfilled0 == 0);
        assign tx_head1  = tfirst1;  assign tx_empty1 = (tfilled1 == 0);
        assign rx_head1  = rfirst1;  assign rx_empty1 = (rfilled1 == 0);

        // Client request signals
        wire want_tf0 = !flush_tx0 && (tfetch0 != tstore0) && (t_res0 < 2);
        wire want_tw0 = !flush_tx0 && t_wait0;
        wire want_rf0 = !flush_rx0 && (rfetch0 != pub0) && (rfetch0 != rstore0) && (r_meta0 || (r_res0 < 2));
        wire wr_rx0   = r_wait0 && !flush_rx0 && !discard0;

        wire want_tf1 = !flush_tx1 && (tfetch1 != tstore1) && (t_res1 < 2);
        wire want_tw1 = !flush_tx1 && t_wait1;
        wire want_rf1 = !flush_rx1 && (rfetch1 != pub1) && (rfetch1 != rstore1) && (r_meta1 || (r_res1 < 2));
        wire wr_rx1   = r_wait1 && !flush_rx1 && !discard1;

        // Tier 1: Urgent empty-prefetch (alternating E0/E1)
        wire urg_tf0 = want_tf0 && (tfilled0 == 0) && !t_ret0;
        wire urg_rf0 = want_rf0 && ((rfilled0 == 0 && !r_meta_ret0) || r_meta0);
        wire urg_tf1 = want_tf1 && (tfilled1 == 0) && !t_ret1;
        wire urg_rf1 = want_rf1 && ((rfilled1 == 0 && !r_meta_ret1) || r_meta1);
        wire any_urg = urg_tf0 || urg_rf0 || urg_tf1 || urg_rf1;

        // Arbiter state
        reg urg_eng_turn, wr_eng_turn;
        reg [2:0] rr_turn;

        // 8 one-hot grant lines
        reg g_tf0, g_tw0, g_rf0, g_wr0;
        reg g_tf1, g_tw1, g_rf1, g_wr1;

        // 6-way round-robin helper order: 0=tf0, 1=tw0, 2=rf0, 3=tf1, 4=tw1, 5=rf1
        wire [5:0] rr_req = {want_rf1, want_tw1, want_tf1, want_rf0, want_tw0, want_tf0};
        integer k;
        reg [3:0] rr_sum, rr_mod;
        reg [2:0] idx;
        reg found;
        always @* begin
            g_tf0=0; g_tw0=0; g_rf0=0; g_wr0=0;
            g_tf1=0; g_tw1=0; g_rf1=0; g_wr1=0;
            found = 0; idx = 0; rr_sum = 0; rr_mod = 0;
            if (any_urg) begin
                // Tier 1: Urgent empty-prefetch, alternating E0/E1
                if (!urg_eng_turn) begin
                    if      (urg_tf0) g_tf0 = 1;
                    else if (urg_rf0) g_rf0 = 1;
                    else if (urg_tf1) g_tf1 = 1;
                    else              g_rf1 = 1;
                end else begin
                    if      (urg_tf1) g_tf1 = 1;
                    else if (urg_rf1) g_rf1 = 1;
                    else if (urg_tf0) g_tf0 = 1;
                    else              g_rf0 = 1;
                end
            end else if (wr_rx0 || wr_rx1) begin
                // Tier 2: Staged RX writes (2-cycle DATA then META), alternating E0/E1
                if (!wr_eng_turn) begin
                    if (wr_rx0) g_wr0 = 1;
                    else        g_wr1 = 1;
                end else begin
                    if (wr_rx1) g_wr1 = 1;
                    else        g_wr0 = 1;
                end
            end else begin
                // Tier 3: 6-way round-robin across non-urgent reads/TX writes
                for (k = 0; k < 6; k = k + 1) begin
                    if (!found) begin
                        rr_sum = {1'b0, rr_turn} + k[3:0];
                        rr_mod = (rr_sum >= 4'd6) ? (rr_sum - 4'd6) : rr_sum;
                        idx = rr_mod[2:0];
                        if (rr_req[idx]) begin
                            found = 1;
                            case (idx)
                                3'd0: g_tf0 = 1;
                                3'd1: g_tw0 = 1;
                                3'd2: g_rf0 = 1;
                                3'd3: g_tf1 = 1;
                                3'd4: g_tw1 = 1;
                                3'd5: g_rf1 = 1;
                                default: begin end
                            endcase
                        end
                    end
                end
            end
        end

        wire other_req0 = any_urg || wr_rx1 || want_tf0 || want_tw0 || want_rf0 || want_tf1 || want_tw1 || want_rf1;
        wire r_reload0  = g_wr0 && w_meta0 && !other_req0;
        wire r_reload1  = g_wr1 && w_meta1 && !(any_urg || wr_rx0 || want_tf0 || want_tw0 || want_rf0 || want_tf1 || want_tw1 || want_rf1);
        assign r_busy0  = r_wait0 && !r_reload0;
        assign r_busy1  = r_wait1 && !r_reload1;

        assign mem_we = g_wr0 || g_wr1 || g_tw0 || g_tw1;
        assign mem_en = mem_we || g_tf0 || g_tf1 || g_rf0 || g_rf1;
        assign mem_addr =
            g_wr0 ? {1'b0, 1'b1, w_meta0, rstore0[5:0]} :
            g_wr1 ? {1'b1, 1'b1, w_meta1, rstore1[5:0]} :
            g_rf0 ? {1'b0, 1'b1, r_meta0, rfetch0[5:0]} :
            g_rf1 ? {1'b1, 1'b1, r_meta1, rfetch1[5:0]} :
            g_tw0 ? {1'b0, 1'b0, tstore0[6:0]} :
            g_tw1 ? {1'b1, 1'b0, tstore1[6:0]} :
            g_tf0 ? {1'b0, 1'b0, tfetch0[6:0]} :
                    {1'b1, 1'b0, tfetch1[6:0]};
        assign mem_wdata =
            g_wr0 ? (w_meta0 ? {25'd0, r_stage0[38:32]} : r_stage0[31:0]) :
            g_wr1 ? (w_meta1 ? {25'd0, r_stage1[38:32]} : r_stage1[31:0]) :
            g_tw0 ? t_stage0 : t_stage1;

        // Arbiter turn updates & 1-cycle registered read-return router
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                urg_eng_turn <= 0; wr_eng_turn <= 0; rr_turn <= 0;
                ret_valid <= 0; ret_eng <= 0; ret_is_tx <= 0; ret_is_meta <= 0;
            end else begin
                if (any_urg) urg_eng_turn <= (g_tf0 || g_rf0) ? 1'b1 : 1'b0;
                if (g_wr0 && w_meta0) wr_eng_turn <= 1'b1;
                else if (g_wr1 && w_meta1) wr_eng_turn <= 1'b0;
                if      (g_tf0) rr_turn <= 3'd1;
                else if (g_tw0) rr_turn <= 3'd2;
                else if (g_rf0) rr_turn <= 3'd3;
                else if (g_tf1) rr_turn <= 3'd4;
                else if (g_tw1) rr_turn <= 3'd5;
                else if (g_rf1) rr_turn <= 3'd0;

                ret_valid   <= g_tf0 || g_tf1 || g_rf0 || g_rf1;
                ret_eng     <= g_tf1 || g_rf1;
                ret_is_tx   <= g_tf0 || g_tf1;
                ret_is_meta <= (g_rf0 && r_meta0) || (g_rf1 && r_meta1);
            end
        end

        // Data storage (never reset; validity tokens reset), clock-gated per buffer
        wire gc_ts0, gc_rs0, gc_tf0, gc_t20, gc_rf0, gc_rd0, gc_rm0;
        wire gc_ts1, gc_rs1, gc_tf1, gc_t21, gc_rf1, gc_rd1, gc_rm1;
        wire tf0_from_ret = t_ret0 && !flush_tx0 && (tfilled0 == 0 || tget0);
        wire tf1_from_ret = t_ret1 && !flush_tx1 && (tfilled1 == 0 || tget1);
        wire rf0_from_ret = r_meta_ret0 && !flush_rx0 && (rfilled0 == 0 || rget0);
        wire rf1_from_ret = r_meta_ret1 && !flush_rx1 && (rfilled1 == 0 || rget1);
        cg_cell u_cg_ts0 (.clk(clk), .en(tput0),                                  .gclk(gc_ts0));
        cg_cell u_cg_rs0 (.clk(clk), .en(rput0),                                  .gclk(gc_rs0));
        cg_cell u_cg_tf0 (.clk(clk), .en((tget0 && tfilled0 == 2) || tf0_from_ret), .gclk(gc_tf0));
        cg_cell u_cg_t20 (.clk(clk), .en(t_ret0 && !flush_tx0 && !tf0_from_ret),  .gclk(gc_t20));
        cg_cell u_cg_rf0 (.clk(clk), .en((rget0 && rfilled0 == 2) || rf0_from_ret), .gclk(gc_rf0));
        cg_cell u_cg_rd0 (.clk(clk), .en(r_data_ret0 && !flush_rx0),              .gclk(gc_rd0));
        cg_cell u_cg_rm0 (.clk(clk), .en(r_meta_ret0 && !flush_rx0 && !rf0_from_ret), .gclk(gc_rm0));
        cg_cell u_cg_ts1 (.clk(clk), .en(tput1),                                  .gclk(gc_ts1));
        cg_cell u_cg_rs1 (.clk(clk), .en(rput1),                                  .gclk(gc_rs1));
        cg_cell u_cg_tf1 (.clk(clk), .en((tget1 && tfilled1 == 2) || tf1_from_ret), .gclk(gc_tf1));
        cg_cell u_cg_t21 (.clk(clk), .en(t_ret1 && !flush_tx1 && !tf1_from_ret),  .gclk(gc_t21));
        cg_cell u_cg_rf1 (.clk(clk), .en((rget1 && rfilled1 == 2) || rf1_from_ret), .gclk(gc_rf1));
        cg_cell u_cg_rd1 (.clk(clk), .en(r_data_ret1 && !flush_rx1),              .gclk(gc_rd1));
        cg_cell u_cg_rm1 (.clk(clk), .en(r_meta_ret1 && !flush_rx1 && !rf1_from_ret), .gclk(gc_rm1));

        always @(posedge gc_ts0) t_stage0 <= tx_wdata0;
        always @(posedge gc_rs0) r_stage0 <= rx_wdata0;
        always @(posedge gc_tf0) tfirst0  <= tf0_from_ret ? mem_rdata : tsecond0;
        always @(posedge gc_t20) tsecond0 <= mem_rdata;
        always @(posedge gc_rd0) rsecond0[31:0]  <= mem_rdata;
        always @(posedge gc_rm0) rsecond0[38:32] <= mem_rdata[6:0];
        always @(posedge gc_rf0) rfirst0  <= rf0_from_ret ? {mem_rdata[6:0], rsecond0[31:0]} : rsecond0;

        always @(posedge gc_ts1) t_stage1 <= tx_wdata1;
        always @(posedge gc_rs1) r_stage1 <= rx_wdata1;
        always @(posedge gc_tf1) tfirst1  <= tf1_from_ret ? mem_rdata : tsecond1;
        always @(posedge gc_t21) tsecond1 <= mem_rdata;
        always @(posedge gc_rd1) rsecond1[31:0]  <= mem_rdata;
        always @(posedge gc_rm1) rsecond1[38:32] <= mem_rdata[6:0];
        always @(posedge gc_rf1) rfirst1  <= rf1_from_ret ? {mem_rdata[6:0], rsecond1[31:0]} : rsecond1;

        // Engine 0 TX/RX SRAM control
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                t_wait0 <= 0; tstore0 <= 0; tfetch0 <= 0; tfilled0 <= 0;
            end else if (flush_tx0) begin
                t_wait0 <= 0; tstore0 <= 0; tfetch0 <= 0; tfilled0 <= 0;
            end else begin
                if (tput0) t_wait0 <= 1;
                if (g_tw0) begin tstore0 <= tstore0 + 1'b1; t_wait0 <= 0; end
                if (g_tf0) tfetch0 <= tfetch0 + 1'b1;
                tfilled0 <= t_res0 - {1'b0, tget0};
            end
        end
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                rstore0 <= 0; r_wait0 <= 0; w_meta0 <= 0; r_meta0 <= 0; rfilled0 <= 0; rfetch0 <= 0;
            end else if (flush_rx0) begin
                rstore0 <= 0; r_wait0 <= 0; w_meta0 <= 0; r_meta0 <= 0; rfilled0 <= 0; rfetch0 <= 0;
            end else begin
                if (discard0) begin rstore0 <= pub0; r_wait0 <= 0; w_meta0 <= 0; end
                else if (g_wr0) begin
                    w_meta0 <= !w_meta0;
                    if (w_meta0) begin rstore0 <= rstore0 + 1'b1; r_wait0 <= rput0; end
                end else if (rput0) r_wait0 <= 1;
                if (g_rf0) begin
                    r_meta0 <= !r_meta0;
                    if (r_meta0) rfetch0 <= rfetch0 + 1'b1;
                end
                rfilled0 <= r_res0 - {1'b0, rget0};
            end
        end

        // Engine 1 TX/RX SRAM control
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                t_wait1 <= 0; tstore1 <= 0; tfetch1 <= 0; tfilled1 <= 0;
            end else if (flush_tx1) begin
                t_wait1 <= 0; tstore1 <= 0; tfetch1 <= 0; tfilled1 <= 0;
            end else begin
                if (tput1) t_wait1 <= 1;
                if (g_tw1) begin tstore1 <= tstore1 + 1'b1; t_wait1 <= 0; end
                if (g_tf1) tfetch1 <= tfetch1 + 1'b1;
                tfilled1 <= t_res1 - {1'b0, tget1};
            end
        end
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                rstore1 <= 0; r_wait1 <= 0; w_meta1 <= 0; r_meta1 <= 0; rfilled1 <= 0; rfetch1 <= 0;
            end else if (flush_rx1) begin
                rstore1 <= 0; r_wait1 <= 0; w_meta1 <= 0; r_meta1 <= 0; rfilled1 <= 0; rfetch1 <= 0;
            end else begin
                if (discard1) begin rstore1 <= pub1; r_wait1 <= 0; w_meta1 <= 0; end
                else if (g_wr1) begin
                    w_meta1 <= !w_meta1;
                    if (w_meta1) begin rstore1 <= rstore1 + 1'b1; r_wait1 <= rput1; end
                end else if (rput1) r_wait1 <= 1;
                if (g_rf1) begin
                    r_meta1 <= !r_meta1;
                    if (r_meta1) rfetch1 <= rfetch1 + 1'b1;
                end
                rfilled1 <= r_res1 - {1'b0, rget1};
            end
        end
    end endgenerate
endmodule
`default_nettype wire
