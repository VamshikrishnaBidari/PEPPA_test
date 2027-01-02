"""Run a strict SRAM-only Magic DRC exception after the standard checker."""
import os
import sys
from pathlib import Path
from librelane.steps import Step, StepError
from librelane.state import DesignFormat

sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from sram_magic_guard import check

@Step.factory.register()
class CheckSRAMMagicDRC(Step):
    id="Project.CheckSRAMMagicDRC"
    name="Check SRAM-only Magic DRC exception"
    inputs=[DesignFormat.DEF]
    outputs=[]
    config_vars=[]

    def run(self,state_in,**kwargs):
        try:
            metric=state_in.metrics.get("magic__drc_error__count")
            if metric is None or int(metric)!=metric or int(metric)<0:
                raise ValueError("Missing/invalid Magic report metric")
            count=int(metric)
            # A zero metric is not an exception and requires no markers waived.
            if count==0:
                print("SRAM Magic DRC guard PASS: Magic reports zero errors.")
                return {},{"magic__sram_waived_count":0,"magic__non_sram_error_count":0}
            reports=list(Path(self.step_dir).parent.glob("*-magic-drc/reports/drc.magic.rpt"))
            if len(reports)!=1:
                raise ValueError(f"Expected exactly one Magic report, got {len(reports)}")
            waived=check(reports[0],state_in[DesignFormat.DEF],count)
        except (ValueError,OSError,TypeError,KeyError) as exc:
            raise StepError("SRAM Magic DRC guard FAIL: "+str(exc)) from exc
        return {},{"magic__sram_waived_count":waived,"magic__non_sram_error_count":0}
