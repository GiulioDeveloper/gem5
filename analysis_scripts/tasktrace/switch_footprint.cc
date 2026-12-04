// Code and branch footprint of each thread slice and how much of it the
// thread already used before it was switched out, in one pass over a PC
// trace (pc_trace.py's format) read from stdin. Built and driven by
// switch_footprint.py, which groups and summarizes the results.
//
// A slice is a thread's run between two task markers (one per context
// switch). A thread is a pid; its user code is keyed by virtual address
// (one address space per thread, except across an exec, which the driver
// flags), kernel code by its global address. Per slice, every item it
// touches is one of:
//   instruction    a distinct PC (user or kernel: PC bit 63);
//   line           a distinct 64-byte code line;
//   branch         a distinct branch PC, by type (as pc_footprint.cc);
//   taken branch   a branch PC whose successor in the thread's stream was
//                  not PC + 4 and not an exception entry (a branch right
//                  before an exception is not marked taken at that
//                  execution: its outcome is hidden; pc_footprint resolves
//                  it at the eret, this pass does not).
// At an item's first touch in the slice it is classed by the thread's own
// history: "prev" (the thread used it in its previous slice), "older" (in an
// earlier slice only) or "new"; the count goes into a log2 bucket of the
// offset of that first touch in the slice (bucket b holds offsets o with
// bit_length(o) == b, so buckets 0..b hold the items first touched within
// the first 2^b instructions). Each "prev" or "older" item also counts in
// one age class, by how many of the thread's slices ago it was last used
// ("age1" = the previous slice, then "age2", "age3-4", ... "age65+"). For a
// "prev" item, "rdist" counts it again by
// how many instructions before the end of the previous slice it was last
// used there. At the end of the slice, "before" counts every item it touched
// by the distance of its last use from the end of the slice (buckets 0..b:
// the footprint of the last 2^b instructions before the switch).
//
// Instructions are trace lines (NOPs included). Cycles come from the commit
// ticks (pc_trace v3): cycles to commit the first 2^b instructions of a
// slice, counted from the commit of the last instruction before it.
//
// usage: zstd -dc pc_trace.zst | switch_footprint OUTDIR VEC0 VEC1
//   VEC0/1  link addresses (hex) of the kernel's EL1 vector tables
// Writes OUTDIR/slices.tsv (one row per slice, by marker index) and
// OUTDIR/fp.tsv (slice, category, class, sparse "bucket:count" list).

#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

constexpr uint64_t kEmpty = ~0ull;
constexpr int kBuckets = 36;

uint64_t
mix(uint64_t x)
{
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdull;
    x ^= x >> 33;
    x *= 0xc4ceb9fe1a85ec53ull;
    x ^= x >> 33;
    return x;
}

// Open-addressing map from 64-bit keys (never kEmpty) to 64-bit values.
class FlatMap
{
  public:
    explicit FlatMap(size_t cap = 1 << 10) { reset(cap); }

    uint64_t *
    get(uint64_t key, uint64_t init, bool *inserted)
    {
        if ((size_ + 1) * 10 > keys_.size() * 6)
            grow();
        size_t i = mix(key) & (keys_.size() - 1);
        while (keys_[i] != kEmpty) {
            if (keys_[i] == key) {
                *inserted = false;
                return &vals_[i];
            }
            i = (i + 1) & (keys_.size() - 1);
        }
        keys_[i] = key;
        vals_[i] = init;
        size_++;
        *inserted = true;
        return &vals_[i];
    }

    uint64_t *
    find(uint64_t key)
    {
        size_t i = mix(key) & (keys_.size() - 1);
        while (keys_[i] != kEmpty) {
            if (keys_[i] == key)
                return &vals_[i];
            i = (i + 1) & (keys_.size() - 1);
        }
        return nullptr;
    }

    size_t size() const { return size_; }

    template <typename F>
    void
    each(F f) const
    {
        for (size_t i = 0; i < keys_.size(); i++)
            if (keys_[i] != kEmpty)
                f(keys_[i], vals_[i]);
    }

