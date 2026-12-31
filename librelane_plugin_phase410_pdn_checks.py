"""Fail-closed, read-only grid checks for the Phase 4.10 Classic flow."""
from pathlib import Path
import math
import os
import re
import subprocess

from librelane.steps import Step, StepError
from librelane.state import DesignFormat

HERE = Path(__file__).resolve().parent
NETS = ("VPWR", "VGND")
DEFAULT_SUPPLY_V = 1.2

def _supply_limit_for_key(key):
    m = re.search(r"__corner:.*_(\d+)p(\d+)V", key)
    if m:
        return float(f"{m.group(1)}.{m.group(2)}")
    return DEFAULT_SUPPLY_V

def require(ok, message):
    if not ok:
        raise ValueError(message)

def verify_log(log, returncode, mode):
    require(returncode == 0, f"OpenROAD exited with status {returncode}")
    require(mode in ("floorplan", "final"), "Invalid PDN mode")
    # Independent evidence: no errors (including tool messages that may not
    # propagate status), an affirmative PSM report, and our Tcl pass marker.
    require("PHASE410_PDN_FAIL" not in log, "PDN Tcl failure marker")
    require(not re.search(r"^\s*\[(?:WARNING|ERROR)\s+PSM-\d+\]", log, re.M),
            "PDNSim reported warnings/errors; inspect the log")
    require(not re.search(r"^\s*(?:\[ERROR\b|Error:)", log, re.M),
            "Tool reported an error; inspect the log")
    for net in NETS:
        psm = rf"^\s*\[INFO PSM-0040\] All shapes on net {net} are connected\.\s*$"
        marker = rf"^PHASE410_PDN_PASS mode={mode} net={net}\s*$"
        require(len(re.findall(psm, log, re.M)) == 1, f"Missing/duplicate positive PSM result for {net}")
        require(len(re.findall(marker, log, re.M)) == 1, f"Missing/duplicate pass marker for {net}")

def verify_ir_metrics(metrics):
    # IRDropReport must have actually produced numerical results for both nets.
    # A credible worst-case drop needs the shuttle's source geometry/activity;
    # we deliberately do not treat the nominal estimate as signoff.
    checked = {}
    for net in NETS:
        prefix = f"design_powergrid__drop__worst__net:{net}__corner:"
        corner_keys = sorted(k for k in metrics if k.startswith(prefix))
        if corner_keys:
            keys_to_check = corner_keys
        else:
            fallback = f"design_powergrid__drop__worst__net:{net}"
            require(fallback in metrics, f"Missing IR-drop result for {net}")
            keys_to_check = [fallback]

        worst = None
        for key in keys_to_check:
            raw = metrics.get(key)
            require(raw is not None and not isinstance(raw, bool),
                    f"Missing IR-drop result for {net} ({key})")
            value = float(raw)
            limit = _supply_limit_for_key(key)
            require(math.isfinite(value) and 0 <= value < limit,
                    f"Invalid IR-drop result for {net} ({key}): {value} (limit < {limit})")
            if worst is None or value > worst:
                worst = value
        checked[net] = (worst, keys_to_check)
        print(f"Phase 4.10 IR-drop check {net}: worst={worst:.6g} V keys={keys_to_check}")
    return checked

def run_check(step, state_in, mode):
    log_path = Path(step.step_dir) / "phase410_pdn_check.log"
    try:
        db = Path(str(state_in[DesignFormat.ODB])).resolve()
        require(db.is_file() and db.stat().st_size > 0, "Missing/empty stage input ODB")
        if mode == "floorplan":
            # Enforce ordering, not just presence of any populated ODB.
            require(db.parent.name.endswith("-project-extendpowerstripes"),
                    f"Expected the output of Project.ExtendPowerStripes, got {db}")
        else:
            verify_ir_metrics(state_in.metrics)
        env = dict(os.environ, PHASE410_PDN_ODB=str(db), PHASE410_PDN_MODE=mode)
        cmd = ["openroad", "-exit", "-no_splash", "-threads", "2", str(HERE / "phase410_check_pdn.tcl")]
        try:
            result = subprocess.run(cmd, cwd=step.step_dir, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                    timeout=600, check=False)
        except subprocess.TimeoutExpired as exc:
            output = exc.stdout or ""
            if isinstance(output, bytes):
                output = output.decode("utf-8", errors="replace")
            log_path.write_text(output + "\nPHASE410_PDN_FAIL: OpenROAD timed out\n")
            raise ValueError("OpenROAD PDN verification timed out") from exc
        log_path.write_text(result.stdout)
        print(result.stdout, end="")
        verify_log(result.stdout, result.returncode, mode)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise StepError(f"Phase 4.10 {mode} PDN check FAIL: {exc}; report: {log_path}") from exc
    # Preserve GeneratePDN's original violation counters. Those historical
    # counts describe the incomplete pre-extension grid, not the checked ODB.
    # Separate positive metrics prevent the warning summary from hiding history.
    print(f"Phase 4.10 {mode} PDN check PASS: both supplies verified.")
    return {}, {
        f"phase410__pdn__{mode}__passed": 1,
        f"phase410__pdn__{mode}__violation_count": 0,
    }

@Step.factory.register()
class CheckCorrectedPDN(Step):
    id = "Project.CheckCorrectedPDN"
    name = "Verify Corrected SRAM Power Grid"
    inputs = [DesignFormat.ODB]
    outputs = []
    config_vars = []

    def run(self, state_in, **kwargs):
        return run_check(self, state_in, "floorplan")

@Step.factory.register()
class CheckFinalPDN(Step):
    id = "Project.CheckFinalPDN"
    name = "Verify Final Routed Power Grid"
    inputs = [DesignFormat.ODB]
    outputs = []
    config_vars = []

    def run(self, state_in, **kwargs):
        return run_check(self, state_in, "final")
