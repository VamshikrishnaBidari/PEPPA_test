## S0 Requirements Inventory

The authoritative source is [docs/INTERFACE.md](../docs/INTERFACE.md). Its IRQ/LA clauses are decomposed into 33 atomic rows in [the detailed comparison](../verify/irq_la_signoff/reports/spec_vs_rtl.md): `REQ-IRQ-001` through `REQ-IRQ-023` and `REQ-LA-001` through `REQ-LA-010`.

S0 static disposition: 27 `MATCH`, 6 `SPEC-SILENT`, and 0 confirmed `MISMATCH`. This classification is not runtime proof. The [traceability matrix](traceability.csv) separates S0 classification from behavioral evidence; behavior status is not assessed by S0. Unspecified details are listed in [the ambiguity register](../verify/irq_la_signoff/reports/ambiguities.md).