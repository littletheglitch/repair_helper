# DEADBOARD — vendored source (Apache-2.0)

This directory contains the complete source of **DEADBOARD**, the
board-level repair trainer by tholtman1-del
(https://github.com/tholtman1-del/deadboard, Apache License 2.0), plus
its open-hardware demo boards, vendored so the EDS tools work fully
offline. Media assets (walkthrough videos, showcase GIF) are excluded to
keep the package small; everything needed to run the engine is included.

## What EDS uses from it

| EDS tool | Uses |
| --- | --- |
| `deadboard` | The `.pcbfix.json` demo boards in `public/demos/` (MNT Reform 2 laptop mainboard · 523 parts, Antmicro Jetson baseboard · 392 parts, ESP32 boards, Rana Tadpole), solved by `eda.dbspice` — a faithful native Python port of `src/spice/` |
| `ltspice` | The SPICE engine port (`eda.dbspice`: Newton–Raphson, diode/BJT/MOSFET models, subcircuits, .op/.dc/.tran) |
| `qucs_s` | Complex-MNA AC sweep over the same engine |
| `trace` | The boards' real copper geometry (connectivity port in `eda.dbspice.connectivity`) |
| `bvsense` | A/B board diff solved by the same engine |

## The port (eda.dbspice)

`src/eda/dbspice/` is a file-by-file Python port of DEADBOARD's
`src/spice/`:

| Python | TypeScript original | what it does |
| --- | --- | --- |
| `units.py` | `units.ts` | SPICE number syntax (4.7k, 10u, 1meg…) |
| `netlist.py` | `netlist.ts` | SPICE3/ngspice deck reader + writer |
| `linalg.py` | `sparse.ts` | Markowitz-pivot sparse LU with cached pivot order |
| `devices.py` | `devices.ts` | device models + MNA stamps (pnjlim/fetlim/limvds junction limiting, Ebers–Moll BJT, Shichman–Hodges MOSFET) |
| `engine.py` | `engine.ts` | elaboration, Newton loop, gmin/source stepping, pseudo-transient, .op/.dc/.tran |
| `connectivity.py` | `connectivity.ts` + `geom.ts` | copper islands: pads/traces/vias/zones, union-find over touching geometry |
| `board.py` | `board.ts` | board + connectivity → SPICE circuit (game state honoured) |
| `powertree.py` | `powertree.ts` + `powermodels.ts` + `loads.ts` + `sequencer.ts` | power-tree discovery, behavioral converter models, rail-load estimates, power-state sequencing |
| `pcbfix.py` | `io/format.ts` | .pcbfix.json scenario loader |
| `dmm.py` | `dmm.ts` | handheld multimeter model (Ω ranges, diode test, lead/contact resistance) |
| `solver.py` | `adapter.ts` | the spice-power flow: board → netlist + converters + loads → op |
| `ac.py` | — | complex-MNA AC sweep (for the Qucs-S tool) |

The port is **validated against the original engine**: running the real
TypeScript CLI (`node --experimental-transform-types src/spice/cli.ts`)
on reference circuits produces identical node voltages, branch currents
and iteration counts (see `tests/test_tools.py`), and the full MNT
Reform 2 scenario (523 parts, 692 copper islands) reproduces the real
game's behaviour: the planted 0.08 Ω shorted cap folds the 3.3 V rail
back to ≈0.64 V, clearing it restores 3.300 V and all objectives pass.

## Running the original app

The upstream project is a browser app (Node.js 20+, WebGPU/WebGL2):

```bash
cd vendor/deadboard
npm install
npm run dev        # http://localhost:5173
npm test           # engine tests
```

Its headless CLI works without a browser:

```bash
node --experimental-transform-types scripts/dbcli.mjs \
    public/demos/demo-mnt-reform2-mb30.pcbfix.json --op --print +3V3,+5V
```

## Licences

- DEADBOARD code: Apache License 2.0 (see `LICENSE`, `NOTICE`)
- Demo boards keep their source designs' licences (CERN-OHL-S-2.0,
  CERN-OHL-P-2.0, Apache-2.0); see `public/demos/NOTICE.txt` and
  `public/demos/licenses/`
- MNT Reform is a trademark of MNT Research GmbH; Jetson a trademark of
  NVIDIA; ESP32 a trademark of Espressif Systems — no endorsement is
  implied
