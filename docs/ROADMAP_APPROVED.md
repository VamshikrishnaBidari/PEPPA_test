# Protocol Emulator ASIC — Phase 4 and Phase 5 roadmap

**Phase 4 delivers one complete programmable engine.** A host with ordinary four-wire SPI can load a program, transfer data, service faults and read a trace using polling alone. The Tiny Tapeout board is the reference platform. Pico 2 W firmware can accelerate transfers without changing the baseline interface.

**Phase 5 starts from the verified single-engine build.** Add a second full engine first. Add lightweight engines individually when area, timing, pin availability and simultaneous traffic justify them.

**Updated 18 December 2026.** Phase 4.5 adopts the team’s updated IRQ/LA package. Two recovery defects remain open. The roadmap describes planned work and distinguishes test results from release requirements.

## Phase 4 · Single-engine implementation

| Phase | Scope | Implementation | Evidence required before moving on |
|---|---|---|---|
| **4.0** | Reproduce the baseline | Keep Phase 3.12 as the reference. Consolidate RTL, firmware, assembler, testbenches and physical-flow configuration. Keep the trial wrapper for comparison only. Exclude obsolete CPU, mailbox and multi-engine logic from synthesis. | Reproduce the existing pin test, equivalence checks and available protocol tests. Record source revisions, constraints, timing, area, power and outstanding warnings. |
| **4.1** | Freeze the interface | Publish one SPI transaction specification and one register map for RTL, Python and firmware. Define reset values, command legality, read side effects, errors, frame sizes, pin ownership and restart semantics. Set a maximum host service gap for each streaming workload. | Review golden transactions for boot, FIFO bursts, descriptor submission, result ACK, IRQ clear and analyzer readout. Check address collisions and pin compatibility. |
| **4.2** | SPI and register decode | Adapt host_spi_ctrl_v2.v and csr_bus_decode.v. Keep a registered bus and one outstanding read. Support single, incrementing and fixed-address transactions. Add deterministic read turnaround, response buffering and error reporting. Remove duplicate configuration banks. | Test varying SCLK phase, late responses, bad addresses, CS deassertion during every word position, burst limits and writes while armed. No stale reads, deferred illegal writes or repeated side effects. |
| **4.3** | Connect the real engine | Retain the ISA and 16.16 divider. Expand trial IMEM from 16 to 32 writable instructions. Connect route, wrap, board mask, descriptor staging, RX start and result readback. Export actual commit, tick, frame, stall, PC and instruction signals. | Through SPI, write and verify all 32 words, run a program, submit a held descriptor, read a stable result and ACK it. Demonstrate pause, abort, restart and reconfiguration separately. |
| **4.4** | Streaming FIFOs | Start with four entries per direction. Add circular pointers, TX staging, RX metadata, threshold events, full/empty checks, separate flushes and RX rollback. Retain manual PUSH/POP and add automatic transfers for complete burst entries. | A reference queue matches every accepted transfer under simultaneous traffic, wraparound, abort and partial bursts. Measure payload rates, first-word latency and refill gaps now. |
| **4.5** | IRQ, recovery and logic analyzer | Integrate `irq_la_merged_v2.zip` with the sequencer through explicit ports. Correct stale fault capture and rollback ordering. Add command arbitration, bounded recovery, watchdog ignore masks and registered IRQ. Start with a 4 × 32 trace, sampled only while armed. | Pass the 218 supplied checks and the additional cases below. Verify fault triggering, frozen trace readback and interrupted HI reads at depth 4. |
| **4.6** | Portable host software | Update pioload registers, chip model, session parser, CLI, v3 assembler and Pico bridge. Support polling, optional IRQ, boot reload, FIFO operations, result logging and trace dumps. Separate board pin assignments from protocol logic. | Run identical transactions against the model and simulated RTL. Prepare demo-board and Pico 2 W profiles. Verify the polling-only path with IRQ, DMA and external buffering disabled. |
| **4.7** | Production Tiny Tapeout wrapper | Replace the byte adapter. Connect SPI, IRQ, clock, reset and GPIO. Default outputs to released until configured and armed. Run complete firmware programs through the public pins and perform an initial integrated physical run. | Check UART, SPI and I²C waveforms with independent monitors. Test deselection, reset and reload. Record achievable speeds and external electrical requirements for each demonstrated protocol. |
| **4.8** | Select memory and host throughput | Compare register FIFOs with 2 KiB and 4 KiB SRAM candidates. Evaluate dual-port versus banked single-port memory, latency, prefetch, arbitration and metadata. Benchmark binary host bursts and optional DMA. Evaluate replay before widening the host bus. | Choose the smallest implementation meeting declared frame and traffic requirements. Show measured clock rates, service gaps, buffer margins, mapped area and timing. Run the full FIFO suite on the chosen backend. |
| **4.9** | Close and release | Re-run integration and gate-level tests on the selected configuration. Run the CMOS5L flow at the 40 MHz target in the 8 × 4 allocation. Check setup, hold, slew, capacitance, fanout, power, congestion, reset, lint and disconnected pins. | Review all required corners, DRC, LVS and precheck. Archive the passing build, instructions, assembler, example programs, tests, hardware guide and measured limits. Document any unresolved failures. |

