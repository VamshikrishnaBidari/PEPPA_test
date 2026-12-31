`default_nettype none
module fv_pc_control_v3 (
    input wire        clk, rst_n, tick, seq_start, instr_stall,
    input wire [2:0]  instr_delay,
    input wire [4:0]  wrap_bottom, wrap_top,
    input wire        literal_header, stream_hold,
    input wire        trap_pending, trap_type,
    input wire [4:0]  trap_pc0, trap_pc1,
    input wire        resync,
    input wire [2:0]  resync_value,
    input wire        jmp_en,
    input wire [2:0]  jmp_cond,
    input wire [4:0]  jmp_addr,
    input wire        out_to_pc,
    input wire [4:0]  osr_pc_target,
    input wire        mov_to_pc,
    input wire [4:0]  mov_pc_target,
    input wire        out_is_rpt, in_is_rpt,
    input wire [5:0]  bit_count,
    input wire        x_is_zero, y_is_zero, x_neq_y, pin_in_sync,
    input wire        osr_empty, osr_shift_en, autopull_en,
    input wire [5:0]  osr_bits_left
);
    wire       trap_take, x_dec_en, y_dec_en, tick_ready, instr_execute_en;
    wire [4:0] pc, next_pc;

    pc_control_v3 dut (
        .clk(clk), .rst_n(rst_n), .tick(tick), .seq_start(seq_start), .instr_stall(instr_stall),
        .instr_delay(instr_delay), .wrap_bottom(wrap_bottom), .wrap_top(wrap_top),
        .literal_header(literal_header), .stream_hold(stream_hold),
        .trap_pending(trap_pending), .trap_type(trap_type), .trap_pc0(trap_pc0), .trap_pc1(trap_pc1),
        .trap_take(trap_take), .resync(resync), .resync_value(resync_value),
        .jmp_en(jmp_en), .jmp_cond(jmp_cond), .jmp_addr(jmp_addr),
        .out_to_pc(out_to_pc), .osr_pc_target(osr_pc_target),
        .mov_to_pc(mov_to_pc), .mov_pc_target(mov_pc_target),
        .out_is_rpt(out_is_rpt), .in_is_rpt(in_is_rpt), .bit_count(bit_count),
        .x_is_zero(x_is_zero), .y_is_zero(y_is_zero), .x_neq_y(x_neq_y), .pin_in_sync(pin_in_sync),
        .osr_empty(osr_empty), .osr_shift_en(osr_shift_en), .autopull_en(autopull_en),
        .osr_bits_left(osr_bits_left),
        .x_dec_en(x_dec_en), .y_dec_en(y_dec_en),
        .pc(pc), .next_pc(next_pc), .tick_ready(tick_ready), .instr_execute_en(instr_execute_en)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;
    always @(*) if (!f_past_valid) assume(!rst_n);

    reg ref_running;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) ref_running <= 1'b0;
        else if (seq_start) ref_running <= 1'b1;
    end

    reg exp_jmp_taken;
    always @(*) begin
        case (jmp_cond)
            3'b000: exp_jmp_taken = 1'b1;
            3'b001: exp_jmp_taken = x_is_zero;
            3'b010: exp_jmp_taken = !x_is_zero;
            3'b011: exp_jmp_taken = y_is_zero;
            3'b100: exp_jmp_taken = !y_is_zero;
            3'b101: exp_jmp_taken = x_neq_y;
            3'b110: exp_jmp_taken = pin_in_sync;
            3'b111: exp_jmp_taken = !osr_empty;
        endcase
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            assert(instr_execute_en == (tick_ready && !instr_stall && !trap_pending));
            assert(x_dec_en == (jmp_en && (jmp_cond == 3'b010)));
            assert(y_dec_en == (jmp_en && (jmp_cond == 3'b100)));
            if (!$past(rst_n)) begin
                assert(pc == 5'd0);
                assert(!tick_ready && !instr_execute_en && !trap_take);
            end else begin
                assert(pc == $past(next_pc));
                if (!$past(seq_start) && !$past(trap_take) && !$past(instr_execute_en))
                    assert(pc == $past(pc));
            end
`ifndef PROVE_ONLY
            if (tick_ready) assert(ref_running);
            if (seq_start && !ref_running) assert(next_pc == 5'd0);
`endif
            // Trap vector priority (when already running / trap_take asserted)
            if (!seq_start && trap_take)
                assert(next_pc == (trap_type ? trap_pc1 : trap_pc0));
            // Normal sequential execution: wrap correctness & no stuck PC
            if (!seq_start && !trap_take && instr_execute_en &&
                !literal_header && !stream_hold && !out_to_pc && !mov_to_pc &&
                !jmp_en && !out_is_rpt && !in_is_rpt) begin
                if (pc == wrap_top && wrap_bottom != wrap_top)
                    assert(next_pc == wrap_bottom);
                else if (pc != wrap_top)
                    assert(next_pc == pc + 5'd1);
            end
            // Unconditional JMP priority
            if (!seq_start && !trap_take && instr_execute_en &&
                !literal_header && !stream_hold && !out_to_pc && !mov_to_pc &&
                !out_is_rpt && !in_is_rpt && jmp_en) begin
                if (exp_jmp_taken)
                    assert(next_pc == jmp_addr);
                else if (pc != wrap_top)
                    assert(next_pc == pc + 5'd1);
            end

            cover(instr_execute_en && pc == wrap_top && wrap_bottom != wrap_top && next_pc == wrap_bottom);
            cover(instr_execute_en && pc == 5'd31 && wrap_top == 5'd31 && wrap_bottom == 5'd0 && next_pc == 5'd0);
            cover(trap_take && !trap_type);
            cover(trap_take && trap_type);
            cover(instr_execute_en && jmp_en && jmp_cond == 3'b110 && pin_in_sync);
        end
    end
endmodule