    // Empty, with a capacity for about n entries (so clearing costs what
    // filling did).
    void
    clear(size_t n)
    {
        size_t cap = 1 << 10;
        while (cap * 6 < n * 20) cap <<= 1;
        reset(cap);
    }

  private:
    void
    reset(size_t cap)
    {
        keys_.assign(cap, kEmpty);
        vals_.assign(cap, 0);
        size_ = 0;
    }

    void
    grow()
    {
        std::vector<uint64_t> k, v;
        k.swap(keys_);
        v.swap(vals_);
        reset(k.size() * 2);
        bool ins;
        for (size_t i = 0; i < k.size(); i++)
            if (k[i] != kEmpty)
                *get(k[i], 0, &ins) = v[i];
    }

    std::vector<uint64_t> keys_, vals_;
    size_t size_ = 0;
};

enum Branch : uint8_t {
    NotBranch, Cond, Direct, Call, IndirectCall, IndirectJump, Return,
    ExceptionReturn, NumBranch
};
const char *kBranchNames[] = {
    "", "cond", "direct", "call", "indirect_call", "indirect_jump",
    "return", "exception_return"
};

bool
startsWith(const char *s, const char *p)
{
    return strncmp(s, p, strlen(p)) == 0;
}

// The same rules as pc_footprint.cc.
Branch
classify(const char *m)
{
    switch (m[0]) {
      case 'b':
        if (m[1] == '\0') return Direct;
        if (m[1] == '.') return Cond;
        if (!strcmp(m, "bl")) return Call;
        if (startsWith(m, "blr")) return IndirectCall;
        if (!strcmp(m, "br") || startsWith(m, "braa") || startsWith(m, "brab"))
            return IndirectJump;
        if (m[1] == 'c' && m[2] == '.') return Cond;   // bc.cond
        return NotBranch;
      case 'c':
        return !strcmp(m, "cbz") || !strcmp(m, "cbnz") ? Cond : NotBranch;
      case 't':
        return !strcmp(m, "tbz") || !strcmp(m, "tbnz") ? Cond : NotBranch;
      case 'r':
        return startsWith(m, "ret") ? Return : NotBranch;
      case 'e':
        return startsWith(m, "eret") ? ExceptionReturn : NotBranch;
      default:
        return NotBranch;
    }
}

// Categories: user and kernel instructions and lines, then branches and
// taken branches by type, user and kernel.
enum { UInst, KInst, ULine, KLine, BrBase = 4,
       TkBase = BrBase + 2 * (NumBranch - 1),
       NumCat = TkBase + 2 * (NumBranch - 1) };
// Age classes: an item last used a slices ago (a = 1 is the previous
// slice) goes into age class bucket(a - 1), capped: 1, 2, 3-4, 5-8, 9-16,
// 17-32, 33-64, 65 and more.
constexpr int kAges = 8;
enum { Prev, Older, New, Before, RDist, Age0, NumCls = Age0 + kAges };
const char *kClsNames[] = {"prev", "older", "new", "before", "rdist",
                           "age1", "age2", "age3-4", "age5-8", "age9-16",
                           "age17-32", "age33-64", "age65+"};

std::string
catName(int c)
{
    if (c == UInst) return "u_inst";
    if (c == KInst) return "k_inst";
    if (c == ULine) return "u_line";
    if (c == KLine) return "k_line";
    bool taken = c >= TkBase;
    int i = c - (taken ? TkBase : BrBase);
    return std::string(i % 2 ? "k_" : "u_") + (taken ? "tk_" : "br_") +
           kBranchNames[i / 2 + 1];
}

int
brCat(int base, Branch b, bool kernel)
{
    return base + 2 * (b - 1) + kernel;
}

int
bucket(uint64_t x)
{
    return x ? 64 - __builtin_clzll(x) : 0;
}

// A thread's history: per item, the thread's slice number of its latest
// use (1-based; high 32 bits) and how many instructions before the end of
// that slice it was last used (low 32 bits, saturated).
struct Thread
{
    uint32_t slices = 0;
    FlatMap hist[3];   // instructions, lines, taken branches
};

