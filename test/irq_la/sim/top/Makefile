SIM ?= icarus
TOPLEVEL_LANG ?= verilog

ROOT := $(abspath ../../../..)
REPORTS_S2 ?= $(abspath ../../reports/s2)

export PYTHONPATH := $(ROOT)/test:$(PYTHONPATH)

SRC_FILES := \
	cg_cell.v clk_divider.v crc_engine.v decoder_v4.v frame_config_v4.v \
	frame_lifecycle_v5.v frame_stream_v5.v gpio_pad_mux_v4.v \
	host_spi_ctrl_v2.v instr_mem_v4.v irq_controller.v \
	irq_event_capture.v irq_interface.v irq_recovery_fsm.v irq_regs.v \
	irq_watchdog.v isa_extension_v4.v isr_v5.v la_capture.v la_regs.v \
	la_top.v la_trigger.v osr_field_v5.v osr_v6.v p4_fifo.v \
	pc_control_v3.v phy_accel.v scratch_xy.v sequencer_phase3_12.v \
	sram_bb.v tt_um_protocol_emulator.v

VERILOG_SOURCES := \
	$(ROOT)/test/sram_model.v \
	$(foreach f,$(SRC_FILES),$(firstword $(wildcard $(ROOT)/src/$(f)) $(ROOT)/extra/rtl/$(f))) \
	$(ROOT)/test/tb.v

COMPILE_ARGS += -g2012 -DSIM -DFUNCTIONAL
SIM_BUILD := $(REPORTS_S2)/top_build
COCOTB_RESULTS_FILE := $(REPORTS_S2)/top_results.xml

TOPLEVEL := tb
COCOTB_TEST_MODULES := test_top_rtl

include $(shell cocotb-config --makefiles)/Makefile.sim
