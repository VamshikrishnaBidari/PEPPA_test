SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := $(SRC_DIR)/clk_divider.v
TOPLEVEL := clk_divider
COCOTB_TEST_MODULES := test_clk_divider
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/clkdiv_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/clkdiv_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
