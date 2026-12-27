// Phase 3.10 -- Local writable IMEM with registered lookahead fetch.
//
// By construction the host accesses IMEM only while the engine is stopped.
// Host readback and execution therefore share one address/read-mux tree.
// Instruction storage has no reset: load the complete program before start
// (INIT_FILE is a simulation convenience). Only the output/fault registers
// reset. Program counter addresses remain 5 bits irrespective of bank depth.
// A smaller bank does not alias an invalid PC into another instruction.
`timescale 1ns/1ps
module instr_mem_v4 #(
    parameter integer ADDR_WIDTH = 5, // 1..5; default 32 words
    parameter INIT_FILE = ""
)(
    input wire clk,
    input wire rst_n,
    input wire [4:0] addr, // next_pc, not current pc
    input wire fetch_en,
    output reg [15:0] instr_out,
    output reg addr_fault,
    input wire host_access,
    input wire load_en,
    input wire [ADDR_WIDTH-1:0] load_addr,
    input wire [15:0] load_data,
    output wire [15:0] readback
);
    /* verilator lint_off MULTIDRIVEN */
    reg [15:0] mem [0:(1<<ADDR_WIDTH)-1];
    /* verilator lint_on MULTIDRIVEN */
    initial if (INIT_FILE != "") $readmemh(INIT_FILE, mem);

    wire [ADDR_WIDTH-1:0] read_address =
        host_access ? load_addr : addr[ADDR_WIDTH-1:0];
    wire [15:0] read_data = mem[read_address];
    wire addr_in_range = (addr >> ADDR_WIDTH) == 0;

    // Same stopped-state host readback semantics as Phase 3.9, but the
    // port is intentionally unavailable while armed or running.
    assign readback = host_access ? read_data : 16'd0;

    genvar w;
    generate
        for (w = 0; w < (1 << ADDR_WIDTH); w = w + 1) begin : g_imem_cg
            wire gclk_w;
            cg_cell u_cg_w (
                .clk  (clk),
                .en   (host_access && load_en && (load_addr == w[ADDR_WIDTH-1:0])),
                .gclk (gclk_w)
            );
            always @(posedge gclk_w) begin
                mem[w] <= load_data;
            end
        end
    endgenerate

    wire gclk_fetch;
    cg_cell u_cg_fetch (
        .clk  (clk),
        .en   (fetch_en && !host_access),
        .gclk (gclk_fetch)
    );
    always @(posedge gclk_fetch or negedge rst_n) begin
        if (!rst_n) begin
            // Reserved SET no-op; fetching PC 0 on start replaces this word
            // before an instruction can be executed.
            instr_out <= 16'h07c0;
            addr_fault <= 1'b0;
        end else begin
            if (addr_in_range && !addr_fault)
                instr_out <= read_data;
            else begin
                instr_out <= 16'h07c0;
                addr_fault <= 1'b1;
            end
        end
    end
endmodule
