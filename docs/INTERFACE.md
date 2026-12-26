# Phase 4.1 frozen interface for build 0x0401

The production top is tt_um_protocol_emulator. All register addresses below are **16-bit word addresses**. Prior byte adapter and earlier pioload protocol are incompatible. The CSR decoder is consolidated in the production top rather than a second independent register bank. Native instruction/config memories remain in the engine; IRQ/LA keep their registered slave.

## Physical pins

| Logical port | TT connection | Pico 2 W external bridge GP |
|---|---|---|
| CS_N | ui[0] | GP17 |
| SCLK | ui[1] | GP18 |
| MOSI | ui[2] | GP19 |
| MISO | uo[3] | GP16 |
| IRQ (optional) | uo[1] | GP21 |
| reset | rst_n | GP20 |
| clock | clk | board's 40 MHz clock source |
| protocol | uio[3:0] | external target |
| protocol expansion | uio[7:4] | released, unused |

Reference TT demoboard GPIO mapping from https://github.com/TinyTapeout/tt-demo-pcb#rp2-pinout : ui0/1/2 on GP17/18/19, uo3 on GP36, uo1 on GP34 on the documented board. These are **not Pico 2 W external wiring GP numbers**. Verify your board revision, power and reset control before driving it. Do not independently drive TT's on-board RP2 outputs from another host without isolating the drivers. Use common ground and compatible logic levels. Hold CS high before selection/reset release. No dedicated READY or analyzer trigger pin. SPI outputs are zero outside a read transaction, IRQ active high and masked. Protocol pins release immediately when deselected or reset. Selection reinitializes internal state; reload program and configuration.

Example routes: UART TX GPIO0, UART RX GPIO0 input (or separate RX via route); SPI MOSI GPIO0/SCK GPIO1/MISO GPIO2/CS GPIO3; I2C SDA GPIO0/SCL GPIO1, external pullups and open-drain mask 0x3. JTAG TDI/TCK/TDO/TMS can occupy four pins. CAN and USB/Ethernet symbol logic require the appropriate external electrical interface; this is not an analog USB/Ethernet PHY or a standards-certified protocol controller.

## Host wire format

Mode 0, MSB first. Stable 40 MHz core; initial maximum 2 MHz SCLK (>=10 core periods per half, >=4 core periods CS setup/hold/high). The host clocks 32-bit header, then writes or reads 16-bit words. Read dummy byte once, not per word. Header bits [31] read, [30:24] address, [23:22] mode (0 single, 1 fixed FIFO, 2 increment, 3 illegal), [21:16] zero, [15:0] count minus 1 (ignored single). Transfer words big endian; FIFO lower word first. No address rollover. Always send exactly intended length with CS low, then release. A read response is valid only after dummy clocks, and contiguous burst data follows. Errors stop future words; already accepted writes/pops are not undone. Check 0x4D and IRQ14. Do not blindly retry partial writes/pops. The host driver restricts complete entries; odd TX/even-short RX count is flagged at CS end. The controller commits previous whole entries but discards incomplete entries.

| Transaction | Hex MOSI (spaces optional) |
|---|---|
| Read device ID | CF 00 00 00 00 00 00 (response 04 01 after dummy) |
| Write GPIO mask 1 | 4A 00 00 00 00 01 |
| One fixed TX word 0x56781234 | 44 40 00 01 12 34 56 78 |
| One RX entry | C0 40 00 02 00 00 00 00 00 00 00 |
| Two sequential config values | 5E 80 00 01 01 5C 00 00 |

## Register map

| Address | Access | Meaning |
|---|---|---|
| 00–1F | RW parked | 32 instruction words, readback while parked |
| 20–2F | mixed | IRQ window below |
| 30–3F | mixed | LA window below |
| 40 / 41 / 42 | R | RX head low / high / metadata (bits 5:0 valid bits, bit 6 last) |
| 43 | W1 | RX pop (manual); fixed RX read auto-pops when all three words received |
| 44 / 45 | W | TX staging low / high, fixed burst at 44 auto-pushes pairs |
| 46 | W1 | push staged 32-bit TX only when both halves valid |
| 47 | R | bits 0 TX full,1 RX empty,2 TX empty,3 RX full,4 TX lo staged,5 TX hi staged,6 atomic RX pending,7 SRAM backend |
| 48 | RW | bit 0 enable; bit 1 atomic RX (change only parked; preserve on enable/disable) |
| 49 | R | bits 0 PHY error,1 config fault,2 CSR ready,3 IMEM ready,4 restart ready,5 descriptor slot free,6 RX start ready,7 result valid,8 frame busy,9 frame fault,10 TX full,11 RX empty,12 armed,13 gated enable,14 recovery busy,15 recovery hold |
| 4A | RW parked | board GPIO permission mask [3:0], forced open-drain mask [7:4] (added for electrical startup safety) |
| 4B / 4C | R | TX / published RX entry counts (9 bits); full/empty may reflect temporary staging/prefetch |
| 4D | R/W1 | sticky last bridge code: 0 none,1 busy,2 invalid address/value,3 partial,4 illegal state,5 TX full,6 RX empty; write 1 to clear |
| 4E | W | exact one-hot command below |
| 4F | R | build ID 0401 |
| 50–55 | RW parked | fixed length, CRC start/end, stuff end, encode end, append start; exclusive ends, FFFF = frame end/default |
| 56–57 | RW parked | CRC polynomial LO/HI |
| 58–59 | RW parked | CRC XOR LO/HI |
| 5A–5B | RW parked | CRC residue LO/HI |
| 5C | RW parked | PHY config (width, direction, stuffing, coding configuration per ISA) |
| 5D | RW parked | link config: bit0 LSB first,1 autopull,2 autopush,8:3 threshold,9 output arm |
| 5E–5F | RW parked | integer / fractional divider |
| 60 | RW parked | bit0 descriptor mode,1 RX gate,2 route/wrap CSR override,3 fixed frame |
| 61 | RW parked | gap ticks |
| 62–63 | RW parked | frame seed LO/HI |
| 64 | RW parked | wrap bottom [4:0], top [9:5] |
| 65 | RW parked | output index [1:0], input index [3:2], side-set index [5:4], GPIO mask [9:6] |
| 66–6B | RW | 6 descriptor staging words, same order as 50–55; immutable while submitted |
| 6C | R | bit15 valid, bits5:0 result flags |
| 6D | R | logical bits committed |
| 6E–6F | R | CRC LO/HI |
| 70–7F | reserved | bad address |

