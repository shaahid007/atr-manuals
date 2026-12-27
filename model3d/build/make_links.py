"""Build atr72-amm.js: links from each part of the real ATR 72 model to the AMM
(removal, installation, tests, servicing), fault isolation and wiring sheets,
from IASL's ATRnavX copy (DQA7, 1 Jan 2025).

Inputs
  model_parts.json   [component id, pn, alternate pns, FINs from the model's IPD data, name]
  atr_manuals.sqlite dm + ipd tables
  ATRnavX XML        MAINTENANCE_PROCEDURE data modules (for the steps)
  wiring engine out  out/v3/*.json (FINs seen on each wiring sheet)
"""
import json, re, sqlite3, glob, os, collections, sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
DB = '/home/claude/atr/atr_manuals.sqlite'
XMLDIR = '/home/claude/atrnavx_raw/atr72/XML/23031_S1KD_C/XML/ATR/DATA'
WIRE = '/home/claude/wiring_engine/out/v3'
OUT = os.path.join(HERE, '..', 'atr72-amm.js')

parts = json.load(open(os.path.join(HERE, 'model_parts.json')))
c = sqlite3.connect(DB)

# ---------- part number -> FINs ----------
pn_fin = collections.defaultdict(set)
for _, pn, alt, fins, _ in parts:
    for f in fins.split():
        for p in [pn] + alt.split():
            if p:
                pn_fin[p].add(f)
ipd_fin = collections.defaultdict(set)
for pn, fin in c.execute("select pn, fin from ipd where aircraft='ATR72' and fin<>''"):
    for f in re.split(r'[ ,;]+', fin.strip()):
        if f:
            ipd_fin[pn].add(f)
model_pns = {p for _, pn, alt, _, _ in parts for p in [pn] + alt.split() if p}
for p in model_pns:
    fs = ipd_fin.get(p, set())
    if 0 < len(fs) <= 4:          # equipment, not standard hardware used everywhere
        pn_fin[p] |= fs
def norm(f):
    return f.replace('-', '').upper()
def dedupe(fs):
    by = {}
    for f in sorted(fs, key=lambda x: ('-' not in x, x)):   # keep ATR's dashed form when both are listed
        by.setdefault(norm(f), f)
    return sorted(by.values())
pn_fin = {p: dedupe(f) for p, f in pn_fin.items() if p in model_pns}
pn_fin = {p: f for p, f in pn_fin.items() if len(f) <= 8}
all_fins = {f for fs in pn_fin.values() for f in fs}

# ---------- data modules ----------
dms = c.execute("select dmc, folder, info, fins, pns, warnings from dm where aircraft='ATR72'").fetchall()
dm_info = {d: (fo, i, w) for d, fo, i, _, _, w in dms}
fin_dm = collections.defaultdict(set)
pn_dm = collections.defaultdict(set)
for d, fo, info, fins, pns, _ in dms:
    if fo not in ('MAINTENANCE_PROCEDURE', 'FAULT_ISOLATION', 'SYSTEM_DESCRIPTION'):
        continue
    for f in (fins or '').split():
        fin_dm[norm(f)].add(d)
    if fo == 'MAINTENANCE_PROCEDURE':
        for p in (pns or '').split():
            pn_dm[p].add(d)

def base(f):
    m = re.match(r'^(\d+[A-Z]+)\d$', f)
    return m.group(1) if m else None

def order(d):
    fo, info, _ = dm_info[d]
    code = d.split('-')[-1][:3]
    rank = {'520': 0, '720': 1}.get(code, 2 if fo == 'MAINTENANCE_PROCEDURE' else 3 if fo == 'FAULT_ISOLATION' else 4)
    return (rank, d)

# containers (ZZZ codes) only point to versions; leave a container out of a list that already holds one of its versions
cont = {}
for fn_dmc in [d for d in dm_info if re.search(r'ZZZ-\d{3}Z$', d)]:
    cont[fn_dmc] = fn_dmc[:11]
def tidy(L):
    have = set(L)
    return [d for d in L if not (d in cont and any(x != d and x[:11] == cont[d] and x[-4:-1] == d[-4:-1] for x in have))]

ft = {}
for f in sorted(all_fins):
    L = fin_dm.get(norm(f)) or (fin_dm.get(base(norm(f))) if base(norm(f)) else None) or set()
    L = sorted(L, key=order)
    mp = [d for d in L if dm_info[d][0] == 'MAINTENANCE_PROCEDURE']
    fi = [d for d in L if dm_info[d][0] == 'FAULT_ISOLATION'][:8]
    sd = [d for d in L if dm_info[d][0] == 'SYSTEM_DESCRIPTION'][:2]
    if mp or fi or sd:
        ft[f] = tidy(mp) + tidy(fi) + sd

pt = {}
for p in model_pns:
    L = pn_dm.get(p)
    if L and len(L) <= 10:
        pt[p] = sorted(L, key=order)

