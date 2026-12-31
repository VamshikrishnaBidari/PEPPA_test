SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := $(SRC_DIR)/gpio_pad_mux_v4.v
ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pgpio_pad_mux_v4.JTAG_TMS_ENABLE=1
else
EXTRA_ARGS += -GJTAG_TMS_ENABLE=1
endif
TOPLEVEL := gpio_pad_mux_v4
COCOTB_TEST_MODULES := test_gpio_pad_mux
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/gpio_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/gpio_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
