// Where the BTB misses of a run come from: one pass over its PC trace
// (pc_trace.py's format, v3 with commit ticks) read from stdin, joined with
// the BTB miss trace gem5 wrote (--btb-miss-trace). Built and driven by
// btb_miss_origin.py, which groups and summarizes the results.
//
// Each miss record (a committed taken branch that had no BTB entry when it
// was predicted) is matched to its instruction in the PC trace by commit
// tick and PC; both list instructions in commit order. For the matched
// instruction the pass reports what the committed stream says about the
// branch before that point:
//   seen       "none": never executed before; "executed": executed but
//              never taken (the BTB holds taken branches only); "taken".
//              Keyed by address space: user code by (process, PC), kernel
//              code by PC.
//   self       the last time this thread took it: in this slice ("same"),
//              its previous slice ("prev"), an earlier one ("older"), or
//              "never" (another thread took it, or nobody did);
//              self_age: how many of the thread's slices ago (0 = this
//              slice), -1 for never.
//   last_by    who took it most recently: "self" or "other" (another thread
//              of the process, or for kernel code any thread).
//   ago        committed instructions since that last taken execution.
//   sdist      distinct taken-branch PCs committed since this PC was last
//              taken (an LRU stack distance on the BTB's own key, the PC
//              alone, without address space): a fully associative LRU BTB of
//              more than sdist entries, filled with committed taken branches
//              only, would have held it. -1 if never taken.
// and, for a miss whose BTB entry had been evicted, the eviction: the slice
// running at the eviction tick, and whether the evicting branch committed
// within W cycles after it (the BTB is updated when a taken branch resolves,
// so a branch on the correct path commits soon after; one that never does
// was on a wrong path).
//
// usage: zstd -dc pc_trace.zst | btb_miss_origin OUTDIR VEC0 VEC1 MISSES W
//   VEC0/1  link addresses (hex) of the kernel's EL1 vector tables
//   MISSES  the BTB miss trace (gzipped or plain)
//   W       cycles within which an evicting branch must commit
//
// For every miss whose branch this thread took in an earlier slice,
// out_dist gives the committed instructions between that last taken
// execution and the end (switch-out) of that slice.
//
// Every committed taken branch, missed or not, is classed the same way
// ("same", "age1" ... "age65+", "other", "exec", "never"; see kOrigins), so
// the misses can be read against all taken branches.
//
// Writes:
//   OUTDIR/slices.tsv  one row per slice, by marker index, with
//     rec_u, rec_k     distinct taken branches (user, kernel) this thread
//                      took in its last 1, 2, 4, ... 64 slices, at the
//                      slice's switch-in
//     tail_u, tail_k   distinct taken branches committed in the last 1K,
//                      2K, ... 16M instructions before the slice's
//                      switch-out, and in the whole slice (16 values)
//   OUTDIR/taken.tsv   per slice, user or kernel code: committed taken
//                      branches by origin class (12 counts) in position
//                      buckets after switch-in ("s") and before switch-out
//                      ("e"), by branch type from the mnemonic ("t"), and
//                      by LRU stack distance bucket ("d")
//   OUTDIR/misses.tsv  one row per miss record, matched or not

#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <array>
#include <memory>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

constexpr uint64_t kNone = ~0ull;

bool
startsWith(const char *s, const char *p)
{
    return strncmp(s, p, strlen(p)) == 0;
}

// Branch mnemonics, as pc_footprint.cc and switch_footprint.cc.
bool
isBranch(const char *m)
{
    switch (m[0]) {
      case 'b':
        return m[1] == '\0' || m[1] == '.' || !strcmp(m, "bl") ||
               startsWith(m, "blr") || !strcmp(m, "br") ||
               startsWith(m, "braa") || startsWith(m, "brab") ||
               (m[1] == 'c' && m[2] == '.');
      case 'c':
        return !strcmp(m, "cbz") || !strcmp(m, "cbnz");
      case 't':
        return !strcmp(m, "tbz") || !strcmp(m, "tbnz");
      case 'r':
        return startsWith(m, "ret");
      case 'e':
        return startsWith(m, "eret");
      default:
        return false;
    }
}

