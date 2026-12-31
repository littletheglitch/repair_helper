"""dbspice — native Python port of the DEADBOARD SPICE engine.

Faithful port of src/spice/{units,netlist,sparse,devices,engine}.ts from
DEADBOARD (Apache-2.0, github.com/tholtman1-del/deadboard). The same MNA
formulation, Newton–Raphson with pnjlim/fetlim/limvds junction limiting,
gmin- and source-stepping plus pseudo-transient fallbacks, and the
Markowitz-pivot sparse LU with cached pivot order.

Modules:
  units    — SPICE number parsing/formatting (4.7k, 10u, 1meg …)
  netlist  — SPICE3/ngspice deck reader and writer
  linalg   — sparse matrix + Markowitz LU (Sparse 1.3 style)
  devices  — device models and their MNA stamps
  engine   — elaboration, Newton loop, .op/.dc/.tran
"""
from .units import parse_spice_number, format_spice_number
from .netlist import parse_spice, write_spice, SpiceParseError
from .types import Circuit, Element, Model, Subckt, Waveform, empty_circuit
from .engine import Engine, OpResult, sample_at

__all__ = [
    "parse_spice_number", "format_spice_number",
    "parse_spice", "write_spice", "SpiceParseError",
    "Circuit", "Element", "Model", "Subckt", "Waveform", "empty_circuit",
    "Engine", "OpResult", "sample_at",
]
