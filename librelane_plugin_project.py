"""Loads the flow steps in scripts/physical/. Must stay in the repo root."""
import importlib
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent / "scripts" / "physical"))
for name in ('librelane_plugin_phase4102', 'librelane_plugin_phase410_pdn_checks',
             'librelane_plugin_phase5', 'librelane_plugin_sram_magic_guard',
             'librelane_plugin_sram_pdn'):
    importlib.import_module(name)
