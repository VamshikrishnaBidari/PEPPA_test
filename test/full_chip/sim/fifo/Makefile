SIM ?= icarus
TOPLEVEL_LANG ?= verilog
REPO_DIR := $(abspath $(CURDIR)/../../../..)
SRC_DIR := $(REPO_DIR)/src
VERILOG_SOURCES := $(REPO_DIR)/test/sram_model.v $(SRC_DIR)/cg_cell.v $(SRC_DIR)/p4_fifo_dual.v $(CURDIR)/tb_fifo_sram.v
COMPILE_ARGS += -DSIM -DFUNCTIONAL
TOPLEVEL := tb_fifo_sram
COCOTB_TEST_MODULES := test_p4_fifo_dual
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/fifo_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/fifo_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
