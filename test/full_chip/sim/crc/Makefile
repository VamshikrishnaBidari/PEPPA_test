SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := $(SRC_DIR)/cg_cell.v $(SRC_DIR)/crc_engine.v
TOPLEVEL := crc_engine
COCOTB_TEST_MODULES := test_crc_engine
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/crc_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/crc_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
