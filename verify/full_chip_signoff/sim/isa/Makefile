SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR := $(abspath $(CURDIR)/../../../../src)
VERILOG_SOURCES := \
  $(SRC_DIR)/cg_cell.v \
  $(SRC_DIR)/clk_divider.v \
  $(SRC_DIR)/crc_engine.v \
  $(SRC_DIR)/decoder_v4.v \
  $(SRC_DIR)/frame_config_v4.v \
  $(SRC_DIR)/frame_lifecycle_v5.v \
  $(SRC_DIR)/frame_stream_v5.v \
  $(SRC_DIR)/gpio_pad_mux_v4.v \
  $(SRC_DIR)/instr_mem_v4.v \
  $(SRC_DIR)/isa_extension_v4.v \
  $(SRC_DIR)/isr_v5.v \
  $(SRC_DIR)/osr_field_v5.v \
  $(SRC_DIR)/osr_v6.v \
  $(SRC_DIR)/pc_control_v3.v \
  $(SRC_DIR)/phy_accel.v \
  $(SRC_DIR)/scratch_xy.v \
  $(SRC_DIR)/sequencer_phase3_12.v
ifeq ($(SIM),icarus)
COMPILE_ARGS += -Psequencer_phase3_12.JTAG_TMS_ENABLE=1
else
EXTRA_ARGS += -GJTAG_TMS_ENABLE=1
endif
TOPLEVEL := sequencer_phase3_12
COCOTB_TEST_MODULES := test_isa_and_phy
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/isa_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/isa_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
