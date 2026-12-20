`timescale 1ns/1ps
`default_nettype none
// Shared SRAM FIFO bridge for one sequencer. Valid head when !empty.
// The read port is synchronous: address sampled on N, data sampled on N+1.
// No RAM return data or live sequencer requests on backpressure paths.
module p4_fifo #(parameter USE_SRAM=1) (
    input wire clk, rst_n, flush_tx, flush_rx,
    input wire tx_push, input wire [31:0] tx_wdata,
    output wire tx_full, output wire [8:0] tx_count,
    input wire tx_pop, output wire [31:0] tx_head, output wire tx_empty,
    input wire rx_push, input wire [38:0] rx_wdata,
    output wire rx_full, output wire [8:0] rx_count,
    input wire rx_pop, output wire [38:0] rx_head, output wire rx_empty,
    input wire rx_mark, rx_commit, rx_rollback, output wire rx_pending,
    output wire mem_en, mem_we, output wire [8:0] mem_addr,
    output wire [31:0] mem_wdata, input wire [31:0] mem_rdata,
    output wire rx_capacity_full, rx_input_busy
);
    localparam TW = USE_SRAM ? 8 : 2;
    localparam RW = USE_SRAM ? 7 : 2;
    // Pointer MSBs distinguish full from empty. Prefetch copies entries
    // without taking ownership of them. A pop alone frees a physical slot.
    reg [TW:0] tw, tr;
    reg [RW:0] rw, rr, published;
    reg marked;
    wire [TW:0] nt = tw - tr;
    wire [RW:0] nr = published - rr;
    assign tx_count = {{(8-TW){1'b0}},nt};
    assign rx_count = {{(8-RW){1'b0}},nr};
    assign rx_pending = marked;
    wire t_busy, r_busy;
    assign tx_full = t_busy || (tw == {~tr[TW],tr[TW-1:0]});
    // Keep rx_full as the ready/valid backpressure signal, but expose
    // physical capacity separately from SRAM write-service backpressure.
    assign rx_capacity_full = (rw == {~rr[RW],rr[RW-1:0]});
    assign rx_input_busy = r_busy;
    assign rx_full = rx_input_busy || rx_capacity_full;
    wire rb = rx_rollback && marked;
    wire tput = tx_push && !tx_full && !flush_tx;
    wire tget = tx_pop && !tx_empty && !flush_tx;
    wire rput = rx_push && !rx_full && !flush_rx && !rb;
    wire rget = rx_pop && !rx_empty && !flush_rx;
    wire [RW:0] rw_next = rw + {{RW{1'b0}},rput};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tw <= 0; tr <= 0;
            rw <= 0; rr <= 0; published <= 0; marked <= 0;
        end else begin
            if (flush_tx) begin tw <= 0; tr <= 0; end
            else begin
                if (tput) tw <= tw + 1'b1;
                if (tget) tr <= tr + 1'b1;
            end
            if (flush_rx) begin
                rw <= 0; rr <= 0; published <= 0; marked <= 0;
            end else begin
                if (rget) rr <= rr + 1'b1;
                if (rb) begin
                    rw <= published;
                    marked <= 0;
                end else begin
                    rw <= rw_next;
                    if (rx_commit || (!marked && !rx_mark)) published <= rw_next;
                    if (rx_commit) marked <= 0;
                    else if (rx_mark) marked <= 1;
                end
            end
        end
    end

    generate if (USE_SRAM == 0) begin : g_reg
        reg [31:0] tm [0:3];
        reg [38:0] rm [0:3];
        always @(posedge clk) begin
            if (tput) tm[tw[1:0]] <= tx_wdata;
            if (rput) rm[rw[1:0]] <= rx_wdata;
        end
        assign tx_head = tm[tr[1:0]];
        assign tx_empty = (tw == tr);
        assign rx_head = rm[rr[1:0]];
        assign rx_empty = (published == rr);
        assign t_busy = 0;
        assign r_busy = 0;
        assign mem_en = 0;
        assign mem_we = 0;
        assign mem_addr = 0;
        assign mem_wdata = 0;
        wire unused_read = &{1'b0,mem_rdata};
    end else begin : g_ram
        // One input stage on each write path to isolate the SRAM. tstore
        // and rstore count only words fully committed to physical storage.
        reg [31:0] t_stage;
        reg [38:0] r_stage;
        reg [8:0] tstore, tfetch;
        reg [7:0] rstore;
        reg t_wait, r_wait, w_meta;
        assign t_busy = t_wait;
        wire discard = rb && rw != published;

        // Two returned TX entries, including a reserved slot for each read
        // currently in flight. No direct macro-output-to-sequencer path.
        reg [31:0] first, second;
        reg [1:0] filled;
        reg t_return;
        wire [1:0] reserved = filled + {1'b0,t_return};
        assign tx_head = first;
        assign tx_empty = (filled == 0);

        // RX DATA and META reads are assembled then added to a two-entry
        // prefetch queue. Reserve a slot throughout a split read including
        // the synchronous META return. A pop alone releases the SRAM slot.
        // This keeps the next RX head ready when a continuous SPI burst pops
        // the previous entry and requests its successor on that same edge.
        reg [38:0] rfirst, rsecond;
        reg [7:0] rfetch;
        reg [1:0] rfilled;
        reg r_meta, data_return, meta_return;
        wire [1:0] rreserved = rfilled + {1'b0,meta_return};
        assign rx_head = rfirst;
        assign rx_empty = (rfilled == 0);

        // Prioritize staged RX writes. Reuse the same write stage on the
        // metadata cycle when no other client is waiting; otherwise leave
        // a service cycle for round-robin TX reads/writes and RX prefetch.
        // A physical RX entry requires two SRAM writes, hence sustained
        // one-entry-per-clock input is not supported by this single port.
        wire wr_rx = r_wait && !flush_rx && !discard;
        wire want_tf = !flush_tx && tfetch != tstore && reserved < 2;
        wire want_tw = !flush_tx && t_wait;
        wire want_rf = !flush_rx && rfetch != published && rfetch != rstore &&
                       (r_meta || rreserved < 2);
        wire r_reload = wr_rx && w_meta && !(want_tf || want_tw || want_rf);
        assign r_busy = r_wait && !r_reload;
        reg [1:0] turn;
        reg grant_tf, grant_tw, grant_rf;
        always @* begin
            grant_tf = 0; grant_tw = 0; grant_rf = 0;
            if (!wr_rx) begin
                case (turn)
                    1: begin
                        if (want_tw) grant_tw = 1;
                        else if (want_rf) grant_rf = 1;
                        else grant_tf = want_tf;
                    end
                    2: begin
                        if (want_rf) grant_rf = 1;
                        else if (want_tf) grant_tf = 1;
                        else grant_tw = want_tw;
                    end
                    default: begin
                        if (want_tf) grant_tf = 1;
                        else if (want_tw) grant_tw = 1;
                        else grant_rf = want_rf;
                    end
                endcase
            end
        end
        assign mem_we = wr_rx || grant_tw;
        assign mem_en = mem_we || grant_tf || grant_rf;
        assign mem_addr = wr_rx ? {1'b1,rstore[6:0],w_meta} :
                          grant_rf ? {1'b1,rfetch[6:0],r_meta} :
                          grant_tw ? {1'b0,tstore[7:0]} : {1'b0,tfetch[7:0]};
        assign mem_wdata = wr_rx ? (w_meta ? {25'd0,r_stage[38:32]} :
                                    r_stage[31:0]) : t_stage;

        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) turn <= 0;
            else if (grant_tf) turn <= 1;
            else if (grant_tw) turn <= 2;
            else if (grant_rf) turn <= 0;
        end

        // Data storage is never reset. Reset clears every validity token.
        always @(posedge clk) begin
            if (tput) t_stage <= tx_wdata;
            if (rput) r_stage <= rx_wdata;
            if (tget && filled == 2) first <= second;
            if (t_return) begin
                if (filled == 0 || tget) first <= mem_rdata;
                else second <= mem_rdata;
            end
            // DATA staging reuses the unoccupied second slot. A split
            // read reserves this slot, so DATA cannot clobber a valid second
            // head. META either completes it in place or moves it to first.
            if (data_return) rsecond[31:0] <= mem_rdata;
            if (rget && rfilled == 2) rfirst <= rsecond;
            if (meta_return) begin
                if (rfilled == 0 || rget) rfirst <= {mem_rdata[6:0],rsecond[31:0]};
                else rsecond[38:32] <= mem_rdata[6:0];
            end
        end

        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                t_wait <= 0; tstore <= 0; tfetch <= 0;
                t_return <= 0; filled <= 0;
            end else if (flush_tx) begin
                t_wait <= 0; tstore <= 0; tfetch <= 0;
                t_return <= 0; filled <= 0;
            end else begin
                if (tput) t_wait <= 1;
                if (grant_tw) begin
                    tstore <= tstore + 1'b1;
                    t_wait <= 0;
                end
                if (grant_tf) tfetch <= tfetch + 1'b1;
                t_return <= grant_tf;
                filled <= reserved - {1'b0,tget};
            end
        end
        always @(posedge clk or negedge rst_n) begin
            if (!rst_n) begin
                rstore <= 0; r_wait <= 0; w_meta <= 0;
                data_return <= 0; meta_return <= 0; r_meta <= 0; rfilled <= 0; rfetch <= 0;
            end else if (flush_rx) begin
                rstore <= 0; r_wait <= 0; w_meta <= 0;
                data_return <= 0; meta_return <= 0; r_meta <= 0; rfilled <= 0; rfetch <= 0;
            end else begin
                if (discard) begin
                    // Keep any older, published head and reads in flight.
                    rstore <= published;
                    r_wait <= 0; w_meta <= 0;
                end else if (wr_rx) begin
                    w_meta <= !w_meta;
                    if (w_meta) begin
                        rstore <= rstore + 1'b1;
                        r_wait <= rput;
                    end
                end else if (rput) r_wait <= 1;
                if (grant_rf) begin
                    r_meta <= !r_meta;
                    if (r_meta) rfetch <= rfetch + 1'b1;
                end
                data_return <= grant_rf && !r_meta;
                meta_return <= grant_rf && r_meta;
                rfilled <= rreserved - {1'b0,rget};
            end
        end
    end endgenerate
endmodule
`default_nettype wire