// Origin classes, as btb_miss_origin_report.py's ORIGINS.
constexpr int kOrigins = 12;
constexpr int kOther = 9, kExec = 10, kNever = 11;
constexpr int kPos = 16;     // position buckets: <1K, 1-2K, ..., 16M+
constexpr int kTypes = 8;    // BranchType order of the report, then other
constexpr int kSd = 26;      // stack distance buckets: 0, 1, 2-3, ...
constexpr int kRec = 7;      // last 1, 2, 4, ... 64 slices

int
bitLength(uint64_t v)
{
    return v ? 64 - __builtin_clzll(v) : 0;
}

int
posBucket(uint64_t off)
{
    return off < 1024 ? 0 : std::min(bitLength(off) - 10, kPos - 1);
}

// The class of a branch from its taken history in this thread (slices
// ago, -1 if never) and whether it was executed or taken before.
int
originOf(uint8_t seen, int64_t age)
{
    if (seen == 0)
        return kNever;
    if (seen == 1)
        return kExec;
    if (age < 0)
        return kOther;
    if (age == 0)
        return 0;
    return 1 + std::min(bitLength(uint64_t(age - 1)), 7);
}

// gem5's BranchType from the mnemonic, in the report's order:
// DirectCond, DirectUncond, CallDirect, CallIndirect, IndirectUncond,
// IndirectCond, Return, other.
int
typeOf(const char *m)
{
    switch (m[0]) {
      case 'b':
        if (m[1] == '\0')
            return 1;
        if (m[1] == '.' || (m[1] == 'c' && m[2] == '.'))
            return 0;
        if (!strcmp(m, "bl"))
            return 2;
        if (startsWith(m, "blr"))
            return 3;
        return 4;   // br, braa, brab
      case 'c':
      case 't':
        return 0;
      case 'r':
        return 6;
      default:
        return 7;
    }
}

// LRU stack distance over a stream of keys: the number of distinct keys
// accessed since the previous access of a key. A Fenwick tree over access
// slots holds a 1 at each key's latest slot; when the slots run out they
// are renumbered in order, one per key.
class StackDistance
{
  public:
    int64_t
    distance(uint64_t key) const
    {
        auto it = last_.find(key);
        if (it == last_.end())
            return -1;
        return prefix(used_) - prefix(it->second + 1);
    }

    void
    access(uint64_t key)
    {
        auto it = last_.find(key);
        if (it != last_.end())
            add(it->second, -1);
        if (used_ == int64_t(bit_.size()) - 1)
            compact();
        int64_t slot = used_++;
        add(slot, 1);
        last_[key] = slot;
    }

  private:
    // Sum of slots [0, n).
    int64_t
    prefix(int64_t n) const
    {
        int64_t s = 0;
        for (int64_t i = n; i > 0; i -= i & -i)
            s += bit_[i];
        return s;
    }

    void
    add(int64_t slot, int v)
    {
        for (int64_t i = slot + 1; i < int64_t(bit_.size()); i += i & -i)
            bit_[i] += v;
    }

    void
    compact()
    {
        std::vector<std::pair<int64_t, uint64_t>> live;
        live.reserve(last_.size());
        for (auto &kv : last_)
            live.emplace_back(kv.second, kv.first);
        std::sort(live.begin(), live.end());
        const int64_t n = live.size();
        bit_.assign(std::max<int64_t>(4 * n, 1 << 22) + 1, 0);
        for (int64_t i = 0; i < n; i++) {
            last_[live[i].second] = i;
            bit_[i + 1] = 1;
        }
        for (int64_t i = 1; i < int64_t(bit_.size()); i++) {
            int64_t j = i + (i & -i);
            if (j < int64_t(bit_.size()))
                bit_[j] += bit_[i];
        }
        used_ = n;
    }

