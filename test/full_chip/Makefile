SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

ROOT := ../..
REPORTS := reports
ENV_SETUP = source ~/oss-cad-suite/environment; unset _OLD_VIRTUAL_PATH; source $(ROOT)/.venv/bin/activate; hash -r

.PHONY: preflight s0 lint sim formal mutate chip report

preflight:
	@mkdir -p $(REPORTS)
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  printf '=== TOOL PATHS & VERSIONS ===\n'; \
	  for t in verilator yosys iverilog vvp sby yices yices-smt2 python3; do \
	    printf '%-12s: %s\n' "$$t" "$$(command -v $$t || echo MISSING)"; \
	  done; \
	  verilator --version; \
	  yosys -V; \
	  iverilog -V | head -n 1; \
	  sby --version; \
	  yices-smt2 --version | head -n 2; \
	  python3 -c "import cocotb; print('cocotb:', cocotb.__version__)"; \
	} 2>&1 | tee $(REPORTS)/tool_versions.txt
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 -u s0_validate.py --preflight-hierarchy; \
	} 2>&1 | tee $(REPORTS)/preflight.log

s0:
	@mkdir -p $(REPORTS)
	@python3 -u s0_validate.py | tee $(REPORTS)/s0_validation.log

lint:
	@mkdir -p $(REPORTS)/s1
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 -u s1_audit.py --waived; \
	} 2>&1 | tee $(REPORTS)/s1/s1_gate.log

sim:
	@mkdir -p $(REPORTS)/s2
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  export LD_LIBRARY_PATH="$$HOME/oss-cad-suite/lib$${LD_LIBRARY_PATH:+:$$LD_LIBRARY_PATH}"; \
	  export PYTHONHOME="$$(python3 -c 'import sys; print(sys.base_prefix)')"; \
	  export PYTHONPATH="$$(python3 -c 'import os, sysconfig; paths=(sysconfig.get_path("stdlib"), sysconfig.get_config_var("DESTSHARED"), sysconfig.get_path("purelib"), sysconfig.get_path("platlib")); print(os.pathsep.join(dict.fromkeys(path for path in paths if path)))')"; \
	  for d in crc spi fifo clkdiv shifters gpio irq_la_dual csr_bridge proto isa top_integ; do \
	    echo "=== SIM $$d ==="; \
	    make -C sim/$$d SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec"; \
	  done; \
	  python3 -u s2_coverage.py; \
	} 2>&1 | tee $(REPORTS)/s2/sim.log

formal:
	@mkdir -p $(REPORTS)/s3
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 -u formal/run_formal.py; \
	} 2>&1 | tee $(REPORTS)/s3/formal.log

mutate:
	@mkdir -p $(REPORTS)/s4
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 -u mutate/run_mutations.py; \
	} 2>&1 | tee $(REPORTS)/s4/mutate.log