Native register reset defaults: length/CRC start/CRC values/PHY/link/seed/gap/control 0, offsets CRC end/stuff/encode/append FFFF, integer divider 1, fraction 0, wrap 0–31, route 0x10. Global controls/masks/descriptor staging/error reset zero. ID always 0401.

Commands 0x4E: 0x01 START (enabled/parked), 0x02 RESTART (disabled, no pending result), 0x04 RX_START (ready), 0x08 ACK (valid result/no recovery decision), 0x10 SUBMIT (free slot), 0x20 FLUSH_TX, 0x40 FLUSH_RX (both require quiescence), 0x80 PHY_CLEAR (no active frame). Disable 0x48[0] releases pins and aborts a frame if necessary. Normal restart preserves IMEM, config and FIFO queue, clears execution/fault/descriptor state; pending atomic RX rolls back. ACK result before restarting. Result status [0] invalid descriptor,[1] TX underrun,[2] RX overflow,[3] disabled,[4] CRC mismatch,[5] PHY error. CRC may be meaningless on an abort. Result held until ACK, queued descriptor cannot launch until ACK. The result snapshot for recovery captures cause and bit count before automatic ACK; do not expect result CRC to be retained across a later result.

## IRQ and LA

IRQ window is the team's v2.1 map, with corrections and 4-deep LA. See source file headers for exact bit descriptions and docs/IRQ_LA_TEAM_REFERENCE.md for the earlier team design (not authoritative where changed).

| Address | Name |
|---|---|
|20/21/22/23| RAW / mask / pending / W1C pending |
|24/25| 2-bit action per cause (8 causes) / W1C fault cause |
|26/27| TX low / RX high thresholds (9-bit count, hysteresis [15:12]) |
|28/29| last fault bit index / drop count and stall flags (write clears drops) |
|2A/2B| retry limits and timeouts / recovery status incl last FIFO error |
|2C| holdoff (read/write, disabled in this build for area) |
|2D/2E| watchdog tick limit / enable and ignore mask |
|2F| control bit2 manual disarm, bit4 release hold, bit5 recover now |
|30/31| arm bit0, force bit1, clear bit2 / armed,triggered,done,count,trigger position |
|32/33/34| trigger mask/value/config (post count [7:0], prescale [11:8], upper compare bit12, PC+instr bit13, fault trigger bit14, edge bit15) |
|35/36/37/38| read index [5:0], auto-inc bit6 / data LO / data HI / build info |

IRQ raw [7:0] native levels, [8] result valid, [9] sticky faulty result/watchdog/frame fault, [10] configuration, [11] PHY, [12:13] watermark levels, [14] sticky bridge/FIFO event, [15] sticky LA. W1C acknowledges edge-latched events; levels must be removed at source. IRQ mask/all policies initially 0, watchdog disabled. Watchdog ignore default C0: descriptor and RX gate waits; qualified overlapping dependent flags removed before applying mask. Watchdog counts execution ticks not wall clock. Use a limit above the longest legitimate delay/Manchester/stuffing sequence. Actions per cause 0 report, 1 rollback+ACK (abort promotes to restart), 2 bounded recovery, 3 hold. Config faults do not auto-restart. Hold/lockout requires release. Recovery prevents conflicting writes, aborts/disarms before rollback, then ACK, TX flush (does not reconstruct data), restart and optional re-arm. Atomic RX is essential if software expects rollback: streaming mode publishes data immediately and previously read entries cannot be undone. For atomic mode, full tentative frame must fit available RX slots. Recovery policy changes while busy are rejected.

LA depth 4, width 32, normal vector bits [3:0] GPIO in,[7:4] effective GPIO out,[11:8] effective OE,[19:12] native IRQ,[20] enable,[21] armed,[22] active,[23] busy,[24:26] fault flags,[27] result,[28:31] commit/pop/push/accept. Auxiliary vector {11'b0, PC[4:0], instr[15:0]}. Read **only after DONE** for coherent two-word samples. Auto-inc on completed HI read only, not address request. The register interface may return live samples before DONE; software must not treat these as frozen. Interrupt fault trigger freezes capture with configured post count. Reserved IRQ/LA reads return zero; write to read-only/reserved offsets is an error.