    std::vector<int32_t> bit_ = std::vector<int32_t>((1 << 22) + 1, 0);
    std::unordered_map<uint64_t, int64_t> last_;
    int64_t used_ = 0;
};

struct Miss
{
    // From the miss trace.
    uint64_t commitTick = kNone, missTick = kNone, pc = 0;
    uint64_t evictTick = kNone, evictor = kNone;
    std::string type, status, inserts;
    int mispred = 0;
    // From the pass.
    int64_t line = -1, slice = -1, off = -1;
    const char *seen = "-", *self = "-", *lastBy = "-";
    int64_t ago = -1, sdist = -1;
    int64_t selfAge = -1;   // this thread's slices since it took it
    int64_t outDist = -1;   // from that take to its slice's switch-out
    int64_t evictSlice = -1;
    int evictorCommitted = -1;
};

uint64_t
tickOrNone(const char *s)
{
    return s[0] == '-' ? kNone : strtoull(s, nullptr, 10);
}

std::vector<Miss>
readMisses(const char *path)
{
    std::string cmd = std::string("gzip -dcf '") + path + "'";
    FILE *f = popen(cmd.c_str(), "r");
    if (!f) {
        perror("popen");
        exit(1);
    }
    std::vector<Miss> out;
    static char buf[4096];
    while (fgets(buf, sizeof buf, f)) {
        if (buf[0] == '#')
            continue;
        std::vector<char *> c;
        for (char *s = strtok(buf, "\t\n"); s; s = strtok(nullptr, "\t\n"))
            c.push_back(s);
        if (c.size() < 12) {
            fprintf(stderr, "bad miss record with %zu fields\n", c.size());
            exit(1);
        }
        Miss m;
        m.commitTick = tickOrNone(c[0]);
        m.missTick = tickOrNone(c[1]);
        m.pc = strtoull(c[3], nullptr, 16);
        m.type = c[4];
        m.mispred = atoi(c[6]);
        m.status = c[7];
        m.inserts = c[8];
        m.evictTick = tickOrNone(c[10]);
        m.evictor = c[11][0] == '-' ? kNone : strtoull(c[11], nullptr, 16);
        out.push_back(m);
    }
    if (pclose(f) != 0) {
        fprintf(stderr, "reading %s failed\n", path);
        exit(1);
    }
    return out;
}

struct Take
{
    uint32_t slice1;   // the thread's slice number, plus one
    uint32_t off;      // position in that slice
};

struct Thread
{
    uint32_t slices = 0;   // completed slices
    // Taken branches by address-space key -> its latest taken execution.
    std::unordered_map<uint64_t, Take> taken;
    std::vector<uint64_t> lens;   // length of each completed slice
    // Per user (0) or kernel (1) code: keys whose latest take is in each
    // of the thread's slices.
    std::vector<int64_t> latest[2];
};

// A committed taken branch of the current slice.
struct TakenBranch
{
    uint64_t key;
    uint32_t off;
    uint8_t origin, kernel, type;
    int8_t sd;   // stack distance bucket, -1 if never taken before
};

struct Last
{
    uint64_t line;
    int64_t pid;
};

}  // namespace

