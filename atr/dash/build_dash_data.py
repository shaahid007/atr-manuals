"""Build the datasets for the ATR files analysis page from the workspace index.
Inputs: /home/claude/atr/atr_manuals.sqlite (ATRnavX Line Maintenance XML for ATR72 DQA7 and ATR42 DQA4,
rev 01-Jan-2025, plus CMM/SIL/SB/EO/mod-list PDFs) and /home/claude/atr/docs/modlists.json.
Each output is JSON {rows, meta}; meta carries this script so the numbers can be checked and rerun."""
import sqlite3, json, re, glob, collections, os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.abspath(__file__), encoding="utf-8").read()
db = sqlite3.connect("/home/claude/atr/atr_manuals.sqlite"); c = db.cursor()
ATA = {"05": "Time limits/inspections", "12": "Servicing", "20": "Standard practices", "21": "Air conditioning", "22": "Auto flight",
       "23": "Communications", "24": "Electrical power", "25": "Equipment/furnishings", "26": "Fire protection", "27": "Flight controls",
       "28": "Fuel", "29": "Hydraulics", "30": "Ice and rain", "31": "Indicating/recording", "32": "Landing gear", "33": "Lights",
       "34": "Navigation", "35": "Oxygen", "36": "Pneumatic", "38": "Water/waste", "42": "Integrated modular avionics", "45": "Central maintenance",
       "46": "Information systems", "49": "APU", "52": "Doors", "53": "Fuselage", "57": "Wings", "61": "Propellers", "71": "Power plant",
       "72": "Engine", "73": "Engine fuel/control", "74": "Ignition", "75": "Engine air", "76": "Engine controls", "77": "Engine indicating",
       "79": "Engine oil", "80": "Starting"}

def save(name, rows, inputs):
    meta = [{"label": "build_dash_data.py", "value": SRC, "type": "code", "lang": "python"}, {"label": "Input", "value": inputs}]
    json.dump({"rows": rows, "meta": meta}, open(os.path.join(HERE, name + ".json"), "w"), indent=0)
    print(name, len(rows))

IDX = "atr_manuals.sqlite (ATRnavX XML index, rev 01-Jan-2025)"

# 1. headline counts per type
rows = []
for ac in ("ATR72", "ATR42"):
    q = lambda s, *a: c.execute(s, (ac, *a)).fetchone()[0]
    rows.append({
        "type": ac,
        "data_modules": q("select count(*) from dm where aircraft=?"),
        "procedures": q("select count(*) from dm where aircraft=? and folder='MAINTENANCE_PROCEDURE'"),
        "fault_isolation_tasks": q("select count(*) from dm where aircraft=? and folder='FAULT_ISOLATION' and dmc like '%-421A'"),
        "ipd_figures": q("select count(*) from dm where aircraft=? and folder='MAINTENANCE_IPD' and dmc like '%94AA'"),
        "part_numbers": q("select count(distinct pn) from ipd where aircraft=?"),
        "equipment_ids": q("select count(distinct fin) from ipd where aircraft=? and fin!=''"),
        "wiring_sheets": q("select count(*) from dm where aircraft=? and folder in ('WIRING_DIAGRAM','SCHEMATIC_DIAGRAM')"),
        "warnings_cautions": q("select count(*) from cir where aircraft=?"),
        "procedures_with_warnings": q("select count(*) from dm where aircraft=? and warnings!=''"),
    })
save("counts", rows, IDX)

# 2. tails: package coverage, SB status, mod list
mods = json.load(open("/home/claude/atr/docs/modlists.json"))
fleet = [("8Q-IAV", "1617", "ATR 42-600"), ("8Q-IAW", "1601", "ATR 42-600"), ("8Q-IAX", "1613", "ATR 42-600"),
         ("8Q-IAY", "1654", "ATR 72-600"), ("8Q-IAZ", "1655", "ATR 72-600")]
rows = []
for reg, msn, model in fleet:
    p = dict(c.execute("select prop,value from product where msn=?", (msn,)).fetchall())
    sb = collections.Counter(v for k, v in p.items() if k.startswith("SB-"))
    rows.append({"tail": reg, "msn": msn, "model": model, "in_atrnavx_package": "Yes" if p else "No",
                 "sb_embodied": sb.get("Embodied", 0), "sb_scheduled": sb.get("Scheduled", 0), "sb_not_reported": sb.get("NotReported", 0),
                 "concessions": sum(1 for k in p if k.startswith("CONC")),
                 "mod_list": "Yes" if msn in mods else "No", "mods_embodied": len(mods[msn]["mods"]) if msn in mods else None})
save("tails", rows, IDX + "; Mod List PDFs (modlists.json)")

