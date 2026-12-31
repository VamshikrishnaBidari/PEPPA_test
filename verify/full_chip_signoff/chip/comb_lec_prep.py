#!/usr/bin/env python3
"""Cutpoint 1 SRAM + 27 ICG macros AND all matched flip-flop boundaries between
gold and gate Yosys JSONs to produce purely combinational gold_comb.json and
gate_comb.json with 100% identical PI/PO port lists for ABC cec."""
import json, re, sys
from collections import deque
from pathlib import Path

BB_TYPES = {"RM_IHPSG13_1P_512x32_c2_bm_bist", "sg13cmos5l_lgcp_1"}
FF_TYPES = {"$dff", "$adff"}
AUTO_RE = re.compile(r"^_\d+_$")
REG_RE = re.compile(r"^(.*)_reg\[(\d+)\]$")


class UnionFind:
    def __init__(self):
        self.p = {}
    def find(self, x):
        while self.p.get(x, x) != x:
            self.p[x] = self.p.get(self.p[x], self.p[x])
            x = self.p[x]
        return x
    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def collect_bb(j, top):
    return {k: v for k, v in j["modules"][top]["cells"].items() if v["type"] in BB_TYPES}


def cut_bb(j, top, names):
    mod = j["modules"][top]
    ports, cells = mod["ports"], mod["cells"]
    for cname in names:
        c = cells.pop(cname)
        pdirs, conns = c["port_directions"], c["connections"]
        for pname in sorted(conns.keys()):
            tdir = "output" if pdirs[pname] == "input" else "input"
            ports[f"__bb__{cname}__{pname}"] = {"direction": tdir, "bits": conns[pname]}
    for bt in list(BB_TYPES):
        j["modules"].pop(bt, None)


def max_bit_id(mod):
    m = 1
    for info in mod["ports"].values():
        for b in info["bits"]:
            if isinstance(b, int) and b > m:
                m = b
    for c in mod["cells"].values():
        for bits in c["connections"].values():
            for b in bits:
                if isinstance(b, int) and b > m:
                    m = b
    for info in mod["netnames"].values():
        for b in info["bits"]:
            if isinstance(b, int) and b > m:
                m = b
    return m


def build_uf(mod):
    uf = UnionFind()
    for c in mod["cells"].values():
        t = c["type"]
        if t in ("$buf", "$_BUF_"):
            for a, y in zip(c["connections"]["A"], c["connections"]["Y"]):
                if isinstance(a, int) and isinstance(y, int):
                    uf.union(a, y)
        elif t == "$pos":
            a_bits, y_bits = c["connections"]["A"], c["connections"]["Y"]
            if len(a_bits) == len(y_bits):
                for a, y in zip(a_bits, y_bits):
                    if isinstance(a, int) and isinstance(y, int):
                        uf.union(a, y)
    return uf


def norm_aliases(name, idx, width):
    if AUTO_RE.match(name) or name.startswith("$"):
        return []
    out = []
    m = REG_RE.match(name)
    if m and width == 1 and idx == 0:
        out.append((m.group(1), int(m.group(2))))
        out.append((name, 0))
    else:
        out.append((name, idx))
    if name == "reset_n" and idx == 0:
        out.append(("rs", 1))
    return out


def analyze_mod(mod):
    uf = build_uf(mod)
    # Map root bit -> set of normalized aliases; also alias -> raw bit (for const lookup)
    root_aliases = {}
    alias_to_bit = {}
    for name, info in mod["netnames"].items():
        if info.get("hide_name", 0):
            continue
        bits = info["bits"]
        w = len(bits)
        for idx, b in enumerate(bits):
            al = norm_aliases(name, idx, w)
            if not al:
                continue
            for a in al:
                alias_to_bit.setdefault(a, b)
            if isinstance(b, int):
                r = uf.find(b)
                root_aliases.setdefault(r, set()).update(al)

    # Map root bit -> input port name (for CLK verification)
    root_inport = {}
    for pname, info in mod["ports"].items():
        if info["direction"] == "input" and len(info["bits"]) == 1 and isinstance(info["bits"][0], int):
            root_inport[uf.find(info["bits"][0])] = pname

    # Unpack all FFs into 1-bit entries
    ffs = []
    other_ffs = set()
    for cname, c in sorted(mod["cells"].items()):
        t = c["type"]
        if t in FF_TYPES:
            clk_b = c["connections"]["CLK"][0]
            clk_port = root_inport.get(uf.find(clk_b), f"RAW_{clk_b}")
            clk_pol = int(c["parameters"]["CLK_POLARITY"], 2)
            d_bits = c["connections"]["D"]
            q_bits = c["connections"]["Q"]
            if t == "$adff":
                arst_b = c["connections"]["ARST"][0]
                arst_pol = int(c["parameters"]["ARST_POLARITY"], 2)
                arst_vals = c["parameters"]["ARST_VALUE"][::-1]  # LSB-first
            else:
                arst_b, arst_pol, arst_vals = None, None, [None] * len(q_bits)
            for i, (db, qb, av) in enumerate(zip(d_bits, q_bits, arst_vals)):
                al = set(root_aliases.get(uf.find(qb), set())) if isinstance(qb, int) else set()
                ffs.append({
                    "cell": cname, "bit_idx": i, "type": t,
                    "clk_b": clk_b, "clk_port": clk_port, "clk_pol": clk_pol,
                    "arst_b": arst_b, "arst_pol": arst_pol, "arst_val": av,
                    "d_b": db, "q_b": qb, "aliases": al,
                })
        elif "dff" in t.lower() or "latch" in t.lower() or "dlatch" in t.lower():
            other_ffs.add(t)
    assert not other_ffs, f"Unsupported sequential cell types: {sorted(other_ffs)}"
    return ffs, alias_to_bit, uf


