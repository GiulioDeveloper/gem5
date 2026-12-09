/*
 * LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD
 */

#include "cpu/o3/probe/btb_miss_trace.hh"

#include "base/cprintf.hh"
#include "base/logging.hh"
#include "cpu/o3/dyn_inst.hh"
#include "cpu/pred/multi_level_btb.hh"
#include "sim/sim_exit.hh"

namespace gem5
{

namespace o3
{

BTBMissTrace::BTBMissTrace(const BTBMissTraceParams &params)
    : ProbeListenerObject(params), bpred(params.bpred), btb(params.btb)
{
    // The trace learns the BTB's contents from its "Update" and
    // "Invalidate" probes, which MultiLevelBTB does not fire: every miss
    // would look cold.
    fatal_if(dynamic_cast<branch_prediction::MultiLevelBTB *>(btb),
             "%s: the BTB miss trace does not support MultiLevelBTB.",
             name());
    out = simout.create(params.file);
    std::ostream &os = *out->stream();
    // Ticks in full; addresses in hex without 0x, as the PC trace.
    ccprintf(os, "#\tbtb_miss_trace\tv1\n");
    ccprintf(os, "#\tcolumns\tcommit_tick\tmiss_tick\tsn\tpc\ttype"
             "\ttarget\tmispred\tstatus\tinserts\tinsert_tick"
             "\tevict_tick\tevictor\n");
    registerExitCallback([this]() {
        if (out) {
            simout.close(out);
            out = nullptr;
        }
    });
}

void
BTBMissTrace::regProbeListeners()
{
    connectListener<ProbeListenerArg<BTBMissTrace, DynInstPtr>>(
        this, "Commit", &BTBMissTrace::commit);
    using HistListener = ProbeListenerArg<BTBMissTrace, const History *>;
    listeners.push_back(bpred->getProbeManager()->connect<HistListener>(
        this, "BTBMiss", &BTBMissTrace::btbMiss));
    listeners.push_back(bpred->getProbeManager()->connect<HistListener>(
        this, "CommitBranch", &BTBMissTrace::commitBranch));
    listeners.push_back(btb->getProbeManager()->connect<
        ProbeListenerArg<BTBMissTrace, BTB::UpdateProbeArg>>(
        this, "Update", &BTBMissTrace::btbUpdate));
    listeners.push_back(btb->getProbeManager()->connect<
        ProbeListenerArg<BTBMissTrace, Tick>>(
        this, "Invalidate", &BTBMissTrace::btbInvalidate));
}

std::deque<std::pair<InstSeqNum, Tick>> &
BTBMissTrace::commitsOf(ThreadID tid)
{
    if (commits.size() <= tid) {
        commits.resize(tid + 1);
    }
    return commits[tid];
}

std::unordered_map<Addr, BTBMissTrace::AddrHistory> &
BTBMissTrace::historyOf(ThreadID tid)
{
    if (history.size() <= tid) {
        history.resize(tid + 1);
    }
    return history[tid];
}

void
BTBMissTrace::commit(const DynInstPtr &inst)
{
    // The commit tick, the one the Exec trace prints. The predictor hears
    // of the commit later.
    if (inst->isControl()) {
        commitsOf(inst->threadNumber).emplace_back(inst->seqNum, curTick());
    }
}

void
BTBMissTrace::btbMiss(const History *const &hist)
{
    Miss m;
    m.tick = curTick();
    const auto &h = historyOf(hist->tid);
    auto it = h.find(hist->pc);
    if (it != h.end()) {
        m.addr = it->second;
    }
    if (btb->valid(hist->tid, hist->pc)) {
        m.status = "resident";  // inserted again after the lookup
    } else if (m.addr.inserts == 0) {
        m.status = "cold";
    } else if (flushTick != MaxTick && flushTick >= m.addr.insertTick &&
               (m.addr.evictTick == MaxTick ||
                m.addr.evictTick < m.addr.insertTick)) {
        // Gone in a flush after its last insertion, with no eviction
        // since that insertion.
        m.status = "flushed";
    } else {
        m.status = "evicted";
    }
    misses[hist] = m;
}

void
BTBMissTrace::commitBranch(const History *const &hist)
{
    auto &q = commitsOf(hist->tid);
    while (!q.empty() && q.front().first < hist->seqNum) {
        q.pop_front();
    }
    Tick commit_tick = MaxTick;
    if (!q.empty() && q.front().first == hist->seqNum) {
        commit_tick = q.front().second;
        q.pop_front();
    }

    auto it = misses.find(hist);
    // A taken branch the BTB did not hold when it was predicted (with the
    // decoupled front end, one it did not detect).
    if (hist->actuallyTaken && !hist->btbHit) {
        const Miss m = it != misses.end() ? it->second : Miss();
        std::ostream &os = *out->stream();
        auto tick = [&os](Tick t) {
            if (t == MaxTick) {
                os << '-';
            } else {
                os << t;
            }
        };
        tick(commit_tick);
        os << '\t';
        tick(m.tick);
        ccprintf(os, "\t%d\t%x\t%s\t%x\t%d\t%s\t%d\t", hist->seqNum,
                 hist->pc, branch_prediction::toString(hist->type), hist->target->instAddr(),
                 hist->mispredict ? 1 : 0, m.status, m.addr.inserts);
        tick(m.addr.insertTick);
        os << '\t';
        tick(m.addr.evictTick);
        os << '\t';
        if (m.addr.evictor == MaxAddr) {
            os << '-';
        } else {
            ccprintf(os, "%x", m.addr.evictor);
        }
        os << '\n';
    }
    if (it != misses.end()) {
        misses.erase(it);
    }
}

void
BTBMissTrace::btbUpdate(const BTB::UpdateProbeArg &arg)
{
    const Tick now = curTick();
    // The entry held a branch if it is in entryPC: entries become valid
    // only through an update and invalid only through an invalidation.
    auto old = entryPC.find(arg.entry);
    // An update of the entry that already holds this address (a BTB hit)
    // is not an insertion.
    if (old != entryPC.end() && old->second == arg.pc) {
        return;
    }
    // Another address (including a tag alias) loses this entry.
    if (old != entryPC.end()) {
        AddrHistory &h = historyOf(arg.tid)[old->second];
        h.evictTick = now;
        h.evictor = arg.pc;
    }
    entryPC[arg.entry] = arg.pc;
    AddrHistory &h = historyOf(arg.tid)[arg.pc];
    h.inserts++;
    h.insertTick = now;
}

void
BTBMissTrace::btbInvalidate(const Tick &tick)
{
    flushTick = tick;
    entryPC.clear();
}

} // namespace o3
} // namespace gem5
