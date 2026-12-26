"""Build a searchable SQLite index from ATRnavX S1000D XML (Line Maintenance package).

Usage: python3 -I index_manuals.py <DATA dir> <aircraft label e.g. ATR72> <out.sqlite>
Tables:
  dm(dmc, folder, ata, tech, info, issue, aircraft, figures, fins, pns, refs, warnings, text)
  dm_fts (full-text over title + text)
  ipd(aircraft, fin, pn, cage, ipd_ref, item, qty, title, dmc)
  afi_step(aircraft, dmc, step_id, kind, text, yes_to, no_to)
  product(aircraft, msn, reg, model, prop, value)   -- PCT: SB / concession status per MSN
"""
import glob, os, re, sqlite3, sys, html

TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"\s+")

def clean(s):
    return WS.sub(" ", html.unescape(TAG.sub(" ", s))).strip()

def dmc_of(path):
    m = re.search(r"ATR-A-([0-9A-Z]{2}-[0-9A-Z]{2}-[0-9A-Z]{2}-[0-9A-Z]{5}-[0-9A-Z]{4})-[A-Z]", os.path.basename(path))
    return m.group(1) if m else os.path.basename(path)

def main(data, aircraft, out):
    db = sqlite3.connect(out)
    c = db.cursor()
    c.executescript("""
    create table if not exists dm(dmc text, folder text, ata text, tech text, info text, issue text, aircraft text,
      figures text, fins text, pns text, refs text, warnings text, text text, primary key(dmc, aircraft));
    create virtual table if not exists dm_fts using fts5(dmc, aircraft, title, text, tokenize='unicode61');
    create table if not exists ipd(aircraft text, fin text, pn text, cage text, ipd_ref text, item text, qty text, title text, dmc text);
    create table if not exists afi_step(aircraft text, dmc text, step_id text, kind text, text text, yes_to text, no_to text);
    create table if not exists product(aircraft text, msn text, reg text, model text, prop text, value text);
    """)
    n = 0
    for path in glob.glob(os.path.join(data, "*", "*.XML")):
        folder = os.path.basename(os.path.dirname(path))
        t = open(path, encoding="utf-8", errors="replace").read()
        if folder == "ACT_PCT":
            for p in re.findall(r"<product\b.*?</product>", t, re.S):
                a = re.findall(r'<assign applicPropertyIdent="([^"]+)" applicPropertyType="[^"]*" applicPropertyValue="([^"]+)"', p)
                d = dict(a)
                for k, v in a:
                    c.execute("insert into product values(?,?,?,?,?,?)", (aircraft, d.get("msnbr"), d.get("acn"), d.get("model"), k, v))
            continue
        dmc = dmc_of(path)
        tech = clean((re.findall(r"<techName>(.*?)</techName>", t, re.S) or [""])[0])
        info = clean((re.findall(r"<infoName>(.*?)</infoName>", t, re.S) or [""])[0])
        issue = (re.findall(r'<issueInfo issueNumber="(\d+)"', t) or [""])[0]
        i = t.find("<content")
        body = t[i:] if i >= 0 else ""
        figs = sorted(set(re.findall(r'infoEntityIdent="(ICN-[^"]+)"', body)))
        fins = sorted(set(re.findall(r'functionalItemNumber="([^"]+)"', body)) |
                      set(re.findall(r"fin([0-9]+[A-Z]{2,3})\b", t)))
        pns = sorted(set(re.findall(r'partNumberValue="([^"]+)"', body)))
        refs = sorted(set("-".join(x) for x in re.findall(
            r'<dmCode [^>]*systemCode="(\w+)" subSystemCode="(\w)" subSubSystemCode="(\w)" assyCode="(\w+)" disassyCode="(\w+)" disassyCodeVariant="(\w+)" infoCode="(\w+)" infoCodeVariant="(\w)"', body)))
        warns = [clean(w) for w in re.findall(r"<(?:warning|caution)\b.*?</(?:warning|caution)>", t, re.S)]
        text = clean(body)
        ata = dmc[:8]
        c.execute("insert or replace into dm values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (dmc, folder, ata, tech, info, issue, aircraft, " ".join(figs), " ".join(fins), " ".join(pns),
                   " ".join(refs), " || ".join(warns), text))
        c.execute("insert into dm_fts values(?,?,?,?)", (dmc, aircraft, f"{tech} - {info}", text))
        if folder == "MAINTENANCE_IPD":
            for m in re.finditer(r"<catalogSeqNumber ([^>]*)>(.*?)</catalogSeqNumber>", body, re.S):
                g = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
                ref = f"{g.get('systemCode')}-{g.get('subSystemCode','')}{g.get('subSubSystemCode','')}-{g.get('assyCode')} Fig {g.get('figureNumber')}{g.get('figureNumberVariant','')}"
                fl = re.findall(r'functionalItemNumber="([^"]+)"', m.group(2)) or [""]
                for isn in re.finditer(r"<itemSeqNumber\b.*?</itemSeqNumber>", m.group(2), re.S):
                    q = (re.findall(r"<quantityPerNextHigherAssy>(\w+)<", isn.group(0)) or [""])[0]
                    for pn, cage in re.findall(r'partNumberValue="([^"]+)" manufacturerCodeValue="([^"]*)"', isn.group(0)):
                        for fin in fl:
                            c.execute("insert into ipd values(?,?,?,?,?,?,?,?,?)",
                                      (aircraft, fin.replace("-", "") if fin else "", pn, cage, ref, g.get("item"), q, tech, dmc))
        if folder == "FAULT_ISOLATION":
            for m in re.finditer(r'<isolation(Step|ProcedureEnd)\b[^>]*id="([^"]+)"[^>]*>(.*?)</isolation(?:Step|ProcedureEnd)>', body, re.S):
                kind, sid, inner = m.groups()
                yes = (re.findall(r'<yesAnswer[^>]*nextActionRefId="([^"]+)"', inner) or [""])[0]
                no = (re.findall(r'<noAnswer[^>]*nextActionRefId="([^"]+)"', inner) or [""])[0]
                c.execute("insert into afi_step values(?,?,?,?,?,?,?)", (aircraft, dmc, sid, kind, clean(inner)[:4000], yes, no))
        n += 1
    db.commit()
    print(aircraft, n, "data modules indexed")

if __name__ == "__main__":
    main(*sys.argv[1:])
