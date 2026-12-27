# ATR 72 real 3D model: manual links

This is an add-on for the real ATR 72 model in the ISLAND app (`real-atr72.js`, repo kokaafani/islandfleet).
When a part card opens, it adds what the AMM holds for that part:

- **FIN** of the part
- **AMM tasks**: removal, installation, tests, servicing. Tap one to read it over the model: warnings and cautions, zones, access panels, circuit breakers, tools, consumables, spares and the steps
- **Tasks that list the part as a spare**, such as O-rings and nuts
- **Fault isolation** tasks and the **system description**
- **Wiring sheets** that show the FIN

The source is IASL's ATRnavX copy, ATR 72 DQA7, 1 Jan 2025. This is ATR licensed data, for company use only.

## Files

| File | What it is |
|---|---|
| `atr72-amm.js` | The links (part number to FIN, FIN to tasks, part number to IPD unit, unit to tasks, FIN to wiring sheets), the task titles and the card code. About 1.2 MB, 0.2 MB compressed. |
| `amm/<chapter>.js` | The text of all 6,226 AMM tasks, one file per ATA chapter. Fetched only when a task is opened. |
| `viewer.html` | Test page. Put it next to `real-atr72.js` and `atr-parts.js` from the ISLAND repo and open it. |
| `build/make_links.py` | Builds the files above from `atr_manuals.sqlite`, the ATRnavX XML and the wiring engine output. |
| `build/p3dx-ui.js` | The card and reader code that `make_links.py` adds to `atr72-amm.js`. |

## In the app

Branch `atr72-manual-links` (local only for now) adds `atr72-amm.js` and `amm/` to the app and loads them in `index.html`, right after `real-atr72.js`, only for the ATR 72 and only in Editor.
If the file is missing, the model works as before.

Before this goes live: the app's files can be fetched by anyone who knows the address. The AMM text should only be served behind a sign-in check.

## How the links are made

1. Part number to FIN: the model's own IPD data, then the ATR 72 IPD (only part numbers with up to 4 FINs, so standard hardware is not linked to every FIN).
2. FIN to tasks: the FINs listed in each data module. A FIN like 19HA1 also matches 19HA.
3. Part number to IPD unit (for example 24-32-60), then all AMM tasks for that unit. If the unit has none, the tasks for its sub-system (for example 24-32-XX).
4. Spares: each task's spares list points to an IPD figure and item, which gives the part number.
5. Wiring sheets: the FINs read on each sheet by the wiring engine, kept only if the FIN is a real one from the IPD. These readings can be wrong; the card says so.

A task code like 07-12-XX-00ZZZ-172Z is a container that only points to the versions of the task. The reader opens the version, or lists them when there is more than one.

## Not in it

- The figures and their torque values
- Effectivity: every version of a step is shown, as in the AMM
- The ATR 42