### Interface decisions for 4.1

| Item | Decision |
|---|---|
| Clock and host | Target 40 MHz core. Start with SPI Mode 0, MSB first, up to 2 MHz subject to testing. Keep the 32-bit v2 header and 16-bit data. Use eight dummy clocks once after each read header, none for writes. No READY pin. Later burst words must be prefetched in time. |
| Board pins | CS_N, SCLK and MOSI use ui_in[0], [1] and [2]. **MISO uses uo_out[3]**, replacing the earlier uo_out[0]. IRQ uses uo_out[1]. On the documented demo board these map to GP17, GP18, GP19, GP36 and GP34 respectively. Pico 2 W uses its own wiring profile. |
| Protocol pins | Phase 4 uses uio[3:0] as four wires for one engine. For SPI these can be MOSI, SCLK, MISO and CS_N. For I²C use two open-drain lines with pull-ups. Reserve uio[7:4] for expansion. |
| Register windows | 0x00–1F IMEM, 0x20–2F IRQ, 0x30–3F LA, 0x40–47 FIFO, 0x48–4F global control, 0x50–65 native CSRs, 0x66–6B descriptor, 0x6C–6F result. Reserve 0x70–7F. |
| FIFO access | Manual RX at 0x40–43 reads LO, HI and META then explicitly pops. Manual TX at 0x44–46 stages LO and HI then pushes. 0x47 reports status. Proposed fixed bursts at 0x44 pack LO/HI pairs and at 0x40 read LO/HI/META triples. Use complete-entry counts, precheck capacity and commit only fully transferred entries. |
| Commands | Keep enable separate. Proposed 0x4E one-hot bits 0–7 issue START, RESTART, RX_START, RESULT_ACK, DESC_SUBMIT, FLUSH_TX, FLUSH_RX and PHY_CLEAR. Flag busy, bad address, partial transfers and forbidden running writes through IRQ bit 14. |
| Reset and restart | After selection, reset and reload IMEM/configuration. Disable releases pins and can abort an active frame. The abort is sampled on the first disabled edge, the result appears on the next. ACK pending results before restart. Restart clears execution state, native flags and engine faults, cancels staged descriptors and preserves configuration, IMEM and queued data unless explicitly flushed. |
| Recovery | Default to report-only. Capture each new result once before ACK. Roll back only an accepted faulty RX frame and finish rollback before ACK permits the next launch. Block conflicting host operations during cleanup. Host wins simultaneous legal requests. Retry with a limit, lock out configuration faults and never assume flushed TX data can be recreated. |
| Fault handling | Frame and configuration faults persist until restart/reset. PHY error clears on permitted idle clear, next frame acceptance or restart/reset. Keep a sticky notification for watchdog and faulty results after auto-ACK. IRQ is active high, reset low and held by enabled pending events or lockout. |
| Analyzer | Reuse registered GPIO, frame, native IRQ and FIFO observations with optional PC/instruction capture. Stop idle sample and prescaler activity. Arm, trigger, freeze and read LO then HI. Advance the index once per successfully completed HI transfer. |

### Phase 4.5 · IRQ and logic analyzer verification

**Baseline** — `irq_la_merged_v2.zip` and `IRQ_LA_MERGED_SPEC_v2.md` (internal revision 2.1). Only `irq_watchdog.v` changed in the synthesizable IRQ/LA RTL. The register map and analyzer RTL are unchanged.

