// =============================================================================
// phy_accel.v -- Serial wire symbol expansion/contraction (Phase 3)
//
// TX: logical bit -> optional stuff insertion -> line encoder -> GPIO.
// RX: GPIO -> line decoder -> optional destuff check -> logical bit.
// CRC sits on the logical/payload side in sequencer_phase3, not on the wire.
//
// A transfer is committed only after the entire data symbol and any immediately
// required stuff symbol have completed. While commit_ready=0 the sequencer
// holds PC, OSR, ISR and .RPT counters. TX may still update the physical pin.
// No queued payload is consumed early. In RX, the fifth (or configured Nth)
// data bit is held until the following stuff bit has been checked.
// Each physical symbol (Manchester half-bit) occupies 1+delay ticks.
// NRZI starts from HIGH; configurable transition polarity. Manchester default
// maps 0 -> HIGH,LOW and 1 -> LOW,HIGH. Encoding 11 is a reserved NRZ bypass.
// Stuffing: opposite bit after N equal bits; optional ones-only mode inserts
// zero after N ones. An inserted bit seeds the next run in equal-bit mode.
// Separate TX/RX histories support alternating directions, but this core has
// one instruction stream (no simultaneous independent TX/RX issue).
// =============================================================================
`timescale 1ns/1ps
module phy_accel (
    input wire clk, rst_n,
    input wire tick_ready,      // Eligible tick, before master stall
    input wire attempt,         // tick_ready and no external/FIFO stall
    input wire tx_req, rx_req,  // Mutually exclusive valid serial operations
    input wire tx_bit, rx_pin,
    input wire [2:0] delay_ticks,
    input wire stuff_en,
    input wire [3:0] stuff_limit, // 0/1 -> 5; 2..15 supported
    input wire stuff_ones_only,
    input wire [1:0] encoding,
    input wire nrzi_on_one,
    input wire manchester_invert,
    input wire reset_stuff, reset_encoding, // SET MODE transition strobes
    input wire error_clear,
    input wire tick,            // every engine tick, including delay ticks
    input wire resync_en,       // re-align RX sampling on line transitions
    output wire resync,
    output wire [2:0] resync_ticks,
    output wire commit_ready,
    output wire tx_write,
    output wire tx_level,
    output wire rx_bit,
    output reg error_sticky
);
    reg [3:0] tx_run, rx_run;
    reg tx_last, rx_last;
    reg tx_prev_level, rx_prev_level;
    reg half_pending, first_level;
    reg stuff_pending, expected_stuff, held_bit;
    reg [2:0] extra_delay;

    wire active = tx_req || rx_req;
    wire manchester = (encoding == 2'b10);
    wire nrzi = (encoding == 2'b01);
    // A transition marks a symbol edge: restart the wait so that the next sample
    // lands near the middle of the symbol. Nothing is sampled on the edge tick.
    reg rx_seen;
    wire line_edge = tick && rx_pin != rx_seen;
    assign resync = resync_en && line_edge && rx_req && nrzi && delay_ticks != 0;
    assign resync_ticks = delay_ticks >> 1;

    // Manchester RX with resync decodes from the mid-bit transition itself
    // (four ticks per bit): the level after it is the bit. A small phase tracker
    // (eighth-tick units, 32 = one bit) says where the next mid-bit transition
    // is expected, so that sampling quantisation and edge jitter are averaged
    // out. Edges far from it are bit-boundary edges and are ignored.
    wire track = resync_en && rx_req && manchester;
    reg [4:0] phase;            // offset from the expected mid-bit transition
    reg [2:0] since_mid;        // ticks since the last decoded bit, saturating
    reg locked;
    wire [4:0] advanced = phase + 5'd8;
    wire in_window = advanced <= 5'd8 || advanced >= 5'd24;   // within one tick
    // Two mid-bit transitions are never closer than three ticks.
    wire mid_edge = line_edge && (!locked || (in_window && since_mid >= 3'd3));
    // Pull the estimate a quarter of the way toward this edge (rounded). Errors
    // too small to move it are counted, so that a steady clock difference still
    // gets corrected while random jitter averages out.
    wire signed [5:0] error = $signed({advanced[4], advanced});
    wire signed [5:0] quarter = (error + 6'sd2) >>> 2;
    reg signed [5:0] residual;
    wire small_err = (quarter == 6'sd0) && (error != 6'sd0);
    wire push_up = small_err && !error[5] && residual == 6'sd23;
    wire push_down = small_err && error[5] && residual == -6'sd23;
    wire signed [5:0] adjust = push_up ? 6'sd1 : push_down ? -6'sd1 : quarter;
    wire [4:0] corrected = advanced - adjust[4:0];
    // No mid-bit transition for 1.5 bit times is a code violation. Keep taking
    // bits so that the frame still ends, flagged, instead of hanging.
    wire lost = locked && tick && since_mid >= 3'd6 && !mid_edge;
    wire symbol_step = active && attempt && !resync &&
                       (track ? (mid_edge || lost) : (extra_delay == 0));
    wire symbol_done = track || !manchester || half_pending;

    // For Manchester, only the second half is a logical bit boundary.
    wire tx_logical = stuff_pending ? expected_stuff : tx_bit;
    wire rx_logical = nrzi ? ((rx_pin != rx_prev_level) == nrzi_on_one) :
                      manchester ? (rx_pin ^ manchester_invert) : rx_pin;
    wire logical_bit = tx_req ? tx_logical : rx_logical;
    assign tx_level = nrzi ? (tx_prev_level ^ (tx_logical == nrzi_on_one)) :
                      manchester ? ((half_pending ? tx_logical : ~tx_logical) ^ manchester_invert) :
                      tx_logical;
    assign tx_write = symbol_step && tx_req;

    wire [3:0] limit = (stuff_limit < 2) ? 4'd5 : stuff_limit;
    wire [3:0] old_run = tx_req ? tx_run : rx_run;
    wire old_last = tx_req ? tx_last : rx_last;
    // Counters never exceed limit; saturate defensively on a live config change.
    wire [3:0] next_run = stuff_ones_only && !logical_bit ? 4'd0 :
                          ((!stuff_ones_only && old_last != logical_bit) || old_run == 0) ? 4'd1 :
                          (old_run < limit ? old_run + 4'd1 : old_run);
    wire needs_stuff = stuff_en && !stuff_pending && (next_run >= limit);
    assign commit_ready = !active || (symbol_step && symbol_done && !needs_stuff);
    assign rx_bit = stuff_pending ? held_bit : rx_logical;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tx_run <= 0; rx_run <= 0;
            tx_last <= 0; rx_last <= 0;
            tx_prev_level <= 1; rx_prev_level <= 1;
            half_pending <= 0; first_level <= 0;
            stuff_pending <= 0; expected_stuff <= 0; held_bit <= 0;
            extra_delay <= 0; error_sticky <= 0; rx_seen <= 1;
            since_mid <= 0; locked <= 0; phase <= 0; residual <= 0;
        end else begin
            if (error_clear) error_sticky <= 0;
            if (tick) rx_seen <= rx_pin;
            if (tick) begin
                phase <= advanced;
                if (since_mid != 3'd7) since_mid <= since_mid + 3'd1;
            end
            if (track && symbol_step) begin
                since_mid <= 3'd1; locked <= 1;
                if (!locked) phase <= 5'd0;
                else if (mid_edge) phase <= corrected;
                if (!locked || quarter != 6'sd0 || push_up || push_down)
                    residual <= 6'sd0;
                else if (mid_edge && small_err)
                    residual <= error[5] ? residual - 6'sd1 : residual + 6'sd1;
                if (lost) error_sticky <= 1;
            end
            if (!rx_req) locked <= 0;
            // Firmware toggles modes only at instruction boundaries. Reset only
            // the affected histories; switching CRC alone must not break stuffing.
            if (reset_stuff) begin
                tx_run <= 0; rx_run <= 0;
                tx_last <= 0; rx_last <= 0;
                stuff_pending <= 0;
            end
            if (reset_encoding) begin
                tx_prev_level <= 1; rx_prev_level <= 1;
                half_pending <= 0;
            end
            if (tick_ready && extra_delay != 0)
                extra_delay <= extra_delay - 3'd1;
            if (resync)
                extra_delay <= 3'd0;

            if (symbol_step) begin
                if (!symbol_done) begin
                    half_pending <= 1;
                    first_level <= rx_pin;
                    extra_delay <= delay_ticks;
                end else begin
                    half_pending <= 0;
                    if (tx_req) tx_prev_level <= tx_level;
                    if (rx_req) rx_prev_level <= rx_pin;
                    if (rx_req && manchester && !track && first_level == rx_pin)
                        error_sticky <= 1; // Invalid Manchester; deterministic second-half decode.

                    if (stuff_pending) begin
                        if (rx_req && logical_bit != expected_stuff)
                            error_sticky <= 1;
                        stuff_pending <= 0;
                        if (tx_req) begin
                            tx_run <= stuff_ones_only ? 4'd0 : 4'd1;
                            tx_last <= expected_stuff;
                        end else begin
                            rx_run <= stuff_ones_only ? 4'd0 : 4'd1;
                            rx_last <= expected_stuff;
                        end
                    end else if (stuff_en) begin
                        if (tx_req) begin
                            tx_run <= next_run;
                            tx_last <= logical_bit;
                        end else begin
                            rx_run <= next_run;
                            rx_last <= logical_bit;
                        end
                        if (needs_stuff) begin
                            held_bit <= logical_bit;
                            expected_stuff <= stuff_ones_only ? 1'b0 : ~logical_bit;
                            stuff_pending <= 1;
                            extra_delay <= delay_ticks;
                        end
                    end
                end
            end
        end
    end
endmodule
