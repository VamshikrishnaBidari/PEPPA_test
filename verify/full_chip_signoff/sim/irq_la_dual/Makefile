SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := \
  $(SRC_DIR)/cg_cell.v \
  $(SRC_DIR)/irq_regs.v \
  $(SRC_DIR)/irq_event_capture.v \
  $(SRC_DIR)/irq_watchdog.v \
  $(SRC_DIR)/irq_recovery_fsm.v \
  $(SRC_DIR)/irq_controller.v \
  $(SRC_DIR)/la_regs.v \
  $(SRC_DIR)/la_trigger.v \
  $(SRC_DIR)/la_capture.v \
  $(SRC_DIR)/la_top.v \
  $(SRC_DIR)/irq_la_dual.v
TOPLEVEL := irq_la_dual
COCOTB_TEST_MODULES := test_irq_la_dual
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/irq_la_dual_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/irq_la_dual_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
