# Visual Demo: Keyboard-Driven Case Analysis Interface

## Terminal Layout

Here's what you'll see when you open the Analysis screen:

```
╔═══════════════════════════════════════════════════════════════════════════╗
║ 🔧 ELECTRONICS DIAGNOSTIC SUITE // CASE ANALYSIS – KEYBOARD MODE         ║
╚═══════════════════════════════════════════════════════════════════════════╝

┌─ ANALYSIS INTAKE — INPUT ─────────────────────────────────────────────────┐
│ ▮ Laptop won't power on. VIN reads 20V but no bootup.                    │
│   Last repair: solder reflow at U47. Suspect cold joint.                 │
│   Measurements: VIN=20V, V5=0V, Vcore=0V                                 │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘

┌─ ANALYSIS — EXTRACTED DATA ──┐  ┌─ ACTIONS — SUGGESTED NEXT ───────────┐
│ SIGNALS:                      │  │ ◯ Measure 5V rail output              │
│   VIN: 20V ✓                  │  │ ◯ Check power delivery IC for shorts  │
│   V5: 0V ✗                    │  │ ◯ Reflow solder at U47               │
│   Vcore: 0V ✗                 │  │ ◯ Search knowledge base               │
│                               │  │ ◯ Request component spec sheet        │
│ COMPONENTS:                   │  │                                        │
│   U47 (suspected issue)        │  │ [Use ↑↓ to select, Enter to execute] │
│                               │  │                                        │
│ SYMPTOMS:                     │  │                                        │
│   Power delivery failure       │  │                                        │
│   No boot sequence            │  │                                        │
│   Multiple rail dropout       │  │                                        │
│                               │  │                                        │
└───────────────────────────────┘  └────────────────────────────────────────┘

┌─ HISTORY — SESSION TIMELINE ──────────────────────────────────────────────┐
│ [14:32:15] First analysis — input: "Laptop won't power..."               │
│           → Found: U47 suspect, V5 missing, power failure detected        │
│ [14:33:42] Second analysis — input: "Checked U47 solder..."              │
│           → Updated: Cold joint confirmed, reflow recommended             │
│ [14:35:21] Current session                                               │
└────────────────────────────────────────────────────────────────────────────┘

┌─ KEYBOARD REFERENCE ──────────────────────────────────────────────────────┐
│ TAB            → Next section        UP/DOWN        ↑↓ Navigate / scroll  │
│ Shift+TAB      ← Previous section    Enter          ✓ Analyze / Execute   │
│ Left/Right     ← → Edit input        Ctrl+C         ⊗ Clear / Back        │
│ ESC            ← Return to menu      q              ⊗ Quit                │
└────────────────────────────────────────────────────────────────────────────┘

Focus: INPUT | Tab/Shift+Tab to navigate | Status: Waiting for input...
```

---

## Multi-Step Workflow

### Step 1: Enter Fault Description (INPUT Section)

```
┌─ ANALYSIS INTAKE — INPUT ─────────────────────────────────────────────────┐
│ ▮ Type your fault description here...                                    │
│                                                                            │
│ You are typing in the INPUT section. Press Tab when done.                │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘

Focus: INPUT | Type freely, Tab to analyze, Ctrl+C to clear
```

**Example input:**
```
Device: ThinkPad X1 Carbon
Issue: No power, no LED indicators
Measurements: VIN=20.1V, 5V_SYS=0V, 3V3=0V
Suspect: Dead power stage, possibly Q1 or L1
Last work: Installed new charger, still dead
```

### Step 2: See Analysis Results (ANALYSIS Section)

After pressing Enter, the analyzer extracts:

```
┌─ ANALYSIS — EXTRACTED DATA ──────────────────────────────────────────────┐
│ SIGNALS DETECTED:                                                        │
│   VIN = 20.1V ✓                                                           │
│   5V_SYS = 0V ✗ (CRITICAL)                                               │
│   3V3 = 0V ✗ (CRITICAL)                                                   │
│                                                                            │
│ COMPONENTS MENTIONED:                                                     │
│   Q1 (FET, suspected)                                                     │
│   L1 (Inductor, suspected)                                               │
│   Power delivery stage                                                    │
│                                                                            │
│ SYMPTOM PATTERN:                                                          │
│   • Power loss on secondary rails                                        │
│   • VIN present but SYS rails dead                                       │
│   • Suggests primary power stage failure                                 │
│   • No boot sequence (expected with dead rails)                          │
│                                                                            │
│ ERROR CODES: None detected                                               │
│                                                                            │
│ KEYWORDS: dead power, power stage, thermal, short circuit               │
│                                                                            │
│ [Use ↑↓ to scroll through more details]                                 │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘

Focus: ANALYSIS | Arrow keys to scroll, Tab for next section
```

### Step 3: Choose Next Action (ACTIONS Section)

```
┌─ ACTIONS — SUGGESTED NEXT ────────────────────────────────────────────────┐
│                                                                            │
│ ◯ Measure Q1 drain-source voltage                                        │
│ ◯ Check inductor L1 for continuity                                       │
│ ◯ Inspect solder joints on power stage                                   │
│ ◯ Compare to schematic at power delivery block                           │
│ ◯ Search knowledge base: "power stage dead no secondary"                 │
│ ◯ Retrieve Q1 datasheet (NDA3328)                                        │
│ ◯ Check thermal imaging of power stage                                   │
│ ◯ Test with power supply current limiter                                 │
│                                                                            │
│ [↑↓ Select, Enter to execute, Tab for next]                             │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘

Focus: ACTIONS | Select an action with arrow keys, press Enter to execute
```

