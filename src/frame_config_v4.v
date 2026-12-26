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
    reg [3:0] osr_dir_mode, isr_dir_mode;
    assign osr_msb = |osr_dir_mode[1:0];
    assign osr_lsb = |osr_dir_mode[3:2];
    assign isr_msb = |isr_dir_mode[1:0];
    assign isr_lsb = |isr_dir_mode[3:2];
    // Canonical link_config remains the CSR readback and other link settings.
    // All encodings update on the SAME accepted host or microcode write.
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            osr_dir_mode <= 4'b0001;
            isr_dir_mode <= 4'b0001;
            dir_msb <= 1'b1;
        end else if (write_en && address == 5'd13) begin
            osr_dir_mode <= 4'b0001 << {data[0],data[1]};
            isr_dir_mode <= 4'b0001 << {data[0],data[2]};
            dir_msb <= !data[0];
        end
    end
    reg [15:0] append_override;
    assign append_start = append_override == 16'hffff ? crc_end : append_override;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            length <= 0; crc_start <= 0; crc_end <= 16'hffff;
            stuff_end <= 16'hffff; encode_end <= 16'hffff;
            append_override <= 16'hffff;
            crc_poly <= 0; crc_xor <= 0; crc_residue <= 0;
            phy_config <= 0; link_config <= 0; div_int <= 1; div_frac <= 0;
            frame_seed <= 0; gap_ticks <= 0; frame_control <= 0;
            wrap_config <= 10'h3e0; route_config <= 14'h0010;
            bus_filter_trap_cfg <= 9'd0; bus_trap_pc <= 10'd0;
        end else if (write_en) begin
            case (address)
                0: length <= data;
                1: crc_start <= data;
                2: crc_end <= data;
                3: stuff_end <= data;
                4: encode_end <= data;
                5: append_override <= data;
                6: crc_poly[15:0] <= data;
                7: crc_poly[31:16] <= data;
                8: crc_xor[15:0] <= data;
                9: crc_xor[31:16] <= data;
                10: crc_residue[15:0] <= data;
                11: crc_residue[31:16] <= data;
                12: phy_config <= data;
                13: link_config <= data[9:0];
                14: div_int <= data;
                15: div_frac <= data;
                16: frame_control <= data[3:0]; // descriptor, RX launch gate, routing override, fixed frame
                17: gap_ticks <= data;
                18: frame_seed[15:0] <= data;
                19: frame_seed[31:16] <= data;
                20: wrap_config <= data[9:0];
                21: route_config <= data[13:0];
                22: bus_filter_trap_cfg <= data[8:0];
                23: bus_trap_pc <= data[9:0];
                default: begin end
            endcase
        end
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
