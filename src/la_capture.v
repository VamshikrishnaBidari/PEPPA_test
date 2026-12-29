// =============================================================================
// la_capture.v -- ring-buffer sample store with pre/post trigger window
//
// Sampling: one sample every 2^prescale clocks. Pulse-type bits (the top four
// bits of the normal sample vector) are OR-accumulated across the interval so
// a one-cycle event is never lost to the prescaler.
// Flow: IDLE --arm--> ARMED (ring fills) --trigger--> POST (post_count more
// samples after the trigger sample) --> DONE (frozen, readable).
// Compare observes exactly sample, at sample_tick. Asynchronous-to-sample
// force/fault events set trig_seen and trigger on the next scheduled sample.
// Readback index 0 is the oldest stored sample.
// DEPTH must be a power of two (PTR_W = log2(DEPTH)), at most 32.
// =============================================================================
`timescale 1ns/1ps
module la_capture #(
    parameter DEPTH  = 16,
    parameter PTR_W  = 4
)(
    input  wire        clk,
    input  wire        rst_n,
    input  wire [31:0] vec,           // registered observation vector
    input  wire [3:0]  pulse_mask_hi, // which of vec[31:28] are pulse-type (1 = accumulate)
    input  wire        use_raw,       // 1: store vec as is (aux source), no pulse accumulation
    input  wire [3:0]  prescale,
    input  wire [7:0]  post_count,
    input  wire        arm,
    input  wire        clear,
    input  wire        trig_hit,
    input  wire [5:0]  rd_index,
    output wire [31:0] rd_data,
    output wire        armed,
    output wire        triggered,
    output wire        done,
    output wire [5:0]  n_valid,
    output wire [5:0]  trig_idx,
    output reg         la_event,
    output wire        sample_tick,
    output wire [31:0] sample
);
    localparam [1:0] S_IDLE = 2'd0, S_ARMED = 2'd1, S_POST = 2'd2, S_DONE = 2'd3;
    reg [1:0]       state;
    /* verilator lint_off MULTIDRIVEN */
    reg [31:0]      mem [0:DEPTH-1];
    /* verilator lint_on MULTIDRIVEN */
    reg [PTR_W-1:0] wr_ptr;
    localparam CW = $clog2(DEPTH+1);
    localparam [CW-1:0]    DEPTH_CW  = DEPTH[CW-1:0];
    localparam [CW-1:0]    CW_ZERO   = {CW{1'b0}};
    localparam [CW-1:0]    CW_ONE    = {{(CW-1){1'b0}}, 1'b1};
    localparam [PTR_W-1:0] PTR_ZERO  = {PTR_W{1'b0}};
    localparam [PTR_W-1:0] PTR_ONE   = {{(PTR_W-1){1'b0}}, 1'b1};
    localparam [PTR_W-1:0] PTR_MAX   = {PTR_W{1'b1}};
    localparam [7:0]       MAX_POST8 = DEPTH[7:0] - 8'd1;

    reg [CW-1:0]    count;
    reg [PTR_W-1:0] post_left;
    reg [PTR_W-1:0] post_eff;
    reg             trig_seen;
    reg [14:0]      ps_cnt;
    reg [3:0]       pulse_acc;

    wire [14:0] ps_mask    = (15'd1 << prescale) - 15'd1;
    assign sample_tick = ((ps_cnt & ps_mask) == ps_mask);
    wire [3:0]  pulse_now  = (vec[31:28] & pulse_mask_hi) | pulse_acc;
    assign sample = use_raw ? vec : {pulse_now | (vec[31:28] & ~pulse_mask_hi), vec[27:0]};
    wire        trig_now   = trig_seen | trig_hit;
    wire [PTR_W-1:0] post_clamped = (post_count > MAX_POST8) ? PTR_MAX : post_count[PTR_W-1:0];

    wire [5:0] count6;
    generate
        if (CW == 6) begin : g_c6_eq
            assign count6 = count;
        end else begin : g_c6_ext
            assign count6 = {{(6-CW){1'b0}}, count};
        end
    endgenerate

    assign armed     = (state == S_ARMED) || (state == S_POST);
    assign triggered = (state == S_POST) || (state == S_DONE);
    assign done      = (state == S_DONE);
    assign n_valid   = count6;
    assign trig_idx  = (state == S_DONE) ? (count6 - 6'd1 - {{(6-PTR_W){1'b0}}, post_eff}) : 6'd0;

    wire [PTR_W-1:0] oldest   = (count == DEPTH_CW) ? wr_ptr : PTR_ZERO;
    wire [PTR_W-1:0] rd_phys  = oldest + rd_index[PTR_W-1:0];
    assign rd_data = (rd_index < count6) ? mem[rd_phys] : 32'd0;

    wire mem_we_base = !clear && ((state == S_ARMED) || (state == S_POST)) && sample_tick;
    genvar li;
    generate
        for (li = 0; li < DEPTH; li = li + 1) begin : g_la_mem_cg
            wire gclk_m;
            cg_cell u_cg_m (
                .clk  (clk),
                .en   (mem_we_base && (wr_ptr == li[PTR_W-1:0])),
                .gclk (gclk_m)
            );
            always @(posedge gclk_m) begin
                mem[li] <= sample;
            end
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE; wr_ptr <= PTR_ZERO; count <= CW_ZERO;
            post_left <= PTR_ZERO; post_eff <= PTR_ZERO; trig_seen <= 1'b0;
            ps_cnt <= 15'd0; pulse_acc <= 4'd0; la_event <= 1'b0;
        end else begin
            la_event <= 1'b0;
            if (armed && prescale != 0) ps_cnt <= ps_cnt + 15'd1;
            if (clear) begin
                state <= S_IDLE; trig_seen <= 1'b0; count <= CW_ZERO; wr_ptr <= PTR_ZERO;
                pulse_acc <= 4'd0;
            end else begin
                case (state)
                S_IDLE: begin
                    pulse_acc <= 4'd0;
                    if (arm) begin
                        state <= S_ARMED; trig_seen <= trig_hit; count <= CW_ZERO;
                        wr_ptr <= PTR_ZERO; post_eff <= post_clamped;
                        ps_cnt <= 15'd0;
                    end
                end
                S_ARMED, S_POST: begin
                    if (trig_hit && state == S_ARMED) trig_seen <= 1'b1;
                    if (sample_tick) begin
                        wr_ptr      <= wr_ptr + PTR_ONE;
                        if (count != DEPTH_CW) count <= count + CW_ONE;
                        pulse_acc   <= 4'd0;
                        if (state == S_ARMED) begin
                            if (trig_now) begin
                                trig_seen <= 1'b0;
                                if (post_eff == PTR_ZERO) begin state <= S_DONE; la_event <= 1'b1; end
                                else begin state <= S_POST; post_left <= post_eff; end
                            end
                        end else begin
                            post_left <= post_left - PTR_ONE;
                            if (post_left == PTR_ONE) begin state <= S_DONE; la_event <= 1'b1; end
                        end
                    end else begin
                        pulse_acc <= pulse_now;
                    end
                end
                default: begin       // S_DONE: frozen; a new arm restarts the capture
                    if (arm) begin
                        state <= S_ARMED; trig_seen <= trig_hit; count <= CW_ZERO;
                        wr_ptr <= PTR_ZERO; post_eff <= post_clamped;
                        ps_cnt <= 15'd0; pulse_acc <= 4'd0;
                    end
                end
                endcase
            end
        end
    end
endmodule
