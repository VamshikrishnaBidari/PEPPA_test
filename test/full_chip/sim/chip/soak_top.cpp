// Stage S5 multi-million-cycle Verilator C++ soak on tt_um_protocol_emulator (USE_SRAM=1).
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <vector>
#include "Vtt_um_protocol_emulator.h"
#include "verilated.h"

static uint64_t total_cycles = 0;
static uint64_t spi_xfers = 0;
static uint64_t words_ok[2] = {0, 0};
static uint64_t malformed_cnt = 0;
static uint64_t flush_cnt = 0;
static uint64_t reset_cnt = 0;
static uint64_t jitter_toggles = 0;
static uint64_t max_rx_wait = 0;
static uint64_t id_checks = 0;
static uint32_t rng_state = 0xC4E9CDA5u;

static inline uint32_t xrnd() {
    uint32_t x = rng_state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    rng_state = x;
    return x;
}

static inline uint32_t bswap32(uint32_t w) {
    return ((w & 0xFFu) << 24) | ((w & 0xFF00u) << 8) |
           ((w >> 8) & 0xFF00u) | ((w >> 24) & 0xFFu);
}

static void tick(Vtt_um_protocol_emulator* top, int n = 1, bool jitter = false) {
    for (int i = 0; i < n; ++i) {
        if (jitter && ((xrnd() & 7) == 0)) {
            top->uio_in = static_cast<uint8_t>(xrnd() & 0xFFu);
            jitter_toggles++;
        }
        top->clk = 0; top->eval();
        top->clk = 1; top->eval();
        total_cycles++;
        if (top->rst_n == 0 || top->ena == 0) {
            if (top->uo_out != 0 || top->uio_oe != 0) {
                std::cerr << "FATAL safety violation at cyc=" << total_cycles
                          << " rst_n=" << int(top->rst_n) << " ena=" << int(top->ena)
                          << " uo_out=0x" << std::hex << int(top->uo_out)
                          << " uio_oe=0x" << int(top->uio_oe) << std::dec << "\n";
                std::exit(2);
            }
        }
    }
}

static void clk_bit(Vtt_um_protocol_emulator* top, uint8_t mosi, uint8_t qin,
                    uint8_t& miso, uint8_t& qout, bool jitter = true) {
    uint8_t base = static_cast<uint8_t>(((qin & 0xFu) << 3) | ((mosi & 1u) << 2));
    top->ui_in = base;
    tick(top, 4, jitter);
    miso = static_cast<uint8_t>((top->uo_out >> 3) & 1u);
    qout = static_cast<uint8_t>((top->uo_out >> 4) & 0xFu);
    top->ui_in = static_cast<uint8_t>(base | 0x02u);
    tick(top, 4, jitter);
    top->ui_in = base;
}

static std::vector<uint16_t> spi_xfer(Vtt_um_protocol_emulator* top, bool read, uint8_t addr,
                                      const std::vector<uint16_t>& words, uint16_t n,
                                      uint8_t mode, bool quad, uint8_t eng, bool jitter = true) {
    uint16_t cnt = read ? n : static_cast<uint16_t>(words.size());
    uint8_t hdr[4] = {
        static_cast<uint8_t>(((read ? 1u : 0u) << 7) | (addr & 0x7Fu)),
        static_cast<uint8_t>(((mode & 3u) << 6) | ((quad ? 1u : 0u) << 5) | ((eng & 1u) << 4)),
        static_cast<uint8_t>(((cnt - 1) >> 8) & 0xFFu),
        static_cast<uint8_t>((cnt - 1) & 0xFFu),
    };
    top->ui_in = 0x01; tick(top, 4, jitter);
    top->ui_in = 0x00; tick(top, 4, jitter);
    uint8_t m = 0, q = 0;
    for (int i = 0; i < 4; ++i)
        for (int sh = 7; sh >= 0; --sh)
            clk_bit(top, (hdr[i] >> sh) & 1u, 0, m, q, jitter);
    std::vector<uint16_t> out;
    if (read) {
        for (int i = 0; i < 8; ++i) clk_bit(top, 0, 0, m, q, jitter);
        out.reserve(n);
        for (uint16_t k = 0; k < n; ++k) {
            uint16_t w = 0;
            if (quad) {
                for (int i = 0; i < 4; ++i) { clk_bit(top, 0, 0, m, q, jitter); w = static_cast<uint16_t>((w << 4) | q); }
            } else {
                for (int i = 0; i < 16; ++i) { clk_bit(top, 0, 0, m, q, jitter); w = static_cast<uint16_t>((w << 1) | m); }
            }
            out.push_back(w);
        }
    } else {
        for (uint16_t w : words) {
            if (quad) {
                for (int sh : {12, 8, 4, 0}) clk_bit(top, 0, (w >> sh) & 0xFu, m, q, jitter);
            } else {
                for (int sh = 15; sh >= 0; --sh) clk_bit(top, (w >> sh) & 1u, 0, m, q, jitter);
            }
        }
    }
    tick(top, 4, jitter);
    top->ui_in = 0x01; tick(top, 4, jitter);
    spi_xfers++;
    return out;
}

