"""Smart wiring engine: one ATR CSDB wiring sheet in, one netlist JSON out.

    python3 engine.py SHEET.SVG [--aircraft ATR72] [--out out.json] [--png out.png]

The JSON carries everything the viewer needs: components (FIN, description, panel, zone,
part numbers from the IPD), terminals, nets (wires, cables, off-sheet refs, geometry in
SVG units of the original sheet), devices for simulation, and ATR AFI cross-checks.
"""
import argparse, json, re, sqlite3, collections, os, sys
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sheet import Sheet
import netlist

DB = '/home/claude/atr/atr_manuals.sqlite'
ENGINE_VERSION = '0.1'


def _poly(path, scale, eps=1.2):
    pts = np.array([[x, y] for (y, x) in path], np.int32).reshape(-1, 1, 2)
    if len(pts) > 2:
        pts = cv2.approxPolyDP(pts, eps, False)
    return [[round(float(p[0][0]) / scale, 2), round(float(p[0][1]) / scale, 2)] for p in pts]


def ipd_lookup(db, fin, aircraft):
    rows = db.execute('select distinct pn, cage, ipd_ref, dmc, title from ipd where fin=? and aircraft=?',
                      (fin, aircraft)).fetchall()
    return [dict(pn=r[0], cage=r[1], ipd_ref=r[2], dmc=r[3], fig_title=r[4]) for r in rows]


def sheet_dms(db, icn):
    rows = db.execute("select dmc, folder, ata, info from dm where figures like ?", ('%' + icn + '%',)).fetchall()
    return [dict(dmc=r[0], folder=r[1], title=r[2], info=r[3]) for r in rows]


def pin_key(p):
    """ATR contactIdent '-A1' / 'B-7K' / '--' -> comparable pin name ('A1', '7K', '-')."""
    if p is None:
        return None
    p = p.strip()
    if p in ('--', '-'):
        return '-'
    if p in ('-+', '+'):
        return '+'
    return p.split('-')[-1] or None


def verify(R, db, aircraft):
    """Compare ATR's AFI pin-to-pin links with what the engine traced."""
    T, nets = R['terms'], {n['id']: n for n in R['nets']}
    by_fin = collections.defaultdict(list)
    for t in T:
        by_fin[t['fin']].append(t)
    fins = set(by_fin)
    out = []
    rows = db.execute('select distinct dmc, from_fin, from_base, from_pin, to_fin, to_base, to_pin from afi_link '
                      'where aircraft=?', (aircraft,)).fetchall()
    for dmc, ff, fb, fp, tf, tb, tp in rows:
        a_on, b_on = fb in fins, tb in fins
        if not (a_on or b_on):
            continue
        def match(base, pin):
            k = pin_key(pin)
            ts = [t for t in by_fin.get(base, []) if k and t['pin'] and t['pin'].upper() == k.upper()]
            return ts
        ta, tb_ = match(fb, fp), match(tb, tp)
        rec = dict(dmc=dmc, a=f"{fb}:{pin_key(fp) or '?'}", b=f"{tb}:{pin_key(tp) or '?'}", a_raw=f'{ff} {fp}', b_raw=f'{tf} {tp}')
        if fb == tb and a_on:
            # both ends on one connector: ATR is measuring through the equipment, not along a wire
            rec['status'] = 'through equipment'
        elif a_on and b_on:
            na = {t['net'] for t in ta}; nb = {t['net'] for t in tb_}
            if na & nb:
                rec['status'] = 'confirmed'
                for t in ta + tb_:
                    if t['net'] in na & nb:
                        t['conf'] = 'atr'
            elif na and nb:
                ra = set().union(*[set(nets[n]['refs']) for n in na]); rb = set().union(*[set(nets[n]['refs']) for n in nb])
                rec['status'] = 'via ' + ', '.join(sorted(ra & rb)) if ra & rb else 'different nets on this sheet'
                if ra & rb:
                    for t in ta + tb_:
                        t.setdefault('conf', 'atr-via-ref')
            else:
                rec['status'] = 'pin not found on sheet'
        else:
            mine = ta if a_on else tb_
            rec['status'] = 'continues off sheet' if mine else 'pin not found on sheet'
            for t in mine:
                t.setdefault('offsheet', []).append(rec['b'] if a_on else rec['a'])
        rec['nets'] = sorted({t['net'] for t in ta + tb_})
        out.append(rec)
    # an ATR link that names both ends of a drawn contact gives the contact's pin names
    for d in R['devices']:
        if d['kind'] != 'contact':
            continue
        for rec in out:
            if rec['a'].split(':')[0] == d['fin'] == rec['b'].split(':')[0]:
                d['pins_atr'] = [rec['a'].split(':')[1], rec['b'].split(':')[1]]
    return out


