SIM ?= icarus
TOPLEVEL_LANG ?= verilog

ROOT := $(abspath ../../..)
RTL_DIR := $(ROOT)/src
RTL_FILES := cg_cell.v irq_interface.v irq_controller.v irq_regs.v irq_event_capture.v irq_recovery_fsm.v irq_watchdog.v la_top.v la_regs.v la_capture.v la_trigger.v
VERILOG_SOURCES := $(foreach f,$(RTL_FILES),$(firstword $(wildcard $(RTL_DIR)/$(f)) $(ROOT)/extra/rtl/$(f)))
COMPILE_ARGS += -Pirq_interface.LA_DEPTH=4 -Pirq_interface.LA_PTR_W=2 -Pirq_interface.ENABLE_HOLDOFF=0 -Pirq_interface.RX_ROLLBACK_EN=1
SIM_BUILD := $(ROOT)/reports/s2/sim_build
COCOTB_RESULTS_FILE := $(ROOT)/reports/s2/results.xml
TOPLEVEL := irq_interface
COCOTB_TEST_MODULES := test_irq_la

include $(shell cocotb-config --makefiles)/Makefile.sim