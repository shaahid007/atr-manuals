"""Fleet defect analysis for the IASL ATR fleet (TRAX defect reports).

Usage: python3 -I analyse_defects.py data/defects.csv out_dir
Writes out_dir/analysis.json (for the dashboard) and out_dir/ATR_defect_analysis.xlsx
"""
import json, re, sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

HOLD_DAYS = 15        # a fix "held" if no similar defect on the same tail within this many days
REPEAT_WINDOW = 30    # window used to build repeat chains
SIM_REPEAT = 0.40     # text similarity needed to call two defects "the same problem"
SIM_CLUSTER = 0.50

ATA = {
    5: "Time limits / inspections", 11: "Placards", 12: "Servicing", 20: "Standard practices", 21: "Air conditioning",
    22: "Auto flight", 23: "Communications", 24: "Electrical power", 25: "Equipment / furnishings",
    26: "Fire protection", 27: "Flight controls", 28: "Fuel", 29: "Hydraulic power", 30: "Ice & rain protection",
    31: "Indicating / recording", 32: "Landing gear", 33: "Lights", 34: "Navigation", 35: "Oxygen",
    36: "Pneumatic", 38: "Water / waste", 45: "Central maintenance", 46: "Information systems", 49: "APU",
    51: "Structures – general", 52: "Doors", 53: "Fuselage", 54: "Nacelles", 55: "Stabilizers", 56: "Windows",
    57: "Wings", 61: "Propellers", 71: "Power plant", 72: "Engine", 73: "Engine fuel & control", 74: "Ignition",
    75: "Engine air", 76: "Engine controls", 77: "Engine indicating", 79: "Engine oil", 80: "Starting",
}

ABBR = [
    (r"\bL/H\b|\bLHS\b", "LH"), (r"\bR/H\b|\bRHS\b", "RH"), (r"\bENGINE\b", "ENG"), (r"\bNO\.?\s*([12])\b", r"#\1"),
    (r"\bINOPERATIVE\b|\bINOPT?\b|\bU/S\b|\bNOT WORKING\b|\bNOT WORK\b", "INOP"), (r"\bINDICATION\b", "IND"),
    (r"\bILLUMINATED\b|\bILLUMINATES\b|\bCAME ON\b|\bCOMES ON\b|\bAPPEARED\b", "ON"), (r"\bLIGHT\b", "LT"),
    (r"\bPROPELLER\b", "PROP"), (r"\bPRESSURE\b", "PRESS"), (r"\bTEMPERATURE\b", "TEMP"),
]
REF = re.compile(r"\b(I\.?A\.?W\.?|IAW|REF|WITH REF TO|AS PER)\b.*$|\bATR-[A-Z0-9-]+\b|\bREV\.?\s*\S+|\bDA?TE?D\b.*$|PICKLIST.*$", re.I)

