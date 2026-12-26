"""Line layer: everything drawn that is not text, turned into a graph of conductors.

Pipeline
  1. remove the pixels of every character that the text reader accepted
  2. find terminal rings (small 'o'), junction dots and component boxes
  3. cut box outlines out of the conductor layer (a wire touching a box is a terminal, not a short)
  4. skeletonise and trace a graph: nodes = ends / junctions, edges = pixel paths
  5. split plain 4-way crossings (no dot = no connection, ATR drafting rule)
"""
import collections
import numpy as np, cv2
from skimage.morphology import skeletonize

N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def conductor_layer(sheet, lab, labels):
    ink = sheet.ink.astype(np.uint8)
    ids = np.array(sorted({b for l in labels for b in l['blobs']}), np.int32)
    text = np.isin(lab, ids)
    cond = ink.copy()
    cond[text] = 0
    return cond


def find_rings(cond, scale):
    """Small hollow circles ('o' terminals) and terminal-block ovals (their number is text, already removed)."""
    cs, hier = cv2.findContours(cond, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    rings = []
    if hier is None:
        return rings
    for i, c in enumerate(cs):
        if hier[0][i][3] < 0:                       # only holes (inner contours)
            continue
        a = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        r = max(w, h) / 2
        if r < 0.4 * scale or r > 5.6 * scale:
            continue
        kind = 'ring' if r <= 2.6 * scale and abs(w - h) <= 3 else 'oval'
        need = 0.40 if kind == 'ring' else 0.72      # pixel contours of tiny holes under-count area
        if a < need * np.pi * w * h / 4:
            continue                                # not round: diamonds, zig-zag pockets
        rings.append(dict(x=x + w / 2, y=y + h / 2, r=float(r), w=w, h=h, kind=kind))
    return rings


def segments(cond, k):
    """Straight horizontal and vertical strokes at least k px long: (x0, x1, y) and (y0, y1, x)."""
    hm = cv2.morphologyEx(cond, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    vm = cv2.morphologyEx(cond, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k)))
    hs, vs = [], []
    n, lab, st, _ = cv2.connectedComponentsWithStats(hm, connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if h <= 8:
            hs.append((int(x), int(x + w - 1), float(y + (h - 1) / 2)))
    n, lab, st, _ = cv2.connectedComponentsWithStats(vm, connectivity=8)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if w <= 8:
            vs.append((int(y), int(y + h - 1), float(x + (w - 1) / 2)))
    return hs, vs, hm, vm


def find_boxes(cond, scale, pitch):
    """Rectangles = two horizontal strokes with matching ends joined by vertical strokes at both ends.
    Robust to what is drawn inside (contacts, coils) and to ATR's zig-zag break marks on an edge."""
    k = int(0.9 * pitch)
    hs, vs, hm, vm = segments(cond, k)
    vcol = cv2.dilate(vm, np.ones((1, 9), np.uint8))
    boxes = []
    hs.sort(key=lambda s: s[2])
    for i, (ax0, ax1, ay) in enumerate(hs):
        for bx0, bx1, by in hs[i + 1:]:
            if by - ay < 0.8 * pitch:
                continue
            if abs(ax0 - bx0) > 8 or abs(ax1 - bx1) > 8:
                continue
            x0, x1 = (ax0 + bx0) // 2, (ax1 + bx1) // 2
            y0, y1 = int(ay), int(by)
            cover = lambda x: vcol[y0:y1, max(0, x - 1):x + 2].any(axis=1).mean()
            if cover(x0) >= 0.55 and cover(x1) >= 0.55:
                boxes.append(dict(x=x0 + 1, y=y0, w=x1 - x0 - 1, h=y1 - y0))
                break                               # nearest matching bottom edge only
    # a tall box with internal dividers is found as a stack: merge boxes sharing an edge
    merged = True
    while merged:
        merged = False
        for a in boxes:
            for b in boxes:
                if a is b:
                    continue
                if abs(a['x'] - b['x']) <= 6 and abs(a['w'] - b['w']) <= 8 and abs((a['y'] + a['h']) - b['y']) <= 8:
                    a['h'] = b['y'] + b['h'] - a['y']; boxes.remove(b); merged = True; break
            if merged:
                break
    for b in boxes:
        b['kind'] = 'boundary' if b['w'] > 40 * pitch else 'box'
    return boxes


def find_dots(cond, scale):
    """Thick compact blobs: junction dots (round) and contact/arrow triangles; long ones are busbars."""
    k = max(3, int(round(1.0 * scale)))
    core = cv2.morphologyEx(cond, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, st, cen = cv2.connectedComponentsWithStats(core, connectivity=8)
    dots, tris, thick = [], [], np.zeros_like(cond)
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if max(w, h) < 1.5 * scale:
            continue                                # anti-aliasing crumbs at corners
        if max(w, h) <= 6 * scale and max(w, h) <= 2.5 * min(w, h):
            m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
            cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            (_, _), r = cv2.minEnclosingCircle(cs[0])
            roundness = a / (np.pi * r * r + 1e-6)
            rec = dict(x=float(cen[i][0]), y=float(cen[i][1]), w=int(w), h=int(h), round=round(float(roundness), 2))
            (dots if roundness > 0.62 else tris).append(rec)
        else:
            thick[lab == i] = 1                     # busbar body
    return dots, tris, thick


def add_shells_and_cells(cond, boxes, rings, pitch):
    """Closed regions that segment-matching misses:
    - 'shell': a connector shell drawn as a (rounded) rectangle against a component box (21PA 'A', 1PA 'A')
    - 'cell' : one position of a terminal block (722VT) - the oval spans the whole box width"""
    cs, hier = cv2.findContours(cond, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return
    def inside(b, x, y, m=0):
        return b['x'] - m <= x <= b['x'] + b['w'] + m and b['y'] - m <= y <= b['y'] + b['h'] + m
    comp_boxes = [b for b in boxes if b['kind'] == 'box']
    for i, c in enumerate(cs):
        if hier[0][i][3] < 0:
            continue
        x, y, w, h = cv2.boundingRect(c)
        cx, cy = x + w / 2, y + h / 2
        host = next((b for b in comp_boxes if inside(b, cx, cy)), None)
        if host is not None:
            if w >= 0.8 * host['w'] and h <= 1.6 * pitch and host['w'] <= 4 * pitch:
                rings.append(dict(x=cx, y=cy, r=max(w, h) / 2, w=w, h=h, x0=x, y0=y, kind='cell'))
            continue
        fill = cv2.contourArea(c) / float(w * h)
        if fill < 0.9 or min(w, h) < 1.2 * pitch or max(w, h) > 25 * pitch:
            continue
        nb = next((b for b in comp_boxes if inside(b, x, cy, 8) or inside(b, x + w, cy, 8)), None)
        if nb is not None:
            boxes.append(dict(x=x - 1, y=y - 1, w=w + 2, h=h + 2, kind='shell', host=boxes.index(nb)))


def outline_mask(shape, boxes, keep):
    m = np.zeros(shape, np.uint8)
    for b in boxes:
        cv2.rectangle(m, (b['x'], b['y']), (b['x'] + b['w'], b['y'] + b['h']), 1, 8)
    for r in keep:                                   # never cut through a terminal ring / block position
        if r['kind'] == 'cell':
            cv2.rectangle(m, (r['x0'] - 8, r['y0'] - 3), (r['x0'] + r['w'] + 8, r['y0'] + r['h'] + 3), 0, -1)
        else:
            cv2.circle(m, (int(r['x']), int(r['y'])), int(r['r'] + 5), 0, -1)
    return m.astype(bool)


def trace(skel, forced=()):
    """Skeleton -> nodes and edges (each edge keeps its pixel path)."""
    ys, xs = np.nonzero(skel)
    pix = set(zip(ys.tolist(), xs.tolist()))
    def nb(p):
        y, x = p
        return [(y + dy, x + dx) for dy, dx in N8 if (y + dy, x + dx) in pix]
    deg = {p: len(nb(p)) for p in pix}
    nodepix = {p for p, d in deg.items() if d != 2} | set(forced)
    # merge touching node pixels into one node
    node_of, nodes = {}, []
    for p in nodepix:
        if p in node_of:
            continue
        stack, members = [p], []
        node_of[p] = len(nodes)
        while stack:
            q = stack.pop(); members.append(q)
            for r in nb(q):
                if r in nodepix and r not in node_of:
                    node_of[r] = len(nodes); stack.append(r)
        my, mx = np.mean(members, axis=0)
        nodes.append(dict(id=len(nodes), x=float(mx), y=float(my), pix=members))
    edges, seen = [], set()
    for n in nodes:
        for p in n['pix']:
            for q in nb(p):
                if q in nodepix or (p, q) in seen:
                    continue
                path = [p, q]; seen.add((p, q))
                prev, cur = p, q
                while cur not in nodepix:
                    nxt = [r for r in nb(cur) if r != prev and r not in path[-3:]]
                    if not nxt:
                        break
                    prev, cur = cur, nxt[0]
                    path.append(cur)
                if cur in nodepix:
                    seen.add((cur, prev))
                    a, b = n['id'], node_of[cur]
                    edges.append(dict(a=a, b=b, path=path))
    # isolated loops (no node pixel): rings that survived, closed shapes
    covered = {q for e in edges for q in e['path']} | nodepix
    rest = pix - covered
    while rest:
        p = rest.pop()
        stack, comp = [p], [p]
        while stack:
            q = stack.pop()
            for r in nb(q):
                if r in rest:
                    rest.discard(r); stack.append(r); comp.append(r)
        my, mx = np.mean(comp, axis=0)
        nid = len(nodes)
        nodes.append(dict(id=nid, x=float(mx), y=float(my), pix=[comp[0]]))
        edges.append(dict(a=nid, b=nid, path=comp, loop=True))
    for i, e in enumerate(edges):
        e['id'] = i
        e['len'] = len(e['path'])
    # drop self-loops between merged pixels of the same node with tiny length
    return nodes, edges


def direction(e, node, nodes, k=12):
    """Unit vector leaving `node` along edge e."""
    path = e['path'] if e['a'] == node else e['path'][::-1]
    p0 = np.array(path[0], float); p1 = np.array(path[min(k, len(path) - 1)], float)
    v = p1 - p0
    n = np.linalg.norm(v)
    return v / n if n else v


def build(sheet, labels, lab, pitch):
    cond = conductor_layer(sheet, lab, labels)
    rings = find_rings(cond, sheet.scale)
    dots, tris, thick = find_dots(cond, sheet.scale)
    # fill rings so each becomes one solid point on the graph
    for r in rings:
        cv2.ellipse(cond, (int(round(r['x'])), int(round(r['y']))), (r['w'] // 2 + 1, r['h'] // 2 + 1), 0, 0, 360, 1, -1)
    boxes = find_boxes(cond, sheet.scale, pitch)
    add_shells_and_cells(cond, boxes, rings, pitch)
    for r in rings:
        if r['kind'] == 'cell':
            cv2.rectangle(cond, (r['x0'], r['y0']), (r['x0'] + r['w'], r['y0'] + r['h']), 1, -1)
    cut = outline_mask(cond.shape, [b for b in boxes if b['kind'] in ('box', 'shell')], rings)
    wires = cond.copy(); wires[cut] = 0
    skel = skeletonize(wires.astype(bool))
    forced = set()
    sy, sx = np.nonzero(skel)
    for r in rings:                                  # every terminal ring is a node, even mid-line
        d = (sx - r['x']) ** 2 + (sy - r['y']) ** 2
        if len(d) and d.min() <= (r['r'] + 2) ** 2:
            i = int(np.argmin(d)); forced.add((int(sy[i]), int(sx[i])))
    nodes, edges = trace(skel, forced)
    # node attributes
    for n in nodes:
        n['deg'] = 0
    for e in edges:
        nodes[e['a']]['deg'] += 1; nodes[e['b']]['deg'] += 1
    dot_xy = np.array([[d['x'], d['y']] for d in dots]) if dots else np.zeros((0, 2))
    ring_xy = np.array([[r['x'], r['y']] for r in rings]) if rings else np.zeros((0, 2))
    for n in nodes:
        p = np.array([n['x'], n['y']])
        n['dot'] = bool(len(dot_xy) and np.min(np.linalg.norm(dot_xy - p, axis=1)) < 2.5 * sheet.scale)
        n['ring'] = None
        for r in rings:
            if np.hypot(r['x'] - n['x'], r['y'] - n['y']) <= max(2.0 * sheet.scale, r['r'] + 3):
                n['ring'] = r; break
    frame = np.zeros(cond.shape, np.uint8)
    for b in boxes:
        if b['kind'] == 'boundary':
            cv2.rectangle(frame, (b['x'] + 2, b['y'] + 2), (b['x'] + b['w'] - 2, b['y'] + b['h'] - 2), 1, 9)
    for e in edges:
        ys = [q[0] for q in e['path']]; xs = [q[1] for q in e['path']]
        e['thick'] = bool(thick[ys, xs].mean() > 0.5) if e['len'] else False
        e['frame'] = bool(frame[ys, xs].mean() > 0.8) if e['len'] else False
    return dict(cond=cond, wires=wires, rings=rings, boxes=boxes, dots=dots, tris=tris, nodes=nodes, edges=edges)


def connectivity(g):
    """Union-find over edges; a plain 4-way crossing (no dot) passes straight through, not across."""
    nodes, edges = g['nodes'], g['edges']
    parent = list(range(len(edges)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    def union(i, j):
        parent[find(i)] = find(j)
    at = collections.defaultdict(list)
    for e in edges:
        if e.get('frame'):
            continue
        at[e['a']].append(e['id'])
        if e['b'] != e['a']:
            at[e['b']].append(e['id'])
    crossings = []
    for nid, es in at.items():
        n = nodes[nid]
        if len(es) == 4 and not n['dot']:
            dirs = [direction(edges[i], nid, nodes) for i in es]
            pairs = []
            used = set()
            for i in range(4):
                if i in used:
                    continue
                j = min((j for j in range(4) if j != i and j not in used),
                        key=lambda j: float(np.dot(dirs[i], dirs[j])))
                if np.dot(dirs[i], dirs[j]) < -0.8:
                    pairs.append((es[i], es[j])); used |= {i, j}
            if len(pairs) == 2:
                for a, b in pairs:
                    union(a, b)
                crossings.append(nid)
                continue
        for i in es[1:]:
            union(es[0], i)
    nets = collections.defaultdict(list)
    for e in edges:
        if not e.get('frame'):
            nets[find(e['id'])].append(e['id'])
    return list(nets.values()), crossings