def find_live_bits(mod, seed_bits):
    # Backward BFS over combinational cells from seed_bits to find all live bits
    driver = {}
    for cname, c in mod["cells"].items():
        if c["type"] in FF_TYPES:
            continue
        pdirs = c["port_directions"]
        in_bits = []
        out_bits = []
        for pname, bits in c["connections"].items():
            (out_bits if pdirs[pname] == "output" else in_bits).extend(
                b for b in bits if isinstance(b, int)
            )
        for ob in out_bits:
            driver.setdefault(ob, []).extend(in_bits)
    live = set(b for b in seed_bits if isinstance(b, int))
    q = deque(live)
    while q:
        b = q.popleft()
        for ib in driver.get(b, ()):
            if ib not in live:
                live.add(ib)
                q.append(ib)
    return live


def add_buf(cells, nxt_idx, src_bit, dst_bit):
    cells[f"$lec_buf${nxt_idx}"] = {
        "hide_name": 1, "type": "$pos",
        "parameters": {"A_SIGNED": "0"*32, "A_WIDTH": "0"*31+"1", "Y_WIDTH": "0"*31+"1"},
        "attributes": {},
        "port_directions": {"A": "input", "Y": "output"},
        "connections": {"A": [src_bit], "Y": [dst_bit]},
    }


def add_not(cells, nxt_idx, src_bit, dst_bit):
    cells[f"$lec_not${nxt_idx}"] = {
        "hide_name": 1, "type": "$not",
        "parameters": {"A_SIGNED": "0"*32, "A_WIDTH": "0"*31+"1", "Y_WIDTH": "0"*31+"1"},
        "attributes": {},
        "port_directions": {"A": "input", "Y": "output"},
        "connections": {"A": [src_bit], "Y": [dst_bit]},
    }


