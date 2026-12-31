"""edaff — native Python port of geekychris's Fault-finding trainer.

Reverse-engineered from the deployed bundle (tools/fault-finder.js +
fault-finder-core.js + circuit-sim.js + the circuit library, by Chris
Collins, https://geekychris.github.io/tools/fault-finder/). The engine's
mechanics are reimplemented natively; the bundled circuits are the tool's
own data, converted verbatim.

Modules:
  en        — engineering notation (parse "4k7", "2.2µ"; fmt with SI)
  net       — label-based netlist (nodes are net labels; elements are the
              circuit-sim device set: R C L V I D SW Q M OA OAS REG A386
              OPT T555 RLY PSU)
  sim       — the solver: dcOp (Newton + gmin/source stepping, stateful
              parts), transient (trap/BE + breakpoints + events), acSweep
  library   — the circuit registry (81 circuits, 11 groups) + checks
  faults    — the fault catalog + injection + evaluate/dealing rules
  meter     — DMM readings: volts (settled average), ohms (power-off
              nodal analysis), diode test (3 V / 2.2 kΩ), continuity
  game      — newGame/judge/score/progress/expertPath/teach-me scenarios
"""
from .en import parse, fmt, spice
from .net import Netlist, Element
from . import library

__all__ = ["parse", "fmt", "spice", "Netlist", "Element", "library"]
