SIM ?= icarus
TOPLEVEL_LANG ?= verilog
REPO_DIR := $(abspath $(CURDIR)/../../../..)
SRC_DIR := $(REPO_DIR)/src
PROJECT_SOURCES := cg_cell.v clk_divider.v crc_engine.v decoder_v4.v frame_config_v4.v frame_lifecycle_v5.v frame_stream_v5.v gpio_pad_mux_v4.v host_spi_ctrl_v2.v instr_mem_v4.v irq_controller.v irq_event_capture.v irq_la_dual.v irq_recovery_fsm.v irq_regs.v irq_watchdog.v isa_extension_v4.v isr_v5.v la_capture.v la_regs.v la_top.v la_trigger.v osr_field_v5.v osr_v6.v p4_fifo_dual.v pc_control_v3.v phy_accel.v scratch_xy.v sequencer_phase3_12.v sram_bb.v tt_um_protocol_emulator.v
ifeq ($(SIM),icarus)
VERILOG_SOURCES := $(REPO_DIR)/test/sram_model.v $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES)) $(REPO_DIR)/test/tb.v
COMPILE_ARGS += -DSIM -DFUNCTIONAL
TOPLEVEL := tb
else
VERILOG_SOURCES := $(REPO_DIR)/test/sram_model.v $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
EXTRA_ARGS += -DSIM -DFUNCTIONAL
TOPLEVEL := tt_um_protocol_emulator
endif
COCOTB_TEST_MODULES := test_csr_bridge
SIM_BUILD := $(abspath $(CURDIR)/../../reports/s2/csr_bridge_build)
COCOTB_RESULTS_FILE := $(abspath $(CURDIR)/../../reports/s2/csr_bridge_results.xml)
EXTRA_ARGS += $(COV_EXTRA_ARGS)
include $(shell cocotb-config --makefiles)/Makefile.sim
