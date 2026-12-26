# Handover: building the ATR manuals connector

**Goal:** a Claude (and ChatGPT) connector for the IASL ATR fleet that works like the King Air one (`iau-manuals`), but better. It should:
- search and read the manuals, with a link to the source page every time
- look up FINs, part numbers and wiring, and trace a circuit
- guide troubleshooting with the AFI, plus IASL's own TRAX defect history
- give a viewer site with readable "smart" wiring diagrams, and always a link back to the original drawing
- keep a search memory, so lookups get faster as Claude learns where things are

**Fleet:**

| Type | Registration | MSN |
|---|---|---|
| ATR 72-212A | 8Q-IAY | 1654 |
| ATR 72-212A | 8Q-IAZ | 1655 |
| ATR 42 | 8Q-IAV, 8Q-IAW, 8Q-IAX | |

The ATR 72s are package customisation **DQA7** and the ATR 42s are **DQA4**.

**Hosting:** use Vercel or another free option, **not** the Molecule Minds Cloudflare account.

## 1. What already exists

### Manuals database: `atr/atr_manuals.sqlite` (gunzip first)

Built from the ATRNavX Standalone XML (`source/ATR/ATRNavX Standalone/*/data/XML.zip`) and the PDFs in `source/ATR`.

| Table | Rows | Contents |
|---|---|---|
| `dm` | 41,801 | Every data module for both types. `folder` is the doc type: MAINTENANCE_PROCEDURE, FAULT_ISOLATION, MAINTENANCE_IPD, SYSTEM_DESCRIPTION, WIRING_DIAGRAM, SCHEMATIC_DIAGRAM, ELECTRICAL_STANDARD_PRACTICES, GENERAL_INFORMATION and others. Also `text`, `warnings`, `figures` (ICNs), `fins`, `pns`, `refs`. |
| `dm_fts` | | Full-text index on `dm` (FTS5) |
| `ipd` | 98,799 | IPD lines: aircraft, FIN, P/N, CAGE, `ipd_ref` (e.g. `36-11-60 Fig 23`), item, qty |
| `afi_step` | 21,360 | Fault isolation steps, including yes/no branches |
| `afi_link` | 3,404 | Pin-to-pin checks pulled from AFI steps (from FIN:pin to FIN:pin) |
| `product` | 319 | Tails, MSNs and SB/mod status |
| `cir` | 806 | Cautions and warnings |
| `doc`, `doc_fts` | 68 docs, 6,770 pages | PDFs: 38 CMMs, 17 EOs, 7 SILs, 4 Mod Lists, 1 SB, 1 ATR doc |

Scripts: `atr/index_manuals.py`, `atr/index_docs.py`, `atr/extract_cir.py`, `atr/neo4j_strings.py`. TRAX defects: `atr/parse_defects.py` and `analyse_defects.py`; the TRAX pull was paused at 91 of 3,097. Dashboard data is in `atr/dash/`. The scripts use absolute paths under `/home/claude/...`, so adjust those.

### Source drawings: `source/ATR/.../csdb/csdb/ICN-*/.../*.SVG`

- **1,346 figures copied:** all ATR 72 wiring sheets and part of the ATR 42 ones. `atr/pull/wiring_icns.json` and `amm_icns.json` list every ICN still on the PC (about 7,300 more: AMM figures, schematics, the rest of the ATR 42 wiring).
- **Two kinds of sheet:**
  - 1,103 are **raster**: base64 PNG tiles inside the SVG.
  - 189 are **vector** (TechSVG): real `<text>` and `<path>` elements, with `apsname` groups carrying ATR's own wire IDs.
- **ATRNavX database:** `data/neo4j` is the catalogue (documents, figures, sheets, hotspots, applicability). It does **not** hold a wire list.

### Wiring engine: `wiring_engine/`

Reads a wiring sheet and turns it into components, terminals, nets, wire numbers and cross-sheet references. It also builds a redrawn interactive page.

