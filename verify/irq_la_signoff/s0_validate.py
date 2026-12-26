import csv
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs/INTERFACE.md"
COMPARISON = ROOT / "verify/irq_la_signoff/reports/spec_vs_rtl.md"
TRACE_FILES = (
    ROOT / "reports/traceability.csv",
    ROOT / "verify/irq_la_signoff/reports/traceability.csv",
)
REVIEW_FILES = (
    ROOT / "reports/spec_vs_rtl.md",
    ROOT / "reports/requirements.md",
    ROOT / "reports/discovery.md",
    ROOT / "verify/irq_la_signoff/reports/spec_vs_rtl.md",
    ROOT / "verify/irq_la_signoff/reports/requirements.md",
    ROOT / "verify/irq_la_signoff/reports/discovery.md",
    ROOT / "verify/irq_la_signoff/reports/SIGNOFF.md",
)


def fail(message):
    print(f"S0 VALIDATION ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def requirement_ids():
    return {
        *(f"REQ-IRQ-{index:03d}" for index in range(1, 24)),
        *(f"REQ-LA-{index:03d}" for index in range(1, 11)),
    }


def read_comparison():
    classifications = {}
    for line in COMPARISON.read_text().splitlines():
        if not line.startswith("| REQ-"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) != 5:
            fail(f"malformed requirement row: {line}")
        requirement_id, classification = cells[0], cells[-1]
        if requirement_id in classifications:
            fail(f"duplicate comparison row: {requirement_id}")
        classifications[requirement_id] = classification
    return classifications


def read_trace(path):
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {row["requirement_id"]: row for row in rows}
    if len(by_id) != len(rows):
        fail(f"duplicate traceability IDs in {path.relative_to(ROOT)}")
    return by_id


def main():
    if not SPEC.is_file():
        fail("docs/INTERFACE.md does not exist")

    expected = requirement_ids()
    classifications = read_comparison()
    if set(classifications) != expected:
        fail("comparison requirement IDs do not match the 33-ID S0 inventory")

    counts = {name: sum(value == name for value in classifications.values())
              for name in ("MATCH", "SPEC-SILENT", "MISMATCH")}
    if counts != {"MATCH": 27, "SPEC-SILENT": 6, "MISMATCH": 0}:
        fail(f"unexpected classification counts: {counts}")

    traces = [read_trace(path) for path in TRACE_FILES]
    for path, trace in zip(TRACE_FILES, traces):
        if set(trace) != expected:
            fail(f"traceability IDs do not match in {path.relative_to(ROOT)}")
        for requirement_id, classification in classifications.items():
            row = trace[requirement_id]
            if row["s0_classification"] != classification:
                fail(f"classification mismatch for {requirement_id} in {path.relative_to(ROOT)}")
            if not row["behavioral_evidence"]:
                fail(f"missing behavioral evidence status for {requirement_id}")
            if row["behavioral_status"] not in {"PASS", "PARTIAL", "NOT VERIFIED", "SPEC-SILENT"}:
                fail(f"invalid behavioral status for {requirement_id}: {row['behavioral_status']}")
            evidence = ROOT / row["evidence_file"]
            if not evidence.is_file():
                fail(f"missing evidence file for {requirement_id}: {row['evidence_file']}")

    for path in REVIEW_FILES:
        text = path.read_text()
        if re.search(r"docs/INTERFACE\.md.{0,50}(?:absent|missing)|(?:absent|missing).{0,50}docs/INTERFACE\.md", text, re.I):
            fail(f"stale missing-spec claim in {path.relative_to(ROOT)}")

    print("S0 SOURCE: docs/INTERFACE.md present")
    print("S0 REQUIREMENTS: 33 unique IRQ/LA clauses")
    print("S0 CLASSIFICATION: 27 MATCH, 6 SPEC-SILENT, 0 confirmed MISMATCH")
    print("S0 TRACEABILITY: both matrices match the comparison and contain separate behavioral status")
    print("S0 RESULT: STATIC REVIEW COMPLETE; no runtime behavior is claimed")


if __name__ == "__main__":
    main()