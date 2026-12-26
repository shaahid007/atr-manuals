"""Redraw model: the traced sheet as a clean graph of components, ports and wires, ready for ELK layout.

Also produces the wire list (from -> to for every wire), which ATR does not publish as data.

Wire pieces (stretches of line between gaps) are joined through the wire numbers written in the
gaps. A piece that only passes a wire through disappears into the wire; a piece where three or more
things meet becomes a junction, or the stud/busbar they all land on.
"""
import collections, re

SIDE_RULE = {'cb': None, 'busbar': 'EAST', 'ground': 'WEST'}


def build(R, out):
    T_keep = {(t['comp'], t['pin'], t['net']): t['id'] for t in out['terminals']}
    useful = {n['id'] for n in out['nets']}
    comps = {c['id']: c for c in out['components']}
    raw_terms = R['terms']
    labels = {l['id']: l for l in R['labels']}
    piece_of = {}
    for pi, piece in enumerate(R['pieces']):
        for e in piece:
            piece_of[e] = pi
    net_of_piece = {pi: R['net_of_edge'].get(piece[0]) for pi, piece in enumerate(R['pieces'])}

    import heapq
    def piece_dist(pi):
        """Distances along the drawn line, within one piece, from an edge to every other edge."""
        es = R['pieces'][pi]
        at = collections.defaultdict(list)
        for i in es:
            at[E[i]['a']].append(i); at[E[i]['b']].append(i)
        def run(start):
            best = {start: 0}
            h = [(0, start)]
            while h:
                d, i = heapq.heappop(h)
                if d > best.get(i, 1e18):
                    continue
                for n in (E[i]['a'], E[i]['b']):
                    for j in at[n]:
                        nd = d + E[j]['len']
                        if nd < best.get(j, 1e18):
                            best[j] = nd; heapq.heappush(h, (nd, j))
            return best
        return run

    # ---- multigraph: P(piece) - T(port) / R(ref);  P - P through a wire label
    adj = collections.defaultdict(list)          # vertex -> list of edge ids
    edges = {}
    sc = R['sheet'].scale
    E = R['graph']['edges']
    def add_edge(u, v, labs, net, pos=None, raw=None):
        eid = max(edges, default=-1) + 1
        edges[eid] = dict(u=u, v=v, labels=list(labs), net=net, pos=pos, raw=raw)
        adj[u].append(eid); adj[v].append(eid)
    def lab_pos(l):
        return ((l['x'] + l['w'] / 2) / sc, (l['y'] + l['h'] / 2) / sc)
    seen = set()
    for t in raw_terms:
        tid = T_keep.get((t['comp'], t['pin'], t['net']))
        p = piece_of.get(t['edge'])
        if tid is None or p is None or t['net'] not in useful:
            continue
        if comps.get(t['comp'], {}).get('type') == 'panel':
            continue
        if (p, tid) in seen:
            continue
        seen.add((p, tid)); add_edge(('P', p), ('T', tid), [], net_of_piece[p], pos=(t['x'] / sc, t['y'] / sc), raw={p: t['edge']})
    for l in R['labels']:
        if l.get('role') == 'ref':
            p = piece_of.get(l['edges'][0])
            if p is not None:
                add_edge(('P', p), ('R', l['id']), [], net_of_piece[p], pos=lab_pos(l), raw={p: l['edges'][0]})
        elif l.get('role') in ('wire', 'cable'):
            a, b = (piece_of.get(x) for x in l['edges'])
            if a is not None and b is not None and a != b:
                add_edge(('P', a), ('P', b), [(l['role'], l['text'])], net_of_piece[a], pos=lab_pos(l), raw={a: l['edges'][0], b: l['edges'][1]})

    def other(eid, x):
        e = edges[eid]
        return e['v'] if e['u'] == x else e['u']

    def drop(eid):
        e = edges.pop(eid)
        adj[e['u']].remove(eid); adj[e['v']].remove(eid)
        return e

    # ---- simplify until stable
    changed = True
    while changed:
        changed = False
        for x in list(adj):
            if x[0] != 'P' or x not in adj:
                continue
            es = list(adj[x])
            if len(es) == 0:
                del adj[x]; changed = True
            elif len(es) == 1 and not edges[es[0]]['labels']:
                drop(es[0]); del adj[x]; changed = True                 # dangling stub
            elif len(es) == 2:                                          # pass-through: merge the two
                e1, e2 = drop(es[0]), drop(es[1])
                a = e1['u'] if e1['v'] == x else e1['v']
                b = e2['u'] if e2['v'] == x else e2['v']
                if a != b:
                    raw = {k: v for k, v in list((e1['raw'] or {}).items()) + list((e2['raw'] or {}).items()) if k != x[1]}
                    add_edge(a, b, e1['labels'] + e2['labels'], e1['net'] if e1['net'] is not None else e2['net'], e1['pos'] or e2['pos'], raw)
                del adj[x]; changed = True
            elif len(es) >= 3:                                          # junction: land on a stud/busbar if there is one
                ports = [other(i, x) for i in es if other(i, x)[0] == 'T' and not edges[i]['labels']]
                owners = {out_term(out, p[1])['comp'] for p in ports}
                if len(ports) >= 2 and len(owners) == 1:
                    # several pins of one item in one piece: an unnamed edge point is the same terminal as a
                    # named pin; on a terminal strip each wire lands on its nearest position (strapped positions)
                    named = [p for p in ports if out_term(out, p[1])['pin']]
                    for i in list(es):
                        y = other(i, x)
                        if y in ports and y not in named and named and comps[next(iter(owners))]['type'] != 'terminal_block':
                            drop(i); changed = True
                    es = list(adj[x]); ports = [other(i, x) for i in es if other(i, x)[0] == 'T' and not edges[i]['labels']]
                    if comps[next(iter(owners))]['type'] == 'terminal_block' and len(ports) >= 2:
                        ppos = {p: edges[i]['pos'] for i in es for p in [other(i, x)] if p in ports}
                        pedge = {p: (edges[i]['raw'] or {}).get(x[1]) for i in es for p in [other(i, x)] if p in ports}
                        dist_from = piece_dist(x[1])
                        for i in list(es):
                            y = other(i, x)
                            if y in ports:
                                continue
                            e = drop(i)
                            start = (e['raw'] or {}).get(x[1])
                            d = dist_from(start) if start is not None else {}
                            near = min(ports, key=lambda p: d.get(pedge[p], 1e9))
                            add_edge(near, y, e['labels'], e['net'], e['pos'], e['raw'])
                        ports.sort(key=lambda p: ppos[p][1] if ppos[p] else 0)
                        for a_, b_ in zip(ports, ports[1:]):
                            add_edge(a_, b_, [('strap', 'shorting link')], net_of_piece[x[1]])
                        for i in list(adj[x]):
                            drop(i)
                        del adj[x]; changed = True
                        continue
                bus = [p for p in ports if comps[out_term(out, p[1])['comp']]['type'] == 'busbar']
                hub = bus[0] if bus else (ports[0] if len(ports) == 1 else None)
                if hub is None:
                    continue
                for i in list(es):
                    e = drop(i)
                    y = e['u'] if e['v'] == x else e['v']
                    if y != hub:
                        add_edge(hub, y, e['labels'], e['net'], e['pos'])
                del adj[x]; changed = True

    # ---- ranks (power flows from sources) for edge direction
    port_net = {t['id']: t['net'] for t in out['terminals']}
    src_ports = set()
    for s in out['sources']:
        for t in out['terminals']:
            if t['net'] == s['net'] and t['fin'] == s['fin']:
                src_ports.add(('T', t['id']))
    inner = collections.defaultdict(set)                            # device links inside a component
    for d in out['devices']:
        ps = [('T', t['id']) for t in out['terminals'] if t['comp'] == d['comp'] and t['net'] in d['nets']]
        for a in ps:
            for b in ps:
                if a != b and port_net[a[1]] != port_net[b[1]]:
                    inner[a].add(b)
    rank = {p: 0 for p in src_ports}
    q = list(src_ports)
    while q:
        x = q.pop(0)
        nxt = [other(i, x) for i in adj.get(x, [])] + list(inner.get(x, ()))
        for y in nxt:
            if y not in rank:
                rank[y] = rank[x] + 1; q.append(y)

    # ---- output graph
    def port_side(t, c):
        if c['type'] == 'cb':
            return 'WEST' if t['pin'] in ('1', None) else 'EAST'
        if c['type'] in SIDE_RULE and SIDE_RULE[c['type']]:
            return SIDE_RULE[c['type']]
        if c['box']:
            x, y = t['at']; bx, by, bw, bh = c['box']
            d = {'WEST': abs(x - bx), 'EAST': abs(x - bx - bw), 'NORTH': abs(y - by), 'SOUTH': abs(y - by - bh)}
            return min(d, key=d.get)
        return 'WEST'

    used_ports = {x for e in edges.values() for x in (e['u'], e['v']) if x[0] == 'T'}
    for d in out['devices']:                          # both sides of a contact/breaker, wired here or not
        for t in out['terminals']:
            if t['comp'] == d['comp'] and t['net'] in d['nets'] and t['net'] is not None:
                used_ports.add(('T', t['id']))
    nodes, ports = {}, {}
    for x in used_ports:
        t = out_term(out, x[1]); c = comps[t['comp']]
        nodes.setdefault(('C', c['id']), dict(id=f"c{c['id']}", kind=c['type'], fin=c['fin'], desc=c['desc'], comp=c['id'],
                                              rating=c.get('rating'), ports=[]))
        side = port_side(t, c)
        ports[x] = dict(id=f"t{t['id']}", pin=t['pin'], side=side, term=t['id'], net=t['net'])
    # pass-through blocks (terminal strips): a port with wires both in and out gets a twin on the far side
    final_edges = []
    for eid, e in edges.items():
        u, v = e['u'], e['v']
        if rank.get(u, 99) > rank.get(v, 99):
            u, v = v, u
        final_edges.append(dict(id=f"e{eid}", src=u, dst=v, labels=e['labels'], net=e['net']))
    for e in final_edges:
        for end, want in (('src', 'EAST'), ('dst', 'WEST')):
            x = e[end]
            if x[0] == 'T' and comps[out_term(out, x[1])['comp']]['type'] == 'terminal_block':
                p = ports[x]
                if p['side'] != want:
                    twin = ('T2', x[1], want)
                    if twin not in ports:
                        ports[twin] = dict(p, id=p['id'] + want[0].lower(), side=want)
                        t = out_term(out, x[1])
                    e[end] = twin
    for x, p in ports.items():
        cid = out_term(out, x[1])['comp']
        nodes[('C', cid)]['ports'].append(p)
    refs = {}
    for e in final_edges:
        for end in ('src', 'dst'):
            x = e[end]
            if x[0] == 'R':
                refs.setdefault(x, dict(id=f"r{x[1]}", kind='ref', text=labels[x[1]]['text']))
            elif x[0] == 'P':
                refs.setdefault(x, dict(id=f"j{x[1]}", kind='junction'))
    def ep(x):
        if x[0] in ('T', 'T2'):
            return ports[x]['id']
        return refs[x]['id']
    wires = []
    for e in final_edges:
        nums = [t for k, t in e['labels'] if k == 'wire']
        cabs = [t for k, t in e['labels'] if k == 'cable']
        kind = 'strap' if any(k == 'strap' for k, _ in e['labels']) else 'wire'
        wires.append(dict(id=e['id'], src=ep(e['src']), dst=ep(e['dst']), net=e['net'], wires=nums, cables=cabs, kind=kind))
    return dict(nodes=list(nodes.values()), extra=list(refs.values()), edges=wires,
                wire_list=wire_list(wires, nodes, refs, ports, out))


def out_term(out, tid):
    for t in out['terminals']:
        if t['id'] == tid:
            return t
    raise KeyError(tid)


def wire_list(wires, nodes, refs, ports, out):
    name = {}
    for x, p in ports.items():
        t = out_term(out, x[1])
        name[p['id']] = f"{t['fin']}{' pin ' + t['pin'] if t['pin'] else ''}"
    for x, r in refs.items():
        name[r['id']] = f"→ {r['text']}" if r['kind'] == 'ref' else 'splice'
    rows = []
    for w in wires:
        if w.get('kind') == 'strap':
            continue
        rows.append(dict(wire=' / '.join(w['wires']) or None, cable=', '.join(w['cables']) or None,
                         frm=name.get(w['src']), to=name.get(w['dst']), net=w['net']))
    rows.sort(key=lambda r: (r['wire'] is None, int(re.sub(r'\D', '', r['wire'].split(' / ')[0]) or 0) if r['wire'] else 0, r['frm'] or ''))
    return rows
