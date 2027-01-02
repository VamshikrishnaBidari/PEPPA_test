"""Phase 5 project-local LibreLane step.
Use the proven OdbpyStep adapter and native registered OpenROAD steps so
library/SDC corner handling, placement, output views, and routing stay on the
standard path. No edits to LibreLane itself.
"""
from pathlib import Path
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

HERE = Path(__file__).resolve().parent


@Step.factory.register()
class UpsizeHeavyDrivers(OdbpyStep):
    id = "Project.UpsizeHeavyDrivers"
    name = "Phase 5: Upsize Heavy Fanout Buffers and Isolate Overloaded _1 Drivers"
    config_vars = []

    def get_script_path(self):
        return str(HERE / "phase5_odb_eco.py")

    def get_command(self):
        return super().get_command() + ["--mode", "drivers"]


@Step.factory.register()
class BufferSRAMInputs(OdbpyStep):
    id = "Project.BufferSRAMInputs"
    name = "Phase 5: Buffer Active SRAM Input Pins Near Macro Face"
    config_vars = []

    def get_script_path(self):
        return str(HERE / "phase5_odb_eco.py")

    def get_command(self):
        return super().get_command() + ["--mode", "sram_in"]


@Step.factory.register()
class LegalizeSRAMInputs(Step.factory.get("OpenROAD.DetailedPlacement")):
    id = "Project.LegalizeSRAMInputs"
    name = "Phase 5: Legalize SRAM Input Buffers"
