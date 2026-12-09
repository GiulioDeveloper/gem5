# dev-arm: Port QEMU_Virt PCI wiring to the v26 PCI host

- **Date:** 2026-12-09 16:28   ·   **Branch:** v26-qemu-virt-restore

## Goal
Make the QPoints (QEMU virt) checkpoints restore on gem5 v26.
`virt_run.py` failed at startup with "GenericArmPciHost has no attribute
'down_request_port'": v26 made PciUpstream a C++ interface (82d4c878aa,
18ec4c985d), which removed the Python port helpers and
`_attach_pci_device`. The VExpress platforms were ported upstream;
QEMU_Virt was not.

## Summary of changes
QEMU_Virt now wires PCI as VExpress_GEM5_Base does: `internal_connect()`,
`connect_upper_bus()` and `connect_device()`. Its own `pci_bus` goes:
the bus is now the host's `internal_bus`. Old checkpoints still restore:
their `board.realview.pci_bus` section holds only zeroed power state and
is ignored, and the new `pci_host.internal_bus` has no section, so it
keeps its defaults.

Validated (with the checkpoint upgrade in the next commit): all 27
agentic checkpoints restore and run a short O3 window, with the same
KASLR slide, task snapshot and context-switch order as before v26.

## Files changed
- `src/dev/arm/RealView.py` — QEMU_Virt: v26 PCI host calls, no separate
  pci_bus.
