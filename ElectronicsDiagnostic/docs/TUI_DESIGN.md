# EDS Terminal UI

The integrated terminal UI is launched from the `ElectronicsDiagnostic`
project directory:

```powershell
.\run.bat tui
```

or, after the package is installed in the active Python environment:

```powershell
python -m eda tui
```

## Visual system

The interface is a real terminal renderer (ANSI colors + box-drawing
characters), not a screenshot, web page or GUI wrapper. It uses a black
terminal background, square panel frames, compact monospaced text and a
consistent engineering palette:

- Cyan: navigation, panel borders and technical structure.
- Green: available engines, actual readings and healthy states.
- Amber: pending work, warnings and missing evidence.
- Red: failed operations and critical status.
- Purple: learning, references and knowledge resources.

A terminal width of 120 columns or more is recommended. The renderer clips
content to the available width and switches the Studies workspace to a
vertical layout on narrow terminals.

## Main workspaces

### Home

Shows the local platform, Python runtime, free disk space, database footprint,
engine availability, recent repair cases, quick command references, built-in
knowledge counts and dataset availability. Values are read from the current
machine/database; the screen does not invent CPU/RAM telemetry.

### Open Case

Shows the active repair case, its device metadata and symptoms, stored
measurements and provenance, persisted hypotheses, saved next-best-test
recommendations, engine execution history and the case timeline. With no
active case, it shows the create/open instructions and recent cases.

### Studies

Shows the 16 canonical learning domains, locally imported documents, available
practice exercises, due reviews, assessments, mastery evidence and a preview
of a real local knowledge-base entry. Empty libraries are shown as empty; no
fake progress or completion percentages are generated.

## Navigation and commands

- `1` Home
- `2` Open Case
- `3` Case History
- `4` Engines
- `5` Measurements
- `6` Studies
- `7` Knowledge
- `8` Reports
- `9` Datasets
- `0` Settings
- `new <title>` create and activate a case
- `symptom <text>` record a symptom for the active case
- `measure <name> = <value><unit> [@ point]` save a measurement
- `analyze` run the integrated diagnostic workflow
- `hypotheses` refresh the structured hypotheses
- `next-test` run and persist the next-best-test recommendation
- `sequence` run the integrated engine sequence
- `r` refresh the current screen
- `q` quit

The UI preserves the existing EDS case, engine, measurement, knowledge and
learning modules. It changes their presentation and TUI command routing; it
does not replace the diagnostic engines or the database schema.
