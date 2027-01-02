`default_nettype none
module fv_p4_fifo_dual (
    input wire        clk, rst_n,
    input wire        flush_tx0, flush_rx0, tx_push0, tx_pop0, rx_push0, rx_pop0,
    input wire        rx_mark0, rx_commit0, rx_rollback0,
    input wire [31:0] tx_wdata0,
    input wire [38:0] rx_wdata0,
    input wire        flush_tx1, flush_rx1, tx_push1, tx_pop1, rx_push1, rx_pop1,
    input wire        rx_mark1, rx_commit1, rx_rollback1,
    input wire [31:0] tx_wdata1,
    input wire [38:0] rx_wdata1
);
    wire        tx_full0, tx_empty0, rx_full0, rx_empty0, rx_pending0, rx_capacity_full0, rx_input_busy0;
    wire        tx_full1, tx_empty1, rx_full1, rx_empty1, rx_pending1, rx_capacity_full1, rx_input_busy1;
    wire [8:0]  tx_count0, rx_count0, tx_count1, rx_count1;
    wire [31:0] tx_head0, tx_head1;
    wire [38:0] rx_head0, rx_head1;
    wire        mem_en, mem_we;
    wire [8:0]  mem_addr;
    wire [31:0] mem_wdata;
    reg  [31:0] mem_rdata;

    reg [31:0] sram [0:511];
    always @(posedge clk) begin
        if (mem_en) begin
            if (mem_we) sram[mem_addr] <= mem_wdata;
            else        mem_rdata      <= sram[mem_addr];
        end
    end

    p4_fifo_dual #(.USE_SRAM(1)) dut (
        .clk(clk), .rst_n(rst_n),
        .flush_tx0(flush_tx0), .flush_rx0(flush_rx0),
        .tx_push0(tx_push0), .tx_wdata0(tx_wdata0), .tx_full0(tx_full0), .tx_count0(tx_count0),
        .tx_pop0(tx_pop0), .tx_head0(tx_head0), .tx_empty0(tx_empty0),
        .rx_push0(rx_push0), .rx_wdata0(rx_wdata0), .rx_full0(rx_full0), .rx_count0(rx_count0),
        .rx_pop0(rx_pop0), .rx_head0(rx_head0), .rx_empty0(rx_empty0),
        .rx_mark0(rx_mark0), .rx_commit0(rx_commit0), .rx_rollback0(rx_rollback0),
        .rx_pending0(rx_pending0), .rx_capacity_full0(rx_capacity_full0), .rx_input_busy0(rx_input_busy0),
        .flush_tx1(flush_tx1), .flush_rx1(flush_rx1),
        .tx_push1(tx_push1), .tx_wdata1(tx_wdata1), .tx_full1(tx_full1), .tx_count1(tx_count1),
        .tx_pop1(tx_pop1), .tx_head1(tx_head1), .tx_empty1(tx_empty1),
        .rx_push1(rx_push1), .rx_wdata1(rx_wdata1), .rx_full1(rx_full1), .rx_count1(rx_count1),
        .rx_pop1(rx_pop1), .rx_head1(rx_head1), .rx_empty1(rx_empty1),
        .rx_mark1(rx_mark1), .rx_commit1(rx_commit1), .rx_rollback1(rx_rollback1),
        .rx_pending1(rx_pending1), .rx_capacity_full1(rx_capacity_full1), .rx_input_busy1(rx_input_busy1),
        .mem_en(mem_en), .mem_we(mem_we), .mem_addr(mem_addr), .mem_wdata(mem_wdata), .mem_rdata(mem_rdata)
    );

    reg [1:0] f_step = 2'd0;
    always @($global_clock) if (f_step < 2'd3) f_step <= f_step + 2'd1;
    always @($global_clock) begin
        if ($initstate) assume(!clk && !rst_n);
        else begin
            assume(clk == !$past(clk));
            if (f_step == 2'd1) assume(!rst_n);
            if (clk) assume(
                $stable(rst_n) &&
                $stable(flush_tx0) && $stable(flush_rx0) && $stable(tx_push0) && $stable(tx_pop0) &&
                $stable(rx_push0) && $stable(rx_pop0) && $stable(rx_mark0) && $stable(rx_commit0) &&
                $stable(rx_rollback0) && $stable(tx_wdata0) && $stable(rx_wdata0) &&
                $stable(flush_tx1) && $stable(flush_rx1) && $stable(tx_push1) && $stable(tx_pop1) &&
                $stable(rx_push1) && $stable(rx_pop1) && $stable(rx_mark1) && $stable(rx_commit1) &&
                $stable(rx_rollback1) && $stable(tx_wdata1) && $stable(rx_wdata1)
            );
        end
    end

    // Local pointer mirrors & symbolic 2-item TX FIFO ordering tracker (100% port-based)
    (* anyconst *) wire [31:0] sym_v1, sym_v2;
    reg [7:0] ref_tw0, ref_tr0;
    reg [1:0] ord_st;
    reg [7:0] ord_p1, ord_p2;
    wire e0_tput = tx_push0 && !tx_full0 && !flush_tx0;
    wire e0_tget = tx_pop0  && !tx_empty0 && !flush_tx0;

    wire e0_idle = !flush_tx0 && !flush_rx0 && !tx_push0 && !tx_pop0 &&
                   !rx_push0 && !rx_pop0 && !rx_mark0 && !rx_commit0 && !rx_rollback0;
    wire e1_idle = !flush_tx1 && !flush_rx1 && !tx_push1 && !tx_pop1 &&
                   !rx_push1 && !rx_pop1 && !rx_mark1 && !rx_commit1 && !rx_rollback1;
    reg       e0_ever_touched, e1_ever_touched;
    reg       prev_valid, prev_e0_idle, prev_rb0, prev_rget0, prev_rx_pend0;
    reg [8:0] prev_tc0, prev_rc0;
    reg [4:0] wait_tx_head0, wait_tx_stage0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ref_tw0 <= 8'd0; ref_tr0 <= 8'd0;
            ord_st <= 2'd0; ord_p1 <= 8'd0; ord_p2 <= 8'd0;
            e0_ever_touched <= 1'b0; e1_ever_touched <= 1'b0;
            prev_valid <= 1'b0; prev_e0_idle <= 1'b0;
            prev_tc0 <= 9'd0; prev_rc0 <= 9'd0;
            prev_rb0 <= 1'b0; prev_rget0 <= 1'b0; prev_rx_pend0 <= 1'b0;
            wait_tx_head0 <= 5'd0; wait_tx_stage0 <= 5'd0;
        end else begin
            if (!e0_idle) e0_ever_touched <= 1'b1;
            if (!e1_idle) e1_ever_touched <= 1'b1;
            prev_valid    <= 1'b1;
            prev_e0_idle  <= e0_idle;
            prev_tc0      <= tx_count0;
            prev_rc0      <= rx_count0;
            prev_rb0      <= rx_rollback0 && rx_pending0 && !flush_rx0;
            prev_rget0    <= rx_pop0 && !rx_empty0 && !flush_rx0;
            prev_rx_pend0 <= rx_pending0;

            // Bounded latency / no-starvation counters (end-to-end across shared SRAM arbiter!)
            if ((tx_count0 > 9'd0) && tx_empty0 && !flush_tx0)
                wait_tx_head0 <= wait_tx_head0 + 5'd1;
            else
                wait_tx_head0 <= 5'd0;

            if ((tx_count0 < 9'd128) && tx_full0 && !flush_tx0)
                wait_tx_stage0 <= wait_tx_stage0 + 5'd1;
            else
                wait_tx_stage0 <= 5'd0;

            if (flush_tx0) begin
                ref_tw0 <= 8'd0;
                ref_tr0 <= 8'd0;
                ord_st  <= 2'd0;
            end else begin
                if (e0_tput) ref_tw0 <= ref_tw0 + 8'd1;
                if (e0_tget) ref_tr0 <= ref_tr0 + 8'd1;

                if (ord_st == 2'd0 && e0_tput && tx_wdata0 == sym_v1) begin
                    ord_st <= 2'd1;
                    ord_p1 <= ref_tw0;
                end else if (ord_st == 2'd1) begin
                    if (e0_tget && ref_tr0 == ord_p1)
                        ord_st <= 2'd0;
                    else if (e0_tput && tx_wdata0 == sym_v2) begin
                        ord_st <= 2'd2;
                        ord_p2 <= ref_tw0;
                    end
                end else if (ord_st == 2'd2) begin
                    if (e0_tget && ref_tr0 == ord_p1) ord_st <= 2'd3;
                end else if (ord_st == 2'd3) begin
                    if (e0_tget && ref_tr0 == ord_p2) ord_st <= 2'd0;
                end
            end
        end
    end

    always @(posedge clk) begin
        if (f_step >= 2'd2 && rst_n) begin
            // 1. Hard SRAM bank isolation: untouched engine's half of SRAM (addr[8]) is NEVER accessed!
            if (!e0_ever_touched && e0_idle && mem_en) assert(mem_addr[8] == 1'b1);
            if (!e1_ever_touched && e1_idle && mem_en) assert(mem_addr[8] == 1'b0);
            // 2. No overflow / no underflow bounds
            assert(tx_count0 <= 9'd128 && tx_count1 <= 9'd128);
            assert(rx_count0 <= 9'd64  && rx_count1 <= 9'd64);
            assert(tx_count0 == {1'b0, (ref_tw0 - ref_tr0)});
            if (tx_count0 == 9'd128) assert(tx_full0);
            if (tx_count1 == 9'd128) assert(tx_full1);
            if (tx_count0 == 9'd0)   assert(tx_empty0);
            if (tx_count1 == 9'd0)   assert(tx_empty1);
            if (rx_count0 == 9'd0)   assert(rx_empty0);
            if (rx_count1 == 9'd0)   assert(rx_empty1);
            // 3. Engine isolation: idle E0 pointers/counts immune to arbitrary E1 traffic
            if (prev_valid && prev_e0_idle) begin
                assert(tx_count0 == prev_tc0);
                assert(rx_count0 == prev_rc0);
                assert(rx_pending0 == prev_rx_pend0);
            end
            // 4. Atomic RX rollback preserves published count & clears pending
            if (prev_valid && prev_rb0) begin
                assert(!rx_pending0);
                assert(rx_count0 == (prev_rc0 - (prev_rget0 ? 9'd1 : 9'd0)));
            end
            // 5. Symbolic 2-word FIFO ordering across SRAM + prefetch pipeline!
            if (ord_st == 2'd1 && e0_tget && ref_tr0 == ord_p1) assert(tx_head0 == sym_v1);
            if (ord_st == 2'd2 && e0_tget && ref_tr0 == ord_p1) assert(tx_head0 == sym_v1);
            if (ord_st == 2'd3 && e0_tget && ref_tr0 == ord_p2) assert(tx_head0 == sym_v2);
            // 6. Arbiter no-starvation (bounded service latency under arbitrary dual-engine traffic)
            assert(wait_tx_head0  <= 5'd16);
            assert(wait_tx_stage0 <= 5'd16);

            // Covers: dual-engine SRAM traffic, atomic rollback, symbolic 2-word pair popped in order
            cover(mem_en && !mem_addr[8] && tx_count1 > 9'd0);
            cover(prev_valid && prev_rb0);
            cover(ord_st == 2'd3 && e0_tget && ref_tr0 == ord_p2 && tx_head0 == sym_v2);
        end
    end
endmodule