**Pipeline:**
1. `sheet.py`: load the raster sheet.
2. `glyphs.py`: kNN glyph model.
3. `text.py`: labels, snapped to real IDs with `lexicon.py`.
4. `lines.py`: line tracing.
5. `netlist.py`: build the nets.
6. `engine.py`: run everything, and check against AFI links.
7. `redraw.py`, `layout/` (elkjs) and `smart_template.html`: draw the smart page.

`vector.py` reads vector sheets, with exact text taken from the SVG.

**Commands:**
- One sheet: `python3 -I engine.py <sheet.SVG> --out x.json`
- All sheets: `RUN=v3 python3 -I batch.py 2`
- Results: `python3 -I analyze.py v3`, then `python3 -I verify.py v3`, which writes `out/v3/_review.json`
- Reference check: `python3 -I truth_243101.py x.json` (24-31-01, 22 of 22 checks pass)
- Retrain the glyph model: `selftrain.py harvest | clean | fix68 | build | eval`

**Accuracy (run v3, checked by eye on random samples):**

| Item | Accuracy |
|---|---|
| Sheet references | 99% real sheet numbers |
| FINs | about 87% overall; verified FINs right 28 of 29 times |
| Wire numbers | about 85% (multi-digit numbers 30 of 31) |
| Pins | about 72% (most misses are bits of line read as `-` or `I`) |
| Connections | **not measured yet**; this is the weakest part |

Known fixes still to do:
- drop line fragments that are read as pins
- tell B/S from 8/5 by where the label sits
- teach the reader the bold font
- stop losing glyphs that touch a line (for example the W in "WIRE")

## 2. The key missing piece: the WIRE LIST

ATRnavX **online** (AirbusWorld, app **2H26**) has the doc type **"WIRE LIST - Line Maintenance"**. That's ATR's CIR Wire. For every wire it gives:
- wire number, type, gauge and length
- the AWD diagram reference
- **termination A and B: FIN, contact number and contact P/N**

Example, wire **2431-0180**:

| | Termination A | Termination B |
|---|---|---|
| FIN | 22PA | 722VT |
| Contact | + | 3 |
| Contact P/N | NSA936507TG0202 | NSA936507TG0805 |

The wire is type DK, gauge 8, 144 cm, on AWD 24-31 DIAG 01. This matches what the engine read off sheet 24-31-01.

**To get it:** My Library → *Line Maintenance for ATR*, ATR72 DQA7 and ATR42 DQA4, 01-Jul-2026 → download **XML Complete** (314 MB for the ATR 72). Shahid's account gets "requires a specific access right – contact your UEA", so IASL's AirbusWorld administrator has to grant the download right or download it for him. **Don't scrape the wire list wire by wire from the website.**

With the wire list, connectivity becomes **exact**. Use the engine only to place wires on the drawing, and to cross-check.

## 3. Suggested build

1. **Ingest the July 2026 package.** Re-run `atr/index_manuals.py` on the new XML, and add a `wire` table (wire, type, gauge, length, awd_ref, a_fin, a_contact, a_contact_pn, b_fin, b_contact, b_contact_pn, aircraft).
2. **API and server.** Put SQLite with FTS5 behind a small API, hosted free on Vercel. Give every passage a stable ID so links work, like `#p1234` on the King Air site.
3. **MCP tools**, mirroring the King Air connector: `search_manuals`, `lookup` (FIN, P/N, wire, connector), `trace_wiring` (from the wire table), `read_section`, `list_sections`, `send_feedback`. Answer rules: tail and effectivity aware, exact values only, keep WARNINGs and CAUTIONs, cite and link every fact.
4. **Viewer.** Serve the ICN SVGs, show the smart diagrams from the engine, link back to the original drawing every time, and add power-flow and switch interaction.
5. **Troubleshooting.** AFI step trees from `afi_step`, plus IASL's TRAX defects (resume the pull) with fixes and repeat-defect analysis.
6. **Search memory.** Store which sections answered which questions, so later lookups are faster.

## 4. Notes

- Online data (July 2026) is newer than this package (January 2025). Always check the current revision before using a reference.
- The MPD is online too (for the weekly and daily check questions). It isn't in this package.
- PW127 engine manuals: only the ETP Offline Premium viewer program was in `C:\ATR`. Its data is stored somewhere else on the PC.