def main():
    gold_in, gate_in, gold_out, gate_out, top = sys.argv[1:6]
    jg = json.loads(Path(gold_in).read_text())
    jt = json.loads(Path(gate_in).read_text())

    # 1. Promote 1 SRAM + 27 ICG hard macros identically
    bb_g, bb_t = collect_bb(jg, top), collect_bb(jt, top)
    assert set(bb_g.keys()) == set(bb_t.keys()), (
        f"Blackbox mismatch: only_gold={sorted(set(bb_g)-set(bb_t))[:5]} only_gate={sorted(set(bb_t)-set(bb_g))[:5]}"
    )
    bb_names = sorted(bb_g.keys())
    cut_bb(jg, top, bb_names)
    cut_bb(jt, top, bb_names)

    mg, mt = jg["modules"][top], jt["modules"][top]
    g_ffs, g_a2b, g_uf = analyze_mod(mg)
    t_ffs, t_a2b, t_uf = analyze_mod(mt)

    # 2. Index gate FFs by alias
    alias_to_tff = {}
    for ti, tf in enumerate(t_ffs):
        for a in tf["aliases"]:
            alias_to_tff.setdefault(a, set()).add(ti)

    # Match each gold FF to gate FF(s) by alias intersection
    t_to_g = {ti: [] for ti in range(len(t_ffs))}
    g_matched = set()
    ambiguous = []
    for gi, gf in enumerate(g_ffs):
        cands = set()
        for a in gf["aliases"]:
            cands.update(alias_to_tff.get(a, ()))
        if len(cands) == 1:
            ti = next(iter(cands))
            t_to_g[ti].append(gi)
            g_matched.add(gi)
        elif len(cands) > 1:
            # Disambiguate by exact clk_port + arst_val
            filt = [ti for ti in cands if t_ffs[ti]["clk_port"] == gf["clk_port"] and t_ffs[ti]["arst_val"] == gf["arst_val"]]
            if len(filt) == 1:
                t_to_g[filt[0]].append(gi)
                g_matched.add(gi)
            else:
                ambiguous.append((gi, sorted(gf["aliases"])[:3], len(cands)))

    assert not ambiguous, f"Ambiguous FF matches ({len(ambiguous)}): {ambiguous[:5]}"

    # Check constant-folded gold FFs (alias maps to constant "0"/"1" in gate)
    const_folded = []
    for gi, gf in enumerate(g_ffs):
        if gi in g_matched:
            continue
        cvals = set()
        for a in gf["aliases"]:
            b = t_a2b.get(a)
            if b in ("0", "1"):
                cvals.add(b)
        if len(cvals) == 1:
            cv = next(iter(cvals))
            if gf["type"] == "$dff" or gf["arst_val"] == cv:
                const_folded.append((gi, cv))
                g_matched.add(gi)

    # Check which remaining unmatched gold FFs are dead (outside COI of POs + matched FFs)
    g_seed = []
    for info in mg["ports"].values():
        if info["direction"] == "output":
            g_seed.extend(info["bits"])
    for gi in g_matched:
        g_seed.append(g_ffs[gi]["d_b"])
        if g_ffs[gi]["arst_b"] is not None:
            g_seed.append(g_ffs[gi]["arst_b"])
    live_g_bits = find_live_bits(mg, g_seed)

    dead_gold = []
    unmatched_gold = []
    for gi, gf in enumerate(g_ffs):
        if gi in g_matched:
            continue
        if isinstance(gf["q_b"], int) and gf["q_b"] not in live_g_bits:
            dead_gold.append(gi)
        else:
            unmatched_gold.append(gi)

    unmatched_gate = [ti for ti, gs in t_to_g.items() if not gs]

    print(
        f"FF_MATCH: gold_total={len(g_ffs)} gate_total={len(t_ffs)} | "
        f"matched_gate={len(t_ffs)-len(unmatched_gate)} "
        f"(1to1={sum(1 for gs in t_to_g.values() if len(gs)==1)}, "
        f"Nto1={sum(1 for gs in t_to_g.values() if len(gs)>1)}) | "
        f"const_folded={len(const_folded)} dead_gold={len(dead_gold)} | "
        f"unmatched_gold={len(unmatched_gold)} unmatched_gate={len(unmatched_gate)}"
    )
    if unmatched_gold or unmatched_gate:
        for gi in unmatched_gold[:12]:
            print("  UNMATCHED_GOLD:", g_ffs[gi]["cell"], g_ffs[gi]["bit_idx"], sorted(g_ffs[gi]["aliases"])[:4])
        for ti in unmatched_gate[:12]:
            print("  UNMATCHED_GATE:", t_ffs[ti]["cell"], t_ffs[ti]["bit_idx"], sorted(t_ffs[ti]["aliases"])[:4])
        sys.exit(2)

    # 3. Remove all FF cells from both modules and wire cutpoint PIs/POs
    for mod in (mg, mt):
        for cname in [k for k, v in mod["cells"].items() if v["type"] in FF_TYPES]:
            mod["cells"].pop(cname)

    g_max, t_max = max_bit_id(mg), max_bit_id(mt)
    g_aux, t_aux = 0, 0

    def alloc_g():
        nonlocal g_max
        g_max += 1
        return g_max

    def alloc_t():
        nonlocal t_max
        t_max += 1
        return t_max

    def add_po(g_src, t_src, name, g_inv=False, t_inv=False):
        nonlocal g_aux, t_aux
        gb, tb = alloc_g(), alloc_t()
        g_aux += 1; t_aux += 1
        (add_not if g_inv else add_buf)(mg["cells"], g_aux, g_src, gb)
        (add_not if t_inv else add_buf)(mt["cells"], t_aux, t_src, tb)
        mg["ports"][name] = {"direction": "output", "bits": [gb]}
        mt["ports"][name] = {"direction": "output", "bits": [tb]}

    arst_checked = set()
    po_count = 0
    pi_count = 0

    for ti in range(len(t_ffs)):
        tf = t_ffs[ti]
        g_list = t_to_g[ti]
        # Shared PI for Q
        g_qpi, t_qpi = alloc_g(), alloc_t()
        pi_name = f"__ff_Q_{ti:04d}"
        mg["ports"][pi_name] = {"direction": "input", "bits": [g_qpi]}
        mt["ports"][pi_name] = {"direction": "input", "bits": [t_qpi]}
        pi_count += 1
        t_aux += 1
        add_buf(mt["cells"], t_aux, t_qpi, tf["q_b"])

        for k, gi in enumerate(g_list):
            gf = g_ffs[gi]
            assert gf["clk_port"] == tf["clk_port"] and gf["clk_pol"] == tf["clk_pol"], (
                f"CLK mismatch on FF {ti}: gold=({gf['clk_port']},{gf['clk_pol']}) gate=({tf['clk_port']},{tf['clk_pol']})"
            )
            inv = False
            if gf["type"] == "$adff" and tf["type"] == "$adff":
                if gf["arst_val"] != tf["arst_val"]:
                    inv = True
            # Drive gold Q (inverted if FF polarity inverted)
            g_aux += 1
            (add_not if inv else add_buf)(mg["cells"], g_aux, g_qpi, gf["q_b"])
            # Check D cone
            add_po(gf["d_b"], tf["d_b"], f"__ff_D_{ti:04d}_{k}", g_inv=inv, t_inv=False)
            po_count += 1
            # Check ARST active signal (deduplicated by bit pair)
            g_arst_key = (gf["arst_b"], gf["arst_pol"])
            t_arst_key = (tf["arst_b"], tf["arst_pol"])
            if (g_arst_key, t_arst_key) not in arst_checked:
                arst_checked.add((g_arst_key, t_arst_key))
                if gf["type"] == "$adff" or tf["type"] == "$adff":
                    gs = gf["arst_b"] if gf["type"] == "$adff" else "0"
                    ts = tf["arst_b"] if tf["type"] == "$adff" else "0"
                    ginv = (gf["type"] == "$adff" and gf["arst_pol"] == 0)
                    tinv = (tf["type"] == "$adff" and tf["arst_pol"] == 0)
                    add_po(gs, ts, f"__ff_ARST_{len(arst_checked):04d}", g_inv=ginv, t_inv=tinv)
                    po_count += 1

    # Inductively check constant-folded gold FFs: Q=const => D=const
    for idx, (gi, cv) in enumerate(const_folded):
        gf = g_ffs[gi]
        g_aux += 1
        add_buf(mg["cells"], g_aux, cv, gf["q_b"])
        add_po(gf["d_b"], cv, f"__ff_CONST_{idx:04d}")
        po_count += 1

    # Tie off dead gold FFs to constant 0 so gold has zero undriven nets
    for gi in dead_gold:
        g_aux += 1
        add_buf(mg["cells"], g_aux, "0", g_ffs[gi]["q_b"])

    # Sort ports identically in both modules
    mg["ports"] = {k: mg["ports"][k] for k in sorted(mg["ports"].keys())}
    mt["ports"] = {k: mt["ports"][k] for k in sorted(mt["ports"].keys())}
    g_sig = [(k, v["direction"], len(v["bits"])) for k, v in mg["ports"].items()]
    t_sig = [(k, v["direction"], len(v["bits"])) for k, v in mt["ports"].items()]
    assert g_sig == t_sig, "Port signature mismatch between gold_comb and gate_comb!"

    for mod in (mg, mt):
        mod["netnames"] = {
            pname: {"hide_name": 0, "bits": list(info["bits"]), "attributes": {}}
            for pname, info in mod["ports"].items()
        }
    Path(gold_out).write_text(json.dumps(jg))
    Path(gate_out).write_text(json.dumps(jt))
    sram_n = sum(1 for k in bb_names if bb_g[k]["type"] == "RM_IHPSG13_1P_512x32_c2_bm_bist")
    icg_n = sum(1 for k in bb_names if bb_g[k]["type"] == "sg13cmos5l_lgcp_1")
    tot_pi = sum(len(v["bits"]) for v in mg["ports"].values() if v["direction"] == "input")
    tot_po = sum(len(v["bits"]) for v in mg["ports"].values() if v["direction"] == "output")
    print(
        f"COMB_LEC_PREP OK: macros={len(bb_names)} ({sram_n} SRAM + {icg_n} ICG) | "
        f"FF_PIs={pi_count} FF_POs={po_count} (unique_ARST={len(arst_checked)}) | "
        f"total_PI={tot_pi} total_PO={tot_po}"
    )


if __name__ == "__main__":
    main()
