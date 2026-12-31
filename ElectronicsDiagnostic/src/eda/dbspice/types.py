"""SPICE circuit intermediate representation (port of src/spice/types.ts)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union


# Waveforms -------------------------------------------------------------------

@dataclass
class WaveDC:
    v: float


@dataclass
class WavePulse:
    v1: float
    v2: float
    td: float
    tr: float
    tf: float
    pw: float
    per: float


@dataclass
class WaveSin:
    vo: float
    va: float
    freq: float
    td: float
    theta: float


@dataclass
class WavePwl:
    pts: List[Tuple[float, float]]


Waveform = Union[WaveDC, WavePulse, WaveSin, WavePwl]


# Models / elements -----------------------------------------------------------

MODEL_TYPES = {"d": "D", "nmos": "NMOS", "pmos": "PMOS", "npn": "NPN",
               "pnp": "PNP", "sw": "SW"}


@dataclass
class Model:
    name: str
    type: str                     # D | NMOS | PMOS | NPN | PNP | SW
    params: Dict[str, float] = field(default_factory=dict)


@dataclass
class Element:
    """One SPICE element card. `kind` selects the meaning of the fields."""
    kind: str                     # R C L V I D M Q S E G X B
    name: str
    n: List[str]                  # nodes
    value: Optional[float] = None
    wave: Optional[Waveform] = None
    model: Optional[str] = None
    area: Optional[float] = None
    w: Optional[float] = None
    l: Optional[float] = None
    on: bool = False
    gain: Optional[float] = None
    subckt: Optional[str] = None
    ic: Optional[float] = None
    mode: Optional[str] = None    # B source: 'V' | 'I'
    expr: Optional[str] = None    # B source expression
    note: Optional[str] = None


@dataclass
class Subckt:
    name: str
    ports: List[str]
    elements: List[Element] = field(default_factory=list)
    models: List[Model] = field(default_factory=list)
    note: Optional[str] = None


@dataclass
class Analysis:
    type: str                     # op | dc | tran | ac
    src: Optional[str] = None
    start: float = 0.0
    stop: float = 0.0
    step: float = 0.0
    tstep: float = 0.0
    tstop: float = 0.0
    tstart: Optional[float] = None
    tmax: Optional[float] = None
    uic: bool = False


@dataclass
class Circuit:
    title: str = "untitled"
    elements: List[Element] = field(default_factory=list)
    models: List[Model] = field(default_factory=list)
    subckts: List[Subckt] = field(default_factory=list)
    analyses: List[Analysis] = field(default_factory=list)
    options: Dict[str, float] = field(default_factory=dict)
    comments: List[str] = field(default_factory=list)


def empty_circuit(title: str = "untitled") -> Circuit:
    return Circuit(title=title)