int
main(int argc, char **argv)
{
    if (argc != 6) {
        fprintf(stderr, "usage: %s OUTDIR VEC0 VEC1 MISSES W\n", argv[0]);
        return 2;
    }
    const std::string out = argv[1];
    const uint64_t vecLink[2] = {strtoull(argv[2], nullptr, 16),
                                 strtoull(argv[3], nullptr, 16)};
    std::vector<Miss> misses = readMisses(argv[4]);
    const uint64_t window = strtoull(argv[5], nullptr, 10);
    for (size_t i = 1; i < misses.size(); i++) {
        if (misses[i].commitTick != kNone &&
            misses[i - 1].commitTick != kNone &&
            misses[i].commitTick < misses[i - 1].commitTick) {
            fprintf(stderr, "miss records out of commit order at %zu\n", i);
            return 1;
        }
    }
    // Evictions in tick order, to find the slice running at each.
    std::vector<size_t> evicts;
    for (size_t i = 0; i < misses.size(); i++)
        if (misses[i].evictTick != kNone)
            evicts.push_back(i);
    std::sort(evicts.begin(), evicts.end(), [&](size_t a, size_t b) {
        return misses[a].evictTick < misses[b].evictTick;
    });
    size_t nextEvict = 0;
    // Evicting branch PC -> misses waiting for it to commit.
    std::unordered_map<uint64_t, std::vector<size_t>> watch;

    FILE *fs = fopen((out + "/slices.tsv").c_str(), "w");
    if (!fs) {
        perror("open output");
        return 1;
    }
    fprintf(fs, "slice\tpid\ttgid\tkthread\tprocess\tcomm\tlen\trec_u"
                "\trec_k\ttail_u\ttail_k\n");

    std::unordered_map<int64_t, std::unique_ptr<Thread>> threads;
    std::unordered_map<std::string, uint64_t> spaces;   // tgid -> index
    std::unordered_map<uint64_t, uint8_t> seen;   // key -> 1 executed, 2 taken
    std::unordered_map<uint64_t, Last> lastTaken;
    StackDistance sd;

    int64_t slice = -1, pid = -1;
    Thread *th = nullptr;
    uint64_t space = 0;
    std::string sPid, sTgid, sProc, sComm;
    bool sKthread = false;
    uint64_t off = 0;
    uint64_t tickUnit = 0, tick = 0;
    bool haveTick = false;

    uint64_t slide = 0, vec[2] = {0, 0};
    std::vector<uint64_t> trampVectors;
    uint64_t prevPc = 0, prevKey = 0;
    bool prevBranch = false;
    int prevOrigin = 0, prevType = 0;
    std::vector<TakenBranch> sliceTaken;
    int64_t rec[2][kRec] = {};

    FILE *ft = fopen((out + "/taken.tsv").c_str(), "w");
    if (!ft) {
        perror("open output");
        return 1;
    }
    fprintf(ft, "slice\tcode\tkind\tbucket");
    for (int o = 0; o < kOrigins; o++)
        fprintf(ft, "\to%d", o);
    fprintf(ft, "\n");
    uint64_t line = 0;
    size_t nextMiss = 0;
    uint64_t skipped = 0;   // records passed without a match

    // User code by (process, PC): PCs are 4-byte aligned and below 2^48, so
    // PC >> 2 takes 46 bits and the process index the bits above, under
    // bit 63, which marks kernel code (keyed by its PC).
    auto keyOf = [&](uint64_t pc) {
        return (pc >> 63) ? pc : (pc >> 2) | (space << 46);
    };

    auto endSlice = [&]() {
        if (slice < 0)
            return;
        th->slices++;
        th->lens.push_back(off);
        // Distinct taken branches in the last 1K, 2K, ... instructions
        // before the switch-out, and in the whole slice.
        int64_t tail[2][kPos];
        {
            std::unordered_set<uint64_t> keys[2];
            int b = 0;
            for (auto it = sliceTaken.rbegin(); it != sliceTaken.rend();
                 ++it) {
                const uint64_t dist = off - 1 - it->off;
                while (b < kPos - 1 && dist >= (1024ull << b)) {
                    tail[0][b] = keys[0].size();
                    tail[1][b] = keys[1].size();
                    b++;
                }
                keys[it->kernel].insert(it->key);
            }
            for (; b < kPos; b++) {
                tail[0][b] = keys[0].size();
                tail[1][b] = keys[1].size();
            }
        }
        auto list = [](const int64_t *v, int n) {
            std::string s;
            for (int i = 0; i < n; i++)
                s += (i ? "," : "") + std::to_string(v[i]);
            return s;
        };
        fprintf(fs, "%" PRId64 "\t%s\t%s\t%d\t%s\t%s\t%" PRIu64
                "\t%s\t%s\t%s\t%s\n", slice,
                sPid.c_str(), sTgid.c_str(), sKthread, sProc.c_str(),
                sComm.c_str(), off, list(rec[0], kRec).c_str(),
                list(rec[1], kRec).c_str(), list(tail[0], kPos).c_str(),
                list(tail[1], kPos).c_str());
        // The slice's taken branches by class.
        for (int k = 0; k < 2; k++) {
            std::vector<std::array<int64_t, kOrigins>> h[4];
            const int sizes[4] = {kPos, kPos, kTypes, kSd};
            for (int i = 0; i < 4; i++)
                h[i].assign(sizes[i], {});
            for (const TakenBranch &t : sliceTaken) {
                if (t.kernel != k)
                    continue;
                h[0][posBucket(t.off)][t.origin]++;
                h[1][posBucket(off - 1 - t.off)][t.origin]++;
                h[2][t.type][t.origin]++;
                if (t.sd >= 0)
                    h[3][t.sd][t.origin]++;
            }
            for (int i = 0; i < 4; i++) {
                for (int b = 0; b < sizes[i]; b++) {
                    int64_t n = 0;
                    for (int64_t c : h[i][b]) n += c;
                    if (!n)
                        continue;
                    fprintf(ft, "%" PRId64 "\t%c\t%c\t%d", slice, "uk"[k],
                            "setd"[i], b);
                    for (int64_t c : h[i][b])
                        fprintf(ft, "\t%" PRId64, c);
                    fprintf(ft, "\n");
                }
            }
        }
        sliceTaken.clear();
    };

    static char buf[1 << 16];
    while (fgets(buf, sizeof buf, stdin)) {
        size_t len = strlen(buf);
        if (len && buf[len - 1] == '\n')
            buf[--len] = '\0';
        if (buf[0] == '#') {
            std::vector<char *> f;
            for (char *s = strtok(buf, "\t"); s; s = strtok(nullptr, "\t"))
                f.push_back(s);
            if (f.size() >= 3 && !strcmp(f[1], "kaslr_slide")) {
                slide = strtoull(f[2], nullptr, 16);
                vec[0] = vecLink[0] + slide;
                vec[1] = vecLink[1] + slide;
            } else if (f.size() >= 3 && !strcmp(f[1], "tick_unit")) {
                tickUnit = strtoull(f[2], nullptr, 10);
            } else if (f.size() >= 7 && !strcmp(f[1], "task")) {
                endSlice();
                slice++;
                sTgid = f[3];
                sPid = f[4];
                sKthread = f[5][0] == 'k';
                sProc = f[6];
                sComm = f.size() > 7 ? f[7] : f[6];
                pid = sPid[0] == '?' ? -1 : atoll(sPid.c_str());
                auto &p = threads[pid];
                if (!p) p = std::make_unique<Thread>();
                th = p.get();
                // Distinct taken branches of the thread's last N slices.
                for (int k = 0; k < 2; k++) {
                    const auto &v = th->latest[k];
                    int64_t sum = 0;
                    uint32_t j = th->slices;
                    for (int r = 0; r < kRec; r++) {
                        const uint32_t lo = th->slices >= (1u << r) ?
                            th->slices - (1u << r) : 0;
                        while (j > lo) {
                            j--;
                            if (j < v.size()) sum += v[j];
                        }
                        rec[k][r] = sum;
                    }
                }
                auto sp = spaces.emplace(sTgid, spaces.size());
                space = sp.first->second;
                if (space >= (1u << 17)) {
                    fprintf(stderr, "too many processes for the key\n");
                    return 1;
                }
                off = 0;
                prevBranch = false;   // a successor across a switch
            }
            continue;
        }
        if (slice < 0)
            continue;

        // "[pc ]mnemonic[\tencoding][\t@commit tick]"
        char *tickField = nullptr;
        if (char *tab = strchr(buf, '\t')) {
            *tab = '\0';
            char *rest = tab + 1;
            if (*rest == '@') {
                tickField = rest;
            } else if (char *t2 = strchr(rest, '\t')) {
                tickField = t2 + 1;
            }
        }
        if (tickField && tickField[0] == '@') {
            if (tickField[1] == '=') {
                tick = strtoull(tickField + 2, nullptr, 10);
                haveTick = true;
            } else {
                tick += strtoull(tickField + 1, nullptr, 10) * tickUnit;
            }
        }
        if (!haveTick) {
            fprintf(stderr, "the PC trace has no commit ticks (v3 needed)\n");
            return 1;
        }
        char *sp = strchr(buf, ' ');
        uint64_t pc;
        const char *mnem;
        if (sp) {
            *sp = '\0';
            pc = strtoull(buf, nullptr, 16);
            mnem = sp + 1;
        } else {
            pc = prevPc + 4;
            mnem = buf;
        }

        // Resolve the previous instruction: a branch whose successor is not
        // PC + 4 and not an exception entry was taken (as pc_footprint.cc).
        if (prevBranch && pc != prevPc + 4) {
            bool userEntry = !(prevPc >> 63) && (pc >> 63);
            if (userEntry) {
                uint64_t base = pc & ~0x7ffull;
                bool known = false;
                for (uint64_t b : trampVectors) known |= b == base;
                if (!known) trampVectors.push_back(base);
            }
            auto inVectors = [&](uint64_t x) {
                bool in = (x >= vec[0] && x < vec[0] + 0x800) ||
                          (x >= vec[1] && x < vec[1] + 0x800);
                for (uint64_t b : trampVectors)
                    in |= x >= b && x < b + 0x800;
                return in;
            };
            bool exception = userEntry ||
                             (inVectors(pc) && !inVectors(prevPc));
            if (!exception) {
                seen[prevKey] = 2;
                lastTaken[prevKey] = {line - 1, pid};
                const int kernel = prevKey >> 63;
                auto &latest = th->latest[kernel];
                auto ins = th->taken.try_emplace(prevKey);
                Take &tk = ins.first->second;
                if (!ins.second)
                    latest[tk.slice1 - 1]--;
                tk = {th->slices + 1, uint32_t(off - 1)};
                if (latest.size() <= th->slices)
                    latest.resize(th->slices + 1, 0);
                latest[th->slices]++;
                const int64_t d = sd.distance(prevPc);
                sliceTaken.push_back({prevKey, uint32_t(off - 1),
                                      uint8_t(prevOrigin), uint8_t(kernel),
                                      uint8_t(prevType),
                                      int8_t(d < 0 ? -1 :
                                             std::min(bitLength(d), kSd - 1))});
                sd.access(prevPc);
            }
        }

        // Evictions up to this tick happened while this slice ran.
        while (nextEvict < evicts.size() &&
               misses[evicts[nextEvict]].evictTick <= tick) {
            Miss &m = misses[evicts[nextEvict++]];
            m.evictSlice = slice;
            m.evictorCommitted = 0;
            watch[m.evictor].push_back(&m - &misses[0]);
        }
        // An evicting branch that commits within W cycles of its eviction.
        if (!watch.empty()) {
            auto w = watch.find(pc);
            if (w != watch.end()) {
                for (size_t i : w->second) {
                    Miss &m = misses[i];
                    if (tick - m.evictTick <= window * tickUnit)
                        m.evictorCommitted = 1;
                }
                watch.erase(w);
            }
        }

        const uint64_t key = keyOf(pc);
        // Match the miss records committed at this tick.
        while (nextMiss < misses.size() &&
               (misses[nextMiss].commitTick == kNone ||
                misses[nextMiss].commitTick < tick)) {
            nextMiss++;
            skipped++;
        }
        if (nextMiss < misses.size() && misses[nextMiss].commitTick == tick &&
            misses[nextMiss].pc == pc) {
            Miss &m = misses[nextMiss++];
            m.line = line;
            m.slice = slice;
            m.off = off;
            auto s = seen.find(key);
            m.seen = s == seen.end() ? "none" :
                     s->second == 2 ? "taken" : "executed";
            auto t = th->taken.find(key);
            m.self = t == th->taken.end() ? "never" :
                     t->second.slice1 == th->slices + 1 ? "same" :
                     t->second.slice1 == th->slices ? "prev" : "older";
            if (t != th->taken.end()) {
                m.selfAge = th->slices + 1 - t->second.slice1;
                if (m.selfAge > 0)
                    m.outDist = th->lens[t->second.slice1 - 1] - 1 -
                                t->second.off;
            }
            auto l = lastTaken.find(key);
            if (l != lastTaken.end()) {
                m.lastBy = l->second.pid == pid ? "self" : "other";
                m.ago = line - l->second.line;
            }
            m.sdist = sd.distance(pc);
        }

        bool branch = isBranch(mnem);
        if (branch) {
            // Its class from the stream before it, for the taken count.
            uint8_t &v = seen[key];
            auto t = th->taken.find(key);
            prevOrigin = originOf(v, t == th->taken.end() ? -1 :
                                  int64_t(th->slices + 1 - t->second.slice1));
            prevType = typeOf(mnem);
            if (!v) v = 1;
        }
        prevPc = pc;
        prevKey = key;
        prevBranch = branch;
        off++;
        line++;
    }
    endSlice();
    fclose(fs);
    fclose(ft);

    FILE *fm = fopen((out + "/misses.tsv").c_str(), "w");
    if (!fm) {
        perror("open output");
        return 1;
    }
    fprintf(fm, "line\tslice\toff\tcommit_tick\tpc\tkernel\ttype\tmispred"
                "\tbtb\tinserts\tseen\tself\tself_age\tlast_by\tago\tsdist"
                "\tevict_cycles\tevict_slice\tevictor\tevictor_kernel"
                "\tevictor_committed\tout_dist\n");
    uint64_t matched = 0;
    for (const Miss &m : misses) {
        matched += m.line >= 0;
        auto tk = [](uint64_t t) {
            return t == kNone ? std::string("-") : std::to_string(t);
        };
        std::string evCyc = "-";
        if (m.evictTick != kNone && m.missTick != kNone && tickUnit)
            evCyc = std::to_string(
                (int64_t(m.missTick) - int64_t(m.evictTick)) /
                int64_t(tickUnit));
        char evictor[32] = "-";
        if (m.evictor != kNone)
            snprintf(evictor, sizeof evictor, "%" PRIx64, m.evictor);
        fprintf(fm, "%" PRId64 "\t%" PRId64 "\t%" PRId64 "\t%s\t%" PRIx64
                "\t%d\t%s\t%d\t%s\t%s\t%s\t%s\t%" PRId64 "\t%s\t%" PRId64
                "\t%" PRId64
                "\t%s\t%" PRId64 "\t%s\t%s\t%d\t%" PRId64 "\n",
                m.line, m.slice, m.off, tk(m.commitTick).c_str(), m.pc,
                int(m.pc >> 63), m.type.c_str(), m.mispred,
                m.status.c_str(), m.inserts.c_str(), m.seen, m.self,
                m.selfAge, m.lastBy, m.ago, m.sdist, evCyc.c_str(), m.evictSlice,
                evictor,
                m.evictor == kNone ? "-" : (m.evictor >> 63 ? "1" : "0"),
                m.evictorCommitted, m.outDist);
    }
    fclose(fm);
    fprintf(stderr, "%" PRIu64 " instructions, %" PRId64 " slices; %zu miss "
            "records, %" PRIu64 " matched, %zu not (%" PRIu64 " passed "
            "without a match)\n", line, slice + 1, misses.size(), matched,
            misses.size() - matched, skipped);
    return 0;
}
