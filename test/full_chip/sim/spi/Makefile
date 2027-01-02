SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := $(SRC_DIR)/host_spi_ctrl_v2.v
TOPLEVEL := host_spi_ctrl_v2
COCOTB_TEST_MODULES := test_host_spi
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/spi_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/spi_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