### Step 4: Track Your Path (HISTORY Section)

```
┌─ HISTORY — SESSION TIMELINE ──────────────────────────────────────────────┐
│                                                                            │
│ [14:32:15] Analysis #1                                                   │
│           Input: "Device: ThinkPad X1 Carbon..."                         │
│           Found: Q1/L1 suspects, power stage failure                     │
│           Action: Measure Q1 drain voltage                               │
│                                                                            │
│ [14:35:42] Analysis #2                                                   │
│           Input: "Q1 drain reads 0V when power applied"                  │
│           Found: Likely Q1 short, secondary stage dead                   │
│           Action: Retrieve datasheet, visual inspect                     │
│                                                                            │
│ [14:38:00] Analysis #3 (CURRENT)                                         │
│           Just started — no results yet                                   │
│                                                                            │
│ [↑↓ Scroll to see previous analyses]                                     │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘

Focus: HISTORY | Scroll with arrow keys, Tab for help section
```

---

## Color Scheme

The interface uses EDS's standard retro DOS/BBS colors:

| Section | Color | Meaning |
|---------|-------|---------|
| INPUT | 🟨 Yellow (AMBER) | Active input focus |
| ANALYSIS | 🟩 Green | Extracted data view |
| ACTIONS | 🟦 Cyan | Suggested next steps |
| HISTORY | 🟪 Purple | Timeline/archive |
| HELP | ⚪ Muted | Reference info |
| STATUS | ⚪ Muted | Bottom status bar |
| ERROR | 🔴 Red | Error messages |

When a section is **not focused**, its border appears in muted gray.

---

## Real-World Examples

### Example 1: Dead MOSFET

**Input:**
```
Device: Laptop power board
No 5V when plugged in. VIN=20V but gate of Q1 is 0V.
Q1 is FDS7N25 N-channel. Looks like gate driver IC dead.
U2 (NCP5187) shows no output. No decoupling cap near U2 output.
```

**Analysis output:**
```
SIGNALS: VIN=20V✓, Gate Q1=0V✗, 5V=0V✗
COMPONENTS: Q1 (FDS7N25), U2 (NCP5187), missing capacitor
SYMPTOMS: Gate driver failure, secondary stage not switching
ACTION: Check U2 supply voltage, inspect decoupling caps, test U2 output
```

### Example 2: Thermal Damage

**Input:**
```
Laptop smells burned. VIN okay. 5V rail shorts out when powered.
Measured 2 Ω between 5V and GND. Thermal spot at D3 rectifier.
D3 appears discolored brown, likely shorted.
```

**Analysis output:**
```
SIGNALS: VIN=20V✓, 5V_to_GND=2Ω (SHORT)
COMPONENTS: D3 (Schottky rectifier), power stage
SYMPTOMS: Output rectifier failure, secondary short, thermal damage
ACTION: Remove and test D3, check for other thermal damage, inspect caps
```

### Example 3: Noisy Measurement

**Input:**
```
5V rail fluctuates 4.8-5.3V. Ripple about 150mV peak-to-peak.
Probably bad ESR capacitor. Main cap C12 bulges slightly.
FPS2000 or similar controller IC. PWM frequency ~600kHz.
```

**Analysis output:**
```
SIGNALS: 5V=4.8-5.3V (ripple), PWM=600kHz
COMPONENTS: C12 (suspected bad ESR), FPS2000 controller
SYMPTOMS: Capacitor aging, ESR drift, excessive ripple
ACTION: Replace output cap C12, check controller stability, verify PWM
```

---

## UI Responsiveness

All interactions are **instant**:

| Action | Response Time |
|--------|-------------------|
| Tab/Shift+Tab | Immediate (< 1ms) |
| Arrow key scroll | Immediate (< 1ms) |
| Enter to analyze | 10-100ms (text parsing) |
| Character input | Immediate (< 1ms) |

No waiting, no loading bars. Pure keyboard responsiveness.

---

## Integration Points

This interface connects to:

- **Case Management**: Saves all analyses to the case record
- **Text Analyzer**: Extracts signals, components, symptoms from input
- **Knowledge Base**: Provides suggested actions based on patterns
- **Measurement Logger**: Can link measured values to analyses
- **Report Generator**: Can include analysis snapshot in repair report

---

## Quick Reference Card

Print this and keep it by your workbench:

```
┌────────────────────────────────────────┐
│  EDS CASE ANALYSIS — KEYBOARD QUICK    │
├────────────────────────────────────────┤
│ a           Open Analysis screen        │
│ Tab         Next section                │
│ Shift+Tab   Previous section            │
│ ↑↓←→        Navigate / Scroll           │
│ Enter       Analyze / Execute           │
│ Ctrl+C      Clear / Go back             │
│ Esc         Return to main menu         │
│ ?           Show help overlay           │
│ q           Quit EDS                    │
│                                         │
│ Sections (in order):                   │
│ 1. INPUT — Type fault description      │
│ 2. ANALYSIS — See extracted data       │
│ 3. ACTIONS — Choose next step          │
│ 4. HISTORY — View session timeline     │
│ 5. HELP — Keyboard reference           │
└────────────────────────────────────────┘
```

---

## Notes

- **No mouse required** — 100% keyboard driven
- **Full screen** — Uses entire terminal width for maximum readability
- **Persistent** — All analyses saved to case history
- **Offline capable** — Works without network or external tools
- **Instant feedback** — Every keystroke shows immediate response
