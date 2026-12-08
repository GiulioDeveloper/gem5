#include "mem/cache/prefetch/mlop.hh"

#include <algorithm>

#include "base/logging.hh"
#include "debug/HWPrefetch.hh"
#include "mem/packet.hh"
#include "mem/request.hh"
#include "params/MLOPPrefetcher.hh"

namespace gem5
{

namespace prefetch
{

MLOP::MLOP(const MLOPPrefetcherParams &p)
    : Queued(p),
      degree(p.degree),
      roundLength(p.round_length),
      thresholdHigh(p.threshold_high * p.round_length),
      thresholdLow(p.threshold_low * p.round_length),
      zoneBlocks(pageBytes / blkSize),
      maxOffset(pageBytes / blkSize - 1),
      tableWays(p.access_map_table_assoc),
      tableSets(p.access_map_table_entries / p.access_map_table_assoc),
      table(p.access_map_table_entries),
      scores(p.degree, std::vector<unsigned>(2 * maxOffset + 1, 0)),
      selected(p.degree),
      fillsThisCache(p.degree, false),
      mlopStats(this, p.degree)
{
    fatal_if(degree == 0, "degree must be at least 1");
    fatal_if(roundLength == 0, "round_length must be at least 1");
    fatal_if(p.threshold_low > p.threshold_high,
             "threshold_low must not exceed threshold_high");
    fatal_if(tableWays == 0 ||
             p.access_map_table_entries % p.access_map_table_assoc != 0,
             "access_map_table_entries must be a multiple of "
             "access_map_table_assoc");
    for (auto &zone : table) {
        zone.blocks.assign(zoneBlocks, BlockState::NotSeen);
    }
}

size_t
MLOP::setOf(Addr zone) const
{
    // Fold the zone number into the index bits, as the authors' code
    // does, before taking the set.
    unsigned bits = 0;
    while ((1ULL << bits) < tableSets) {
        bits++;
    }
    Addr key = zone;
    if (bits > 0) {
        for (Addr upper = zone >> bits; upper > 0; upper >>= bits) {
            key ^= upper & mask(bits);
        }
    }
    return key % tableSets;
}

MLOP::Zone *
MLOP::findZone(Addr zone)
{
    const size_t set = setOf(zone);
    for (unsigned w = 0; w < tableWays; w++) {
        Zone &z = table[set * tableWays + w];
        if (z.valid && z.number == zone) {
            return &z;
        }
    }
    return nullptr;
}

MLOP::Zone &
MLOP::allocateZone(Addr zone)
{
    const size_t set = setOf(zone);
    Zone *victim = nullptr;
    for (unsigned w = 0; w < tableWays; w++) {
        Zone &z = table[set * tableWays + w];
        if (!z.valid) {
            victim = &z;
            break;
        }
        if (victim == nullptr || z.lastUse < victim->lastUse) {
            victim = &z;
        }
    }
    victim->valid = true;
    victim->number = zone;
    victim->blocks.assign(zoneBlocks, BlockState::NotSeen);
    victim->history.clear();
    return *victim;
}

void
MLOP::train(Zone &zone, unsigned offset)
{
    if (zone.blocks[offset] == BlockState::Accessed) {
        mlopStats.repeatedTriggers++;
        return;
    }
    mlopStats.triggers++;
    updates++;

    // Level d scores the offsets as if the d latest accesses of the zone
    // had not happened yet.
    std::vector<BlockState> blocks = zone.blocks;
    for (unsigned d = 0; d <= zone.history.size(); d++) {
        if (d > 0) {
            blocks[zone.history[d - 1]] = BlockState::NotSeen;
        }
        for (unsigned i = 0; i < zoneBlocks; i++) {
            if (blocks[i] == BlockState::Accessed) {
                const int off = static_cast<int>(offset) - static_cast<int>(i);
                if (off != 0) {
                    scores[d][maxOffset + off]++;
                }
            }
        }
    }

    if (updates == roundLength) {
        endRound();
    }
}

void
MLOP::endRound()
{
    updates = 0;
    mlopStats.rounds++;

    // From the farthest level to the nearest, each level keeps its
    // best-scoring offsets not already kept by a farther level.
    std::vector<bool> taken(2 * maxOffset + 1, false);
    for (int d = degree - 1; d >= 0; d--) {
        selected[d].clear();
        fillsThisCache[d] = false;
        const unsigned best =
            *std::max_element(scores[d].begin(), scores[d].end());
        const bool high = best >= thresholdHigh;
        if (!high && best < thresholdLow) {
            continue;
        }
        for (int off = -maxOffset; off <= maxOffset; off++) {
            if (scores[d][maxOffset + off] == best &&
                !taken[maxOffset + off]) {
                selected[d].push_back(off);
            }
        }
        for (int off : selected[d]) {
            taken[maxOffset + off] = true;
        }
        fillsThisCache[d] = high;
        if (!selected[d].empty()) {
            mlopStats.levelsSelected[d]++;
        }
        if (high) {
            mlopStats.offsetsSelected += selected[d].size();
        } else {
            mlopStats.offsetsNextLevel += selected[d].size();
        }
    }

    for (auto &level : scores) {
        std::fill(level.begin(), level.end(), 0);
    }
}

void
MLOP::notify(const CacheAccessProbeArg &acc, const PrefetchInfo &pfi)
{
    // As in the authors' code, which acts on loads only: reads for
    // ownership, page-table walks and upper-level prefetches are ignored.
    const RequestPtr &req = acc.pkt->req;
    if (acc.pkt->needsWritable() || req->isPTWalk() ||
        req->taskId() == context_switch_task_id::Prefetcher) {
        mlopStats.ignoredAccesses++;
        return;
    }
    Queued::notify(acc, pfi);
}

void
MLOP::calculatePrefetch(const PrefetchInfo &pfi,
                        std::vector<AddrPriority> &addresses,
                        const CacheAccessor &cache)
{
    std::vector<AddrPriority> next_level_addresses;
    calculatePrefetchByLevel(pfi, addresses, next_level_addresses, cache);
}

void
MLOP::calculatePrefetchByLevel(const PrefetchInfo &pfi,
                               std::vector<AddrPriority> &addresses,
                               std::vector<AddrPriority> &next_level_addresses,
                               const CacheAccessor &cache)
{
    const Addr addr = pfi.getAddr();
    const Addr block = addr >> lBlkSize;
    const Addr zone_number = block / zoneBlocks;
    const unsigned offset = block % zoneBlocks;

    // A miss or the first demand hit on a prefetched block trains.
    const bool trigger = pfi.isCacheMiss() ||
                         cache.hasBeenPrefetched(addr, pfi.isSecure());
    Zone *zone = findZone(zone_number);
    if (trigger && zone != nullptr) {
        train(*zone, offset);
    }

    if (zone == nullptr) {
        zone = &allocateZone(zone_number);
    }
    zone->lastUse = ++useCounter;
    zone->history.push_front(offset);
    if (zone->history.size() > degree - 1) {
        zone->history.pop_back();
    }
    zone->blocks[offset] = BlockState::Accessed;

    const Addr zone_addr = zone_number * zoneBlocks * blkSize;
    for (unsigned d = 0; d < degree; d++) {
        const bool this_level = fillsThisCache[d];
        if (!this_level && !nextLevelFills) {
            continue;
        }
        for (int off : selected[d]) {
            const int target = static_cast<int>(offset) + off;
            if (target < 0 || target >= static_cast<int>(zoneBlocks)) {
                mlopStats.outsideZone++;
                continue;
            }
            BlockState &state = zone->blocks[target];
            if (state == BlockState::Accessed) {
                mlopStats.skippedAccessed++;
                continue;
            }
            // A block prefetched into the next level may still be
            // prefetched into this cache, not the other way round.
            if (state == BlockState::Prefetched ||
                (state == BlockState::PrefetchedNextLevel && !this_level)) {
                mlopStats.skippedPrefetched++;
                continue;
            }
            const Addr pf_addr = zone_addr + target * blkSize;
            DPRINTF(HWPrefetch, "MLOP: prefetch %#x level %u offset %d%s\n",
                    pf_addr, d, off, this_level ? "" : " (next level)");
            if (this_level) {
                addresses.push_back(AddrPriority(pf_addr, 0));
                state = BlockState::Prefetched;
            } else {
                next_level_addresses.push_back(AddrPriority(pf_addr, 0));
                state = BlockState::PrefetchedNextLevel;
                mlopStats.issuedNextLevel++;
            }
        }
    }
}

void
MLOP::notifyEvict(const CacheDataUpdateProbeArg &info)
{
    // Only lines this cache held: a next-level prefetch passes through
    // without allocating, and its departure is not an eviction.
    if (!info.accessor.inCache(info.addr, info.isSecure)) {
        return;
    }
    const Addr block = info.addr >> lBlkSize;
    Zone *zone = findZone(block / zoneBlocks);
    if (zone == nullptr) {
        return;
    }
    zone->blocks[block % zoneBlocks] = BlockState::NotSeen;
    if (std::all_of(zone->blocks.begin(), zone->blocks.end(),
                    [](BlockState s) { return s == BlockState::NotSeen; })) {
        zone->valid = false;
    }
}

MLOP::MLOPStats::MLOPStats(statistics::Group *parent, unsigned degree)
    : statistics::Group(parent),
      ADD_STAT(triggers, statistics::units::Count::get(),
               "trigger accesses that updated the offset scores"),
      ADD_STAT(repeatedTriggers, statistics::units::Count::get(),
               "trigger accesses to a block already accessed in its zone, "
               "not scored"),
      ADD_STAT(rounds, statistics::units::Count::get(),
               "rounds of offset selection completed"),
      ADD_STAT(levelsSelected, statistics::units::Count::get(),
               "rounds in which each lookahead level kept offsets"),
      ADD_STAT(offsetsSelected, statistics::units::Count::get(),
               "offsets kept to fill this cache, summed over rounds"),
      ADD_STAT(offsetsNextLevel, statistics::units::Count::get(),
               "offsets kept to fill the next level, summed over rounds"),
      ADD_STAT(issuedNextLevel, statistics::units::Count::get(),
               "prefetches into the next level sent to the queue"),
      ADD_STAT(skippedAccessed, statistics::units::Count::get(),
               "prefetches not sent because the block was accessed"),
      ADD_STAT(skippedPrefetched, statistics::units::Count::get(),
               "prefetches not sent because the block was prefetched"),
      ADD_STAT(outsideZone, statistics::units::Count::get(),
               "prefetches not sent because the block is outside the page"),
      ADD_STAT(ignoredAccesses, statistics::units::Count::get(),
               "reads for ownership, page-table walks and upper-level "
               "prefetches ignored")
{
    levelsSelected.init(degree);
}

} // namespace prefetch
} // namespace gem5