chip:
	@mkdir -p $(REPORTS)/s5
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  export LD_LIBRARY_PATH="$$HOME/oss-cad-suite/lib$${LD_LIBRARY_PATH:+:$$LD_LIBRARY_PATH}"; \
	  export PYTHONHOME="$$(python3 -c 'import sys; print(sys.base_prefix)')"; \
	  export PYTHONPATH="$$(python3 -c 'import os, sysconfig; paths=(sysconfig.get_path("stdlib"), sysconfig.get_config_var("DESTSHARED"), sysconfig.get_path("purelib"), sysconfig.get_path("platlib")); print(os.pathsep.join(dict.fromkeys(path for path in paths if path)))')"; \
	  echo "=== S5A-1: RTL Full-Chip Torture (6 tests) ==="; \
	  make -C sim/chip SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec" \
	    COCOTB_TEST_MODULES=test_chip_torture \
	    SIM_BUILD="$$(pwd)/$(REPORTS)/s5/chip_build" \
	    COCOTB_RESULTS_FILE="$$(pwd)/$(REPORTS)/s5/chip_results.xml" \
	    2>&1 | tee $(REPORTS)/s5/torture.log; \
	  echo "=== S5A-2: White-Box X & Illegal-FSM Injection (2 tests) ==="; \
	  make -C sim/chip SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec" \
	    COCOTB_TEST_MODULES=test_chip_whitebox \
	    SIM_BUILD="$$(pwd)/$(REPORTS)/s5/wb_build" \
	    COCOTB_RESULTS_FILE="$$(pwd)/$(REPORTS)/s5/wb_results.xml" \
	    2>&1 | tee $(REPORTS)/s5/whitebox.log; \
	  echo "=== S5A-3: Build & Run 2.5M-Cycle Verilator C++ Soak ==="; \
	  SOAK_SRCS="$$(tr ' ' '\n' < $(REPORTS)/s5/sources.txt | grep -v 'sram_bb\.v' | sed 's|^|$(ROOT)/|' | tr '\n' ' ')"; \
	  verilator --cc --exe --build -j 2 --top-module tt_um_protocol_emulator \
	    -Mdir $(REPORTS)/s5/soak_obj -DSIM -DFUNCTIONAL -Wno-fatal -CFLAGS -Os \
	    $(ROOT)/test/sram_model.v $$SOAK_SRCS sim/chip/soak_top.cpp \
	    2>&1 | tee $(REPORTS)/s5/soak_build.log; \
	  $(REPORTS)/s5/soak_obj/Vtt_um_protocol_emulator 2>&1 | tee $(REPORTS)/s5/soak.log; \
	  echo "=== S5B: Synthesis + Formal RTL-vs-Netlist LEC ==="; \
	  env -u PYTHONHOME -u PYTHONPATH -u VIRTUAL_ENV bash -c "source ~/oss-cad-suite/environment && ./chip/lec.sh"; \
	  echo "=== S5C: 4-State Post-Synthesis GLS Torture (6 tests) ==="; \
	  make -C sim/chip SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec" \
	    NETLIST="$$(pwd)/$(REPORTS)/s5/tt_um_protocol_emulator_synth.v" \
	    SIMCELLS="$$(pwd)/chip/sg13cmos5l_icg_sim.v" \
	    COCOTB_TEST_MODULES=test_chip_torture \
	    SIM_BUILD="$$(pwd)/$(REPORTS)/s5/gls_build" \
	    COCOTB_RESULTS_FILE="$$(pwd)/$(REPORTS)/s5/gls_results.xml" \
	    2>&1 | tee $(REPORTS)/s5/gls.log; \
	} 2>&1 | tee $(REPORTS)/s5/chip.log

report:
	@test -s $(REPORTS)/tool_versions.txt
	@test -s $(REPORTS)/preflight.log
	@test -s $(REPORTS)/s0_validation.log
	@test -s $(REPORTS)/discovery.md
	@test -s $(REPORTS)/requirements.md
	@test -s $(REPORTS)/spec_vs_rtl.md
	@test -s $(REPORTS)/traceability.csv
	@test -s $(REPORTS)/bug_log.csv
	@test -s lint.vlt
	@test -s $(REPORTS)/waivers.md
	@test -s $(REPORTS)/s1/lint.log
	@test -s $(REPORTS)/s1/s1_gate.log
	@test -s $(REPORTS)/s1/s1_audit_report.md
	@test -s $(REPORTS)/s2/coverage.md
	@for d in crc spi fifo clkdiv shifters gpio irq_la_dual csr_bridge proto isa top_integ; do test -s $(REPORTS)/s2/$$d.log; done
	@test -s $(REPORTS)/s3/formal.log
	@test -s $(REPORTS)/s3/formal_summary.md
	@test -s $(REPORTS)/s3/assumptions.md
	@test -s $(REPORTS)/s4/mutate.log
	@test -s $(REPORTS)/s4/mutations.csv
	@test -s $(REPORTS)/s4/mutation_summary.md
	@test -s $(REPORTS)/s5/torture.log
	@test -s $(REPORTS)/s5/whitebox.log
	@test -s $(REPORTS)/s5/soak.log
	@test -s $(REPORTS)/s5/gls.log
	@test -s $(REPORTS)/s5/synth.log
	@test -s $(REPORTS)/s5/lec.log
	@test -s $(REPORTS)/s5/stat_diff_5079866.txt
	@test -s $(REPORTS)/SIGNOFF.md
	@grep -q "TESTS=6 PASS=6 FAIL=0" $(REPORTS)/s5/torture.log
	@grep -q "TESTS=2 PASS=2 FAIL=0" $(REPORTS)/s5/whitebox.log
	@grep -q "SOAK PASS:" $(REPORTS)/s5/soak.log
	@grep -q "TESTS=6 PASS=6 FAIL=0" $(REPORTS)/s5/gls.log
	@grep -q "UNSATISFIABLE" $(REPORTS)/s5/lec.log
	@printf '%s\n' 'FULL-CHIP SIGNOFF ARTIFACTS (S0-S5) PRESENT & VERIFIED'
