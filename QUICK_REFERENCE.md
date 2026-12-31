# CASE ANALYSIS — QUICK REFERENCE CARD
## Print this and keep at your workbench

---

## 🚀 LAUNCH

```
python -m eda          # Start EDS
Press 'a'              # Jump to Analysis (or Tab to cycle)
```

---

## ⌨️ KEYBOARD CONTROLS

```
TAB              Next section (INPUT → ANALYSIS → ACTIONS → HISTORY → HELP)
Shift+TAB        Previous section
↑ ↓ ← →          Navigate / Scroll
Enter            Analyze input / Execute action
Backspace        Delete character (INPUT only)
Ctrl+C           Clear input / Go back
Esc              Return to main menu
q                Quit EDS
```

---

## 🎯 5-SECTION INTERFACE

```
┌─────────────────────────────────────────────┐
│ INPUT (Yellow)                              │
│ Type your fault description here            │
├─────────────────────────────────────────────┤
│ ANALYSIS (Green)    │ ACTIONS (Cyan)        │
│ Extracted data      │ Suggested next steps  │
├─────────────────────────────────────────────┤
│ HISTORY (Purple)                            │
│ Timeline of analyses                        │
├─────────────────────────────────────────────┤
│ HELP (Muted)                                │
│ Keyboard reference                          │
└─────────────────────────────────────────────┘
```

---

## 📝 INPUT TIPS

**Good format:**
```
VIN=20V, 5V_SYS=0V, 3V3=0V
Components: Q1, U47, L1
Suspect: Cold joint at U47, thermal spot at Q1
```

**Use standard notation:**
- ✓ `U47` not "that chip"
- ✓ `VIN=20V` not "voltage okay"
- ✓ `No 5V rail` not "power broken"
- ✓ Gate voltage = 0V` not "not switching"

---

## 🔍 WHAT GETS EXTRACTED

```
INPUT: "VIN=20V, 5V=0V, U47 cold joint, thermal spot"

SIGNALS:        VIN=20V ✓, 5V=0V ✗
COMPONENTS:     U47
SYMPTOMS:       Power delivery failure, thermal damage
KEYWORDS:       cold joint, solder, power stage
```

---

## 🎮 BASIC WORKFLOW

```
1. INPUT section: Type fault description
   └─ "Laptop won't boot, VIN=20V, 5V rail dead"

2. Press Enter: Analyze
   └─ System extracts signals, components, symptoms

3. ANALYSIS section: Review results
   └─ Scroll with ↑↓ to see all details

4. Tab to ACTIONS: Choose next step
   └─ Select: "Measure 5V rail output"

5. Tab to HISTORY: See your path
   └─ All analyses recorded

6. Esc: Return to main menu
   └─ All data saved to case
```

---

## ⚡ QUICK COMMANDS

```
Focus on INPUT:
  - Type freely
  - Backspace to delete
  - Tab to analyze
  - Ctrl+C to clear

Focus on ANALYSIS:
  - ↑↓ to scroll
  - Tab to next section
  - Shift+Tab to previous

Focus on ACTIONS:
  - ↑↓ to select action
  - Enter to execute
  - Tab to continue

Focus on HISTORY:
  - ↑↓ to scroll past analyses
  - See your diagnostic path
```

---

## 🆘 TROUBLESHOOTING

| Problem | Solution |
|---------|----------|
| "Can't type" | Make sure INPUT has yellow border (press Tab to focus) |
| "No results" | Add device name + voltage values + component names |
| "Characters appear slowly" | Normal — system processes as you type |
| "Scroll isn't working" | Make sure you're in ANALYSIS/ACTIONS/HISTORY (not INPUT) |
| "Can't find old analysis" | Tab to HISTORY and scroll with ↑↓ arrows |

---

## 💡 PRO TIPS

1. **Paste reports**: Ctrl+V large diagnostic reports into INPUT
2. **Tab through fast**: Tab/Shift+Tab faster than navigating menus
3. **Scroll with arrows**: Use ↑↓ instead of mouse wheel
4. **Ctrl+C anytime**: Clear input and start fresh from anywhere
5. **Press Esc quick**: Returns to main menu instantly
6. **Check HISTORY**: Review your diagnostic thinking process

---

## 🎨 COLOR MEANINGS

```
🟨 Yellow   = INPUT section (editable, focus here to type)
🟩 Green    = ANALYSIS section (extracted data, read-only)
🟦 Cyan     = ACTIONS section (interactive, select with arrows)
🟪 Purple   = HISTORY section (read-only, shows past work)
⚪ Gray     = Sections not focused, HELP section
🔴 Red      = Error messages (if any)
```

---

## 📊 WHAT TO MEASURE & ENTER

**For power delivery issues:**
```
VIN=20V, 5V_sys=0V, 3V3=0V, Vcore=0V
Q1 gate=0V, Q1 drain=0V
Thermal spot at U2
```

**For logic/component issues:**
```
Clock present: Yes/No
Reset signal: 0V / 3.3V
Data lines toggle: Yes / frozen
Suspect: IC at U47, U51, possibly RAM
```

**For thermal/mechanical:**
```
Burned smell, brown discoloration at D3
Capacitor C12 bulges
Solder joint cracked near U47
```

---

## 📌 REMEMBER

```
✓ Keyboard only (no mouse needed)
✓ No network required (offline mode)
✓ All data saved to case automatically
✓ Tab/Shift+Tab cycles through 5 sections
✓ Arrow keys navigate within sections
✓ Enter analyzes (INPUT) or executes (ACTIONS)
✓ Esc returns to menu anytime
```

---

## 🔗 DOCUMENTATION

```
📖 Full guides in /mnt/data/:
   - CASE_ANALYSIS_README.md (Quick start + troubleshooting)
   - CASE_ANALYSIS_KEYBOARD_GUIDE.md (Detailed workflows)
   - VISUAL_DEMO.md (Interface layouts)
   - INTEGRATION_SUMMARY.md (Technical details)
   - INDEX.md (Documentation index)
```

---

## 📞 GETTING HELP

1. **Can't get started?** → Read `CASE_ANALYSIS_README.md` (5 min)
2. **Need examples?** → Read `CASE_ANALYSIS_KEYBOARD_GUIDE.md` (15 min)
3. **Want to see layouts?** → Read `VISUAL_DEMO.md` (10 min)
4. **Need details?** → Read `INTEGRATION_SUMMARY.md` (20 min)

---

## ⏱️ PERFORMANCE

```
Keyboard input:        < 1 ms (instant)
Text analysis:         10-100 ms (feels instant)
Full screen render:    < 50 ms (smooth)
Focus cycling:         < 1 ms (snappy)
Scrolling:             < 1 ms (responsive)
```

---

## 🎯 ONE-MINUTE START

```
1. cd ElectronicsDiagnostic && python -m eda
2. Press 'a' (or Tab to Analysis)
3. Type: "Device won't boot, VIN=20V, 5V=0V, U47 suspect"
4. Press Enter
5. Tab to see ANALYSIS results
6. Tab again to see ACTIONS suggestions
7. Press Esc to return to menu
```

**Done! You've completed one full analysis cycle.**

---

## 📋 SESSION TIPS

- Each analysis is timestamped
- History persists for entire session
- Press Esc anytime (data is saved)
- Multiple cases? Just press 'a' again for next case
- Want to export? Use main menu → Export case

---

✂️ **CUT ALONG THIS LINE AND LAMINATE**

Print this page, cut it out, and keep it at your workbench.
Laminate for durability. Tape to your monitor or keyboard.

**Happy diagnosing! 🔧**
