// =============================================================================
// irq_regs.v -- interrupt controller register window, 16 x 16-bit (0x20-0x2F)
//
//  off name              access  fields
//  00  IRQ_RAW_STATUS    R       see irq_event_capture
//  01  IRQ_ENABLE_MASK   RW      reset 0
//  02  IRQ_PENDING       R       raw & mask
//  03  IRQ_PENDING_CLEAR W1C     [7:0] -> irq_ext_clear, [9,10,11,14,15] sticky
//                                bits, [11] also -> phy_error_clear
//  04  IRQ_FAULT_ACTIONS RW      2 bits per cause (irq_recovery_fsm). reset 0
//  05  IRQ_FAULT_CAUSE   R/W1C   [5:0] result-status bits seen, [6] config, [7] watchdog
//  06  IRQ_TX_THRESHOLD  RW      [8:0] assert level (<=), [15:12] hysteresis. reset 0x1000
//  07  IRQ_RX_THRESHOLD  RW      [8:0] assert level (>=, 0 = off), [15:12] hysteresis
//  08  IRQ_FAULT_DETAIL  R       result_bits of the last faulty frame
//  09  IRQ_DROP_STALL    R/W     [15:8] Tier-1 frame-drop count, [7:0] stall flags at the
//                                last fault. Any write clears the drop count.
//  0A  IRQ_RETRY_CFG     RW      [3:0] max retries (reset 3, 0 = never restart),
//                                [4] auto re-arm (reset 1), [15:8] recovery step
//                                timeout in 64-clock units (reset 0xFF)
//  0B  IRQ_RECOVERY_STATUS R     [0] disarmed [1] busy [2] lockout [3] step failed
//                                [7:4] FSM state [11:8] retry count [14:12] last host/FIFO
//                                error code
//  0C  IRQ_HOLDOFF       RW      [7:0] watermark coalescing window, 64-clock units
//  0D  IRQ_WDOG_LIMIT    RW      [11:0] engine ticks without a commit, 0 = off
//  0E  IRQ_WDOG_CTRL     RW      [0] enable, [15:8] legitimate-wait ignore mask (reset 0xC0)
//  0F  IRQ_CONTROL       R/W     W: [2] manual disarm (level), [4] release hold/lockout,
//                                [5] recover now.  R: [15:8] = 0x21 (merged build v2.1),
//                                [2] manual disarm
// =============================================================================
`timescale 1ns/1ps
module irq_regs (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        wr_en,
    input  wire [3:0]  wr_addr,
    input  wire [15:0] wr_data,
    input  wire [3:0]  rd_addr,
    output reg  [15:0] rd_data,
    output wire        wr_err,
    // configuration
    output reg  [15:0] mask,
    output reg  [15:0] actions,
    output reg  [15:0] tx_thr,
    output reg  [15:0] rx_thr,
    output reg  [15:0] retry_cfg,
    output reg  [7:0]  holdoff,
    output reg  [11:0] wd_limit,
    output reg         wd_enable,
    output reg  [7:0]  wd_ignore,
    output reg         manual_disarm,
    // pulses
    output reg  [15:0] clr_pending,
    output reg  [7:0]  clr_cause,
    output reg         clr_drop,
    output reg         cmd_release,
    output reg         cmd_recover,
    // read sources
    input  wire [15:0] raw,
    input  wire [15:0] pending,
    input  wire [7:0]  cause,
    input  wire [15:0] detail,
    input  wire [7:0]  drop_cnt,
    input  wire [7:0]  stall_snap,
    input  wire [15:0] recov_status
);
    assign wr_err = (wr_addr == 4'h0) || (wr_addr == 4'h2) || (wr_addr == 4'h8) || (wr_addr == 4'hB);

    wire g_m, g_a, g_tx, g_rx, g_rc, g_h, g_wl, g_wi;
    cg_cell u_cg_m  (.clk(clk), .en(wr_en && wr_addr == 4'h1), .gclk(g_m));
    cg_cell u_cg_a  (.clk(clk), .en(wr_en && wr_addr == 4'h4), .gclk(g_a));
    cg_cell u_cg_tx (.clk(clk), .en(wr_en && wr_addr == 4'h6), .gclk(g_tx));
    cg_cell u_cg_rx (.clk(clk), .en(wr_en && wr_addr == 4'h7), .gclk(g_rx));
    cg_cell u_cg_rc (.clk(clk), .en(wr_en && wr_addr == 4'hA), .gclk(g_rc));
    cg_cell u_cg_h  (.clk(clk), .en(wr_en && wr_addr == 4'hC), .gclk(g_h));
    cg_cell u_cg_wl (.clk(clk), .en(wr_en && wr_addr == 4'hD), .gclk(g_wl));
    cg_cell u_cg_wi (.clk(clk), .en(wr_en && wr_addr == 4'hE), .gclk(g_wi));

    always @(posedge g_m  or negedge rst_n) if (!rst_n) mask      <= 16'd0;    else mask      <= wr_data;
    always @(posedge g_a  or negedge rst_n) if (!rst_n) actions   <= 16'd0;    else actions   <= wr_data;
    always @(posedge g_tx or negedge rst_n) if (!rst_n) tx_thr    <= 16'h1000; else tx_thr    <= wr_data;
    always @(posedge g_rx or negedge rst_n) if (!rst_n) rx_thr    <= 16'h1000; else rx_thr    <= wr_data;
    always @(posedge g_rc or negedge rst_n) if (!rst_n) retry_cfg <= 16'hFF13; else retry_cfg <= wr_data;
    always @(posedge g_h  or negedge rst_n) if (!rst_n) holdoff   <= 8'd0;     else holdoff   <= wr_data[7:0];
    always @(posedge g_wl or negedge rst_n) if (!rst_n) wd_limit  <= 12'd0;    else wd_limit  <= wr_data[11:0];
    always @(posedge g_wi or negedge rst_n) if (!rst_n) begin wd_enable <= 1'b0; wd_ignore <= 8'hC0; end
                                            else        begin wd_enable <= wr_data[0]; wd_ignore <= wr_data[15:8]; end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            manual_disarm <= 1'b0;
            clr_pending <= 16'd0; clr_cause <= 8'd0; clr_drop <= 1'b0;
            cmd_release <= 1'b0; cmd_recover <= 1'b0;
        end else begin
            clr_pending <= 16'd0; clr_cause <= 8'd0; clr_drop <= 1'b0;
            cmd_release <= 1'b0; cmd_recover <= 1'b0;
            if (wr_en) begin
                case (wr_addr)
                4'h3: clr_pending <= wr_data;
                4'h5: clr_cause <= wr_data[7:0];
                4'h9: clr_drop  <= 1'b1;
                4'hF: begin
                          manual_disarm <= wr_data[2];
                          cmd_release   <= wr_data[4];
                          cmd_recover   <= wr_data[5];
                      end
                default: begin end
                endcase
            end
        end
    end

    always @* begin
        case (rd_addr)
        4'h0: rd_data = raw;
        4'h1: rd_data = mask;
        4'h2: rd_data = pending;
        4'h4: rd_data = actions;
        4'h5: rd_data = {8'd0, cause};
        4'h6: rd_data = tx_thr;
        4'h7: rd_data = rx_thr;
        4'h8: rd_data = detail;
        4'h9: rd_data = {drop_cnt, stall_snap};
        4'hA: rd_data = retry_cfg;
        4'hB: rd_data = recov_status;
        4'hC: rd_data = {8'd0, holdoff};
        4'hD: rd_data = {4'd0, wd_limit};
        4'hE: rd_data = {wd_ignore, 7'd0, wd_enable};
        4'hF: rd_data = {8'h21, 5'd0, manual_disarm, 2'd0};
        default: rd_data = 16'd0;
        endcase
    end
endmodule
