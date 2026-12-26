"""Netlist: join the line graph and the labels into wires, terminals, components and devices.

Confidence levels written on every item:
  auto      - read from the drawing by the engine
  atr       - confirmed by ATR data (IPD FIN, AFI pin-to-pin links)        (filled by verify.py)
  engineer  - confirmed by an engineer in the viewer                        (filled by the viewer)
"""
import collections, re
import numpy as np
import glyphs, text, lines


class UF:
    def __init__(self, n):
        self.p = list(range(n))
    def find(self, i):
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]; i = self.p[i]
        return i
    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def _box_of(l):
    return l['x'], l['y'], l['x'] + l['w'], l['y'] + l['h']


def comp_type(c):
    d = (c.get('desc') or '') + ' ' + (c.get('title') or '')
    fin = c['fin']
    if re.search(r'BATTERY|\bBAT\b-?$', d) and 'CNTOR' not in d and 'SHUNT' not in d:
        return 'battery'
    if 'SHUNT' in d:
        return 'shunt'
    if re.search(r'CNTOR|CONTACTOR', d):
        return 'contactor'
    if re.search(r'\bRLY\b|RELAY', d):
        return 'relay'
    if 'BUSBAR' in d or fin.endswith('PP'):
        return 'busbar'
    if re.match(r'^\d{3}VT$', fin):
        return 'terminal_block'
    if re.match(r'^\d{3}VN$', fin) or re.match(r'^DC\d', fin):
        return 'ground'
    if re.match(r'^\d{3}VU$', fin):
        return 'panel'
    if re.search(r'C/B|CIRCUIT BREAKER', d):
        return 'cb'
    return 'item'