static inline void spi_wr(Vtt_um_protocol_emulator* top, uint8_t addr, uint16_t val, uint8_t eng = 0) {
    spi_xfer(top, false, addr, {val}, 1, 0, true, eng);
}
static inline uint16_t spi_rd(Vtt_um_protocol_emulator* top, uint8_t addr, uint8_t eng = 0) {
    return spi_xfer(top, true, addr, {}, 1, 0, true, eng)[0];
}

static void reset_dut(Vtt_um_protocol_emulator* top, int hold) {
    top->ena = 1; top->rst_n = 0; top->ui_in = 0x01; top->uio_in = 0x00;
    tick(top, hold, false);
    top->rst_n = 1; tick(top, 8, false);
    reset_cnt++;
}

static void load_engines(Vtt_um_protocol_emulator* top) {
    std::vector<uint16_t> p0(32, 0x07C0), p1(32, 0x07C0);
    p0[0] = 0x0420; p0[1] = 0x0585; p0[2] = 0x04A0; p0[3] = 0x0000;
    p1[0] = 0x0420; p1[1] = 0x059D; p1[2] = 0x04A0; p1[3] = 0x0000;
    spi_xfer(top, false, 0x00, p0, 32, 2, true, 0, false);
    spi_xfer(top, false, 0x00, p1, 32, 2, true, 1, false);
    spi_wr(top, 0x5D, 0x0000, 0); spi_wr(top, 0x5D, 0x0000, 1);
    spi_wr(top, 0x5E, 1, 0);      spi_wr(top, 0x5E, 1, 1);
    spi_wr(top, 0x48, 1, 0);      spi_wr(top, 0x48, 1, 1);
    spi_wr(top, 0x72, 0x0001, 0);
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    uint64_t target_cycles = 2500000ULL;
    if (const char* env_c = std::getenv("SOAK_CYCLES")) target_cycles = std::strtoull(env_c, nullptr, 10);
    if (const char* env_s = std::getenv("SOAK_SEED")) rng_state = static_cast<uint32_t>(std::strtoul(env_s, nullptr, 0));
    std::cout << "SOAK START: target_cycles=" << target_cycles << " seed=0x"
              << std::hex << rng_state << std::dec << std::endl;

    auto* top = new Vtt_um_protocol_emulator;
    reset_dut(top, 10);
    load_engines(top);
    std::deque<uint32_t> exp[2];
    uint64_t last_progress_cyc[2] = {0, 0};
    uint64_t next_id_check = 100000;

    while (total_cycles < target_cycles) {
        if (total_cycles >= next_id_check) {
            uint16_t idv = spi_rd(top, 0x4F, 0);
            id_checks++;
            if (idv != 0x0402) {
                std::cerr << "FATAL 0x4F mismatch at cyc=" << total_cycles
                          << " got=0x" << std::hex << idv << std::dec << "\n";
                return 2;
            }
            next_id_check += 100000;
        }

        uint32_t r = xrnd() % 100;
        if (r == 0) {
            reset_dut(top, (xrnd() & 1) ? 2 : 16);
            load_engines(top);
            exp[0].clear(); exp[1].clear();
            last_progress_cyc[0] = last_progress_cyc[1] = total_cycles;
            continue;
        } else if (r == 1) {
            for (int e = 0; e < 2; ++e) {
                spi_wr(top, 0x48, 0, e); spi_wr(top, 0x4E, 0x20, e);
                spi_wr(top, 0x4E, 0x40, e); spi_wr(top, 0x4E, 0x02, e);
                exp[e].clear();
            }
            load_engines(top);
            flush_cnt++;
            last_progress_cyc[0] = last_progress_cyc[1] = total_cycles;
            continue;
        } else if (r < 6) {
            top->ui_in = 0x00; tick(top, 3, true);
            uint8_t m = 0, q = 0;
            for (int i = 0; i < (5 + int(xrnd() % 20)); ++i) clk_bit(top, xrnd() & 1, 0, m, q, true);
            top->ui_in = 0x01; tick(top, 6, true);
            malformed_cnt++;
            continue;
        } else if (r < 9) {
            spi_wr(top, 0x72, static_cast<uint16_t>(((xrnd() & 1) << 4) | ((xrnd() & 1) << 2)), 0);
        }

        uint8_t e = static_cast<uint8_t>(xrnd() & 1);
        if (exp[e].size() < 40) {
            uint16_t txc = spi_rd(top, 0x4B, e);
            uint16_t rxc = spi_rd(top, 0x4C, e);
            if (txc + rxc < 50) {
                int nw = 1 + int(xrnd() % 8);
                std::vector<uint16_t> hw;
                hw.reserve(nw * 2);
                for (int k = 0; k < nw; ++k) {
                    uint32_t w = xrnd();
                    hw.push_back(static_cast<uint16_t>(w & 0xFFFFu));
                    hw.push_back(static_cast<uint16_t>((w >> 16) & 0xFFFFu));
                    exp[e].push_back(e == 0 ? w : bswap32(w));
                }
                spi_xfer(top, false, 0x44, hw, 0, 1, true, e);
                if (exp[e].size() == static_cast<size_t>(nw)) last_progress_cyc[e] = total_cycles;
            }
        }

        for (uint8_t de = 0; de < 2; ++de) {
            if (exp[de].empty()) continue;
            uint16_t rxc = spi_rd(top, 0x4C, de);
            if (rxc > 0) {
                int take = (rxc > 12) ? 12 : rxc;
                auto raw = spi_xfer(top, true, 0x40, {}, static_cast<uint16_t>(take * 3), 1, true, de);
                for (int k = 0; k < take; ++k) {
                    uint32_t got = (uint32_t(raw[k * 3 + 1]) << 16) | uint32_t(raw[k * 3]);
                    if (exp[de].empty() || got != exp[de].front()) {
                        std::cerr << "FATAL scoreboard mismatch E" << int(de)
                                  << " cyc=" << total_cycles
                                  << " got=0x" << std::hex << got
                                  << " exp=0x" << (exp[de].empty() ? 0 : exp[de].front())
                                  << std::dec << "\n";
                        return 2;
                    }
                    exp[de].pop_front();
                    words_ok[de]++;
                }
                uint64_t wait = total_cycles - last_progress_cyc[de];
                if (wait > max_rx_wait) max_rx_wait = wait;
                last_progress_cyc[de] = total_cycles;
            } else if (total_cycles - last_progress_cyc[de] > 50000) {
                std::cerr << "FATAL deadlock/livelock E" << int(de)
                          << " no RX progress for " << (total_cycles - last_progress_cyc[de])
                          << " cycles (queued=" << exp[de].size() << ")\n";
                return 2;
            }
        }
        tick(top, 1 + int(xrnd() % 32), true);
    }

    std::cout << "SOAK PASS: cycles=" << total_cycles
              << " spi_xfers=" << spi_xfers
              << " words_ok_E0=" << words_ok[0]
              << " words_ok_E1=" << words_ok[1]
              << " id_checks=" << id_checks
              << " malformed=" << malformed_cnt
              << " flushes=" << flush_cnt
              << " resets=" << reset_cnt
              << " jitter_toggles=" << jitter_toggles
              << " max_rx_wait_cyc=" << max_rx_wait << std::endl;
    delete top;
    return 0;
}
