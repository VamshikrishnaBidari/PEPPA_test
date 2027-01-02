#!/usr/bin/env bash
# Move the three newer flow files next to the helpers they need. Safe to run twice.
set -euo pipefail
cd "$(dirname "$0")/.."
for f in librelane_plugin_phase410_pdn_checks.py librelane_plugin_phase5.py phase5_odb_eco.py; do
    if [ -f "$f" ]; then
        mv -f "$f" "scripts/physical/$f"    # root copy is the newer one
        echo "moved $f -> scripts/physical/"
    fi
    test -f "scripts/physical/$f" || { echo "MISSING $f"; exit 1; }
done
echo "layout OK"