def build(sheet):
    pitch = glyphs.PITCH_UNITS * sheet.scale
    H = glyphs.CHAR_H_UNITS * sheet.scale
    labels, lab = text.read_labels(sheet)
    tlines, tblocks = text.blocks(labels, sheet.scale)
    g = lines.build(sheet, labels, lab, pitch)
    E, Nd = g['edges'], g['nodes']

    # ---------------------------------------------------------------- components from label blocks
    comps = []
    for b in tblocks:
        first = b['lines'][0]['labels'][0]
        r = text.describe_block(b)
        if r is None and first['kind'] == 'ground':             # "DC2 / 930VN / 213"
            r = dict(fin=first['text'], desc='GROUND', panel=None, zone=None)
            for l in [l for L in b['lines'] for l in L['labels']][1:]:
                if l['kind'] == 'panel': r['panel'] = l['text']
                elif l['kind'] == 'number': r['zone'] = l['text']
        if r:
            r.update(id=len(comps), x=b['x'], y=b['y'], x1=b['x1'], y1=b['y1'], box=None, rot=0, terms=[],
                     label_ids=[l['id'] for L in b['lines'] for l in L['labels']],
                     fbox=(first['x'], first['y'], first['x'] + first['w'], first['y'] + first['h']))
            comps.append(r)
    for l in labels:                                   # rotated FIN alone (e.g. 9PP along a busbar)
        if l['rot'] and l['kind'] == 'fin':
            comps.append(dict(id=len(comps), fin=l['text'], desc='', panel=None, zone=None, x=l['x'], y=l['y'],
                              x1=l['x'] + l['w'], y1=l['y'] + l['h'], box=None, rot=l['rot'], terms=[], label_ids=[l['id']],
                              fbox=(l['x'], l['y'], l['x'] + l['w'], l['y'] + l['h'])))
    boxes = [b for b in g['boxes'] if b['kind'] == 'box']
    for bx in boxes:
        best = None
        for c in comps:
            if c['box'] is not None:
                continue
            if bx['x'] - pitch <= c['x'] <= bx['x'] + bx['w'] and bx['y'] + bx['h'] - 6 <= c['y'] <= bx['y'] + bx['h'] + 1.3 * H:
                d = c['y'] - (bx['y'] + bx['h'])
                if best is None or d < best[0]:
                    best = (d, c)
        if best:
            best[1]['box'] = bx; bx['comp'] = best[1]['id']
    for bx in g['boxes']:
        if bx['kind'] == 'shell' and 'comp' in g['boxes'][bx['host']]:
            bx['comp'] = g['boxes'][bx['host']]['comp']
    for c in comps:
        c['type'] = comp_type(c)
        c['shells'] = [b for b in g['boxes'] if b['kind'] == 'shell' and b.get('comp') == c['id']]

    def inside(bx, x, y, m=0):
        return bx['x'] - m <= x <= bx['x'] + bx['w'] + m and bx['y'] - m <= y <= bx['y'] + bx['h'] + m

    # ---------------------------------------------------------------- devices drawn as symbols
    devices = []
    body_edges = set()
    # (a) circuit breakers: two rings side by side just above a designator block with a rating
    rings = [n for n in Nd if n['ring'] and n['ring']['kind'] == 'ring']
    for c in comps:
        if c['box'] is not None or c['type'] not in ('item', 'cb'):
            continue
        above = [n for n in rings if c['x'] - 2 * pitch <= n['x'] <= c['x1'] + pitch and 0.3 * H <= c['y'] - n['y'] <= 2.4 * H]
        above.sort(key=lambda n: n['x'])
        if len(above) < 2:
            continue
        r1, r2 = above[0], above[1]
        if abs(r1['y'] - r2['y']) > 6 or not (1.0 * pitch <= r2['x'] - r1['x'] <= 4 * pitch):
            continue
        rating = [l for l in labels if l['kind'] == 'number' and r1['x'] - pitch <= l['x'] <= r2['x'] + pitch
                  and r1['y'] <= l['y'] <= c['y']]
        c['type'] = 'cb'
        c['rating'] = (rating[0]['text'] + 'A') if rating else None
        if rating:
            c['label_ids'].append(rating[0]['id'])
        x0, x1, ytop = r1['x'] - 3, r2['x'] + 3, r1['y'] - 1.6 * H
        for e in E:                                    # the arc and push-button between the two rings
            ys = [q[0] for q in e['path']]; xs = [q[1] for q in e['path']]
            if min(xs) >= x0 and max(xs) <= x1 and min(ys) >= ytop and max(ys) <= r1['y'] + 4:
                body_edges.add(e['id'])
        devices.append(dict(id=len(devices), kind='cb', comp=c['id'], fin=c['fin'], nodes=[r1['id'], r2['id']],
                            normal='closed', rating=c.get('rating'), conf='auto'))
    # ---------------------------------------------------------------- leaders
    # a line from a label that ends in an arrowhead on a wire (2GB on this sheet) is a note, not a conductor
    leaders = []
    at = collections.defaultdict(list)
    for e in E:
        if not e.get('frame') and e['id'] not in body_edges:
            at[e['a']].append(e['id']); at[e['b']].append(e['id'])
    def other(e, nid):
        return e['b'] if e['a'] == nid else e['a']
    for tri in g['tris']:
        cand = [nd for nd in Nd if len(at[nd['id']]) == 3 and np.hypot(nd['x'] - tri['x'], nd['y'] - tri['y']) <= 16]
        if not cand:
            continue
        nd = cand[0]
        def tip(eid):
            e = E[eid]; path = e['path'] if e['a'] == nd['id'] else e['path'][::-1]
            y, x = path[min(12, len(path) - 1)]
            return np.hypot(x - tri['x'], y - tri['y'])
        eid = min(at[nd['id']], key=tip)
        rest = [i for i in at[nd['id']] if i != eid]           # the wire: straight through the T
        if len(rest) != 2:                                      # a loop edge counted twice at this node
            continue
        if np.dot(lines.direction(E[rest[0]], nd['id'], Nd), lines.direction(E[rest[1]], nd['id'], Nd)) > -0.8:
            continue
        chain, cur, node = [eid], eid, other(E[eid], nd['id'])
        while len(at[node]) == 4 and not Nd[node]['dot']:         # straight on through a plain crossing
            d0 = lines.direction(E[cur], node, Nd)
            nxt = [i for i in at[node] if i != cur and np.dot(lines.direction(E[i], node, Nd), d0) < -0.8]
            if not nxt:
                break
            cur = nxt[0]; chain.append(cur); node = other(E[cur], node)
        if len(at[node]) != 1 or sum(E[i]['len'] for i in chain) < 1.5 * pitch:
            continue
        end = Nd[node]
        tag = min((l for l in labels if l['kind'] in ('fin', 'word') and l.get('role') is None and any(ch.isalnum() for ch in l['text'])),
                  key=lambda l: np.hypot(l['x'] + l['w'] / 2 - end['x'], l['y'] + l['h'] / 2 - end['y']), default=None)
        if tag is None or np.hypot(tag['x'] + tag['w'] / 2 - end['x'], tag['y'] + tag['h'] / 2 - end['y']) > 2.5 * pitch:
            continue
        for i in chain:
            body_edges.add(i)
        tag['role'] = 'leader'
        leaders.append(dict(label=tag['text'], label_id=tag['id'], node=nd['id'], x=nd['x'], y=nd['y'], edges=chain))

    # ---------------------------------------------------------------- base connectivity
    for e in E:
        if e['id'] in body_edges:
            e['frame'] = True                          # excluded like the panel frame
    nets0, crossings = lines.connectivity(g)
    uf = UF(len(E))
    for net in nets0:
        for i in net[1:]:
            uf.union(net[0], i)
    deg = collections.Counter()
    for e in E:
        if e.get('frame'):
            continue
        deg[e['a']] += 1; deg[e['b']] += 1
    ends = []
    for e in E:
        if e.get('frame'):
            continue
        for side in ('a', 'b'):
            n = Nd[e[side]]
            if deg[e[side]] == 1:
                ends.append(dict(edge=e['id'], node=n['id'], x=n['x'], y=n['y'],
                                 dir=lines.direction(e, n['id'], Nd), used=None))

    def near_end(x, y, rx, ry, want=None):
        best = None
        for p in ends:
            if p['used'] is not None:
                continue
            dx, dy = p['x'] - x, p['y'] - y
            if abs(dx) <= rx and abs(dy) <= ry:
                if want is not None and np.dot(p['dir'], want) < 0.7:
                    continue
                d = abs(dx) + abs(dy)
                if best is None or d < best[0]:
                    best = (d, p)
        return best[1] if best else None

    # inline labels: a wire number or cable written in a gap of the line joins both sides
    for l in labels:
        if l['rot'] != 0 or l['kind'] not in ('number', 'cable', 'bus_name'):
            continue
        x0, y0, x1, y1 = _box_of(l); cy = (y0 + y1) / 2
        left = near_end(x0 - 0.55 * pitch, cy, 0.75 * pitch, 0.35 * H, want=np.array([0., -1.]))
        right = near_end(x1 + 0.55 * pitch, cy, 0.75 * pitch, 0.35 * H, want=np.array([0., 1.]))
        if left and right:
            uf.union(left['edge'], right['edge'])
            l['role'] = 'wire' if l['kind'] == 'number' else 'cable'
            l['edges'] = [left['edge'], right['edge']]
            left['used'] = right['used'] = ('label', l['id'])
    # off-sheet references at line ends
    for l in labels:
        if l['kind'] != 'ata_ref':
            continue
        x0, y0, x1, y1 = _box_of(l)
        if l['rot'] == 0:
            cy = (y0 + y1) / 2
            cand = [near_end(x0 - 0.5 * pitch, cy, 0.8 * pitch, 0.45 * H), near_end(x1 + 0.5 * pitch, cy, 0.8 * pitch, 0.45 * H)]
        else:
            cx = (x0 + x1) / 2
            cand = [near_end(cx, y0 - 0.5 * pitch, 0.45 * H, 0.8 * pitch), near_end(cx, y1 + 0.5 * pitch, 0.45 * H, 0.8 * pitch)]
        cand = [c for c in cand if c]
        if cand:
            p = min(cand, key=lambda c: abs(c['x'] - (x0 + x1) / 2) + abs(c['y'] - (y0 + y1) / 2))
            l['role'] = 'ref'; l['edges'] = [p['edge']]
            p['used'] = ('ref', l['id'])

    # ---------------------------------------------------------------- terminals
    used_pin_labels = {i for c in comps for i in c['label_ids']}
    pinlabels = [l for l in labels if l['rot'] == 0 and l.get('role') is None and l['id'] not in used_pin_labels
                 and (l['kind'] == 'pin' or (l['kind'] == 'number' and len(l['text']) <= 2))]

    def nearest_pin(x, y, r, bx=None):
        best = None
        for l in pinlabels:
            cx, cy = l['x'] + l['w'] / 2, l['y'] + l['h'] / 2
            d = np.hypot(cx - x, cy - y)
            if bx is not None and not inside(bx, cx, cy):
                d += 0.6 * pitch                          # prefer the pin name written inside the box
            if d <= r and (best is None or d < best[0]):
                best = (d, l)
        return best[1] if best else None

    terms = []
    def add_term(c, edge, x, y, ring, pinlabel):
        t = dict(id=len(terms), comp=c['id'], fin=c['fin'], pin=pinlabel['text'] if pinlabel else None,
                 pin_label=pinlabel['id'] if pinlabel else None, edge=edge, x=float(x), y=float(y), ring=bool(ring))
        terms.append(t); c['terms'].append(t['id'])
        return t

    # (1) box edges: a conductor node just outside an outline is a terminal; join it to an
    #     element end just inside (the outline itself was cut out of the conductor layer)
    edges_at = collections.defaultdict(list)
    for e in E:
        if not e.get('frame'):
            edges_at[e['a']].append(e['id']); edges_at[e['b']].append(e['id'])
    for c in comps:
      for bx in ([c['box']] if c['box'] else []) + c['shells']:
        others = [b for b in ([c['box']] if c['box'] else []) + c['shells'] if b is not bx]
        inner = [p for p in ends if p['used'] is None and inside(bx, p['x'], p['y']) and not inside(bx, p['x'], p['y'], -9)]
        for n in Nd:
            if not edges_at[n['id']] or n['ring'] or inside(bx, n['x'], n['y']) or not inside(bx, n['x'], n['y'], 9):
                continue
            if any(inside(o, n['x'], n['y']) for o in others):
                continue
            p = next((p for p in ends if p['node'] == n['id']), None)
            if p is not None and p['used'] is not None:
                continue
            q = min(inner, key=lambda q: np.hypot(q['x'] - n['x'], q['y'] - n['y']), default=None)
            if q is not None and np.hypot(q['x'] - n['x'], q['y'] - n['y']) <= 14:
                uf.union(edges_at[n['id']][0], q['edge']); q['used'] = ('term', c['id'])
            add_term(c, edges_at[n['id']][0], n['x'], n['y'], False, nearest_pin(n['x'], n['y'], 2.4 * pitch, bx))
            if p is not None:
                p['used'] = ('term', c['id'])
    # (2) rings: terminals of the box they sit on, or of the symbol whose designator is below them
    for n in Nd:
        if not n['ring']:
            continue
        es = [e['id'] for e in E if (e['a'] == n['id'] or e['b'] == n['id']) and not e.get('frame')]
        if not es:
            continue
        c = next((c for c in comps if c['box'] and inside(c['box'], n['x'], n['y'], 6)), None) or \
            next((c for c in comps if any(inside(b, n['x'], n['y'], 6) for b in c['shells'])), None)
        if c is None:
            cand = [c for c in comps if not c['box'] and c['x'] - 2 * pitch <= n['x'] <= c['x1'] + 2 * pitch and -0.6 * H <= c['y'] - n['y'] <= 3.2 * H]
            cand += [c for c in comps if not c['box'] and 0 <= c['x'] - n['x'] <= 3 * pitch and c['y'] - 0.5 * H <= n['y'] <= c['y1'] + 0.5 * H]
            c = min(cand, key=lambda c: abs(c['y'] - n['y']) + abs(c['x'] - n['x']), default=None)
        if c is None:
            continue
        add_term(c, es[0], n['x'], n['y'], True, nearest_pin(n['x'], n['y'], (2.2 if c['box'] else 1.6) * pitch, c['box']))
        n['term'] = terms[-1]['id']

    # busbars: chains of thick edges; ATR writes the busbar FIN just below the bar's end
    #          (or along it, rotated)
    thick = [e for e in E if e['thick'] and not e.get('frame')]
    tuf = UF(len(E))
    by_node = collections.defaultdict(list)
    for e in thick:
        by_node[e['a']].append(e['id']); by_node[e['b']].append(e['id'])
    for es in by_node.values():
        for i in es[1:]:
            tuf.union(es[0], i)
    chains = collections.defaultdict(list)
    for e in thick:
        chains[tuf.find(e['id'])].append(e['id'])
    for ch in chains.values():
        pts = np.array([q for i in ch for q in E[i]['path']])
        if len(pts) < 2 * pitch:
            continue
        ys, xs = pts[:, 0], pts[:, 1]
        best = None
        for c in comps:
            if c['type'] != 'busbar':
                continue
            fx0, fy0, fx1, fy1 = c['fbox']
            if c['rot']:
                dx = max(0, fx0 - xs.max(), xs.min() - fx1)
                dy = max(0, fy0 - ys.max(), ys.min() - fy1)
                d = dx + dy
            else:
                yb = ys.max(); xb = xs[ys.argmax()]
                if fy0 < yb - 6:
                    continue
                d = (fy0 - yb) + max(0, fx0 - xb, xb - fx1)
            if d < 4 * pitch and (best is None or d < best[0]):
                best = (d, c)
        if best:
            for i in ch:
                E[i]['busbar'] = best[1]['fin']
            i = max(ch, key=lambda i: E[i]['len'])
            add_term(best[1], i, float(xs.mean()), float(ys.mean()), False, None)

    # contacts drawn inside a contactor/relay box: two element ends facing each other on one line,
    # each side already joined to an outside terminal of the same component (NO contact, shown open)
    term_roots = collections.defaultdict(set)
    for t in terms:
        term_roots[t['comp']].add(uf.find(t['edge']))
    for c in comps:
        if not c['box'] or c['type'] not in ('contactor', 'relay', 'item'):
            continue
        bx = c['box']
        inner = [p for p in ends if p['used'] is None and inside(bx, p['x'], p['y'], -2)]
        found = set()
        for p in inner:
            for q in inner:
                if q['x'] <= p['x'] or abs(q['y'] - p['y']) > 10 or not (0.3 * pitch <= q['x'] - p['x'] <= 3.5 * pitch):
                    continue
                rp, rq = uf.find(p['edge']), uf.find(q['edge'])
                if rp == rq or rp not in term_roots[c['id']] or rq not in term_roots[c['id']]:
                    continue
                key = tuple(sorted((rp, rq)))
                if key in found:
                    continue
                found.add(key)
                devices.append(dict(id=len(devices), kind='contact', comp=c['id'], fin=c['fin'], edges=[p['edge'], q['edge']],
                                    normal='open', conf='auto', at=(float((p['x'] + q['x']) / 2), float(p['y']))))
                if c['type'] == 'item':
                    c['type'] = 'contactor'

    # devices -> the nets on each side
    for d in devices:
        if d['kind'] == 'cb':
            sides = []
            for nid in d['nodes']:
                es = [e['id'] for e in E if (e['a'] == nid or e['b'] == nid) and not e.get('frame')]
                sides.append(es[0] if es else None)
            d['edges'] = sides
            d['pins'] = [terms[Nd[nid]['term']]['pin'] if 'term' in Nd[nid] else None for nid in d['nodes']]

    # ---------------------------------------------------------------- nets
    roots = {}
    def net_of(edge):
        r = uf.find(edge)
        if r not in roots:
            roots[r] = dict(id=len(roots), edges=[], wires=[], cables=[], refs=[], terms=[], busbars=set())
        return roots[r]
    for e in E:
        if e.get('frame'):
            continue
        n = net_of(e['id']); n['edges'].append(e['id'])
        if e.get('busbar'):
            n['busbars'].add(e['busbar'])
    for l in labels:
        if l.get('role') == 'wire':
            net_of(l['edges'][0])['wires'].append(l['text'])
        elif l.get('role') == 'cable':
            net_of(l['edges'][0])['cables'].append(l['text'])
        elif l.get('role') == 'ref':
            net_of(l['edges'][0])['refs'].append(l['text'])
    for t in terms:
        net_of(t['edge'])['terms'].append(t['id']); t['net'] = net_of(t['edge'])['id']
    for ld in leaders:                                  # the wire the arrow points at carries the tag
        es = [e['id'] for e in E if (e['a'] == ld['node'] or e['b'] == ld['node']) and not e.get('frame')]
        if es:
            net_of(es[0]).setdefault('tags', []).append(ld['label'])
    for d in devices:
        d['nets'] = [net_of(e)['id'] if e is not None else None for e in d['edges']]
    nets = []
    for n in roots.values():
        n['length'] = int(sum(E[i]['len'] for i in n['edges']))
        n['busbars'] = sorted(n['busbars'])
        n['tags'] = n.get('tags', [])
        n['useful'] = bool(n['wires'] or n['refs'] or n['terms'] or n['busbars'])
        nets.append(n)
    return dict(sheet=sheet, labels=labels, blocks=tblocks, graph=g, comps=comps, terms=terms, nets=nets,
                devices=devices, crossings=crossings, leaders=leaders, pieces=nets0, net_of_edge={e['id']: net_of(e['id'])['id'] for e in E if not e.get('frame')},
                pitch=pitch, H=H)


def summary(R):
    T = R['terms']
    out = []
    for n in sorted(R['nets'], key=lambda n: -n['length']):
        if not n['useful']:
            continue
        ts = sorted({f"{T[t]['fin']}{':' + T[t]['pin'] if T[t]['pin'] else ''}" for t in n['terms']})
        out.append(f"net {n['id']:>3}  wires {','.join(n['wires']) or '-':<24} cable {','.join(sorted(set(n['cables']))) or '-':<7}"
                   f" bus {','.join(n['busbars']) or '-':<8} terms {' '.join(ts) or '-':<40} refs {' '.join(sorted(set(n['refs']))) or '-'}")
    for d in R['devices']:
        out.append(f"device {d['kind']:<8} {d['fin']:<6} nets {d['nets']} normal {d['normal']} {d.get('rating') or ''}")
    return '\n'.join(out)
