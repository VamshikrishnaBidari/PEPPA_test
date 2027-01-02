"""Phase 4.10.2 project-local LibreLane steps.
Use the already proven OdbpyStep adapter and native registered OpenROAD
steps, so library/SDC corner handling, placement, output views and rerouting
stay on the standard path. No edits to LibreLane itself.
"""
from pathlib import Path
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

HERE = Path(__file__).resolve().parent


class _Eco(OdbpyStep):
    id = "Project.Phase4102EcoBase"
    name = "Phase 4.10.2 ECO Base"
    config_vars = []
    mode = None

    def get_script_path(self):
        return str(HERE / "phase4102_odb_eco.py")

    def get_command(self):
        return super().get_command() + ["--mode", self.mode]


@Step.factory.register()
class BufferSRAMOutputs(_Eco):
    id = "Project.BufferSRAMOutputs"
    name = "Isolate SRAM Data Output Loads"
    mode = "sram"


@Step.factory.register()
class SplitClockBranches(_Eco):
    id = "Project.SplitClockBranches"
    name = "Clone Overloaded CTS Branch Drivers"
    mode = "clock"


@Step.factory.register()
class SplitAntennaFanout(_Eco):
    id = "Project.SplitAntennaFanout"
    name = "Split Antenna-Loaded Signal Fanout"
    mode = "antenna"


# The registered IDs below were present in the archived 3.1.0rc1 flow.
# Distinct IDs avoid ambiguous repeated steps and metrics can still be
# reconciled against the final database rather than last-stage counters.
@Step.factory.register()
class LegalizeClockBranches(Step.factory.get("OpenROAD.DetailedPlacement")):
    id = "Project.LegalizeClockBranches"
    name = "Legalize CTS Branch Clones"


@Step.factory.register()
class PostAntennaRepair(Step.factory.get("OpenROAD.RepairDesignPostGRT")):
    id = "Project.PostAntennaRepair"
    name = "Electrical Repair After Antenna Insertion"


@Step.factory.register()
class RecheckAntennas(Step.factory.get("OpenROAD.RepairAntennas")):
    id = "Project.RecheckAntennas"
    name = "Recheck and Repair Antennas After Electrical and Timing Repair"
