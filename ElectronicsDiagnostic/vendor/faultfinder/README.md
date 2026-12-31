# Fault-finder trainer — vendored data

The `eda.edaff` package is a native Python port of the browser-based
**fault-finding trainer** by Chris Collins (geekychris,
https://geekychris.github.io/tools/fault-finder/ — "A repair bench for
the circuit library's circuits: one secretly gets a fault"). The port
was reverse-engineered from the deployed bundle
(`fault-finder-core.js`, `circuit-sim.js`, `circuit-library-*.js`);
those original files are kept here for reference.

## What is here

| File | What it is |
| --- | --- |
| `circuits.json` | The trainer's own circuit library — 81 circuits in 11 groups (basics, LED, transistor, op-amp, 555 timers, filters, oscillators, power, audio, interfacing, sensors), converted verbatim from the bundle's group files (parts, nets, probes, expectations, PCB placements) |
| `fault-finder-core.js` | The original engine (game logic, fault catalog, meter model) |
| `circuit-sim.js` | The original solver (MNA + DC/AC/transient) |
| `circuit-library-core.js` | The original library engine (part types, checks, breadboard) |
| `circuit-library-pcb.js` | The original PCB side (footprints, A* maze router, connectivity) |
| `circuit-library/` | The original 11 circuit-group files |
| `fault-finder.js` | The original page (UI) |

## The port (eda.edaff)

`src/eda/edaff/` reimplements the engine natively, module by module:

| Python | Original | what it does |
| --- | --- | --- |
| `en.py` | `EN` | engineering notation (parse "4k7", fmt with SI prefixes) |
| `net.py` | — | label-based netlist (nodes are net labels, ground = 0) |
| `sim.py` | `SIM` | dense MNA, Newton with pnjlim, gmin/source stepping, stateful parts (555 latch, relay), transient stepper with pulse breakpoints + scripted events, complex AC sweep |
| `library.py` | `CircuitLibrary` | part types → sim units, registry, netlist validation, expectation checks (dc/final/max/min/pp/avg/freq/duty/gain/current/imax/imin) |
| `model.py` | `model`/`circuitSchematic` | the label model + netlist builder (faults move pins/pads; extras are added parts) |
| `faults.py` | `faults`/`inject` | the 22-kind fault catalog, injection, source internal resistance for low-ohm faults |
| `meter.py` | `simulate`/`measure`/… | the DMM: volts (settled-half average), ohms (power-off nodal analysis, OL > 40 MΩ), diode test (3 V / 2.2 kΩ, OL > 2 V), continuity (< 30 Ω), scope; the good/faulty comparison (rawDifference > 0.1 V + a symptom → the fault is dealt) |
| `game.py` | game logic | seeded dealing (mulberry32), judge, scoring (1000 at par 3, ×0.92/unit over, ×0.6/wrong, practice ×0.5), progress, the expected-voltage table, the expert's path, the three teach-me scenarios |
| `pcb.py` | `circuit-library-pcb` | KiCad footprints, placement, the 2-layer 0.635 mm-grid A* maze router with rip-up retry, copper connectivity, board faults (solder bridges ≤ 2.6 mm, broken tracks) |

The port is **numerically validated against the original**: running the
original `fault-finder-core.js` under node on the same circuit + fault +
measurement produces matching readings (volts, ohms including OL, diode
test, scope with frequency), the same complaint text, and the same
offered-fault list — see `tests/test_edaff_crossval.py`.

Use it in the suite: `ff list` · `ff new challenge 2` · `ff v R1.2` ·
`ff call D1 reversed` · `ff teach led-backwards`.

## Credit and licence

The fault-finding trainer, circuit simulator and circuit library are
Chris Collins's work (geekychris.github.io). No licence file ships with
the bundle; the files here are the trainer's own deployed source, kept
for reference and offline use, with the mechanics reimplemented (not
copied) in `eda.edaff`. If you are the author and want this handled
differently, the vendored files can be dropped — `circuits.json` and the
port carry everything the tool needs.
