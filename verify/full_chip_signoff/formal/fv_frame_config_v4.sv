`default_nettype none
module fv_frame_config_v4 (
    input wire        clk,
    input wire        rst_n,
    input wire        write_en,
    input wire [4:0]  address,
    input wire [4:0]  read_address,
    input wire [15:0] data
);
    wire [15:0] read_data, length, crc_start, crc_end, stuff_end, encode_end, append_start;
    wire [31:0] crc_poly, crc_xor, crc_residue, frame_seed;
    wire [15:0] phy_config, div_int, div_frac, gap_ticks;
    wire [9:0]  link_config, wrap_config, bus_trap_pc;
    wire [3:0]  frame_control;
    wire [13:0] route_config;
    wire [8:0]  bus_filter_trap_cfg;
    wire        osr_lsb, osr_msb, isr_lsb, isr_msb, dir_msb;

    frame_config_v4 dut (
        .clk(clk), .rst_n(rst_n), .write_en(write_en),
        .address(address), .read_address(read_address), .data(data),
        .read_data(read_data),
        .length(length), .crc_start(crc_start), .crc_end(crc_end),
        .stuff_end(stuff_end), .encode_end(encode_end), .append_start(append_start),
        .crc_poly(crc_poly), .crc_xor(crc_xor), .crc_residue(crc_residue), .frame_seed(frame_seed),
        .phy_config(phy_config), .link_config(link_config),
        .osr_lsb(osr_lsb), .osr_msb(osr_msb), .isr_lsb(isr_lsb), .isr_msb(isr_msb), .dir_msb(dir_msb),
        .div_int(div_int), .div_frac(div_frac), .gap_ticks(gap_ticks),
        .frame_control(frame_control), .wrap_config(wrap_config), .route_config(route_config),
        .bus_filter_trap_cfg(bus_filter_trap_cfg), .bus_trap_pc(bus_trap_pc)
    );

    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;
    always @(*) if (!f_past_valid) assume(!rst_n);

    (* anyconst *) wire [4:0] sym_addr;

    function [15:0] reset_of(input [4:0] a);
        case (a)
            5'd2, 5'd3, 5'd4, 5'd5: reset_of = 16'hffff;
            5'd14: reset_of = 16'd1;
            5'd20: reset_of = 16'h03e0;
            5'd21: reset_of = 16'h0010;
            default: reset_of = 16'd0;
        endcase
    endfunction

    function [15:0] mask_of(input [4:0] a, input [15:0] d);
        case (a)
            5'd13, 5'd20, 5'd23: mask_of = {6'd0, d[9:0]};
            5'd16:               mask_of = {12'd0, d[3:0]};
            5'd21:               mask_of = {2'd0, d[13:0]};
            5'd22:               mask_of = {7'd0, d[8:0]};
            default:             mask_of = (a <= 5'd23) ? d : 16'd0;
        endcase
    endfunction

    reg [15:0] ref_val;
    always @(posedge clk) begin
        if (!rst_n)
            ref_val <= reset_of(sym_addr);
        else if (write_en && address == sym_addr && sym_addr <= 5'd23)
            ref_val <= mask_of(sym_addr, data);
    end

    reg [15:0] dut_sym;
    always @(*) begin
        case (sym_addr)
            5'd0:  dut_sym = length;
            5'd1:  dut_sym = crc_start;
            5'd2:  dut_sym = crc_end;
            5'd3:  dut_sym = stuff_end;
            5'd4:  dut_sym = encode_end;
            5'd5:  dut_sym = ref_val; // checked directly via read_data when read_address==5 & append_start
            5'd6:  dut_sym = crc_poly[15:0];
            5'd7:  dut_sym = crc_poly[31:16];
            5'd8:  dut_sym = crc_xor[15:0];
            5'd9:  dut_sym = crc_xor[31:16];
            5'd10: dut_sym = crc_residue[15:0];
            5'd11: dut_sym = crc_residue[31:16];
            5'd12: dut_sym = phy_config;
            5'd13: dut_sym = {6'd0, link_config};
            5'd14: dut_sym = div_int;
            5'd15: dut_sym = div_frac;
            5'd16: dut_sym = {12'd0, frame_control};
            5'd17: dut_sym = gap_ticks;
            5'd18: dut_sym = frame_seed[15:0];
            5'd19: dut_sym = frame_seed[31:16];
            5'd20: dut_sym = {6'd0, wrap_config};
            5'd21: dut_sym = {2'd0, route_config};
            5'd22: dut_sym = {7'd0, bus_filter_trap_cfg};
            5'd23: dut_sym = {6'd0, bus_trap_pc};
            default: dut_sym = 16'd0;
        endcase
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            if (sym_addr != 5'd5) begin
                assert(dut_sym == ref_val);
                if (read_address == sym_addr)
                    assert(read_data == ref_val);
            end else begin
`ifndef PROVE_ONLY
                if (read_address == 5'd5)
                    assert(read_data == ref_val);
                assert(append_start == ((ref_val == 16'hffff) ? crc_end : ref_val));
`endif
            end
            if (read_address == 5'd5)
                assert(append_start == ((read_data == 16'hffff) ? crc_end : read_data));
            if (read_address >= 5'd24)
                assert(read_data == 16'd0);
            assert(osr_msb == dir_msb && osr_lsb == !dir_msb);
            assert(isr_msb == dir_msb && isr_lsb == !dir_msb);
            assert(dir_msb == !link_config[0]);
            cover(write_en && address == 5'd13 && data[0] == 1'b1);
            cover(sym_addr == 5'd23 && read_address == 5'd23 && read_data != 16'd0);
            cover(read_address == 5'd24 && read_data == 16'd0);
        end
    end
endmodule