# 3. fault isolation tasks and ATR-authored wiring links by ATA chapter
roots = {"ATR72": "/home/claude/atrnavx_raw/atr72/XML/23031_S1KD_C/XML/ATR/DATA", "ATR42": glob.glob("/home/claude/atrnavx_raw/atr42/XML/*/XML/ATR/DATA")[0]}
afi = collections.defaultdict(lambda: {"ATR72": 0, "ATR42": 0}); wire = collections.defaultdict(lambda: {"ATR72": set(), "ATR42": set()})
for ac, root in roots.items():
    for f in glob.glob(root + "/FAULT_ISOLATION/*-421A-*.XML"):
        ch = re.search(r"ATR-A-(\w\w)-", os.path.basename(f)).group(1)
        afi[ch][ac] += 1
        t = open(f, encoding="utf-8", errors="replace").read()
        for x in re.findall(r"<wiringPossibleCause\b.*?</wiringPossibleCause>", t, re.S):
            ends = []
            for side in ("From", "To"):
                s = re.search(rf"<wiringPossibleCause{side}>(.*?)</wiringPossibleCause{side}>", x, re.S)
                fi = re.search(r'functionalItemNumber="([^"]+)"', s.group(1)) if s else None
                nm = re.search(r"<name>([^<]+)", s.group(1)) if s else None
                pin = re.search(r'contactIdent="([^"]*)"', s.group(1)) if s else None
                ends.append(((fi.group(1) if fi else (nm.group(1) if nm else "?")), pin.group(1) if pin else ""))
            wire[ch][ac].add(tuple(sorted(ends)))
rows = [{"chapter": ch, "system": ATA.get(ch, "Other"), "fault_isolation_atr72": v["ATR72"], "fault_isolation_atr42": v["ATR42"],
         "wiring_links_atr72": len(wire[ch]["ATR72"]), "wiring_links_atr42": len(wire[ch]["ATR42"])} for ch, v in sorted(afi.items())]
save("by_chapter", rows, "ATRnavX FAULT_ISOLATION XML (info code 421A), both types")

# 4. procedure task types (ATR72)
LABEL = {"720": "Installation", "520": "Removal", "281": "Scheduled inspection", "320": "Operational test", "340": "Functional test",
         "350": "Structural/other test", "310": "Visual examination", "271": "Lubrication/servicing", "25B": "Repair", "250": "Repair",
         "282": "Unscheduled inspection", "130": "Deactivation", "133": "Reactivation", "132": "Deactivation", "610": "Draining/filling"}
cnt = collections.Counter()
for (dmc,) in c.execute("select dmc from dm where aircraft='ATR72' and folder='MAINTENANCE_PROCEDURE'"):
    cnt[dmc[-4:-1]] += 1
rows = [{"task_type": LABEL.get(k, "Other (" + k + ")"), "info_code": k, "procedures": v} for k, v in cnt.most_common(10)]
save("task_types", rows, IDX)

# 5. CMMs on the laptop matched to fitted equipment through ATR's part number list
res = json.load(open("/home/claude/atr/cmm_coverage.json"))
rows = []
for ata, name, hits in res:
    if name.startswith("PCS_") or name.startswith("SB_"):
        continue
    e72, e42 = hits["ATR72"][1], hits["ATR42"][1]
    if not re.match(r"^(A?CMM|OMM)_\d\d-\d\d-\d\d", name):  # number in the name is a date, not the ATA reference
        ata = {"PSMM": "61 (PSMM)", "OG": "35 (OG)"}.get(name.split("_")[0], "?")
        e72, e42 = None, None
    if e72 is None:  # no CMM number to look up in ATR's part number list
        rows.append({"cmm": ata, "document": re.sub(r"\.pdf.*$", "", name, flags=re.I)[:58], "atr72_equipment": "Not checked",
                     "atr42_equipment": "Not checked", "applies_to": "Not checked (no CMM number)"})
        continue
    rows.append({"cmm": ata, "document": re.sub(r"\.pdf.*$", "", name, flags=re.I)[:58], "atr72_equipment": " ".join(e72) or "None found",
                 "atr42_equipment": " ".join(e42) or "None found",
                 "applies_to": "Both" if e72 and e42 else ("ATR 72 only" if e72 else ("ATR 42 only" if e42 else "No match in ATR parts data"))})
save("cmm_match", rows, "CMM PDFs on the laptop + ATR General_PN_Data_List (Ref of Maint Manual) + IPD")

# 6. commonality
pn72 = {r[0] for r in c.execute("select distinct pn from ipd where aircraft='ATR72'")}; pn42 = {r[0] for r in c.execute("select distinct pn from ipd where aircraft='ATR42'")}
d72 = {r[0] for r in c.execute("select dmc from dm where aircraft='ATR72'")}; d42 = {r[0] for r in c.execute("select dmc from dm where aircraft='ATR42'")}
save("common", [{"what": "Part numbers", "atr72_only": len(pn72 - pn42), "both": len(pn72 & pn42), "atr42_only": len(pn42 - pn72)},
                {"what": "Data modules", "atr72_only": len(d72 - d42), "both": len(d72 & d42), "atr42_only": len(d42 - d72)}], IDX)

# 7. supporting documents
rows = [{"kind": k, "documents": n, "pages": p} for k, n, p in c.execute("select kind,count(*),sum(pages) from doc group by 1 order by 3 desc")]
save("docs", rows, "Supporting PDFs from C:\\ATR (CMM, SIL, SB, EOs, Mod List, ATR Docs)")

# 8. most-used warnings (ATR72)
w = collections.Counter()
for (ws,) in c.execute("select warnings from dm where aircraft='ATR72' and warnings!=''"):
    for x in dict.fromkeys(ws.split(" || ")):
        w[x] += 1
save("warnings", [{"text": k, "procedures": v} for k, v in w.most_common(8)], IDX + " + warning texts recovered from ATRnavX database")
