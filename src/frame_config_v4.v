// Phase 3.9 -- Static configuration bank for the reusable single engine.
// IDs 0..15 retain exactly the Phase 3.8 extended SET meanings. The same
// storage is writable through a stopped-engine CSR port or by microcode.
// Direction is locally encoded at each accepted configuration write.
// The new host-only registers are not new ISA destinations.
`timescale 1ns/1ps
module frame_config_v4 (
    input wire clk, rst_n, write_en,
    input wire [4:0] address, read_address,
    input wire [15:0] data,
    output reg [15:0] read_data,
    output reg [15:0] length, crc_start, crc_end, stuff_end, encode_end,
    output wire [15:0] append_start,
    output reg [31:0] crc_poly, crc_xor, crc_residue, frame_seed,
    output reg [15:0] phy_config,
    output reg [9:0] link_config,
    output wire osr_lsb, osr_msb, isr_lsb, isr_msb,
    output reg dir_msb,
    output reg [15:0] div_int, div_frac, gap_ticks,
    output reg [3:0] frame_control,
    output reg [9:0] wrap_config,
    output reg [13:0] route_config,  // [13:10]: pins preset high at engine start
    output reg [8:0] bus_filter_trap_cfg,
    output reg [9:0] bus_trap_pc
);
    // Distinct one-hot encodings of {direction, auto mode}. These are
    // deliberately not identical flop copies (which opt_merge can collapse).
    // The auto mode participates in the encoding, not in direction semantics.
    
    assign osr_msb = dir_msb;
    assign osr_lsb = !dir_msb;
    assign isr_msb = dir_msb;
    assign isr_lsb = !dir_msb;
    // Canonical link_config remains the CSR readback and other link settings.
    // All encodings update on the SAME accepted host or microcode write.
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            dir_msb <= 1'b1;
        end else if (write_en && address == 5'd13) begin
            dir_msb <= !data[0];
        end
    end
    reg [15:0] append_override;
    assign append_start = append_override == 16'hffff ? crc_end : append_override;

    wire [23:0] cg_clk;
    wire _unused_cg16 = &{1'b0, cg_clk[16]};
    genvar ci;
    generate
        for (ci = 0; ci < 24; ci = ci + 1) begin : g_csr_cg
            if (ci != 16) begin : g_en
                cg_cell u_cg (
                    .clk  (clk),
                    .en   (write_en && (address == ci[4:0])),
                    .gclk (cg_clk[ci])
                );
            end else begin : g_unused
                assign cg_clk[ci] = 1'b0;
            end
        end
    endgenerate

    always @(posedge cg_clk[0]  or negedge rst_n) if (!rst_n) length              <= 16'd0;     else length              <= data;
    always @(posedge cg_clk[1]  or negedge rst_n) if (!rst_n) crc_start           <= 16'd0;     else crc_start           <= data;
    always @(posedge cg_clk[2]  or negedge rst_n) if (!rst_n) crc_end             <= 16'hffff;  else crc_end             <= data;
    always @(posedge cg_clk[3]  or negedge rst_n) if (!rst_n) stuff_end           <= 16'hffff;  else stuff_end           <= data;
    always @(posedge cg_clk[4]  or negedge rst_n) if (!rst_n) encode_end          <= 16'hffff;  else encode_end          <= data;
    always @(posedge cg_clk[5]  or negedge rst_n) if (!rst_n) append_override     <= 16'hffff;  else append_override     <= data;
    always @(posedge cg_clk[6]  or negedge rst_n) if (!rst_n) crc_poly[15:0]      <= 16'd0;     else crc_poly[15:0]      <= data;
    always @(posedge cg_clk[7]  or negedge rst_n) if (!rst_n) crc_poly[31:16]     <= 16'd0;     else crc_poly[31:16]     <= data;
    always @(posedge cg_clk[8]  or negedge rst_n) if (!rst_n) crc_xor[15:0]       <= 16'd0;     else crc_xor[15:0]       <= data;
    always @(posedge cg_clk[9]  or negedge rst_n) if (!rst_n) crc_xor[31:16]      <= 16'd0;     else crc_xor[31:16]      <= data;
    always @(posedge cg_clk[10] or negedge rst_n) if (!rst_n) crc_residue[15:0]   <= 16'd0;     else crc_residue[15:0]   <= data;
    always @(posedge cg_clk[11] or negedge rst_n) if (!rst_n) crc_residue[31:16]  <= 16'd0;     else crc_residue[31:16]  <= data;
    always @(posedge cg_clk[12] or negedge rst_n) if (!rst_n) phy_config          <= 16'd0;     else phy_config          <= data;
    always @(posedge cg_clk[13] or negedge rst_n) if (!rst_n) link_config         <= 10'd0;     else link_config         <= data[9:0];
    always @(posedge cg_clk[14] or negedge rst_n) if (!rst_n) div_int             <= 16'd1;     else div_int             <= data;
    always @(posedge cg_clk[15] or negedge rst_n) if (!rst_n) div_frac            <= 16'd0;     else div_frac            <= data;
    always @(posedge cg_clk[17] or negedge rst_n) if (!rst_n) gap_ticks           <= 16'd0;     else gap_ticks           <= data;
    always @(posedge cg_clk[18] or negedge rst_n) if (!rst_n) frame_seed[15:0]    <= 16'd0;     else frame_seed[15:0]    <= data;
    always @(posedge cg_clk[19] or negedge rst_n) if (!rst_n) frame_seed[31:16]   <= 16'd0;     else frame_seed[31:16]   <= data;
    always @(posedge cg_clk[20] or negedge rst_n) if (!rst_n) wrap_config         <= 10'h3e0;   else wrap_config         <= data[9:0];
    always @(posedge cg_clk[21] or negedge rst_n) if (!rst_n) route_config        <= 14'h0010;  else route_config        <= data[13:0];
    always @(posedge cg_clk[22] or negedge rst_n) if (!rst_n) bus_filter_trap_cfg <= 9'd0;      else bus_filter_trap_cfg <= data[8:0];
    always @(posedge cg_clk[23] or negedge rst_n) if (!rst_n) bus_trap_pc         <= 10'd0;     else bus_trap_pc         <= data[9:0];
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) frame_control <= 4'd0;
        else if (write_en && address == 5'd16) frame_control <= data[3:0];
    end
    always @(*) begin
        case (read_address)
            0: read_data=length;
            1: read_data=crc_start;
            2: read_data=crc_end;
            3: read_data=stuff_end;
            4: read_data=encode_end;
            5: read_data=append_override;
            6: read_data=crc_poly[15:0];
            7: read_data=crc_poly[31:16];
            8: read_data=crc_xor[15:0];
            9: read_data=crc_xor[31:16];
            10: read_data=crc_residue[15:0];
            11: read_data=crc_residue[31:16];
            12: read_data=phy_config;
            13: read_data={6'd0,link_config};
            14: read_data=div_int;
            15: read_data=div_frac;
            16: read_data={12'd0,frame_control};
            17: read_data=gap_ticks;
            18: read_data=frame_seed[15:0];
            19: read_data=frame_seed[31:16];
            20: read_data={6'd0,wrap_config};
            21: read_data={2'd0,route_config};
            22: read_data={7'd0,bus_filter_trap_cfg};
            23: read_data={6'd0,bus_trap_pc};
            default: read_data=0;
        endcase
    end
endmodule
