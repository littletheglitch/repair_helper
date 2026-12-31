# Keyboard-Driven Case Analysis Interface

## Overview

The **Case Analysis** screen (press `a` from the main menu) is a pure keyboard-driven interface for analyzing electronics repair cases. No mouse required—everything is controlled via Tab, arrow keys, and Enter.

## Screen Layout

The analysis interface is divided into **5 sections** that you navigate with **Tab** and **Shift+Tab**:

```
┌─ ANALYSIS INTAKE ──────────────────────────────────────────┐
│ INPUT: Type or paste your fault description here           │
│ (Multi-line editor — type freely, press Tab to move on)    │
└────────────────────────────────────────────────────────────┘

┌─ ANALYSIS ─────────────────────┐  ┌─ ACTIONS ──────────────┐
│ Extracted signals, components, │  │ Suggested next steps:  │
│ symptoms, error codes, etc.    │  │  • Measure VIN         │
│                                 │  │  • Check power rails   │
└────────────────────────────────┘  │  • Inspect solder      │
                                    └────────────────────────┘

┌─ HISTORY ──────────────────────────────────────────────────┐
│ Timeline of analyses in this session                        │
└────────────────────────────────────────────────────────────┘

┌─ KEYBOARD REFERENCE ───────────────────────────────────────┐
│ TAB          → Next section                                │
│ Shift+TAB    ← Previous section                            │
│ Arrow keys   ↑↓← → Navigate / scroll within sections       │
│ Enter        ✓ Analyze input / Execute action              │
│ Ctrl+C       ⊗ Clear input or back to nav                  │
│ ESC          ← Return to main menu                         │
└────────────────────────────────────────────────────────────┘
```

## Sections

### 1. INPUT (Focus: Type Here)
- **Purpose**: Enter or paste a fault description, repair ticket, or measurements
- **Keys**:
  - Type freely (any printable character)
  - Arrow keys move cursor left/right within the input
  - Backspace deletes the last character
  - Tab moves to the ANALYSIS section
  - Enter runs the analysis on what you've typed
  - Ctrl+C clears all input

**Example input**:
```
Device: Laptop ThinkPad
Symptom: No power, no LED
Measurements: VIN=20V, Vcore=0V, BATT=0V
Suspect: Dead power delivery IC
```

### 2. ANALYSIS (Results)
- **Purpose**: Shows extracted data from the fault description
- **Contains**:
  - **Signals** (voltages, frequencies detected in text)
  - **Components** (ICs, capacitors, regulators mentioned)
  - **Symptoms** (failure modes: power loss, thermal, etc.)
  - **Error codes** (if any were mentioned)
  - **Keywords** (key repair indicators)
  
- **Keys**:
  - Arrow keys scroll within this panel
  - Tab moves to the ACTIONS section

### 3. ACTIONS (Suggested Next Steps)
- **Purpose**: Recommended diagnostics and repair steps
- **Contains**:
  - Measure specific voltages
  - Check particular components
  - Run specific diagnostic tests
  - Search knowledge base
  
- **Keys**:
  - Arrow keys navigate through actions
  - Enter selects an action (applies it to your case)
  - Tab moves to HISTORY section

### 4. HISTORY (Session Timeline)
- **Purpose**: Shows all analyses you've run in this session
- **Contains**:
  - Timestamp of each analysis
  - Input text snippets
  - Key results from each run
  
- **Keys**:
  - Arrow keys scroll through history
  - Tab moves to HELP section

### 5. HELP (Keyboard Reference)
- **Purpose**: Quick reference for all keyboard shortcuts
- **Keys**:
  - Tab cycles back to INPUT section
  - Shows current focus and status

---

## Workflow Example

### Step 1: Enter Fault Description
```
1. Press 'a' from main menu to open Case Analysis
2. You're in INPUT section (yellow border)
3. Type your fault description:
   
   Laptop won't turn on. VIN reads 20V but motherboard is dead.
   No 5V rail. Last solder point near U47 looks cracked.
   
4. Press Enter to analyze
```

