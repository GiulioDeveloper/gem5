# LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD

from m5.objects.Probe import *
from m5.params import *
from m5.proxy import *


class BTBMissTrace(ProbeListenerObject):
    """Write the BTB miss trace: one line per committed taken branch that
    had no BTB entry when it was predicted, with its commit tick and what
    the BTB knew about its address then. Listens to the O3 CPU's "Commit"
    probe (manager), the branch predictor's "BTBMiss" and "CommitBranch",
    and the BTB's "Update" and "Invalidate". Changes no timing."""

    type = "BTBMissTrace"
    cxx_class = "gem5::o3::BTBMissTrace"
    cxx_header = "cpu/o3/probe/btb_miss_trace.hh"

    bpred = Param.BranchPredictor("The O3 CPU's branch predictor")
    btb = Param.BranchTargetBuffer("Its BTB")
    file = Param.String(
        "btb_miss.tsv.gz",
        "File in the output directory; a name ending in .gz is gzipped",
    )
