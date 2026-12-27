SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = cg_cell.v clk_divider.v crc_engine.v decoder_v4.v frame_config_v4.v frame_lifecycle_v5.v frame_stream_v5.v gpio_pad_mux_v4.v host_spi_ctrl_v2.v instr_mem_v4.v irq_controller.v irq_event_capture.v irq_la_dual.v irq_recovery_fsm.v irq_regs.v irq_watchdog.v isa_extension_v4.v isr_v5.v la_capture.v la_regs.v la_top.v la_trigger.v osr_field_v5.v osr_v6.v p4_fifo_dual.v pc_control_v3.v phy_accel.v scratch_xy.v sequencer_phase3_12.v sram_bb.v tt_um_protocol_emulator.v
COMPILE_ARGS += -DSIM -DFUNCTIONAL
SRAM_MODEL ?= $(PWD)/sram_model.v
VERILOG_SOURCES += $(SRAM_MODEL)
ifneq ($(GATES),yes)
SIM_BUILD = sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
else
SIM_BUILD = sim_build/gl
COMPILE_ARGS += -DGL_TEST
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v
endif
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb
COCOTB_TEST_MODULES = test
include $(shell cocotb-config --makefiles)/Makefile.sim
