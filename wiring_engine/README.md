# ATR smart wiring engine (v0.1)

One ATR CSDB wiring sheet (SVG wrapping PNG tiles) in, one netlist JSON + viewer page out. About 2 s per sheet.

    python3 -I engine.py sheets/ICN-...SVG --aircraft ATR72 --out out/x.json --png out/x.png
    python3 -I build_viewer.py out/x.json out/x.png out/index.html
    python3 -I truth_243101.py out/243101.json     # 22/22 on the build sheet

## Pipeline
- `sheet.py`: stitch tiles; repair the blank seam row/column ATR's converter leaves at tile edges.
- `glyphs.py`: learned ATR CAD font (monospace, pitch 5.08 u, cap height 5.75 u). Model in `glyph_model.npz`,
  bootstrapped from tesseract plus `seed_lexicon.py`; reads upright and rotated text; size-gated kNN.
- `text.py`: words, then fixes by label type (ATA ref, FIN, panel, cable, pin); label blocks -> FIN + desc + panel + zone.
- `lines.py`: remove text, rings/ovals/terminal-block cells, boxes (stroke-matched) + connector shells, dots vs triangles,
  cut component outlines, skeleton graph, crossings without a dot pass straight through, panel frame ignored.
- `netlist.py`: inline wire numbers bridge gaps, ATA refs at line ends, terminals at box edges/rings with pin labels,
  busbar chains, C/B (two rings + rating), contacts (facing ends inside a contactor box), leader arrows (2GB) as tags.
- `engine.py`: IPD part numbers by FIN, ATR AFI pin links (`afi_links.py` -> table afi_link) for confidence,
  shunt pass-through, simulation sources and grounds.

## Known limits
- Tuned on one sheet (24-31-01). Expect new symbol types on other sheets: coils, diodes, switches, multi-pin connectors.
- Simulation is continuity only (no coil logic).
- Original-diagram deep link: `ORIGINAL_URL` in viewer_template.html, format still to come from Shahid.

## Redraw (v0.2)
- `redraw.py`: pieces (line stretches between wire-number gaps) -> wires from/to; junction pieces land on a stud,
  busbar or terminal-strip position (nearest by distance along the line); strip straps = shorting links. Gives the wire list.
- `layout/layout.js` (elkjs 0.9.3, layered, orthogonal): ports keep the drawing's pin order per side.
    node layout/layout.js out/x.json out/x.layout.json
    python3 -I build_viewer.py out/x.json out/x.png out/x.layout.json out/index.html
- Symbols follow ATR's own legend: AWD introduction 00-61-05 (ICN-ATR-A-006105-*, rendered in symbols/*.png).
  Confirmed meanings: diamond with number = hook-up flag (several wires on one lug); zig-zag on an outline =
  component incomplete on this diagram; bars between strip positions = shorting link; arrow on a line = identifies the subject.
- ATR "CIR Wire" (extended wire list, intro 00-62-08) is not in the standalone package; wire ID format 2421-0011.
- Laptop csdb is unzipped at C:\ATR\ATRNavX Standalone\LOGS_C_Tech_RNXS_ATR72_01-Jan-2025_DQA7\data\csdb\csdb (stage per file, <=50/call).
