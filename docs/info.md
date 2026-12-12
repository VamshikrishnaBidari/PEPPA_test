## How it works
Phase 3.12 engine with 16 instruction words, 32-bit datapath, and JTAG support. A temporary pin adapter exposes programming and live engine observations. No production SPI, SRAM, FIFO storage or CPU is included.

## How to test
After reset, hold ena high for an idle rising edge before issuing commands. uio[4] latches ui_in[4:0] as a write address, uio[5] writes ui_in as a byte, uio[6] issues the configured event(s). Address latch takes priority. Inputs must be stable for the rising clock edge. uio[3:0] are the engine GPIO. Raw ena immediately disables pad OE; the internal engine enable is sampled and can take one more edge to stop.

uo_out is a **registered observation byte**: place read address on ui_in[4:0], then sample uo_out after the next rising edge. Page 0 ready/status reflects the pre-edge value. If descriptor valid and sampled ready are both high, the descriptor was accepted at that edge. Keep valid asserted independently of ready, then deassert without an extra offered edge. RX start must follow sampled RX-ready. All GPIO protocol outputs and the core FIFO handshake remain unpipelined. This is a diagnostic adapter, not a production FIFO/host interface.