// Item values in the current slice: last offset (low 40 bits) and the
// branch type (bits 40..47).
constexpr uint64_t kOffMask = (1ull << 40) - 1;

}  // namespace

int
main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: %s OUTDIR VEC0 VEC1\n", argv[0]);
        return 2;
    }
    const std::string out = argv[1];
    const uint64_t vecLink[2] = {strtoull(argv[2], nullptr, 16),
                                 strtoull(argv[3], nullptr, 16)};
    FILE *fs = fopen((out + "/slices.tsv").c_str(), "w");
    FILE *ff = fopen((out + "/fp.tsv").c_str(), "w");
    if (!fs || !ff) {
        perror("open output");
        return 1;
    }
    fprintf(fs, "slice\tpid\ttgid\tkthread\tprocess\tcomm\tk\tlen\tu_len"
                "\tk_len\tcycles");
    for (int b = 0; b < kBuckets; b++)
        fprintf(fs, "\tcyc_%d", b);
    fprintf(fs, "\n");
    fprintf(ff, "slice\tcat\tcls\tbuckets\n");

    std::unordered_map<int64_t, std::unique_ptr<Thread>> threads;
    FlatMap cur[3];   // instructions, lines, taken branches of the slice
    std::vector<uint64_t> acc(NumCat * NumCls * kBuckets);
    auto at = [&](int cat, int cls, int b) -> uint64_t & {
        return acc[(cat * NumCls + cls) * kBuckets + b];
    };

    // Current slice.
    int64_t slice = -1;
    Thread *th = nullptr;
    std::string sPid, sTgid, sProc, sComm;
    bool sKthread = false;
    uint64_t off = 0, uLen = 0, kLen = 0;
    uint64_t tickUnit = 0, tick = 0, startTick = 0;
    bool haveTick = false;
    std::vector<int64_t> cyc(kBuckets);

    uint64_t slide = 0, vec[2] = {0, 0};
    std::vector<uint64_t> trampVectors;   // EL0 entry tables (fixmap alias)
    uint64_t prevPc = 0;
    Branch prevBranch = NotBranch;
    uint64_t prevOff = 0;
    uint64_t lines = 0, unresolvedExc = 0;

    // First touch of an item in the slice: class it by the thread's history.
    auto touch = [&](int m, uint64_t key, uint64_t o, Branch type,
                     int cat, int brcat) {
        bool ins;
        uint64_t *v = cur[m].get(key, 0, &ins);
        *v = o | (uint64_t(type) << 40);
        if (!ins)
            return;
        int cls = New;
        if (uint64_t *h = th->hist[m].find(key)) {
            const uint64_t ago = th->slices + 1 - (*h >> 32);   // >= 1
            const int age = Age0 + std::min(bucket(ago - 1), kAges - 1);
            at(cat, age, bucket(o))++;
            if (brcat >= 0)
                at(brcat, age, bucket(o))++;
            if ((*h >> 32) == th->slices) {
                cls = Prev;
                at(cat, RDist, bucket(*h & 0xffffffffull))++;
                if (brcat >= 0)
                    at(brcat, RDist, bucket(*h & 0xffffffffull))++;
            } else {
                cls = Older;
            }
        }
        at(cat, cls, bucket(o))++;
        if (brcat >= 0)
            at(brcat, cls, bucket(o))++;
    };

    auto endSlice = [&]() {
        if (slice < 0)
            return;
        const uint32_t n = th->slices + 1;
        for (int m = 0; m < 3; m++) {
            FlatMap &h = th->hist[m];
            cur[m].each([&](uint64_t key, uint64_t v) {
                uint64_t o = v & kOffMask;
                Branch type = Branch((v >> 40) & 0xff);
                uint64_t d = off - 1 - o;
                bool kernel = key >> 63;
                int b = bucket(d);
                if (m == 0) {
                    at(kernel ? KInst : UInst, Before, b)++;
                    if (type != NotBranch)
                        at(brCat(BrBase, type, kernel), Before, b)++;
                } else if (m == 1) {
                    at(kernel ? KLine : ULine, Before, b)++;
                } else {
                    at(brCat(TkBase, type, kernel), Before, b)++;
                }
                bool ins;
                *h.get(key, 0, &ins) = (uint64_t(n) << 32) |
                                       (d > 0xffffffffull ? 0xffffffffull : d);
            });
            cur[m].clear(cur[m].size());
        }
        th->slices = n;
        fprintf(fs, "%" PRId64 "\t%s\t%s\t%d\t%s\t%s\t%u\t%" PRIu64
                "\t%" PRIu64 "\t%" PRIu64 "\t%" PRId64, slice, sPid.c_str(),
                sTgid.c_str(), sKthread, sProc.c_str(), sComm.c_str(), n - 1,
                off, uLen, kLen,
                haveTick && tickUnit ? int64_t((tick - startTick) / tickUnit)
                                     : -1);
        for (int b = 0; b < kBuckets; b++)
            fprintf(fs, "\t%" PRId64, cyc[b]);
        fprintf(fs, "\n");
        for (int c = 0; c < NumCat; c++) {
            for (int k = 0; k < NumCls; k++) {
                int last = -1;
                for (int b = 0; b < kBuckets; b++)
                    if (at(c, k, b)) last = b;
                if (last < 0)
                    continue;
                fprintf(ff, "%" PRId64 "\t%s\t%s\t", slice,
                        catName(c).c_str(), kClsNames[k]);
                bool first = true;
                for (int b = 0; b <= last; b++) {
                    if (!at(c, k, b)) continue;
                    fprintf(ff, "%s%d:%" PRIu64, first ? "" : ",", b,
                            at(c, k, b));
                    first = false;
                    at(c, k, b) = 0;
                }
                fprintf(ff, "\n");
            }
        }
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
                int64_t pid = sPid[0] == '?' ? -1 : atoll(sPid.c_str());
                auto &p = threads[pid];
                if (!p) p = std::make_unique<Thread>();
                th = p.get();
                off = uLen = kLen = 0;
                startTick = tick;
                std::fill(cyc.begin(), cyc.end(), -1);
                prevBranch = NotBranch;   // a successor across a switch
            }
            continue;
        }
        if (slice < 0)
            continue;
        lines++;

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
                if (!haveTick) startTick = tick;
                haveTick = true;
            } else {
                tick += strtoull(tickField + 1, nullptr, 10) * tickUnit;
            }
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

        // Exception entries, as in pc_footprint.cc: not a taken branch.
        if (pc != prevPc + 4) {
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
            if (prevBranch != NotBranch) {
                if (exception) {
                    unresolvedExc++;
                } else {
                    bool k = prevPc >> 63;
                    touch(2, prevPc, prevOff, prevBranch,
                          brCat(TkBase, prevBranch, k), -1);
                }
            }
        }

        bool kernel = pc >> 63;
        Branch type = classify(mnem);
        touch(0, pc, off, type, kernel ? KInst : UInst,
              type != NotBranch ? brCat(BrBase, type, kernel) : -1);
        touch(1, pc & ~63ull, off, NotBranch, kernel ? KLine : ULine, -1);
        (kernel ? kLen : uLen)++;
        if (((off + 1) & off) == 0 && tickUnit) {
            int b = bucket(off + 1) - 1;   // off + 1 == 2^b instructions
            if (b < kBuckets)
                cyc[b] = int64_t((tick - startTick) / tickUnit);
        }
        prevPc = pc;
        prevBranch = type;
        prevOff = off;
        off++;
    }
    endSlice();
    fclose(fs);
    fclose(ff);
    fprintf(stderr, "%" PRIu64 " instructions, %" PRId64 " slices, %zu "
            "threads; %" PRIu64 " branches followed by an exception entry "
            "(not marked taken)\n", lines, slice + 1, threads.size(),
            unresolvedExc);
    return 0;
}