### Step 2: Review Extracted Data
```
5. Screen moves to ANALYSIS section (green border)
6. You see:
   - Signals detected: VIN=20V, U47 (component)
   - Components: U47 (suspected)
   - Symptoms: No power delivery
   
7. Press Down arrow to scroll through more details
```

### Step 3: Choose Next Action
```
8. Press Tab to move to ACTIONS section (cyan border)
9. See suggestions like:
   - Measure 5V rail output
   - Check U47 for continuity
   - Reflow solder point
   
10. Use arrow keys to select an action
11. Press Enter to apply it
```

### Step 4: Track Your Progress
```
12. Press Tab to see HISTORY
13. All your analyses are logged with timestamps
14. Easy to recall what you've tried
```

---

## Advanced Tips

### 1. Copy-Paste Workflow
- Paste entire diagnostic reports into INPUT
- The analyzer extracts signals, components, and measurements automatically
- Useful for integrating with external tools

### 2. Multi-Session Persistence
- Each case gets its own analysis history
- When you close and reopen a case, your analysis history is preserved
- Builds a knowledge artifact as you work

### 3. Hotkey Navigation
- **Tab/Shift+Tab** cycle through sections in a fixed order
- **Arrow keys** scroll or navigate within each section
- **Ctrl+C** clears input (or returns to main nav if input is empty)
- **ESC** immediately returns to main menu

### 4. Status Indicators
- Bottom of screen shows current focus section
- Last action message appears (fades after 3 seconds)
- Error messages shown in red if input is malformed

---

## Integration with Case Management

When you're in the Analysis section and select an action via Enter:

1. The analysis is **captured** as a snapshot
2. The snapshot is **added to case history**
3. Any suggested measurements are **linked to your case**
4. The repair timeline is **automatically updated**

Later, you can review all analyses from the **Case History** screen.

---

## Keyboard Shortcut Reference

| Key | Action | Context |
|-----|--------|---------|
| `Tab` | Next section | Anywhere |
| `Shift+Tab` | Previous section | Anywhere |
| `↑↓←→` | Scroll/navigate | Within sections |
| `Enter` | Analyze / Execute | INPUT / ACTIONS |
| `Backspace` | Delete char | INPUT only |
| `Ctrl+C` | Clear / Back | INPUT or nav |
| `ESC` | Return to nav | Anywhere |
| `q` | Quit | Anywhere |
| `a` | Open Analysis (from main menu) | Main menu |

---

## Troubleshooting

### "No analysis result"
- Input might be too short or unclear
- Try adding specific measurements or component names
- Example: "VIN=20V, U47 capacitor" is clearer than "not working"

### Analysis seems wrong
- Check for typos in component names (U47 vs U74)
- Use standard voltage notation (VIN, VCC, GND)
- Include context: "No power" is clearer than "dead"

### Can't find the section I need
- Press Tab repeatedly to cycle through all 5 sections
- Check the help section (press Tab 5 times to reach it)
- Status bar shows current focus

### How do I save my analysis?
- Analyses are **automatically saved** to your case history
- Press Tab to HISTORY section to see all saved analyses
- Review them later via Case History screen in main menu

---

## Workflow Integration

This keyboard interface pairs with the main EDS workflow:

1. **Case Selection** (Open Case screen) → Pick a repair case
2. **Analysis** (This screen) → Deep dive into fault description
3. **Measurements** → Record actual voltages/signals
4. **Diagnosis** → Get repair recommendations
5. **Repair Plan** → Execute fixes
6. **Close Case** → Log results

The keyboard-driven analysis is designed to fit seamlessly between case selection and measurements, letting you think through the problem before diving into the lab.

---

## Questions?

- Press `?` or `F1` from any screen to see the global help overlay
- Press Tab repeatedly in HELP section to see keyboard reference
- Review existing cases via Case History for analysis examples