# ---------- wiring sheets that show each FIN ----------
fw = collections.defaultdict(list)
known = {norm(f): f for f in all_fins}
for fn in glob.glob(os.path.join(WIRE, '*.json')):
    try:
        j = json.load(open(fn))
    except Exception:
        continue
    if not isinstance(j, dict) or j.get('aircraft') != 'ATR72':
        continue
    dmref = (j.get('data_modules') or [{}])[0]
    dmc = dmref.get('dmc')
    if not dmc:
        continue
    seen = {known[norm(comp.get('fin') or '')] for comp in j.get('components', []) if norm(comp.get('fin') or '') in known}
    for f in seen:
        if not any(x[0] == dmc for x in fw[f]):
            fw[f].append([dmc, dmref.get('info', '')])
fw = {f: sorted(v)[:12] for f, v in fw.items()}

# ---------- task bodies from the XML ----------
files = {}
for fn in glob.glob(os.path.join(XMLDIR, 'MAINTENANCE_PROCEDURE', '*.XML')):
    m = re.search(r'ATR-A-(.+?)-A_\d', os.path.basename(fn))
    if m:
        files[m.group(1)] = fn

def dmcode(e):
    a = e.attrib
    return f"{a['systemCode']}-{a['subSystemCode']}{a['subSubSystemCode']}-{a['assyCode']}-{a['disassyCode']}{a['disassyCodeVariant']}-{a['infoCode']}{a['infoCodeVariant']}"

def text(e):
    """Text of an element, with references written out; no figure-only links."""
    out = []
    def walk(x):
        t = x.tag
        if t == 'dmRef':
            dc = x.find('.//dmCode')
            nm = x.find('.//infoName')
            out.append(f" [{dmcode(dc) if dc is not None else ''}{' ' + nm.text.strip() if nm is not None and nm.text else ''}]")
            if x.tail: out.append(x.tail)
            return
        if t == 'externalPubRef':
            tt = x.find('.//externalPubTitle')
            out.append(f" [{tt.text.strip() if tt is not None and tt.text else 'external publication'}]")
            if x.tail: out.append(x.tail)
            return
        if t in ('proceduralStep', 'note', 'warning', 'caution', 'figure', 'title'):
            if x.tail and x is not e: out.append(x.tail)
            return
        if x.text: out.append(x.text)
        for k in x: walk(k)
        if x.tail and x is not e: out.append(x.tail)
    walk(e)
    s = re.sub(r'\s+', ' ', ''.join(out)).strip()
    return re.sub(r' ?\(Go to \)', '', s)

def steps(proc):
    rows = []
    def walk(x, depth):
        for k in x:
            if k.tag == 'proceduralStepAlts':
                walk(k, depth)       # alternatives for effectivity: show them all, as the AMM does
                continue
            if k.tag != 'proceduralStep':
                continue
            ti = k.find('title')
            paras = [p for p in k if p.tag == 'para' and p.get('commercialClassification') != 'cc99']
            body = ' '.join(t for t in (text(p) for p in paras) if t)
            notes = [text(n) for n in k if n.tag == 'note']
            if ti is not None and ti.text:
                rows.append([depth, '#' + ti.text.strip()])
            if body:
                rows.append([depth, body])
            for n in notes:
                if n: rows.append([depth, 'NOTE: ' + n])
            for g in k:
                if g.tag == 'circuitBreakerDescrGroup':
                    for cb in g.iter('circuitBreakerDescr'):
                        r = cb.find('circuitBreakerRef'); a = cb.find('accessPointRef')
                        rows.append([depth + 1, '\u2022 ' + ' '.join(x for x in [r.get('circuitBreakerNumber') if r is not None else '', (cb.findtext('name') or '').strip(),
                                     ('panel ' + a.get('accessPointNumber')) if a is not None else '', (cb.findtext('circuitBreakerLocation') or '').strip()] if x)])
                elif g.tag == 'table':
                    for tr in g.iter('row'):
                        cells = [text(e) for e in tr.findall('entry')]
                        if any(cells): rows.append([depth + 1, '| ' + ' | '.join(cells)])
            walk(k, depth + 1)
    walk(proc, 0)
    return rows

ipd_pn = {}
for ref, item, pn in c.execute("select ipd_ref, item, pn from ipd where aircraft='ATR72'"):
    ipd_pn.setdefault((ref, item.lstrip('0') or '0'), pn)

