# Phase 4.8: selected candidate and measurements

We deliberately retained universal single-lane SPI and did not add quad-SPI, extra pins, replay hardware or a DMA inside the ASIC. Baseline can be used by any SPI controller that satisfies the timing contract. Pico binary transfer option is experimental; no hardware USB/DMA benchmark has been performed.

## Buffer options and selected candidate
- Reference: 4 TX × 32 bits + 4 RX × 39 bits implemented using register arrays. Small and useful for correctness comparison, insufficient for most long high-rate frames.
- Initial 2 KiB candidate: 512 × 32 single-port macro. TX uses rows 0–255, 256 × 32 bits = 1024 bytes. RX uses rows 256–511 as 128 data+metadata row pairs: 128 × 32 payload = 512 bytes; 7 metadata bits per entry occupy the second row. This simple layout wastes unused metadata bits but avoids cross-entry packing/unpacking logic and permits rollback with circular pointers.
- No confirmed compatible dual-port 2 KiB macro was provided. This candidate uses one port with registered arbitration, one pending write per direction, TX prefetch with two returned slots, RX head prefetch, separate pointers for published and tentative RX. Both versions share API. The SRAM is NOT reset; logical pointers invalidate old contents. A real macro must satisfy the assumed one-clock latency. This is not yet a final area-optimized macro selection.
- 4 KiB, dual-port or banked SRAM are still decisions for physical comparison. A dual-port design is not required at present host throughput. The 2 KiB candidate cannot store a complete 1500-byte Ethernet payload in either direction; RX is more constrained. External staging cannot overcome sustained host bandwidth mismatch. Test smaller frames, stream only within proven service limits, or enlarge buffer after measurement.

## Calculated ideal wire rates (not actual hardware bandwidth)

At 40 MHz core, tested Mode-0 SCLK 2 MHz:

| Method | SPI clocks (per batch N entries) | Ideal payload N=1 | N=32 |
|---|---:|---:|---:|
| Manual TX (3 single writes) | 144 N | 0.444 Mbit/s | 0.444 Mbit/s |
| Fixed TX | 32+32N | 1.000 Mbit/s | 1.939 Mbit/s |
| Manual RX (3 reads + POP write) | 216 N | 0.296 Mbit/s | 0.296 Mbit/s |
| Fixed RX | 40+48N | 0.727 Mbit/s | 1.299 Mbit/s |

Read dummy costs eight clocks only once. At max Pico bridge payload 512 bytes, 127 TX entries per transfer give 1.984 Mbit/s ideal, 84 RX entries give 1.320 Mbit/s ideal. Metadata and headers are not payload; final partial RX entries carry fewer than 32 bits. CS gaps, status polling, USB, software, synchronizer margins reduce these further. Simulations prove transfer correctness at 2 MHz, not real-world bandwidth or maximum SCLK; the 2 MHz pin benches use 180ns+ CS setup/hold and 380ns high gaps. No guaranteed host service time is assumed.

Initial preload/watermark must satisfy at every time: initial queued bits + guaranteed received bits >= consumed bits. For 10 Mbit/s TX from a 2 MHz host, finite SRAM only buys time; it cannot sustain arbitrary continuous frames. Full-preload or bounded-gap streaming small frames and autonomous repeated program sequences are valid. Separate RX and TX host transactions also compete for SPI service; do not add their ideal rates.

## Verified and deferred
Independent randomized FIFO queue scoreboard: 62,830 cycles register build and 82,598 cycles SRAM build; simultaneous TX/RX, wrap, flush, mark/rollback, reset. Whole-chip pin tests exercise fixed TX and RX, descriptor restart, faulty RX rollback, LA read abort and UART/SPI/I2C. The generic synthesis reports compare control/datapath logic PLUS blackbox count, excluding SRAM internal cells. Neither count is CMOS5L mapped area. Measure actual macro footprint, pin delay, controller area, maximum gaps and speed on board before selecting a different topology. Remaining roadmap 4.8D/F/G/H/I and physical stages require the pinned macro views and actual hardware; no claim of completed full throughput closure.
