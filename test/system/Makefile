# Run from repo root:  make -C test/system <sources|integration|data|fifo|speed|all>
ROOT := $(abspath $(CURDIR)/../..)
SUITES := integration data fifo speed

ifndef SUITE
.PHONY: all sources clean $(SUITES)
all: sources $(SUITES)
sources:
	python3 check_sources.py
$(SUITES):
	@rm -f results_$@.xml
	$(MAKE) SUITE=$@
	@test -f results_$@.xml && ! grep -q "<failure" results_$@.xml
clean:
	rm -rf sim_build results_*.xml __pycache__
else
SIM ?= icarus
TOPLEVEL_LANG := verilog
# RTL list comes straight from info.yaml, i.e. exactly what the GDS flow builds
RTL := $(shell sed -n '/source_files:/,/^pinout:/s/^ *- *"\(.*\)".*/\1/p' $(ROOT)/info.yaml)
VERILOG_SOURCES := $(addprefix $(ROOT)/src/,$(RTL)) $(ROOT)/test/sram_model.v $(CURDIR)/tb_system.v
COMPILE_ARGS += -g2012 -DSIM -DFUNCTIONAL
export PYTHONPATH := $(CURDIR):$(PYTHONPATH)
SIM_BUILD := sim_build/$(SUITE)
COCOTB_TEST_MODULES := test_$(SUITE)
COCOTB_RESULTS_FILE := results_$(SUITE).xml
ifeq ($(SUITE),fifo)
COCOTB_TOPLEVEL := tb_fifo
else
COCOTB_TOPLEVEL := tb_system
endif
include $(shell cocotb-config --makefiles)/Makefile.sim
endif
