/**
 * @file
 * Multi-Lookahead Offset Prefetcher (MLOP).
 * Reference:
 *   Shakerinava, M., Bakhshalipour, M., Lotfi-Kamran, P.,
 *   Sarbazi-Azad, H. (2019). Multi-Lookahead Offset Prefetching. The 3rd
 *   Data Prefetching Championship (DPC3).
 *
 * An offset prefetcher, like BOP, that picks offsets for several
 * lookahead levels instead of one. An Access Map Table keeps, for each
 * recently used page (zone), the state of every block (not seen,
 * accessed, prefetched) and the order of its last accesses. On each
 * trigger access (a miss, or the first hit on a prefetched block), every
 * offset that would have predicted it from an accessed block of its zone
 * scores a point at lookahead level 0. Hiding the most recent access and
 * scoring again gives level 1, and so on: an offset that scores at level
 * d would have issued the prefetch d accesses earlier.
 *
 * Every round of 500 score updates, each level keeps its best offsets if
 * their score reaches the fill threshold, walking from the farthest level
 * to the nearest so that no offset is picked twice. On every load, each
 * selected offset prefetches its block of the zone, unless the block was
 * already accessed or prefetched.
 *
 * This follows the authors' DPC3 code as shipped in CMU-SAFARI/Pythia
 * (prefetcher/mlop), with its L2 configuration (degree 16, rounds of 500
 * updates, thresholds of 75% for the L2 and 30% for the next level).
 * Differences from that code:
 *  - Levels whose best score is between the two thresholds fill the
 *    next level, only with next_level_fills. Without it their offsets
 *    are still picked (and so not picked again for a nearer level) but
 *    not issued.
 *  - Prefetches are not held back when the MSHRs or the prefetch queue
 *    are full; the queue drops its oldest entries instead.
 *  - The Access Map Table is tagged with the full zone number.
 */

#ifndef __MEM_CACHE_PREFETCH_MLOP_HH__
#define __MEM_CACHE_PREFETCH_MLOP_HH__

#include <cstdint>
#include <deque>
#include <vector>

#include "base/statistics.hh"
#include "mem/cache/prefetch/queued.hh"

namespace gem5
{

struct MLOPPrefetcherParams;

namespace prefetch
{

class MLOP : public Queued
{
  protected:
    enum class BlockState : uint8_t
    {
        NotSeen,
        Accessed,
        /** Prefetched into this cache */
        Prefetched,
        /** Prefetched into the next level only */
        PrefetchedNextLevel
    };

    /** An Access Map Table entry: one zone (page) */
    struct Zone
    {
        bool valid = false;
        Addr number = 0;
        /** Last use, for LRU replacement */
        uint64_t lastUse = 0;
        std::vector<BlockState> blocks;
        /** Block offsets of the latest accesses, most recent first */
        std::deque<unsigned> history;
    };

    /** Lookahead levels, and so the most offsets selected per round */
    const unsigned degree;
    /** Score updates per round */
    const unsigned roundLength;
    /** Best score at which a level fills this cache */
    const unsigned thresholdHigh;
    /** Best score at which a level fills the next level */
    const unsigned thresholdLow;

    /** Blocks per zone, the page size in blocks */
    const unsigned zoneBlocks;
    /** Offsets run from -(zoneBlocks - 1) to zoneBlocks - 1 */
    const int maxOffset;

    const unsigned tableWays;
    const unsigned tableSets;
    std::vector<Zone> table;
    uint64_t useCounter = 0;

    /** scores[d][maxOffset + offset]: the offset's score at level d */
    std::vector<std::vector<unsigned>> scores;
    unsigned updates = 0;

    /** Offsets selected for each level in the last round */
    std::vector<std::vector<int>> selected;
    /** Whether each level's offsets fill this cache */
    std::vector<bool> fillsThisCache;

    Zone *findZone(Addr zone);
    Zone &allocateZone(Addr zone);
    size_t setOf(Addr zone) const;

    /** Score the offsets with a trigger access */
    void train(Zone &zone, unsigned offset);
    void endRound();

    struct MLOPStats : public statistics::Group
    {
        MLOPStats(statistics::Group *parent, unsigned degree);

        statistics::Scalar triggers;
        statistics::Scalar repeatedTriggers;
        statistics::Scalar rounds;
        statistics::Vector levelsSelected;
        statistics::Scalar offsetsSelected;
        statistics::Scalar offsetsNextLevel;
        statistics::Scalar issuedNextLevel;
        statistics::Scalar skippedAccessed;
        statistics::Scalar skippedPrefetched;
        statistics::Scalar outsideZone;
        statistics::Scalar ignoredAccesses;
    } mlopStats;

  public:
    MLOP(const MLOPPrefetcherParams &p);

    void notify(const CacheAccessProbeArg &acc,
                const PrefetchInfo &pfi) override;

    void calculatePrefetch(const PrefetchInfo &pfi,
                           std::vector<AddrPriority> &addresses,
                           const CacheAccessor &cache) override;

    void calculatePrefetchByLevel(
        const PrefetchInfo &pfi, std::vector<AddrPriority> &addresses,
        std::vector<AddrPriority> &next_level_addresses,
        const CacheAccessor &cache) override;

    void notifyEvict(const CacheDataUpdateProbeArg &info) override;
};

} // namespace prefetch
} // namespace gem5

#endif // __MEM_CACHE_PREFETCH_MLOP_HH__
