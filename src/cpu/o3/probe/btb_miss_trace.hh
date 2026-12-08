/*
 * LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD
 */

/**
 * @file
 * The BTB miss trace: one line per committed taken branch that had no BTB
 * entry when it was predicted, with its commit tick and what the BTB knew
 * about its address then (never inserted, evicted and by which branch,
 * flushed, or back in the BTB). It only listens to probe points: the O3
 * CPU's "Commit", the branch predictor's "BTBMiss" and "CommitBranch", and
 * the BTB's "Update" and "Invalidate". It changes no timing.
 */

#ifndef __CPU_O3_PROBE_BTB_MISS_TRACE_HH__
#define __CPU_O3_PROBE_BTB_MISS_TRACE_HH__

#include <deque>
#include <unordered_map>
#include <utility>
#include <vector>

#include "base/output.hh"
#include "base/types.hh"
#include "cpu/inst_seq.hh"
#include "cpu/o3/dyn_inst_ptr.hh"
#include "cpu/pred/bpred_unit.hh"
#include "cpu/pred/btb.hh"
#include "params/BTBMissTrace.hh"
#include "sim/probe/probe_listener_object.hh"

namespace gem5
{

namespace o3
{

class BTBMissTrace : public ProbeListenerObject
{
  public:
    BTBMissTrace(const BTBMissTraceParams &params);

    void regProbeListeners() override;

  private:
    using BPredUnit = branch_prediction::BPredUnit;
    using History = BPredUnit::PredictorHistory;
    using BTB = branch_prediction::BranchTargetBuffer;

    /** The BTB's history of one branch address. */
    struct AddrHistory
    {
        /** Times the address was inserted (refreshes included). */
        uint64_t inserts = 0;
        /** Tick of its last insertion, MaxTick if none. */
        Tick insertTick = MaxTick;
        /** Tick its last entry was replaced, MaxTick if never. */
        Tick evictTick = MaxTick;
        /** Address of the branch whose insertion replaced it. */
        Addr evictor = MaxAddr;
    };

    /** What the trace keeps of a branch predicted without a BTB hit. */
    struct Miss
    {
        Tick tick = MaxTick;
        const char *status = "unknown";
        AddrHistory addr;
    };

    void commit(const DynInstPtr &inst);
    void btbMiss(const History *const &hist);
    void commitBranch(const History *const &hist);
    void btbUpdate(const BTB::UpdateProbeArg &arg);
    void btbInvalidate(const Tick &tick);

    BPredUnit *bpred;
    BTB *btb;
    OutputStream *out = nullptr;

    /** Per thread: committed control instructions not yet seen by
     *  commitBranch(), oldest first, with their commit tick. */
    std::vector<std::deque<std::pair<InstSeqNum, Tick>>> commits;
    /** Misses of branches in flight, by their predictor history. A
     *  squashed branch's record stays until a history at the same address
     *  misses again (it is overwritten) or commits (it is dropped). */
    std::unordered_map<const History *, Miss> misses;
    /** Per thread: branch address -> its history in the BTB. */
    std::vector<std::unordered_map<Addr, AddrHistory>> history;
    /** The full branch address each valid entry holds (an entry keeps only
     *  a partial tag). */
    std::unordered_map<const void *, Addr> entryPC;
    /** Tick of the last invalidation, MaxTick if none. */
    Tick flushTick = MaxTick;

    std::deque<std::pair<InstSeqNum, Tick>> &commitsOf(ThreadID tid);
    std::unordered_map<Addr, AddrHistory> &historyOf(ThreadID tid);
};

} // namespace o3
} // namespace gem5

#endif // __CPU_O3_PROBE_BTB_MISS_TRACE_HH__
