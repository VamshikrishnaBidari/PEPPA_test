# Optional early physical check using the real stage after the custom plugin.
# Usage: PDN_ODB=/absolute/path/to/stage22/tt_um_protocol_emulator.odb openroad -exit check_pdn.tcl
if {![info exists ::env(PDN_ODB)] || ![file isfile $::env(PDN_ODB)]} {
    error "Set PDN_ODB to the new Project.ExtendPowerStripes output ODB"
}
read_db $::env(PDN_ODB)
foreach net {VPWR VGND} {
    puts "=== Floorplanning connectivity: $net ==="
    if {[catch {check_power_grid -net $net -floorplanning} msg]} {
        puts stderr $msg
        exit 1
    }
}
puts "PASS: both floorplanning power-grid connectivity checks. Final IR-drop and sign-off still required."
