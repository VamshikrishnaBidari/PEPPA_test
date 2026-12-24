SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

ROOT := ../..
REPORTS := reports
RTL_FILES := irq_interface.v irq_controller.v irq_regs.v irq_event_capture.v irq_recovery_fsm.v irq_watchdog.v la_top.v la_regs.v la_capture.v la_trigger.v
RTL_SOURCES := $(addprefix $(ROOT)/src/,$(RTL_FILES))
VERILATOR_CONFIG := lint.vlt
TOPS := irq_interface irq_controller irq_regs irq_event_capture irq_recovery_fsm irq_watchdog la_top la_regs la_capture la_trigger
ENV_SETUP = source ~/oss-cad-suite/environment; unset _OLD_VIRTUAL_PATH; source $(ROOT)/.venv/bin/activate; hash -r
TEST_DIR := $(abspath $(ROOT)/test)

.PHONY: s0 lint sim formal mutate report

s0:
	@mkdir -p $(REPORTS) ../../reports/stage0
	@python3 s0_validate.py | tee $(REPORTS)/s0_validation.log $(REPORTS)/s0_spec_validation.log ../../reports/stage0/discovery_validation.log

lint:
	@mkdir -p $(REPORTS)/s1
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  printf '\n=== Verilator executable/version ===\n'; \
	  command -v verilator; \
	  verilator --version; \
	  failures=0; \
	  for top in $(TOPS); do \
	    printf '\n=== Verilator -Wall: %s ===\n' "$$top"; \
	    if verilator --lint-only -Wall --top-module "$$top" $(VERILATOR_CONFIG) $(RTL_SOURCES); then \
	      printf 'LINT OK: %s\n' "$$top"; \
	    else \
	      printf 'LINT ISSUE: %s\n' "$$top"; failures=$$((failures+1)); \
	    fi; \
	  done; \
	  for top in $(TOPS); do \
	    mkdir -p $(REPORTS)/s1/yosys; \
	    printf '\n=== Yosys synth -flatten/check: %s ===\n' "$$top"; \
	    if yosys -Q -p "read_verilog $(RTL_SOURCES); hierarchy -check -top $$top; synth -flatten -top $$top; check -assert" > $(REPORTS)/s1/yosys/$$top.log 2>&1; then \
	      grep -E "Found and reported" $(REPORTS)/s1/yosys/$$top.log | tail -n 1 || printf 'NOTE: no "Found and reported" line in %s\n' "$(REPORTS)/s1/yosys/$$top.log"; \
	      printf 'SYNTH FLATTEN CHECK OK: %s\n' "$$top"; \
	    else \
	      printf 'SYNTH FLATTEN CHECK ISSUE: %s\n' "$$top"; tail -n 20 $(REPORTS)/s1/yosys/$$top.log; failures=$$((failures+1)); \
	    fi; \
	  done; \
	  if [[ $$failures -ne 0 ]]; then printf '\nS1 LINT: BLOCKED/FAILED; %s module checks reported issues.\n' "$$failures"; exit 1; fi; \
	  printf '\nS1 LINT: OK; all module checks completed without tool-reported issues.\n'; \
	} 2>&1 | tee $(REPORTS)/s1/lint.log

sim:
	@mkdir -p $(REPORTS)/s2
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  export LD_LIBRARY_PATH="$$HOME/oss-cad-suite/lib$${LD_LIBRARY_PATH:+:$$LD_LIBRARY_PATH}"; \
	  export PYTHONHOME="$$(python3 -c 'import sys; print(sys.base_prefix)')"; \
	  export PYTHONPATH="$$(python3 -c 'import os, sysconfig; paths=(sysconfig.get_path("stdlib"), sysconfig.get_config_var("DESTSHARED"), sysconfig.get_path("purelib"), sysconfig.get_path("platlib")); print(os.pathsep.join(dict.fromkeys(path for path in paths if path)))')"; \
	  make -C sim SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec"; \
	  make -C sim/fifo SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec"; \
	  make -C sim/top SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec" REPORTS_S2="$$(realpath $(REPORTS)/s2)"; \
	  make -C $(TEST_DIR) PWD=$(TEST_DIR) SIM=icarus ICARUS_BIN_DIR="$$HOME/oss-cad-suite/libexec"; \
	} 2>&1 | tee $(REPORTS)/s2/sim.log

formal:
	@mkdir -p $(REPORTS)/s3
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 formal/run_formal.py; \
	} 2>&1 | tee $(REPORTS)/s3/formal.log

mutate:
	@mkdir -p $(REPORTS)/s4
	@set -o pipefail; { \
	  $(ENV_SETUP); \
	  python3 -u mutate/run_mutations.py; \
	} 2>&1 | tee $(REPORTS)/s4/mutate.log

report:
	@test -s $(REPORTS)/spec_vs_rtl.md
	@test -s $(REPORTS)/traceability.csv
	@test -s $(REPORTS)/s0_validation.log
	@test -s $(REPORTS)/s1/lint.log
	@test -s $(REPORTS)/s2/sim.log
	@test -s $(REPORTS)/s2/coverage.md
	@test -s $(REPORTS)/s3/formal.log
	@test -s $(REPORTS)/s3/formal_summary.md
	@test -s $(REPORTS)/s3/assumptions.md
	@test -s $(REPORTS)/s4/mutate.log
	@test -s $(REPORTS)/s4/mutations.csv
	@test -s $(REPORTS)/s4/mutation_summary.md
	@test -s $(REPORTS)/lec_5079866.log
	@test -s $(REPORTS)/SIGNOFF.md
	@echo 'SIGNOFF REPORT : verify/irq_la_signoff/reports/SIGNOFF.md'
	@echo 'Spec comparison: verify/irq_la_signoff/reports/spec_vs_rtl.md'
	@echo 'Traceability   : verify/irq_la_signoff/reports/traceability.csv'
	@echo 'S1 Lint        : verify/irq_la_signoff/reports/s1/lint.log'
	@echo 'S2 Simulation  : verify/irq_la_signoff/reports/s2/sim.log'
	@echo 'S3 Formal      : verify/irq_la_signoff/reports/s3/formal_summary.md'
	@echo 'S4 Mutation    : verify/irq_la_signoff/reports/s4/mutation_summary.md'
	@echo 'GDS 5079866 LEC: verify/irq_la_signoff/reports/lec_5079866.log'