SP = collections.defaultdict(set)
def task(dmc):
    fn = files.get(dmc)
    if not fn:
        return None
    try:
        root = ET.parse(fn).getroot()
    except ET.ParseError:
        return None
    box = root.find('.//container')
    if box is not None:   # a container: it only points to the versions of the task for different aircraft
        return ['@'] + [dmcode(r.find('.//dmCode')) for r in box.iter('dmRef') if r.find('.//dmCode') is not None]
    t = root.find('.//dmTitle')
    title = ' '.join(x.text.strip() for x in t.iter() if x.text and x.text.strip() and x.tag == 'infoName') if t is not None else dmc
    zones = list(dict.fromkeys(f"{z.get('zoneNumber')} {(z.findtext('name') or '').strip()}" for z in root.iter('zoneRef')))
    acc = list(dict.fromkeys(a.get('accessPointNumber') for a in root.find('.//workAreaLocationGroup').iter('accessPointRef'))) if root.find('.//workAreaLocationGroup') is not None else []
    cond = []
    rc = root.find('.//reqCondGroup')
    if rc is not None:
        for r in rc.iter('dmRef'):
            dc = r.find('.//dmCode'); nm = r.find('.//infoName')
            cond.append(f"{dmcode(dc)} {nm.text.strip() if nm is not None and nm.text else ''}".strip())
    tools = [(s.findtext('name') or '').strip() for s in root.iter('supportEquipDescr')]
    supplies = [(s.findtext('name') or '').strip() for s in root.iter('supplyDescr')]
    spares = []
    for s in root.iter('spareDescr'):
        cs = s.find('catalogSeqNumberRef')
        pn = ''
        if cs is not None:
            ref = f"{cs.get('systemCode')}-{cs.get('subSystemCode')}{cs.get('subSubSystemCode')}-{cs.get('assyCode')} Fig {cs.get('figureNumber')}{cs.get('figureNumberVariant') or ''}"
            pn = ipd_pn.get((ref, (cs.get('item') or '').lstrip('0') or '0'), '')
        if pn: SP[pn].add(dmc)
        spares.append(f"{(s.findtext('name') or '').strip()}{' (' + s.findtext('shortName').strip() + ')' if s.findtext('shortName') else ''}{' ' + pn if pn else ''}")
    proc = root.find('.//mainProcedure')
    st = steps(proc) if proc is not None else []
    warn = [w.strip() for w in (dm_info.get(dmc, ('', '', ''))[2] or '').split('||') if w.strip()]
    return [title, zones, acc, cond, [x for x in tools if x], [x for x in supplies if x], spares, warn, st]

model_sns = set(json.load(open(os.path.join(HERE, 'model_sns.json'))))
ps = collections.defaultdict(set)
for pn, ref in c.execute("select pn, ipd_ref from ipd where aircraft='ATR72'"):
    if pn in model_pns and ref:
        ps[pn].add(ref[:8])
ps = {p: sorted(v) for p, v in ps.items() if len(v) <= 3}
model_sns |= {x for v in ps.values() for x in v}
st = collections.defaultdict(list)
for d, (fo, info, w) in dm_info.items():
    if fo == 'MAINTENANCE_PROCEDURE' and d[:8] in model_sns:
        st[d[:8]].append(d)
for k in model_sns:   # no task for the unit itself: fall back to the tasks for its sub-system (SS-SS-XX)
    if k not in st:
        L = [d for d, (fo, _, _) in dm_info.items() if fo == 'MAINTENANCE_PROCEDURE' and d[:8] == k[:5] + '-XX']
        if L:
            st[k] = L
st = {k: tidy(sorted(v, key=order)) for k, v in st.items()}

need = {d for d, (fo, _, _) in dm_info.items() if fo == 'MAINTENANCE_PROCEDURE'}   # every task, so references inside a task open too
T = collections.defaultdict(dict)
for d in sorted(need):
    r = task(d)
    if r:
        T[d[:2]][d] = r
pt = {p: tidy(sorted(v, key=order)) for p, v in SP.items() if p in model_pns and len(v) <= 12}
ps = {p: [x for x in v if st.get(x)] for p, v in ps.items()}
ps = {p: v for p, v in ps.items() if v and len(v) <= 2}
H = {}
for L in list(ft.values()) + list(pt.values()) + list(st.values()):
    for d in L:
        H[d] = [dm_info[d][1], dm_info[d][0][0], 1 if d in T[d[:2]] else 0]
for f, v in fw.items():
    for dmc, info in v:
        H.setdefault(dmc, [dm_info[dmc][1] if dmc in dm_info else info, 'W', 0])

os.makedirs(os.path.join(HERE, '..', 'amm'), exist_ok=True)
index = {'v': 1, 'src': 'ATRnavX DQA7, 1 Jan 2025', 'pf': pn_fin, 'ps': ps, 'ft': ft, 'pt': pt, 'fw': fw, 'st': st, 'H': H}
head = '/* ISLAND ATR 72 manual links 1 : ATR licensed data, company use only. Source ATRnavX DQA7, 1 Jan 2025 */\n'
open(OUT, 'w').write(head + 'window.P3DX=Object.assign(window.P3DX||{},' + json.dumps(index, separators=(',', ':'), ensure_ascii=False) + ');\n')
tot = 0
for ch, v in T.items():
    js = head + 'P3DX.put(' + json.dumps(ch) + ',' + json.dumps(v, separators=(',', ':'), ensure_ascii=False) + ');\n'
    open(os.path.join(HERE, '..', 'amm', ch + '.js'), 'w').write(js)
    tot += len(js)
print('pn->sns', len(ps), 'spare pn->dm', len(pt), 'pn->fin', len(pn_fin), 'fin->dm', len(ft), 'fin->wiring', len(fw), 'units', len(st), 'tasks', sum(len(v) for v in T.values()),
      'index KB', os.path.getsize(OUT) // 1024, 'task files KB', tot // 1024, file=sys.stderr)
open(OUT, 'a').write(open(os.path.join(HERE, 'p3dx-ui.js')).read())
