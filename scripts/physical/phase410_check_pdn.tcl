# Read-only PDNSim verification on the exact ODB handed over by LibreLane.
# Floorplanning mode excludes unplaced/nonfixed cells, but checks the
# fixed SRAM and connected grid shapes. Final mode checks the placed design.
proc fail {message} {
    puts stderr "PHASE410_PDN_FAIL: $message"
    exit 1
}
foreach var {PHASE410_PDN_ODB PHASE410_PDN_MODE} {
    if {![info exists ::env($var)]} {
        fail "Missing environment variable $var"
    }
}
set db $::env(PHASE410_PDN_ODB)
set mode $::env(PHASE410_PDN_MODE)
if {![file isfile $db] || [file size $db] <= 0} {
    fail "Missing/empty input database: $db"
}
if {$mode ne "floorplan" && $mode ne "final"} {
    fail "Unsupported connectivity check mode: $mode"
}
if {[catch {read_db $db} message]} {
    fail "Cannot read database: $message"
}
foreach net {VPWR VGND} {
    set command [list check_power_grid -net $net]
    if {$mode eq "floorplan"} {
        lappend command -floorplanning
    }
    puts "PHASE410 checking $net ($mode)"
    if {[catch {{*}$command} result]} {
        fail "$net connectivity checker failed: $result"
    }
    # Current OpenROAD returns a boolean (1 when connected).
    # Never interpret an absent, false, or nonboolean result as success.
    if {![string is boolean -strict $result] || !$result} {
        fail "$net did not return a positive connectivity result: $result"
    }
    puts "PHASE410_PDN_PASS mode=$mode net=$net"
}
exit 0
