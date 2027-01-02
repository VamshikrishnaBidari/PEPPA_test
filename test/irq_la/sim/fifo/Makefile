SIM ?= icarus
TOPLEVEL_LANG ?= verilog

ROOT := $(abspath ../../../..)
VERILOG_SOURCES := $(ROOT)/extra/rtl/p4_fifo.v
COMPILE_ARGS += -Pp4_fifo.USE_SRAM=0
SIM_BUILD := $(ROOT)/reports/s2/fifo_build
COCOTB_RESULTS_FILE := $(ROOT)/reports/s2/fifo_results.xml
TOPLEVEL := p4_fifo
COCOTB_TEST_MODULES := test_p4_fifo

include $(shell cocotb-config --makefiles)/Makefile.sim