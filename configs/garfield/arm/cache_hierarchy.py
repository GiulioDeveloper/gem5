# Copyright (c) 2025 Technical University of Munich
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are
# met: redistributions of source code must retain the above copyright
# notice, this list of conditions and the following disclaimer;
# redistributions in binary form must reproduce the above copyright
# notice, this list of conditions and the following disclaimer in the
# documentation and/or other materials provided with the distribution;
# neither the name of the copyright holders nor the names of its
# contributors may be used to endorse or promote products derived from
# this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
# A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
# OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
# THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

"""Neoverse V2 classic cache hierarchy for the garfield ARM SE config.

Per core: private L1I (with FDP + tagged instruction prefetch), L1D (with
the Stride+SMS stack from the L1D class), a private L2 (with the BOP
prefetcher from the L2 class), and an MMU/page-table-walker cache, all
behind a per-core L2 crossbar. Prefetching is controlled by the four
constructor flags (enable_fdp / enable_l1i_prefetch / enable_l1d_prefetch /
enable_l2_prefetch); with FDP and the L1I tagged prefetcher both off the L1I
has no prefetcher. l1d_prefetchers and l2_prefetchers pick the L1D and L2
stacks (L1D_PREFETCHERS, L2_PREFETCHERS).

With perfect_l2 the L2 and the per-core L2 crossbars are dropped: the L1s
and the MMU cache connect straight to a memory bus with the L2 crossbar's
timing. Paired with a fixed-latency memory set to the L2 hit latency
(sim_opts.make_memory), every L1 miss costs an L2 hit.

l1i_latency, when set, overrides the L1I tag, data and response latency
(cycles); the default is the L1Cache value in neoverse_v2.py.

With enable_l3, the L2s share an L3 (the L3 class) through a coherent
crossbar in front of the memory bus; without it, they connect to the
memory bus directly. l3_size and l3_assoc override the size and the
associativity of the L3 class. cache_scale does not scale the L3, and
enable_l3 cannot be combined with perfect_l2, which has no L2s to put an
L3 under.
"""

from typing import Optional

from m5.objects import (
    BadAddr,
    BOPPrefetcher,
    FetchDirectedPrefetcher,
    IndirectMemoryPrefetcher,
    IrregularStreamBufferPrefetcher,
    L2XBar,
    MLOPPrefetcher,
    MultiPrefetcher,
    PythiaPrefetcher,
    SignaturePathPPFPrefetcher,
    SignaturePathPrefetcher,
    SmsPrefetcher,
    SnoopFilter,
    STeMSPrefetcher,
    StridePrefetcher,
    SystemXBar,
    TaggedPrefetcher,
)
from m5.params import NULL
from m5.util.convert import toMemorySize

from gem5.components.boards.abstract_board import AbstractBoard
from gem5.components.cachehierarchies.classic.caches.mmu_cache import (
    MMUCache,
)
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)

from . import neoverse_v2

# The L1D prefetchers --l1d-prefetchers can stack. stride is the one the
# NeoverseV2 L1D class configures; the others keep gem5's defaults.
L1D_PREFETCHERS = {
    "stride": lambda: StridePrefetcher(
        degree=8, latency=1, prefetch_on_access=True
    ),
    "sms": SmsPrefetcher,
    "isb": IrregularStreamBufferPrefetcher,
    "stems": STeMSPrefetcher,
    "indirect": IndirectMemoryPrefetcher,
    "spp": SignaturePathPrefetcher,
}
DEFAULT_L1D_PREFETCHERS = ("stride", "sms")

# The L2 prefetchers --l2-prefetchers can stack. bop is the one the L2
# class carries.
L2_PREFETCHERS = {
    "bop": BOPPrefetcher,
    "pythia": PythiaPrefetcher,
    "spp-ppf": SignaturePathPPFPrefetcher,
    "mlop": MLOPPrefetcher,
}
DEFAULT_L2_PREFETCHERS = ("bop",)
# L2 prefetchers that also prefetch into the next level. With enable_l3
# they get next_level_fills, so those prefetches fill the L3 only.
NEXT_LEVEL_L2_PREFETCHERS = ("spp-ppf", "mlop")