def continuation_words(R):
    """'BUSBAR-' written on the line above '28VDC,1' belongs to 1PP's description."""
    H, pitch = R['H'], R['pitch']
    for b in R['blocks']:
        L = b['lines'][0]
        if len(b['lines']) != 1 or not L['text'].endswith('-') or L['labels'][0]['kind'] != 'word':
            continue
        for c in R['comps']:
            if not c.get('label_ids'):
                continue
            labs = [l for l in R['labels'] if l['id'] in c['label_ids']]
            if any(abs(l['x'] - L['x']) <= 0.6 * pitch and 0 < l['y'] - L['y'] <= 1.6 * H for l in labs):
                c['desc'] = (L['text'] + ' ' + c['desc']).strip()
                c['label_ids'] = list(c['label_ids']) + [l['id'] for l in L['labels']]
                break


def run(path, aircraft='ATR72'):
    try:
        s = Sheet(path)
    except ValueError:                                      # no raster tiles: a vector (TechSVG) sheet
        import vector
        s = vector.VectorSheet(path)
    R = netlist.build(s)
    continuation_words(R)
    db = sqlite3.connect(DB)
    sc = s.scale
    for c in R['comps']:
        c['parts'] = ipd_lookup(db, c['fin'], aircraft)
        c['type'] = netlist.comp_type(c) if c['type'] == 'item' else c['type']
    checks = verify(R, db, aircraft)
    # contact pins named by ATR (3KG A1-A2): give the unnamed side its pin
    for d in R['devices']:
        if d['kind'] != 'contact' or not d.get('pins_atr'):
            continue
        p1, p2 = d['pins_atr']
        side = [[t for t in R['terms'] if t['comp'] == d['comp'] and t['net'] == nid] for nid in d['nets']]
        for a, b in ((0, 1), (1, 0)):
            known = {t['pin'] for t in side[a]}
            for pa, pb in ((p1, p2), (p2, p1)):
                if pa in known:
                    for t in side[b]:
                        if t['pin'] is None:
                            t['pin'] = pb; t['conf'] = 'atr'
    # shunt: pass-through between its '-' (in) and '+' (out) power terminals for the simulation
    netinfo = {n['id']: n for n in R['nets']}
    for c in R['comps']:
        if c['type'] != 'shunt':
            continue
        side = {}
        for pol in ('-', '+'):
            ns = [R['terms'][t]['net'] for t in c['terms'] if R['terms'][t]['pin'] == pol]
            if ns:
                side[pol] = max(ns, key=lambda n: len(netinfo[n]['wires']) + len(netinfo[n]['cables']) + len(netinfo[n]['terms']))
        if len(side) == 2:
            R['devices'].append(dict(id=len(R['devices']), kind='shunt', comp=c['id'], fin=c['fin'], nets=[side['-'], side['+']],
                                     normal='closed', conf='auto'))
    # sources for the simulation
    sources = []
    for c in R['comps']:
        if c['type'] == 'battery':
            plus = [R['terms'][t]['net'] for t in c['terms'] if R['terms'][t]['pin'] == '+']
            if plus:
                sources.append(dict(name=f"{c['fin']} {c['desc']}".strip(), fin=c['fin'], net=plus[0], kind='battery'))
        if c['type'] == 'busbar':
            ns = [R['terms'][t]['net'] for t in c['terms']]
            if ns and not any(s_['net'] == ns[0] for s_ in sources):     # 9PP sits on the battery net
                sources.append(dict(name=f"{c['fin']} {c['desc']}".strip(), fin=c['fin'], net=ns[0], kind='busbar'))
    grounds = sorted({R['terms'][t]['net'] for c in R['comps'] if c['type'] == 'ground' for t in c['terms']})

    labels_out = [dict(id=l['id'], text=l['text'], raw=l['raw'], kind=l['kind'], role=l.get('role'), conf=l['conf'],
                       fixed=l['fixed'], rot=l['rot'],
                       box=[round(l['x'] / sc, 2), round(l['y'] / sc, 2), round(l['w'] / sc, 2), round(l['h'] / sc, 2)])
                  for l in R['labels']]
    E = R['graph']['edges']
    dev_nets = {x for d in R['devices'] for x in d['nets']}
    nets_out = []
    for n in R['nets']:
        owners = {R['terms'][t]['comp'] for t in n['terms']}
        if not (n['wires'] or n['refs'] or n['busbars'] or n['cables'] or len(owners) >= 2 or n['id'] in dev_nets):
            continue                                    # pieces of a symbol inside one component
        nets_out.append(dict(id=n['id'], wires=n['wires'], cables=sorted(set(n['cables'])), refs=sorted(set(n['refs'])),
                             busbars=n['busbars'], terms=n['terms'], tags=n['tags'],
                             paths=[_poly(E[i]['path'], sc) for i in n['edges'] if E[i]['len'] >= 2]))
    useful = {n['id'] for n in nets_out}
    leader_tags = {ld['label'] for ld in R['leaders']}
    R['comps'] = [c for c in R['comps'] if not (c['fin'] in leader_tags and not c['terms'] and not c['parts'])]
    comps_out = []
    for c in R['comps']:
        bx = c['box']
        comps_out.append(dict(id=c['id'], fin=c['fin'], type=c['type'], desc=c['desc'], panel=c['panel'], zone=c['zone'],
                              rating=c.get('rating'), parts=c['parts'], terms=c['terms'],
                              label=[round(c['x'] / sc, 2), round(c['y'] / sc, 2), round((c['x1'] - c['x']) / sc, 2), round((c['y1'] - c['y']) / sc, 2)],
                              box=[round(bx['x'] / sc, 2), round(bx['y'] / sc, 2), round(bx['w'] / sc, 2), round(bx['h'] / sc, 2)] if bx else None,
                              conf='atr' if c['parts'] else 'auto'))
    ctype = {c['id']: c['type'] for c in R['comps']}
    for t in R['terms']:
        if ctype.get(t['comp']) in ('ground', 'busbar'):
            t['pin'] = None                             # no pins on a ground stud or a busbar
    # terminal strip positions: one unread position number among 1..n is the missing one
    for c in R['comps']:
        if c['type'] != 'terminal_block':
            continue
        ts = [R['terms'][t] for t in c['terms']]
        named = {t['pin'] for t in ts if t['pin'] and t['pin'].isdigit()}
        blanks = [t for t in ts if not t['pin']]
        if named and blanks:
            missing = set(map(str, range(1, max(map(int, named)) + 1))) - named
            if len(missing) == 1:
                for t in blanks:
                    t['pin'] = sorted(missing)[0]
    terms_out, seen = [], {}
    for t in R['terms']:                                # one terminal per component pin per net
        key = (t['comp'], t['pin'], t['net'])
        if key in seen:
            t2 = seen[key]
            t2['offsheet'] = sorted(set(t2['offsheet']) | set(t.get('offsheet', [])))
            if t.get('conf') == 'atr':
                t2['conf'] = 'atr'
            continue
        rec = dict(id=t['id'], comp=t['comp'], fin=t['fin'], pin=t['pin'], net=t['net'] if t['net'] in useful else None,
                   at=[round(t['x'] / sc, 2), round(t['y'] / sc, 2)], conf=t.get('conf', 'auto'),
                   offsheet=sorted(set(t.get('offsheet', []))))
        seen[key] = rec; terms_out.append(rec)
    keep = {t['id'] for t in terms_out}
    for n in nets_out:
        n['terms'] = [t for t in n['terms'] if t in keep]
    for c in comps_out:
        c['terms'] = [t for t in c['terms'] if t in keep]
    dev_out = []
    for d in R['devices']:
        dd = dict(id=d['id'], kind=d['kind'], fin=d['fin'], comp=d['comp'], nets=d['nets'], normal=d['normal'],
                  rating=d.get('rating'), pins=d.get('pins_atr') or d.get('pins'), conf=d['conf'])
        if d.get('at'):
            dd['at'] = [round(d['at'][0] / sc, 2), round(d['at'][1] / sc, 2)]
        dev_out.append(dd)
    import redraw
    _out = dict(components=comps_out, terminals=terms_out, nets=nets_out, devices=dev_out, sources=sources, grounds=grounds)
    redraw_model = redraw.build(R, _out)
    prefix = None
    words = ' '.join(l['text'] for l in sorted(R['labels'], key=lambda l: (round(l['y'] / R['H']), l['x'])) if l['rot'] == 0)
    m = re.search(r'PREFIX ALL WIRE IDENTIFICATION WITH ATA (\d{4})', words)
    if m:
        prefix = m.group(1)
    g = re.search(r'ALL WIRES ARE (\w+) GAUGE', words)
    # panel boundaries (e.g. 123VU C/B panel): what sits inside, by designator position
    panels = []
    for b in R['graph']['boxes']:
        if b['kind'] != 'boundary':
            continue
        x0, y0, x1, y1 = b['x'] / sc, b['y'] / sc, (b['x'] + b['w']) / sc, (b['y'] + b['h']) / sc
        name = next((c for c in comps_out if c['type'] == 'panel' and x0 - 5 <= c['label'][0] <= x0 + 60 and y1 - 5 <= c['label'][1] <= y1 + 25), None)
        inside = [c['id'] for c in comps_out if c['type'] != 'panel' and x0 <= c['label'][0] <= x1 and y0 <= c['label'][1] <= y1]
        panels.append(dict(box=[round(x0, 2), round(y0, 2), round(x1 - x0, 2), round(y1 - y0, 2)],
                           panel=name['fin'] if name else None, title=(name['fin'] + ' ' + name['desc']) if name else 'Panel',
                           zone=name['zone'] if name else None, comps=inside))
    return dict(
        engine=ENGINE_VERSION, aircraft=aircraft, icn=s.icn, viewbox=s.viewbox, panels=panels,
        size_px=list(s.size), scale=sc, data_modules=sheet_dms(db, s.icn),
        wire_prefix=prefix, default_gauge=g.group(1) if g else None,
        components=comps_out, terminals=terms_out, nets=nets_out, devices=dev_out,
        sources=sources, grounds=grounds, atr_checks=checks, labels=labels_out, redraw=redraw_model,
        stats=dict(labels=len(R['labels']), fixed_labels=sum(l['fixed'] for l in R['labels']),
                   nets=len(nets_out), components=len(comps_out), terminals=len(terms_out), devices=len(dev_out),
                   crossings=len(R['crossings']))), s


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('svg'); ap.add_argument('--aircraft', default='ATR72')
    ap.add_argument('--out'); ap.add_argument('--png')
    a = ap.parse_args()
    data, s = run(a.svg, a.aircraft)
    out = a.out or os.path.splitext(os.path.basename(a.svg))[0] + '.json'
    json.dump(data, open(out, 'w'), indent=1)
    if a.png:
        im = s.image.convert('1')
        im.save(a.png, optimize=True)
    print(json.dumps(data['stats']), '->', out)
