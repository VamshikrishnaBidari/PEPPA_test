`timescale 1ns/1ps
`default_nettype none
module tt_um_protocol_emulator (
    input wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input wire ena, clk, rst_n
);
`ifdef P4_FLOPS
    localparam USE_SRAM = 0;
`else
    localparam USE_SRAM = 1;
`endif
    // Asynchronous assertion, synchronized release. Re-selection starts parked.
    wire reset_req_n = rst_n && ena;
    (* ASYNC_REG="TRUE" *) reg [1:0] rs;
    always @(posedge clk or negedge reset_req_n)
        if (!reset_req_n) rs <= 0;
        else rs <= {rs[0],1'b1};
    wire reset_n = rs[1];
    wire spi_miso, miso_oe, irq_out;
    wire wr, rd, rd_done, fixed_burst, frame_end, spi_err;
    wire [2:0] spi_code;
    wire [6:0] addr;
    wire [15:0] wd;
    reg [15:0] rdata;
    reg rvalid, bus_err;
    host_spi_ctrl_v2 u_spi (
        .clk(clk),.rst_n(reset_n),.spi_cs_n(ui_in[0]),.spi_sclk(ui_in[1]),.spi_mosi(ui_in[2]),
        .spi_miso(spi_miso),.spi_miso_oe(miso_oe),.bus_wr_en(wr),.bus_rd_en(rd),.bus_addr(addr),
        .bus_wdata(wd),.bus_rdata(rdata),.bus_rvalid(rvalid),.bus_err(bus_err),
        .bus_fixed(fixed_burst),.bus_rd_done(rd_done),.frame_end(frame_end),.spi_err(spi_err),.spi_err_code(spi_code));
    assign uo_out = {4'b0,(spi_miso & miso_oe & ena & reset_n),1'b0,(irq_out & ena & reset_n),1'b0};
    wire [3:0] pad_out, pad_oe, pad_sync;
    reg [3:0] od_mask;
    wire run_armed;
    assign uio_out = {4'b0,pad_out & ~od_mask};
    assign uio_oe = {4'b0,pad_oe & (~od_mask | ~pad_out) & {4{ena & rst_n & reset_n & run_armed}}};

    reg host_enable, atomic_rx;
    reg [3:0] board_mask;
    wire engine_enable, restart_ready, csr_ready, imem_ready, csr_error;
    wire phy_error, config_fault, frame_fault, frame_busy, result_valid, rx_start_ready;
    wire [5:0] result_status, rx_bits;
    wire [15:0] result_bits, csr_rdata, imem_rdata;
    wire [31:0] result_crc, engine_rx;
    wire rx_last, engine_push, engine_pop;
    wire tick, commit, frame_active, frame_accept, rx_accept, descriptor_mode;
    wire tx_starve, rx_overflow;
    wire [7:0] stalls, irq_flags, irq_clear;
    wire [4:0] pc, unused_mode;
    wire [15:0] instr;
    reg [15:0] desc[0:5];
    reg desc_valid;
    wire desc_ready;
    wire recovery_busy, recovery_hold;
    wire [1:0] result_action;
    wire rec_valid;
    wire [2:0] rec_op;
    wire [1:0] rec_mask;
    wire irq_phy_clear, irq_csr_ready, irq_csr_err;
    wire [15:0] irq_rdata;
    wire irq_sel = addr[6:5]==2'b01;
    reg irq_rd_pending, irq_wr_pending;
    wire native_sel = addr>=7'h50 && addr<=7'h65;
    wire imem_sel = addr<7'h20;
    wire desc_sel = addr>=7'h66 && addr<=7'h6b;
    wire [4:0] native_addr = addr[4:0]-5'h10;
    wire engine_config_ok = csr_ready && !recovery_busy && !recovery_hold && !host_enable;
    wire fifo_safe = !engine_enable && !frame_busy && !recovery_busy;
    wire cmd_wr = wr && addr==7'h4e;
    wire h_start = cmd_wr && wd==16'h0001 && engine_enable && !run_armed && !recovery_busy && !recovery_hold && !frame_fault && !config_fault;
    wire h_restart = cmd_wr && wd==16'h0002 && restart_ready && !host_enable && !recovery_busy;
    wire h_rxstart = cmd_wr && wd==16'h0004 && rx_start_ready && !recovery_busy;
    wire h_ack = cmd_wr && wd==16'h0008 && result_valid && !recovery_busy;
    wire h_submit = cmd_wr && wd==16'h0010 && !desc_valid && !recovery_busy && !recovery_hold;
    wire h_flush_tx = cmd_wr && wd==16'h0020 && fifo_safe;
    wire h_flush_rx = cmd_wr && wd==16'h0040 && fifo_safe;
    wire h_phy = cmd_wr && wd==16'h0080 && !frame_active;
    wire host_exec = h_start|h_restart|h_rxstart|h_ack|h_submit|h_flush_tx|h_flush_rx|h_phy;
    // Host STOP remains possible during automatic recovery. Other commands
    // must be legal. ACK is prohibited while a recovery decision is pending.
    wire rec_grant = rec_valid && !host_exec &&
        ((rec_op==1 && result_valid) ||
         (rec_op==2 && !frame_busy && !engine_enable) ||
         (rec_op==3 && restart_ready) ||
         (rec_op==4 && engine_enable && host_enable && !run_armed) ||
         (rec_op==5 && !frame_busy));
    wire restart = h_restart || (rec_grant && rec_op==3);
    wire start = h_start || (rec_grant && rec_op==4);
    wire ack = h_ack || (rec_grant && rec_op==1);
    wire flush_tx = h_flush_tx || (rec_grant && rec_op==2 && rec_mask[0]);
    wire flush_rx = h_flush_rx || (rec_grant && rec_op==2 && rec_mask[1]);
    wire rx_pending;
    wire atomic_finish = atomic_rx && result_valid && rx_pending;
    // Atomic mode discards faulty RX frames even when configured report-only.
    // Completed good frames publish only while normal execution owns them.
    wire rollback = (rec_grant && rec_op==5) || restart ||
                    (atomic_finish && ((|result_status) || recovery_hold));
    wire publish = atomic_finish && result_status==0 && !recovery_hold;
    reg [15:0] tx_lo,tx_hi;
    reg tx_lo_valid,tx_hi_valid;
    reg fixed_tx_half;
    reg [1:0] fixed_rx_part;
    reg frame_bus_failed;
    wire [31:0] tx_head;
    wire [38:0] rx_head;
    wire tx_full,tx_empty,rx_full,rx_empty;
    wire rx_capacity_full,rx_input_busy;
    // Keep the cause across rollback, result ACK and automatic restart.
    // A newly accepted frame starts with a fresh cause; true capacity takes
    // precedence if both conditions were asserted at the failure edge.
    reg rx_fault_capacity, rx_fault_service;
    always @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            rx_fault_capacity <= 0; rx_fault_service <= 0;
        end else if (rx_overflow) begin
            rx_fault_capacity <= rx_capacity_full;
            rx_fault_service <= !rx_capacity_full && rx_input_busy;
        end else if (frame_accept) begin
            rx_fault_capacity <= 0; rx_fault_service <= 0;
        end
    end
    wire [8:0] tx_count,rx_count;
    wire tx_access_ok = !recovery_busy && !recovery_hold;
    wire tx_stream_push = wr && fixed_burst && addr==7'h44 && fixed_tx_half && tx_access_ok && !tx_full;
    wire tx_manual_push = wr && !fixed_burst && addr==7'h46 && wd==1 && tx_lo_valid && tx_hi_valid && tx_access_ok && !tx_full;
    wire tx_push = tx_stream_push || tx_manual_push;
    wire [31:0] tx_wdata = {tx_stream_push ? wd : tx_hi,tx_lo};
    wire rx_stream_pop = rd_done && fixed_burst && addr==7'h40 && fixed_rx_part==2 && !rx_empty;
    wire rx_manual_pop = wr && !fixed_burst && addr==7'h43 && wd==1 && !rx_empty;
    wire rx_pop = rx_stream_pop || rx_manual_pop;
    wire mem_en,mem_we;
    wire [8:0] mem_addr;
    wire [31:0] mem_wdata,mem_rdata;
    p4_fifo #(.USE_SRAM(USE_SRAM)) u_fifo (
        .clk(clk),.rst_n(reset_n),.flush_tx(flush_tx),.flush_rx(flush_rx),
        .tx_push(tx_push),.tx_wdata(tx_wdata),.tx_full(tx_full),.tx_count(tx_count),
        .tx_pop(engine_pop),.tx_head(tx_head),.tx_empty(tx_empty),
        .rx_push(engine_push),.rx_wdata({rx_last,rx_bits,engine_rx}),.rx_full(rx_full),.rx_count(rx_count),
        .rx_pop(rx_pop),.rx_head(rx_head),.rx_empty(rx_empty),
        .rx_mark(rx_accept && atomic_rx),.rx_commit(publish),.rx_rollback(rollback),.rx_pending(rx_pending),
        .mem_en(mem_en),.mem_we(mem_we),.mem_addr(mem_addr),.mem_wdata(mem_wdata),.mem_rdata(mem_rdata),
        .rx_capacity_full(rx_capacity_full),.rx_input_busy(rx_input_busy));
`ifndef P4_FLOPS
    RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
        .A_CLK(clk),.A_MEN(mem_en),.A_WEN(mem_en & mem_we),.A_REN(mem_en & ~mem_we),
        .A_ADDR(mem_addr),.A_DIN(mem_wdata),.A_DLY(1'b1),.A_DOUT(mem_rdata),.A_BM(32'hFFFFFFFF),
        .A_BIST_CLK(1'b0),.A_BIST_EN(1'b0),.A_BIST_MEN(1'b0),.A_BIST_WEN(1'b0),.A_BIST_REN(1'b0),
        .A_BIST_ADDR(9'd0),.A_BIST_DIN(32'd0),.A_BIST_BM(32'd0));
`else
    assign mem_rdata = 32'd0;
`endif

    sequencer_phase3_12 #(.IMEM_DEPTH(5),.JTAG_TMS_ENABLE(1)) u_engine (
        .clk(clk),.rst_n(reset_n),.csr_valid(wr && native_sel && engine_config_ok),.csr_ready(csr_ready),
        .csr_error(csr_error),.csr_address(native_addr),.csr_read_address(native_addr),.csr_wdata(wd),.csr_rdata(csr_rdata),
        .imem_valid(wr && imem_sel && engine_config_ok),.imem_ready(imem_ready),.imem_address(addr[4:0]),
        .imem_wdata(wd),.imem_rdata(imem_rdata),.engine_restart(restart),.engine_restart_ready(restart_ready),
        .desc_valid(desc_valid),.desc_ready(desc_ready),.desc_length(desc[0]),.desc_crc_start(desc[1]),
        .desc_crc_end(desc[2]),.desc_stuff_end(desc[3]),.desc_encode_end(desc[4]),.desc_append_start(desc[5]),
        .rx_start(h_rxstart),.rx_start_ready(rx_start_ready),.frame_busy(frame_busy),.frame_fault(frame_fault),
        .frame_result_valid(result_valid),.frame_result_ready(ack),.frame_result_status(result_status),
        .frame_result_bits(result_bits),.frame_result_crc(result_crc),.rx_fifo_last(rx_last),.rx_fifo_valid_bits(rx_bits),
        .seq_start(start),.seq_en(engine_enable),.wrap_bottom(5'd0),.wrap_top(5'd31),.out_pin_idx(2'd0),.in_pin_idx(2'd0),
        .sideset_pin_b0(1'b1),.sideset_pin_b1(1'b0),.gpio_output_mask(board_mask),
        .phy_error_clear(h_phy | irq_phy_clear),.phy_error(phy_error),.config_fault(config_fault),
        .tx_fifo_data(tx_head[7:0]),.tx_fifo_data_hi(tx_head[31:8]),.tx_fifo_empty(tx_empty),.tx_fifo_ren(engine_pop),
        .rx_fifo_data(engine_rx),.rx_fifo_full(rx_full),.rx_fifo_wen(engine_push),
        .gpio_pin_in(uio_in[0]),.gpio_pin(),.gpio_pindir(),.sideset_pin(),.gpio_pads_in_hi(uio_in[3:1]),
        .gpio_pads_out(pad_out),.gpio_pads_oe(pad_oe),.irq_ext_clear(irq_clear),.irq_flags(irq_flags),.mode_flags(unused_mode),
        .obs_tick(tick),.obs_commit(commit),.obs_armed(run_armed),.obs_frame_active(frame_active),.obs_frame_accept(frame_accept),
        .obs_rx_accept(rx_accept),.obs_descriptor_mode(descriptor_mode),.obs_tx_starve(tx_starve),.obs_rx_overflow(rx_overflow),
        .obs_stalls(stalls),.obs_pc(pc),.obs_instr(instr),.obs_gpio_in(pad_sync));

    reg [2:0] last_error;
    reg event_valid;
    reg [2:0] event_code;
    // Reject policy changes during recovery. Read trace only once frozen.
    wire irq_wr_allow = !(addr==7'h24 && recovery_busy);
    irq_interface #(.LA_DEPTH(4),.LA_PTR_W(2),.ENABLE_HOLDOFF(0),.RX_ROLLBACK_EN(1)) u_irq (
        .clk(clk),.rst_n(reset_n),.csr_sel(irq_sel),.csr_addr(addr[4:0]),.csr_wr_en(wr && irq_wr_allow),
        .csr_rd_en(rd),.csr_wdata(wd),.csr_rdata(irq_rdata),.csr_ready(irq_csr_ready),.csr_err(irq_csr_err),
        .irq_flags(irq_flags),.irq_ext_clear(irq_clear),.phy_error(phy_error),.phy_error_clear(irq_phy_clear),
        .config_fault(config_fault),.frame_fault(frame_fault),.instr_commit(commit),.frame_active(frame_active),.frame_busy(frame_busy),
        .frame_result_valid(result_valid),.frame_result_status(result_status),.frame_result_bits(result_bits),
        .engine_restart_ready(restart_ready),.run_armed(run_armed),.engine_tick(tick),.stall_flags(stalls),
        .host_seq_en(host_enable),.seq_en_gated(engine_enable),.la_hi_done(rd_done && addr==7'h37),
        .recovery_busy(recovery_busy),.recovery_hold(recovery_hold),.result_action(result_action),
        .rec_cmd_valid(rec_valid),.rec_cmd_opcode(rec_op),.rec_cmd_flush_mask(rec_mask),.rec_cmd_grant(rec_grant),
        .tx_fifo_count(tx_count),.rx_fifo_count(rx_count),.tx_underrun(tx_starve),.rx_overflow(rx_overflow),
        .host_tx_push_full(event_valid && event_code==3'd5),.host_rx_pop_empty(event_valid && event_code==3'd6),.bridge_err_pulse(event_valid),.bridge_err_code(event_code),
        .gpio_in({4'b0,pad_sync}),.gpio_out(uio_out),.gpio_oe(uio_oe),
        .desc_accepted(frame_accept),.fifo_tx_pop(engine_pop && !tx_empty),.fifo_rx_push(engine_push && !rx_full),
        .pc(pc),.instr(instr),.irq_out(irq_out),.la_trig_out());

    // All host requests are registered by the SPI block. Read results are
    // captured here. Error codes are sticky until explicit clear. A failing
    // word aborts the remaining burst; earlier accepted words stay committed.
    reg [15:0] read_value;
    reg [2:0] rd_error, wr_error;
    // Published occupancy is not the same as prefetched-head validity.
    // Wait for a registered head, within the SPI launch deadline; cancel on
    // transaction abort, bridge error or RX flush. No speculative pop.
    reg rx_hold, rx_rd_wait;
    wire rd_go = (rd || rx_rd_wait) && !frame_end && !spi_err;
    always @* begin
        rd_error=0; read_value=0; rx_hold=0;
        if (imem_sel) begin
            if (!imem_ready) rd_error=4;
            else read_value=imem_rdata;
        end else if (native_sel) read_value=csr_rdata;
        else if (desc_sel) begin
            case(addr[2:0])
                6:read_value=desc[0]; 7:read_value=desc[1]; 0:read_value=desc[2];
                1:read_value=desc[3]; 2:read_value=desc[4]; 3:read_value=desc[5];
                default:read_value=0;
            endcase
        end else if (!irq_sel) begin
            case(addr)
                7'h40,7'h41,7'h42: begin
                    if (rx_empty) begin
                        if (rx_count==0) rd_error=3'd6;
                        else rx_hold=1;
                    end
                    else if ((fixed_burst && fixed_rx_part==0)||(!fixed_burst&&addr==7'h40)) read_value=rx_head[15:0];
                    else if ((fixed_burst && fixed_rx_part==1)||(!fixed_burst&&addr==7'h41)) read_value=rx_head[31:16];
                    else read_value={9'b0,rx_head[38:32]};
                end
                7'h47:read_value={4'd0,rx_fault_service,rx_fault_capacity,rx_capacity_full,rx_input_busy,(USE_SRAM!=0),rx_pending,tx_hi_valid,tx_lo_valid,rx_full,tx_empty,rx_empty,tx_full};
                7'h48:read_value={14'd0,atomic_rx,host_enable};
                7'h49:read_value={recovery_hold,recovery_busy,engine_enable,run_armed,rx_empty,tx_full,frame_fault,frame_busy,result_valid,
                                   rx_start_ready,!desc_valid,restart_ready,imem_ready,csr_ready,config_fault,phy_error};
                7'h4a:read_value={8'd0,od_mask,board_mask};
                7'h4b:read_value={7'd0,tx_count};
                7'h4c:read_value={7'd0,rx_count};
                7'h4d:read_value={13'd0,last_error};
                7'h4f:read_value=16'h0401;
                7'h6c:read_value={result_valid,9'd0,result_status};
                7'h6d:read_value=result_bits;
                7'h6e:read_value=result_crc[15:0];
                7'h6f:read_value=result_crc[31:16];
                default:rd_error=2;
            endcase
        end
    end
    always @* begin
        wr_error=0;
        if (imem_sel || native_sel) begin
            if (!engine_config_ok) wr_error=4;
            else if (native_sel && csr_error) wr_error=2;
        end else if (desc_sel) begin
            if (desc_valid || recovery_busy || recovery_hold) wr_error=1;
        end else if (irq_sel) begin
            if (!irq_wr_allow) wr_error=1;
        end else case(addr)
            7'h43: if (wd!=1) wr_error=2; else if (rx_empty) wr_error=(rx_count==0) ? 3'd6 : 3'd1;
            7'h44,7'h45: begin
                if (!tx_access_ok) wr_error=1;
                else if (fixed_burst && fixed_tx_half && tx_full) wr_error=5;
            end
            7'h46: begin
                if (wd!=1) wr_error=2;
                else if (!tx_access_ok) wr_error=1;
                else if (!(tx_lo_valid && tx_hi_valid)) wr_error=3;
                else if (tx_full) wr_error=5;
            end
            7'h48: if (|wd[15:2]) wr_error=2;
                   else if ((wd[1]!=atomic_rx && !engine_config_ok) ||
                            (wd[0] && !host_enable && (recovery_busy || recovery_hold || frame_fault || config_fault))) wr_error=4;
            7'h4a: if (|wd[15:8] || !engine_config_ok) wr_error=4;
            7'h4d: if (wd!=1) wr_error=2;
            7'h4e: if (!host_exec) wr_error=4;
            default:wr_error=2;
        endcase
    end
    // A single shared fault reporting path, set wins clear.
    wire partial_entry = frame_end && fixed_burst &&
                ((addr==7'h44 && fixed_tx_half) || (addr==7'h40 && fixed_rx_part!=0));
    wire [2:0] new_error = spi_err ? spi_code :
        (wr && wr_error!=0) ? wr_error :
        (rd_go && rd_error!=0) ? rd_error :
        (irq_wr_pending && irq_csr_err) ? 3'd2 :
        partial_entry && !frame_bus_failed ? 3'd3 : 3'd0;
    integer i;
    always @(posedge clk or negedge reset_n) begin
        if (!reset_n) begin
            host_enable<=0; atomic_rx<=0; board_mask<=0; od_mask<=0; desc_valid<=0;
            for (i=0;i<6;i=i+1) desc[i]<=0;
            tx_lo<=0; tx_hi<=0; tx_lo_valid<=0; tx_hi_valid<=0;
            fixed_tx_half<=0; fixed_rx_part<=0; frame_bus_failed<=0;
            last_error<=0; event_valid<=0; event_code<=0;
            rdata<=0; rvalid<=0; bus_err<=0; rx_rd_wait<=0; irq_rd_pending<=0; irq_wr_pending<=0;
        end else begin
            rvalid<=0;
            bus_err<= (wr && wr_error!=0) || (rd_go && rd_error!=0) || (irq_wr_pending && irq_csr_err);
            irq_rd_pending<=rd && irq_sel;
            irq_wr_pending<=wr && irq_sel && irq_wr_allow;
            rx_rd_wait <= rd_go && rx_hold && !flush_rx;
            if (rd_go && !irq_sel && rd_error==0 && !rx_hold &&
                !(rx_rd_wait && flush_rx)) begin rdata<=read_value; rvalid<=1; end
            if (irq_rd_pending) begin rdata<=irq_rdata; rvalid<=1; end
            event_valid<=new_error!=0;
            event_code<=new_error;
            if (wr && addr==7'h4d && wd==1) last_error<=0;
            if (new_error!=0) last_error<=new_error;
            if (desc_valid && desc_ready) desc_valid<=0;
            if (restart) desc_valid<=0;
            else if (h_submit) desc_valid<=1;
            if (wr && wr_error==0) begin
                case(addr)
                    7'h48: begin host_enable<=wd[0]; atomic_rx<=wd[1]; end
                    7'h4a: begin board_mask<=wd[3:0]; od_mask<=wd[7:4]; end
                    7'h44: if (fixed_burst) begin
                        fixed_tx_half<=!fixed_tx_half;
                        if (!fixed_tx_half) tx_lo<=wd;
                        tx_lo_valid<=0; tx_hi_valid<=0;
                    end else begin tx_lo<=wd; tx_lo_valid<=1; end
                    7'h45: begin tx_hi<=wd; tx_hi_valid<=1; end
                    default: begin end
                endcase
                if (desc_sel) begin
                    case(addr)
                        7'h66:desc[0]<=wd; 7'h67:desc[1]<=wd; 7'h68:desc[2]<=wd;
                        7'h69:desc[3]<=wd; 7'h6a:desc[4]<=wd; 7'h6b:desc[5]<=wd;
                        default: begin end
                    endcase
                end
            end
            // RX head may be prefetched but is consumed only on the last
            // bit of the metadata word. Do not advance on read request.
            if (rd_done && fixed_burst && addr==7'h40)
                fixed_rx_part <= (fixed_rx_part==2) ? 0 : fixed_rx_part+1'b1;
            if (tx_manual_push || flush_tx || restart) begin tx_lo_valid<=0; tx_hi_valid<=0; end
            if (bus_err || spi_err) frame_bus_failed<=1;
            if (frame_end) begin
                frame_bus_failed<=0;
                fixed_tx_half<=0; fixed_rx_part<=0;
                if (partial_entry || spi_err) begin tx_lo_valid<=0; tx_hi_valid<=0; end
            end
        end
    end
    // Keep synthesis lint explicit for signals used by the shared interfaces.
    wire _unused = &{1'b0, ui_in[7:3],uio_in[7:4],unused_mode,descriptor_mode,
                    irq_csr_ready,result_action,mem_en,mem_we,mem_addr,mem_wdata};
endmodule
`default_nettype wire
