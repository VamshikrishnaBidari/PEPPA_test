`timescale 1ns/1ps
// Phase 4 update of the team's host_spi_ctrl_v2. Mode 0, MSB first.
// Header: read[31], addr[30:24], mode[23:22], quad[21], eng[20], zero[19:16], words-1[15:0].
// quad=1: header and dummy stay single-wire; data moves on io[3:0], high nibble first.
// 00 one 16-bit word, 01 FIFO burst, 10 increment, 11 reserved.
// Reads insert 8 dummy clocks ONCE, then contiguous data. No SCLK domain logic.
// 40 MHz core: allow >=10 core periods per SCLK half and >=4 periods CS
// setup, hold and deselect. First raise CS after reset. See docs/spi.md.
module host_spi_ctrl_v2 (
    input  wire clk, rst_n,
    input  wire spi_cs_n, spi_sclk, spi_mosi,
    output reg  spi_miso, spi_miso_oe,
    input  wire [3:0] spi_io_in,
    output reg  [3:0] spi_io_out,
    output reg  spi_io_oe,
    output reg  bus_wr_en, bus_rd_en,
    output reg  [6:0] bus_addr,
    output reg        bus_eng,
    output reg  [15:0] bus_wdata,
    input  wire [15:0] bus_rdata,
    input  wire bus_rvalid,
    input  wire bus_err,
    output wire bus_fixed,
    output reg  bus_rd_done, frame_end, spi_err,
    output reg  [2:0] spi_err_code
);
    // Two synchronizing stages. The third bit is the sampled edge history.
    // CS resets low so reset in mid-frame cannot create a false falling edge.
    (* ASYNC_REG="TRUE" *) reg [2:0] cs_sync, sclk_sync;
    (* ASYNC_REG="TRUE" *) reg [1:0] mosi_sync;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cs_sync <= 3'd0;
            sclk_sync <= 3'd0;
            mosi_sync <= 2'd0;
        end else begin
            cs_sync <= {cs_sync[1:0],spi_cs_n};
            sclk_sync <= {sclk_sync[1:0],spi_sclk};
            mosi_sync <= {mosi_sync[0],spi_mosi};
        end
    end
    (* ASYNC_REG="TRUE" *) reg [3:0] io_meta, io_sync;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            io_meta <= 4'd0;
            io_sync <= 4'd0;
        end else begin
            io_meta <= spi_io_in;
            io_sync <= io_meta;
        end
    end
    wire cs_fall = cs_sync[2] && !cs_sync[1];
    wire rise = !sclk_sync[2] && sclk_sync[1];
    wire fall = sclk_sync[2] && !sclk_sync[1];
    localparam [2:0] IDLE=3'd0, HEADER=3'd1, DUMMY=3'd2,
                     DATA=3'd3, DONE=3'd4, FAILED=3'd5;
    reg [2:0] state;
    reg [4:0] bit_idx;
    reg [15:0] words_rem;
    reg is_read, bad_header, advance, waiting, quad;
    reg [1:0] mode;
    assign bus_fixed = mode == 2'b01;

    // Use one shift register for both header halves, writes and read payload.
    // The decoder consumes bus_wdata only on a registered bus_wr_en.
    wire [15:0] shifted = {bus_wdata[14:0],mosi_sync[1]};
    wire [15:0] data_in = quad ? {bus_wdata[11:0],io_sync} : shifted;
    wire word_last = quad ? bit_idx==5'd3 : bit_idx==5'd15;
    wire wrong_fifo = shifted[15] ? shifted[14:8]!=7'h40 : shifted[14:8]!=7'h44;
    wire wraps = (|shifted[15:7]) || (shifted[6:0] > ~bus_addr);
    wire first_bit_late = (state == DATA) && is_read && fall && waiting && !bus_rvalid;
    wire active_spi = (state != IDLE) && !cs_sync[1] && !(bus_err || first_bit_late);
    wire wrem_en = active_spi && (
        (state == HEADER && rise && bit_idx == 31 && !(bad_header || (mode==2'b10 && wraps))) ||
        (state == DATA   && rise && word_last && words_rem != 0));
    wire wdata_en = active_spi && (
        (waiting && bus_rvalid) ||
        (state == HEADER && rise) ||
        (state == DATA && ((fall && is_read) || (rise && !is_read))));
    wire g_wrem, g_wdata;
    cg_cell u_cg_wrem  (.clk(clk), .en(wrem_en),  .gclk(g_wrem));
    cg_cell u_cg_wdata (.clk(clk), .en(wdata_en), .gclk(g_wdata));
    always @(posedge g_wrem or negedge rst_n) begin
        if (!rst_n) words_rem <= 16'd0;
        else if (state == HEADER) words_rem <= (mode==0) ? 16'd0 : shifted;
        else words_rem <= words_rem - 1'b1;
    end
    always @(posedge g_wdata or negedge rst_n) begin
        if (!rst_n) bus_wdata <= 16'd0;
        else if (waiting && bus_rvalid) begin
            if (state == DATA && fall && is_read && quad) bus_wdata <= {bus_rdata[11:0],4'd0};
            else if (state == DATA && fall && is_read)    bus_wdata <= {bus_rdata[14:0],1'b0};
            else                                          bus_wdata <= bus_rdata;
        end else if (state == HEADER) begin
            bus_wdata <= shifted;
        end else if (state == DATA && fall && is_read && quad) begin
            bus_wdata <= {bus_wdata[11:0],4'd0};
        end else if (state == DATA && fall && is_read) begin
            bus_wdata <= {bus_wdata[14:0],1'b0};
        end else begin
            bus_wdata <= data_in;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            bit_idx <= 0;
            bus_addr <= 0;
            bus_eng <= 0;
            bus_rd_en <= 0;
            bus_wr_en <= 0;
            bus_rd_done <= 0;
            spi_miso <= 0;
            spi_miso_oe <= 0;
            spi_io_out <= 0;
            spi_io_oe <= 0;
            quad <= 0;
            is_read <= 0;
            bad_header <= 0;
            advance <= 0;
            waiting <= 0;
            mode <= 0;
            frame_end <= 0;
            spi_err <= 0;
            spi_err_code <= 0;
        end else begin
            bus_rd_en <= 0;
            bus_wr_en <= 0;
            bus_rd_done <= 0;
            frame_end <= 0;
            spi_err <= 0;
            advance <= 0;

            if (state == IDLE) begin
                // Retain the mode and address through the frame_end strobe.
                mode <= 0;
                if (cs_fall) begin
                    state <= HEADER;
                    bit_idx <= 0;
                end
            end else if (cs_sync[1]) begin
                state <= IDLE;
                frame_end <= 1;
                spi_miso <= 0;
                spi_miso_oe <= 0;
                spi_io_oe <= 0;
                waiting <= 0;
                if (!bus_err && state != DONE && state != FAILED) begin
                    spi_err <= 1;
                    spi_err_code <= 3'd3;
                end
            end else if (bus_err || first_bit_late) begin
                // The decoder reports bus errors independently. A missing read
                // response at the launch deadline cancels all remaining words.
                state <= FAILED;
                spi_miso <= 0;
                spi_miso_oe <= 0;
                spi_io_oe <= 0;
                waiting <= 0;
                if (!bus_err) begin
                    spi_err <= 1;
                    spi_err_code <= 3'd1;
                end
            end else begin
                if (waiting && bus_rvalid) begin
                    waiting <= 0;
                end
                case (state)
                    HEADER: if (rise) begin
                        bit_idx <= bit_idx + 1'b1;
                        if (bit_idx == 15) begin
                            is_read <= shifted[15];
                            bus_addr <= shifted[14:8];
                            mode <= shifted[7:6];
                            quad <= shifted[5];
                            bus_eng <= shifted[4];
                            bad_header <= (|shifted[3:0]) || shifted[7:6]==2'b11 ||
                                          (shifted[7:6]==2'b01 && wrong_fifo);
                        end
                        if (bit_idx == 31) begin
                            if (bad_header || (mode==2'b10 && wraps)) begin
                                state <= FAILED;
                                spi_err <= 1;
                                spi_err_code <= 3'd2;
                            end else begin

                                state <= is_read ? DUMMY : DATA;
                                bus_rd_en <= is_read;
                                waiting <= is_read;
                            end
                        end
                    end
                    DUMMY: if (rise) begin
                        if (bit_idx==7) begin
                            bit_idx <= 0;
                            state <= DATA;
                        end else bit_idx <= bit_idx + 1'b1;
                    end
                    DATA: begin
                        // The previous address stays valid through write or
                        // read completion. The decoder consumes that strobe
                        // before seeing the next registered read request.
                        if (advance) begin
                            if (mode==2'b10) bus_addr <= bus_addr + 1'b1;
                            bus_rd_en <= is_read;
                            waiting <= is_read;
                        end
                        if (fall && is_read && quad) begin
                            spi_io_oe <= 1;
                            if (waiting && bus_rvalid) begin
                                spi_io_out <= bus_rdata[15:12];
                            end else begin
                                spi_io_out <= bus_wdata[15:12];
                            end
                        end else if (fall && is_read) begin
                            spi_miso_oe <= 1;
                            if (waiting && bus_rvalid) begin
                                spi_miso <= bus_rdata[15];
                            end else begin
                                spi_miso <= bus_wdata[15];
                            end
                        end
                        if (rise) begin
                            if (word_last) begin
                                bus_wr_en <= !is_read;
                                bus_rd_done <= is_read;
                                bit_idx <= 0;
                                if (words_rem==0) state <= DONE;
                                else begin

                                    advance <= 1;
                                end
                            end else bit_idx <= bit_idx + 1'b1;
                        end
                    end
                    DONE: begin
                        if (fall) begin
                            spi_miso <= 0;
                            spi_miso_oe <= 0;
                            spi_io_oe <= 0;
                        end
                        if (rise) begin
                            spi_err <= 1;
                            spi_err_code <= 3'd3;
                            state <= FAILED;
                        end
                    end
                    default: state <= FAILED;
                endcase
            end
        end
    end
endmodule