**Verified** — All 218 supplied checks passed, including 136 system checks, 60 analyzer checks at depths 8 and 16, and 22 checks with the actual Phase 3.12 engine. The integration bench still models the FIFOs, command arbiter and host ACK path.

| Status | Finding | Required implementation and test |
|---|---|---|
| **Open defect** | CRC cause bit 4 returned after a write-one-to-clear (W1C) operation even though the result had been acknowledged. | Capture status only on a new valid result. After auto-ACK, write `0x0010` to `IRQ_FAULT_CAUSE` at `0x25`. Verify the bit stays clear until another CRC fault. |
| **Open defect** | With a second descriptor queued, the engine accepted the next frame one clock before the previous RX rollback. | Finish rollback before ACK and block competing host ACKs during cleanup. Queue the second descriptor before the first result is acknowledged. Check that no new frame starts until cleanup finishes and earlier good RX words survive. |
| **Watchdog retest** | The watchdog now ignores a stall when any asserted flag is masked. This prevents a false timeout when descriptor wait and autopull occur together. | Exercise overlapping stall flags, then release the legitimate wait while keeping the unmasked stall active. Verify timeout at the configured limit. Include Manchester, bit stuffing and RX-start waits. |
| **Integration pending** | The bench reads internal engine signals directly. | Export commit, tick, run state, frame acceptance, stall flags, PC and instruction as ports. Connect the real FIFO, command arbiter and SPI path. Test concurrent host/recovery commands, PHY errors and legacy mode. |

### Phase 4.8 · Detailed memory and throughput optimization

Use the Phase 4.4 FIFO measurements and Phase 4.7 integrated build as the baseline. Keep the same workloads and 40 MHz core target across candidates. Standard four-wire SPI must remain usable without host acceleration.

| Subphase | Objective | Implementation | Completion criteria |
|---|---|---|---|
| **4.8A** | Characterize bandwidth | Measure TX refill and RX drain rates separately and together. Include SPI headers, dummy clocks, RX metadata, chip-select gaps and laptop-to-board delays. Test short bursts and sustained traffic. | Record payload rate, time to first word, longest observed service gap and FIFO occupancy per workload. Distinguish measured gaps from guaranteed limits. |
| **4.8B** | Reduce FIFO transfer overhead | Tune fixed-address bursts. Assemble each TX word from LO and HI. Consume RX only after LO, HI and META have been completely transferred. Prefetch the next response. | Compare useful bits per SPI clock against manual PUSH/POP. Interrupt a burst at each word boundary and verify no duplicate or lost entries. |
| **4.8C** | Overlap loading and execution | Run the engine while the host services circular FIFOs. Set the startup watermark from consumption rate, guaranteed refill rate and maximum service gap. Preload complete frames where refill cannot be guaranteed. | Verify continuous output within the declared limits. When deliberately starved, confirm the expected fault and safe recovery. Preserve unread good frames during RX rollback. |
| **4.8D** | Compare SRAM architectures | Compare register FIFOs, 2 KiB and 4 KiB SRAM builds. Evaluate a dual-port macro and separate single-port TX/RX banks. Confirm CMOS5L views, port restrictions, physical fit and usable entries after metadata packing. | Tabulate usable TX/RX capacity, macro footprint, controller cost, access latency and bank conflicts. Eliminate candidates that cannot meet required workloads or fit the floorplan. |
| **4.8E** | Implement and verify the SRAM controller | Align read ownership with actual macro latency. Retain requests until granted, bound arbitration delay, prefetch TX data and buffer RX writes. Handle flush and rollback with reads outstanding. | Run the register-FIFO reference tests on each shortlisted backend. Verify data, metadata, occupancy and response timing under contention, wraparound and reset. |
| **4.8F** | Evaluate autonomous replay | Retain an immutable TX region for repeated frames. Test start/end pointers and repeat count. Try existing ISA instructions for simple payload patterns before adding logic. | Verify identical repeated frames without host refill, correct stop behaviour and no overwrite of live data. Record saved host transfers and added area. |
| **4.8G** | Accelerate the reference host | Benchmark binary USB transfers, RP2350 DMA, optional local SRAM staging and IRQ-driven FIFO servicing. Keep a polling-only driver for other hosts. | Report laptop-to-board and board-to-ASIC rates separately. Demonstrate the same functional results with acceleration disabled. |
| **4.8H** | Evaluate a faster host interface | Sweep single-lane SCLK above the initial 2 MHz target. Check synchronizers, MISO timing and burst response deadlines. Evaluate optional four-lane writes only if a measured TX bottleneck remains. | Establish a verified operating range for reads and writes. Quantify throughput gain, pin cost and added logic. Retain standard SPI boot and control. |
| **4.8I** | Select the release configuration | Compare verified candidates on sustained throughput, worst-case service latency, frame capacity, mapped area, power and timing under identical conditions. | Select the smallest build meeting the declared requirements. Record unsupported workloads and the selected parameters. Pass the complete integration suite before Phase 4.9. |

