#!/bin/bash
# usage: lec.sh <baseline_src_dir> <current_src_dir> <top>
F="clk_divider crc_engine decoder_v4 frame_config_v4 frame_lifecycle_v5 frame_stream_v5 gpio_pad_mux_v4 instr_mem_v4 isa_extension_v4 isr_v5 osr_field_v5 osr_v6 pc_control_v3 phy_accel scratch_xy sequencer_phase3_12"
files() { for m in $F; do echo -n "$1/$m.v "; done; }
timeout 900 yosys -q -l lec_$3.log -p "
read_verilog $(files $1); prep -flatten -top $3; memory_map; async2sync; opt_clean; rename $3 gold; design -stash g
read_verilog $(files $2); prep -flatten -top $3; memory_map; async2sync; opt_clean; rename $3 gate; design -stash t
design -copy-from g -as gold gold; design -copy-from t -as gate gate
equiv_make gold gate equiv; hierarchy -top equiv; clean -purge
equiv_simple; equiv_induct; equiv_status -assert" && echo "EQUIVALENT $3" || echo "NOT PROVEN $3 (see lec_$3.log)"