def norm(t):
    t = str(t or "").upper()
    for a, b in ABBR:
        t = re.sub(a, b, t)
    t = re.sub(r"[^A-Z0-9#/ ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def strip_refs(t):
    return re.sub(r"\s+", " ", REF.sub("", str(t or "").upper())).strip()

def kind(row):
    d = str(row.description).upper()
    if re.search(r"\bREMOVED\b.*\b(TO|FOR)\s+(SERVICE|INST(ALL)?|FIT)\w*\b.*\b8Q-", d) or re.search(r"TO SERVICE 8Q-|FOR INST\w* ON 8Q-", d):
        return "transfer"            # part robbed / transferred to another aircraft
    if re.match(r"^(REQ\w*|REQUIRE\w*|REQUEST\w*)\b", d) or row.resolution_cat == "SERVICED" and row.ata_chap == 12:
        return "servicing"           # routine servicing / work requests
    if row.source == "PILOT":
        return "pilot"
    if row.source and "CAB" in str(row.source):
        return "cabin"
    return "maint"

def side(t):
    t = norm(t)
    s = set()
    if re.search(r"\bLH\b|#1\b|\bLEFT\b", t): s.add("L")
    if re.search(r"\bRH\b|#2\b|\bRIGHT\b", t): s.add("R")
    return s

def fix_type(row):
    r = f"{row.resolution_cat or ''} {row.resolution or ''}".upper()
    for k, pat in [
        ("Replaced", r"\bREPLAC|REMREP|\bR/R\b|\bRENEW"), ("Reset / recycled", r"\bRESET|RECYCL|CB CYCL|C/B"),
        ("Cleaned / reseated connector", r"CLEAN|RESEAT|RE-SEAT|CONNECTOR|RECONNECT|RE-CONNECT"),
        ("Adjusted / rigged", r"ADJUST|RIG\b|RIGG|TIGHTEN|TORQU"), ("Repaired", r"REPAIR|SPLIC|RE-?TERMINAT|CRIMP"),
        ("Serviced", r"SERVIC|REPLENISH|TOP(PED)? UP|LUBRIC"),
        ("No fault found", r"NO FAULT|N\.?F\.?F|FOUND (OK|SATIS|SERV)|OPS CHK|OPS CHECK|FUNCTIONAL CHECK|INSP|NIL DEFECT|COULD NOT|UNABLE TO DUPLICATE|NOT DUPLICAT"),
        ("Deferred", r"DEFER|MEL"),
    ]:
        if re.search(pat, r):
            return k
    return "Other"

def main(src, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(src, parse_dates=["reported", "resolved"]).rename(columns={"tail": "reg"})
    df = df[df.reg.str.match(r"8Q-IA[V-Z]$", na=False)].copy()
    df["kind"] = df.apply(kind, axis=1)
    df["ata_name"] = df.ata_chap.map(lambda c: ATA.get(int(c), "Other") if pd.notna(c) else "Unknown")
    df["ata"] = df.ata_chap.map(lambda c: f"{int(c):02d}" if pd.notna(c) else "??")
    df["fix_type"] = df.apply(fix_type, axis=1)
    df["text"] = df.description.map(norm)
    df["fix_text"] = df.resolution.map(strip_refs)
    df["hours_to_fix"] = (df.resolved - df.reported).dt.total_seconds() / 3600

    tech = df[df.kind.isin(["pilot", "maint", "cabin"])].copy().reset_index(drop=True)
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)
    X = vec.fit_transform(tech.text.fillna(""))
    S = cosine_similarity(X)

    # ---- repeats & fix held ----
    tech["repeat_of"] = None
    tech["recurred_within_days"] = np.nan
    sides = tech.text.map(side)
    order = tech.sort_values("reported").index.tolist()
    for i in order:
        a = tech.loc[i]
        if pd.isna(a.reported):
            continue
        cands = tech[(tech.reg == a.reg) & (tech.ata_chap == a.ata_chap) & (tech.reported > a.reported) &
                     (tech.reported <= a.reported + pd.Timedelta(days=REPEAT_WINDOW))].index
        best = None
        for j in cands:
            if S[i, j] < SIM_REPEAT:
                continue
            if sides[i] and sides[j] and not (sides[i] & sides[j]):
                continue      # LH vs RH: not the same problem
            if best is None or tech.loc[j].reported < tech.loc[best].reported:
                best = j
        if best is not None:
            days = (tech.loc[best].reported - a.reported).total_seconds() / 86400
            tech.at[i, "recurred_within_days"] = round(days, 1)
            if tech.at[best, "repeat_of"] is None:
                tech.at[best, "repeat_of"] = f"{a.defect}/{a.item}"
    tech["fix_held"] = (~(tech.recurred_within_days <= HOLD_DAYS)).astype(float)
    # a fix can only be judged once HOLD_DAYS have passed since it
    last = df.reported.max()
    tech.loc[tech.reported > last - pd.Timedelta(days=HOLD_DAYS), "fix_held"] = np.nan

    # ---- clusters of the same problem across the fleet ----
    n = len(tech); parent = list(range(n))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for i in range(n):
        for j in np.where(S[i] >= SIM_CLUSTER)[0]:
            if j > i and tech.ata_chap[i] == tech.ata_chap[j]:
                if sides[i] and sides[j] and not (sides[i] & sides[j]):
                    pass  # still the same kind of problem fleet-wide (LH/RH): allow
                parent[find(i)] = find(j)
    tech["cluster"] = [find(i) for i in range(n)]
    terms = np.array(vec.get_feature_names_out())
    clusters = []
    for cid, g in tech.groupby("cluster"):
        if len(g) < 3:
            continue
        centroid = np.asarray(X[g.index].mean(axis=0)).ravel()
        label = " ".join(t for t in terms[centroid.argsort()[::-1][:6]] if " " not in t)[:60]
        judged = g[g.fix_held.notna()]
        fixes = (judged.groupby("fix_type").fix_held.agg(["count", "mean"]).sort_values("count", ascending=False))
        clusters.append({
            "id": int(cid), "label": label, "ata": g.ata.mode().iat[0], "ata_name": g.ata_name.mode().iat[0],
            "count": int(len(g)), "tails": sorted(g.reg.unique().tolist()),
            "first": str(g.reported.min().date()), "last": str(g.reported.max().date()),
            "pilot_reports": int((g.kind == "pilot").sum()),
            "held_rate": None if judged.empty else round(float(judged.fix_held.mean()), 2),
            "fixes": [{"fix": k, "times": int(v["count"]), "held_rate": round(float(v["mean"]), 2)} for k, v in fixes.iterrows()],
            "examples": g.sort_values("reported").tail(4)[["reg", "reported", "description", "resolution"]]
                         .assign(reported=lambda x: x.reported.dt.date.astype(str)).to_dict("records"),
        })
    clusters.sort(key=lambda c: -c["count"])

    # ---- repeat chains per tail (3+ occurrences of the same problem within 30 days of each other) ----
    chains = []
    for (reg, cid), g in tech.groupby(["reg", "cluster"]):
        g = g.sort_values("reported")
        if len(g) < 3:
            continue
        gaps = g.reported.diff().dt.days.fillna(0)
        run, best = [g.index[0]], []
        for idx, gap in zip(g.index[1:], gaps.iloc[1:]):
            run = run + [idx] if gap <= REPEAT_WINDOW else [idx]
            if len(run) > len(best):
                best = list(run)
        if len(best) >= 3:
            gg = tech.loc[best]
            chains.append({"reg": reg, "ata": gg.ata.iat[0], "problem": gg.description.iat[0][:120], "times": len(best),
                           "from": str(gg.reported.min().date()), "to": str(gg.reported.max().date()),
                           "steps": gg[["reported", "description", "fix_type", "resolution"]]
                           .assign(reported=lambda x: x.reported.dt.date.astype(str)).to_dict("records")})
    chains.sort(key=lambda c: (-c["times"], c["to"]))

    # ---- summaries ----
    months = df.groupby("reg").reported.agg(["min", "max"])
    months["months"] = ((months["max"] - months["min"]).dt.days / 30.44).clip(lower=1)
    per_tail = (df.groupby(["reg", "kind"]).size().unstack(fill_value=0))
    per_tail["months_in_data"] = months.months.round(1)
    per_tail["tech_defects_per_month"] = (per_tail.reindex(columns=["pilot", "maint", "cabin"], fill_value=0).sum(axis=1) / months.months).round(1)
    ata_pareto = (tech.groupby(["ata", "ata_name"]).size().rename("defects").reset_index()
                  .sort_values("defects", ascending=False))
    ata_pilot = tech[tech.kind == "pilot"].groupby(["ata", "ata_name"]).size().rename("pilot_reports").reset_index()
    ata_pareto = ata_pareto.merge(ata_pilot, how="left").fillna({"pilot_reports": 0})
    ata_by_tail = tech.pivot_table(index=["ata", "ata_name"], columns="reg", values="defect", aggfunc="count", fill_value=0)
    judged = tech[tech.fix_held.notna()]
    fix_eff = judged.groupby("fix_type").fix_held.agg(times="count", held_rate="mean").round(2).sort_values("times", ascending=False)
    monthly = tech.assign(m=tech.reported.dt.to_period("M").astype(str)).groupby(["m", "reg"]).size().unstack(fill_value=0)
    deferred = df[df.deferred == True]

    summary = {
        "records": int(len(df)), "tech_defects": int(len(tech)),
        "pilot_reports": int((df.kind == "pilot").sum()), "servicing": int((df.kind == "servicing").sum()),
        "transfers": int((df.kind == "transfer").sum()), "deferred": int(len(deferred)),
        "period": [str(df.reported.min().date()), str(df.reported.max().date())],
        "repeat_rate": round(float((judged.fix_held == 0).mean()), 3) if len(judged) else None,
        "hold_days": HOLD_DAYS,
    }
    res = {"summary": summary, "per_tail": per_tail.reset_index().to_dict("records"),
           "ata_pareto": ata_pareto.to_dict("records"),
           "ata_by_tail": ata_by_tail.reset_index().to_dict("records"),
           "fix_effectiveness": fix_eff.reset_index().to_dict("records"),
           "monthly": monthly.reset_index().to_dict("records"),
           "clusters": clusters[:40], "chains": chains[:40]}
    (out / "analysis.json").write_text(json.dumps(res, default=str, indent=1))

    with pd.ExcelWriter(out / "ATR_defect_analysis.xlsx") as xw:
        pd.DataFrame([summary]).T.rename(columns={0: "value"}).to_excel(xw, sheet_name="Summary")
        per_tail.to_excel(xw, sheet_name="Per tail")
        ata_pareto.to_excel(xw, sheet_name="ATA Pareto", index=False)
        ata_by_tail.to_excel(xw, sheet_name="ATA by tail")
        fix_eff.to_excel(xw, sheet_name="Fix effectiveness")
        pd.DataFrame([{k: v for k, v in c.items() if k not in ("examples", "fixes")} | {
            "fixes": "; ".join(f"{f['fix']} x{f['times']} (held {int(f['held_rate']*100)}%)" for f in c["fixes"])} for c in clusters]
        ).to_excel(xw, sheet_name="Recurring problems", index=False)
        pd.DataFrame([{k: v for k, v in c.items() if k != "steps"} for c in chains]).to_excel(xw, sheet_name="Repeat chains", index=False)
        cols = ["reg", "defect", "item", "reported", "source", "kind", "ata", "ata_name", "description", "resolution_cat",
                "fix_type", "resolution", "resolved", "hours_to_fix", "recurred_within_days", "fix_held", "repeat_of", "cluster",
                "deferred", "defer_category", "root_cause", "station"]
        tech.reindex(columns=cols).to_excel(xw, sheet_name="Technical defects", index=False)
        df.drop(columns=["text", "fix_text"]).to_excel(xw, sheet_name="All records", index=False)
    print(json.dumps(summary, indent=1))
    print("clusters", len(clusters), "chains", len(chains))

if __name__ == "__main__":
    main(*sys.argv[1:])