## Phase 5 · Scaling beyond one engine

| Phase | Implementation | Decision or acceptance test |
|---|---|---|
| **5.0** | Reserve a selected-engine register or banked window. Keep the post-reset target at engine 0. Define shared versus per-engine registers, events, memory ownership and pin limits. | Existing single-engine boot works unchanged. Engine selection cannot redirect a transaction in progress. |
| **5.1** | Instantiate a second full engine with local IMEM, scratch state, divider, CRC, stuffing, coding and frame control. Share the host interface. | Run two unrelated protocols simultaneously. Restart, mask or fault one without disturbing the other. Measure area and timing before adding more engines. |
| **5.2** | Partition SRAM statically per build or configure boundaries while stopped and empty. Maintain per-engine FIFO state. Bound arbitration latency and account for reads in flight. | Stress simultaneous TX/RX, host transfers, bank conflicts, flush and rollback. Demonstrate worst-case service before each active engine’s deadline. |
| **5.3** | Build one lightweight engine, then evaluate a second. Retain the common instruction subset, GPIO, divider, shifts and FIFO access. Remove unused accelerators at synthesis. | Publish supported instructions. Reject unsupported programs before loading. Measure the incremental cost of configurations with two, three and four engines. |
| **5.4** | Assign exclusive output ownership on eight bidirectional pins. Aggregate IRQs with per-engine cause visibility. Share a selectable analyzer unless separate traces prove necessary. | Demonstrate two four-wire or four two-wire assignments where supported. Reject collisions and check concurrent fault isolation. |
| **5.5** | Compare complete builds using the same physical constraints and traffic. Repeat the release checks on the chosen configuration. | Select the highest useful concurrency that meets PPA, protocol, memory and verification requirements. Keep the verified Phase 4 release available. |

### Memory and bandwidth decisions

| Question | How to decide |
|---|---|
| How much SRAM? | With 128 TX and 128 RX entries per full engine and 32 each per lightweight engine, logical FIFO storage is 2,272 B for two full engines, 2,556 B with one lightweight engine and 2,840 B with two. This assumes 32-bit TX and 39-bit RX with tightly packed metadata. Halving all depths gives 1,420 B for four engines. Include packing, banking and skid storage before selecting a macro. |
| Which ports? | Compare one dual-port macro against independent TX and RX single-port banks at equal usable capacity. Check the real macro’s supported read/write combinations, collisions, latency, views and floorplan in the pinned CMOS5L PDK. Two banks can conflict when the host and engine access the same bank. |
| When can execution start? | For a slow host, preload the whole frame or start at a proven safe watermark. Require initial data plus guaranteed arrivals to cover consumption at every instant. Include worst-case host pauses. Automatic RX rollback needs the entire tentative frame to remain unread. |
| What can 2 MHz SPI sustain? | With one 32-bit header and 32 packed TX words the ideal rate is 1.94 Mbit/s. A four-entry FIFO cannot accept that whole burst without space becoming available. Measure actual gaps, RX metadata overhead and concurrent host traffic. A larger FIFO only absorbs finite deficits. |
| What gets optimized first? | Batch binary transfers, then benchmark RP2350 DMA and optional local staging. Evaluate replay for repeated frames. Test higher SCLK or optional four-lane writes only if measurements justify the pins and logic. Keep every core operation accessible over standard SPI. |

### References

- [Jane Street competition rules and FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/)
- [Tiny Tapeout demo-board GPIO and SPI mapping](https://github.com/TinyTapeout/tt-demo-pcb#rp2-pinout)
- [Tiny Tapeout SRAM comparison tables](https://www.tinytapeout.com/specs/memory/) provide SG13G2 estimates. Verify CMOS5L availability before physical integration.
