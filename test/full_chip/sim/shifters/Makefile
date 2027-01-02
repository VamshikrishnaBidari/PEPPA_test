SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := $(SRC_DIR)/cg_cell.v $(SRC_DIR)/osr_v6.v $(SRC_DIR)/osr_field_v5.v $(SRC_DIR)/isr_v5.v $(CURDIR)/tb_shifters.v
TOPLEVEL := tb_shifters
COCOTB_TEST_MODULES := test_shifters
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/shifters_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/shifters_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