class NeoverseV2CacheHierarchy(PrivateL1PrivateL2CacheHierarchy):
    """Neoverse V2 private L1/L2 hierarchy with prefetcher toggles."""

    def __init__(
        self,
        enable_fdp: bool = True,
        enable_l1i_prefetch: bool = True,
        enable_l1d_prefetch: bool = True,
        enable_l2_prefetch: bool = True,
        l1d_prefetchers=DEFAULT_L1D_PREFETCHERS,
        l1d_prefetch_va: bool = False,
        l2_prefetchers=DEFAULT_L2_PREFETCHERS,
        cache_scale: int = 1,
        perfect_l2: bool = False,
        l1i_latency: Optional[int] = None,
        enable_l3: bool = False,
        l3_size: Optional[str] = None,
        l3_assoc: Optional[int] = None,
    ) -> None:
        if enable_l3 and perfect_l2:
            raise ValueError(
                "enable_l3 cannot be combined with perfect_l2: there are "
                "no L2s to put the L3 under"
            )
        # Sizes here are unused (incorporate_cache builds the real caches
        # from the neoverse_v2 classes); passed for documentation only.
        super().__init__(
            l1d_size="64KiB",
            l1i_size="64KiB",
            l2_size="2MiB",
            membus=_l2xbar_timed_membus() if perfect_l2 else None,
        )
        self._enable_fdp = enable_fdp
        self._enable_l1i_prefetch = enable_l1i_prefetch
        self._enable_l1d_prefetch = enable_l1d_prefetch
        self._enable_l2_prefetch = enable_l2_prefetch
        self._l1d_prefetchers = tuple(l1d_prefetchers)
        self._l1d_prefetch_va = l1d_prefetch_va
        self._l2_prefetchers = tuple(l2_prefetchers)
        self._cache_scale = cache_scale
        self._perfect_l2 = perfect_l2
        self._l1i_latency = l1i_latency
        self._enable_l3 = enable_l3
        self._l3_size = l3_size
        self._l3_assoc = l3_assoc

    def incorporate_cache(self, board: AbstractBoard) -> None:
        num_cores = board.get_processor().get_num_cores()

        board.connect_system_port(self.membus.cpu_side_ports)
        for _, port in board.get_memory().get_mem_ports():
            self.membus.mem_side_ports = port

        self.l1icaches = [neoverse_v2.L1I() for _ in range(num_cores)]
        self.l1dcaches = [neoverse_v2.L1D() for _ in range(num_cores)]
        scaled = self.l1icaches + self.l1dcaches
        # A SimObject vector cannot be empty, so perfect_l2 leaves
        # l2buses and l2caches unset.
        if not self._perfect_l2:
            self.l2buses = [L2XBar() for _ in range(num_cores)]
            self.l2caches = [neoverse_v2.L2() for _ in range(num_cores)]
            scaled += self.l2caches
        self.mmucaches = [MMUCache(size="8KiB") for _ in range(num_cores)]

        # Capacity limit study: more sets, same associativity and latency.
        if self._cache_scale != 1:
            for cache in scaled:
                size = toMemorySize(str(cache.size))
                cache.size = f"{size * self._cache_scale}B"
        # L1I latency study: the hit (tag and data) and response latency.
        if self._l1i_latency is not None:
            for cache in self.l1icaches:
                cache.tag_latency = self._l1i_latency
                cache.data_latency = self._l1i_latency
                cache.response_latency = self._l1i_latency
        self.mmubuses = [L2XBar(width=64) for _ in range(num_cores)]

        # The level below the L2s: the shared L3, or the memory bus.
        if self._enable_l3:
            self.l3bus = L2XBar()
            self.l3cache = neoverse_v2.L3()
            if self._l3_size is not None:
                self.l3cache.size = self._l3_size
            if self._l3_assoc is not None:
                self.l3cache.assoc = self._l3_assoc
            self.l3bus.mem_side_ports = self.l3cache.cpu_side
            self.l3cache.mem_side = self.membus.cpu_side_ports
            below_l2 = self.l3bus
        else:
            below_l2 = self.membus

        for i in range(num_cores):
            cpu = board.get_processor().get_cores()[i].core

            # L1I: optional FDP (decoupled front-end) and optional
            # next-line tagged prefetcher. A MultiPrefetcher cannot be
            # empty, so with both off the L1I has no prefetcher.
            l1i_prefetchers = []
            if self._enable_fdp:
                fdp = FetchDirectedPrefetcher(
                    use_virtual_addresses=True, cpu=cpu
                )
                fdp.registerCache(self.l1icaches[i])
                l1i_prefetchers.append(fdp)
            if self._enable_l1i_prefetch:
                l1i_prefetchers.append(
                    TaggedPrefetcher(use_virtual_addresses=True)
                )
            for pf in l1i_prefetchers:
                pf.registerMMU(cpu.mmu)
            if l1i_prefetchers:
                self.l1icaches[i].prefetcher = MultiPrefetcher(
                    prefetchers=l1i_prefetchers
                )

            # L1D Stride+SMS stack is defined on the L1D class; detach it
            # for ablation.
            # Any other list, or virtual-address training, replaces it, still
            # under a MultiPrefetcher so the stats keep their prefetchersN
            # names. With l1d_prefetch_va the prefetchers train on virtual
            # addresses and get the MMU: a queued prefetcher without one
            # drops every candidate that crosses a page.
            if not self._enable_l1d_prefetch:
                self.l1dcaches[i].prefetcher = NULL
            elif (
                self._l1d_prefetchers != DEFAULT_L1D_PREFETCHERS
                or self._l1d_prefetch_va
            ):
                pfs = [L1D_PREFETCHERS[n]() for n in self._l1d_prefetchers]
                if self._l1d_prefetch_va:
                    for pf in pfs:
                        pf.use_virtual_addresses = True
                        pf.registerMMU(cpu.mmu)
                self.l1dcaches[i].prefetcher = MultiPrefetcher(prefetchers=pfs)

            # L2 BOP prefetcher is defined on the L2 class; detach it for
            # ablation. Any other list replaces it, under a MultiPrefetcher
            # that takes one prefetch from each in turn.
            if self._perfect_l2:
                pass
            elif not self._enable_l2_prefetch:
                self.l2caches[i].prefetcher = NULL
            elif self._l2_prefetchers != DEFAULT_L2_PREFETCHERS:
                pfs = []
                for n in self._l2_prefetchers:
                    pf = L2_PREFETCHERS[n]()
                    if self._enable_l3 and n in NEXT_LEVEL_L2_PREFETCHERS:
                        pf.next_level_fills = True
                    pfs.append(pf)
                self.l2caches[i].prefetcher = MultiPrefetcher(prefetchers=pfs)

        if board.has_coherent_io():
            self._setup_io_cache(board)

        for i, cpu in enumerate(board.get_processor().get_cores()):
            # Without an L2 the caches sit on the memory bus themselves:
            # behind a shared crossbar the bus's snoop filter would see
            # L1I and L1D misses to one line as a double request.
            if self._perfect_l2:
                l1_bus = self.membus
            else:
                l1_bus = self.l2buses[i]
                self.l2buses[i].mem_side_ports = self.l2caches[i].cpu_side
                below_l2.cpu_side_ports = self.l2caches[i].mem_side

            cpu.connect_icache(self.l1icaches[i].cpu_side)
            self.l1icaches[i].mem_side = l1_bus.cpu_side_ports

            cpu.connect_dcache(self.l1dcaches[i].cpu_side)
            self.l1dcaches[i].mem_side = l1_bus.cpu_side_ports

            self.mmucaches[i].mem_side = l1_bus.cpu_side_ports
            self.mmubuses[i].mem_side_ports = self.mmucaches[i].cpu_side

            cpu.connect_walker_ports(
                self.mmubuses[i].cpu_side_ports,
                self.mmubuses[i].cpu_side_ports,
            )
            cpu.connect_interrupt()


def _l2xbar_timed_membus() -> SystemXBar:
    """A memory bus with the L2 crossbar's width and latencies, standing
    in for it under perfect_l2 so the L1 miss path keeps its timing."""
    membus = SystemXBar(
        width=L2XBar.width,
        frontend_latency=L2XBar.frontend_latency,
        forward_latency=L2XBar.forward_latency,
        response_latency=L2XBar.response_latency,
        snoop_response_latency=L2XBar.snoop_response_latency,
        snoop_filter=SnoopFilter(lookup_latency=0),
    )
    membus.badaddr_responder = BadAddr()
    membus.default = membus.badaddr_responder.pio
    return membus
