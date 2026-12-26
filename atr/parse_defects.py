"""Parse TRAX defect-report scrape (JSON from the browser) into a clean table.

Usage: python3 -I parse_defects.py <in.json> [<in2.json> ...] <out.csv>
Personal identifiers (Reported By / Resolved By) were never collected; staff
numbers that appear inside free text are masked here as well.
"""
import json, re, sys
from datetime import datetime
import pandas as pd

def first(pairs, label, after=None):
    """Value of the first pair with this label (optionally after another label)."""
    start = 0
    if after:
        for i, (l, _) in enumerate(pairs):
            if l == after:
                start = i + 1
                break
    for l, v in pairs[start:]:
        if l == label:
            return v
    return None

def hhmm(pairs, after):
    hr = first(pairs, "HR", after=after)
    mn = first(pairs, "MN", after=after)
    try:
        return int(hr or 0), int(mn or 0)
    except ValueError:
        return 0, 0

def dt(d, hm=(0, 0)):
    if not d:
        return None
    try:
        x = datetime.strptime(d, "%d/%m/%Y")
        return x.replace(hour=min(hm[0], 23), minute=min(hm[1], 59))
    except ValueError:
        return None

STAFF = re.compile(r"\b(?:ID|EMP|STAFF|AUTH(?:ORISATION|ORIZATION)?)\s*(?:NO\.?|#)?\s*[:\-]?\s*\d{3,6}\b", re.I)

def mask(t):
    return STAFF.sub("[staff no]", t or "").strip()

def parse(rec):
    g, p = rec.get("g") or [None] * 9, rec.get("p") or []
    rep = dt(first(p, "Reported Date"), hhmm(p, "Reported Date"))
    res = dt(first(p, "Resolved Date"), hhmm(p, "Resolved Date"))
    return {
        "tail": first(p, "A/C") or g[4],
        "defect": first(p, "Defect") or g[2],
        "item": first(p, "Item") or g[3],
        "status": g[0],
        "source": first(p, "Defect Type") or g[1],          # PILOT / MAINT / CABIN ...
        "ata_chap": first(p, "Chap") or g[5],
        "ata_sec": first(p, "Sec") or g[6],
        "defect_cat": first(p, "Defect CAT"),
        "reported": rep,
        "station": first(p, "Station"),
        "description": mask(first(p, "Defect Description") or g[8]),
        "mel": first(p, "MEL/CDL CAT"),
        "deferred": first(p, "Defer Date") is not None or first(p, "Defer Category") is not None,
        "defer_category": first(p, "Defer Category"),
        "defer_date": first(p, "Defer Date"),
        "defer_note": mask(first(p, "Defer Note")),
        "resolution_cat": first(p, "Resolution CAT"),
        "resolved": res,
        "resolution": mask(first(p, "Resolution Description")),
        "root_cause": mask(first(p, "Root Cause")),
        "scrape_error": rec.get("err"),
    }

def main(args):
    *ins, out = args
    recs = []
    for f in ins:
        recs += json.load(open(f))["recs"]
    df = pd.DataFrame([parse(r) for r in recs])
    df = df.drop_duplicates(subset=["tail", "defect", "item"])
    for c in ("ata_chap", "ata_sec"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    df = df.sort_values(["tail", "reported", "defect", "item"])
    df.to_csv(out, index=False)
    print(f"{len(df)} records -> {out}")

if __name__ == "__main__":
    main(sys.argv[1:])
