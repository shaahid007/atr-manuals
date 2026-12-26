# ATR manuals: data and tools (IASL)

Private. This repo holds ATR and Thales manufacturer data licensed to Island Aviation Services Ltd (IASL).
Keep it private and share it only with people covered by those licences.

Everything built so far for an ATR 72 / ATR 42 manuals connector, like the King Air one (`iau-manuals`).
Read **[HANDOVER.md](HANDOVER.md)** first.

| Folder | What it is |
|---|---|
| `atr/` | The manuals database `atr_manuals.sqlite.gz` (gunzip it first), plus the scripts that built it and the analysis and dashboard data |
| `wiring_engine/` | The smart wiring-diagram engine: code, glyph models, the latest batch run (`out/v3`), and the review list |
| `source/ATR/` | Every file copied from `C:\ATR` on the IASL PC: the ATRNavX Standalone packages (1 Jan 2025), CMMs, EOs, SILs, SB, Mod List, ATR Docs |
| `source/Downloads/` | TRAX defect pull test |
| `source/photos/` | Photos from troubleshooting chats |

## Large files

GitHub rejects files over 100 MB, so these are gzipped. Gunzip them before use:
- `atr/atr_manuals.sqlite.gz`
- `source/ATR/ATRNavX Standalone/*/data/neo4j/databases/neo4j/neostore.propertystore.db.strings.gz`

Not included: `neostore.relationshipstore.db` (it wouldn't copy, and it isn't needed), two older engine runs, and the unzipped XML (unzip `data/XML.zip` again to get it).

## Revision

The ATRNavX Standalone data here is the **1 January 2025** package. ATRnavX online (AirbusWorld app 2H26) has the **1 July 2026** revision, including the **WIRE LIST** document type.
