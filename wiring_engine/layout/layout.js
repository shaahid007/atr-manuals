// Redraw layout: engine JSON (redraw model) -> positions, ports and orthogonal wire routes, using ELK layered.
//   node layout.js in.json out.json [names.json] [v]
//   v = ladder: sources at the top, flow downward, ground at the bottom (for tall screens). Default: left to right.
const fs = require('fs');
const ELK = require('elkjs');
const elk = new ELK();
const [, , inp, outp, namesFile, mode] = process.argv;   // optional notes/<sheet>.roles.json: names shown beside each part
const V = mode === 'v';
const TSIDE = {WEST: 'NORTH', EAST: 'SOUTH', NORTH: 'WEST', SOUTH: 'EAST'};   // ladder = the drawing transposed
const D = JSON.parse(fs.readFileSync(inp, 'utf8'));
const M = D.redraw;
const TERM = Object.fromEntries(D.terminals.map(t => [t.id, t]));
const COMP = Object.fromEntries(D.components.map(c => [c.id, c]));
const NAMES = namesFile && fs.existsSync(namesFile) ? JSON.parse(fs.readFileSync(namesFile, 'utf8')) : {};
const CH = 7.2, PITCH = 26;                       // character width and port pitch (px, 12px mono)

function portXY(n) {
  // fixed positions: ports keep the drawing's order on each side
  const by = {WEST: [], EAST: [], NORTH: [], SOUTH: []};
  n.ports.forEach(p => by[p.side].push(p));
  const at = p => TERM[p.term].at;
  by.WEST.sort((a, b) => at(a)[1] - at(b)[1]); by.EAST.sort((a, b) => at(a)[1] - at(b)[1]);
  by.NORTH.sort((a, b) => at(a)[0] - at(b)[0]); by.SOUTH.sort((a, b) => at(a)[0] - at(b)[0]);
  let w, h, top = 30;
  const k = n.kind;
  if (k === 'busbar') { w = 10; h = Math.max(60, Math.max(by.EAST.length, by.WEST.length) * PITCH + 20); top = 14; }
  else if (k === 'cb') { w = 64; h = 46; top = 27; }               // room above the lead for the pulled button
  else if (k === 'ground') { w = 26; h = 30; top = 9; }
  else if (k === 'terminal_block') {
    const pos = [...new Set(n.ports.map(p => p.pin))].sort((a, b) => (+a || 0) - (+b || 0));
    w = 44; h = pos.length * 34 + 10;
    n._rows = pos;
  } else {
    const rows = Math.max(by.WEST.length, by.EAST.length, 1);
    w = Math.max(132, by.NORTH.length * PITCH + 40, by.SOUTH.length * PITCH + 40); h = top + rows * PITCH + 14;
  }
  const ports = [];
  const put = (list, side) => list.forEach((p, i) => {
    let x, y;
    if (k === 'terminal_block') { const r = n._rows.indexOf(p.pin); y = 22 + r * 34; x = side === 'WEST' ? 0 : w; }
    else if (k === 'cb' || k === 'ground') { y = top; x = side === 'WEST' ? 0 : w; }
    else if (side === 'WEST' || side === 'EAST') { y = top + i * PITCH + (k === 'busbar' ? 0 : 6); x = side === 'WEST' ? 0 : w; }
    else { x = 30 + i * PITCH; y = side === 'NORTH' ? 0 : h; }
    const sd = V ? TSIDE[side] : side;
    ports.push({id: p.id, x: V ? y : x, y: V ? x : y, width: 0, height: 0, layoutOptions: {'elk.port.side': sd}, _pin: p.pin, _side: sd});
  });
  Object.entries(by).forEach(([s, l]) => put(l, s));
  return V ? {w: h, h: w, ports} : {w, h, ports};
}

const children = [];
const SRC = new Set((D.sources || []).map(s => s.fin));
const order = n => { const ts = n.ports.map(p => TERM[p.term].at); return ts.length ? Math.min(...ts.map(a => a[1])) : 0; };
M.nodes.slice().sort((a, b) => order(a) - order(b)).forEach(n => {
  const {w, h, ports} = portXY(n);
  const c = COMP[n.comp];
  const nm = NAMES[n.fin] ? NAMES[n.fin][0] : (c.desc || '');
  const lab = [n.fin, nm.slice(0, 40)].filter(Boolean).join('  ');
  // the part's tag goes on a side with no wires: top or bottom first in the wide layout, right or left first in the ladder
  const used = new Set(ports.map(p => p._side));
  const PLACE = {NORTH: 'OUTSIDE V_TOP H_LEFT', SOUTH: 'OUTSIDE V_BOTTOM H_LEFT', EAST: 'OUTSIDE H_RIGHT V_TOP', WEST: 'OUTSIDE H_LEFT V_TOP'};
  const side = (V ? ['EAST', 'WEST', 'NORTH', 'SOUTH'] : ['NORTH', 'SOUTH', 'EAST', 'WEST']).find(sd => !used.has(sd)) || (V ? 'EAST' : 'NORTH');
  const lo = {'elk.portConstraints': 'FIXED_POS', 'elk.nodeLabels.placement': PLACE[side]};
  if (SRC.has(n.fin)) lo['elk.layered.layering.layerConstraint'] = 'FIRST';            // ladder: sources on the first rung
  if (n.kind === 'ground') lo['elk.layered.layering.layerConstraint'] = 'LAST';         // and ground on the last
  children.push({id: n.id, width: w, height: h, ports,
    labels: [{text: lab, width: lab.length * CH + 16, height: 22}],
    layoutOptions: lo, _kind: n.kind, _fin: n.fin, _comp: n.comp});
});
// sheet links: all the links hanging off one pin become one stacked flag (one stub per pin)
const refEdge = id => M.edges.find(e => e.src === id || e.dst === id);
const refGroups = new Map(), dropEdges = new Set();
M.extra.filter(x => x.kind === 'ref').forEach(x => { const e = refEdge(x.id); const at = e ? (e.src === x.id ? e.dst : e.src) : x.id;
  if (!refGroups.has(at)) refGroups.set(at, {lead: x, texts: [], ids: []});
  const g = refGroups.get(at); g.texts.push(x.text); g.ids.push(x.id); if (g.lead !== x && e) dropEdges.add(e.id); });
refGroups.forEach(g => { const w = Math.max(...g.texts.map(t => t.length)) * CH + 26, h = g.texts.length * 18 + 4;
  children.push({id: g.lead.id, width: w, height: h, _kind: 'ref', _text: g.texts.join(', '), _texts: g.texts, _refs: g.ids,
    ports: [{id: g.lead.id + 'p', x: V ? 14 : 0, y: V ? 0 : 11, width: 0, height: 0, layoutOptions: {'elk.port.side': V ? 'NORTH' : 'WEST'}, _side: V ? 'NORTH' : 'WEST'}],
    layoutOptions: {'elk.portConstraints': 'FIXED_POS'}}); });
M.extra.filter(x => x.kind !== 'ref').forEach(x => children.push({id: x.id, width: 6, height: 6, _kind: 'junction'}));
const refPort = id => children.find(c => c.id === id && c._kind === 'ref') ? id + 'p' : id;
const straps = M.edges.filter(e => e.kind === 'strap').map(e => [e.src, e.dst]);
const edges = M.edges.filter(e => e.kind !== 'strap' && !dropEdges.has(e.id)).map(e => {
  const net = (D.nets || []).find(n => n.id === e.net);           // the label carries every tag the page shows (e.g. 2GB)
  const txt = [e.wires.join(' / '), e.cables.join(', '), (net && net.tags || []).join(', ')].filter(Boolean).join(' · ');
  return {id: e.id, sources: [refPort(e.src)], targets: [refPort(e.dst)], _net: e.net, _kind: e.kind, _txt: txt,
    labels: txt ? [{text: txt, width: txt.length * CH + 14, height: 18, layoutOptions: {'elk.edgeLabels.placement': 'CENTER'}}] : []};
});
// panels (123VU C/B panel): members become children of one compound node, like the panel boundary on the sheet
const panels = (D.panels || []).filter(p => p.comps.length);
let rootChildren = children;
panels.forEach((p, i) => {
  const ids = new Set(p.comps.map(c => 'c' + c));
  // a sheet link (or junction) sits in the same panel as the part it hangs off, so its stub stays short
  M.extra.forEach(x => { const e = M.edges.find(e => e.src === x.id || e.dst === x.id); if (!e) return;
    const other = e.src === x.id ? e.dst : e.src; const t = TERM[+String(other).replace(/^t(\d+).*$/, '$1')];
    if (t && p.comps.includes(t.comp)) ids.add(x.id); });
  const kids = rootChildren.filter(c => ids.has(c.id));
  if (!kids.length) return;
  rootChildren = rootChildren.filter(c => !ids.has(c.id));
  rootChildren.push({id: 'pnl' + i, children: kids, _kind: 'panel', _title: p.title, _zone: p.zone,
    layoutOptions: {'elk.padding': '[top=40,left=24,bottom=24,right=24]', 'elk.algorithm': 'layered', 'elk.direction': V ? 'DOWN' : 'RIGHT'}});
});
const graph = {id: 'root', children: rootChildren, edges, layoutOptions: {
  'elk.hierarchyHandling': 'INCLUDE_CHILDREN', 'elk.json.shapeCoords': 'ROOT', 'elk.json.edgeCoords': 'ROOT',
  'elk.algorithm': 'layered', 'elk.direction': V ? 'DOWN' : 'RIGHT', 'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.spacing.nodeNodeBetweenLayers': '70', 'elk.spacing.nodeNode': '34', 'elk.spacing.edgeEdge': '9',
  'elk.spacing.edgeNode': '14', 'elk.spacing.edgeLabel': '3', 'elk.layered.spacing.edgeNodeBetweenLayers': '16',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES', 'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.layered.mergeEdges': 'true', 'elk.padding': '[top=30,left=20,bottom=20,right=20]',
  'elk.spacing.labelNode': '6', 'elk.nodeLabels.padding': '4'}};

// ---------------------------------------------------------------- label placement pass
// ELK keeps label boxes clear of parts but not always of wires passing by. After layout, every part tag and wire
// number is checked against every wire, part and other label; a crossed one moves to the first clear position
// around its part (tags) or along its own wire (wire numbers). A tag with no clear position drops to the FIN alone.
function placeLabels(out) {
  const segs = [];
  out.edges.forEach(e => e.pts.forEach((p, i) => { if (i) segs.push({a: e.pts[i - 1], b: p, edge: e.id}); }));
  (out.panels || []).forEach((p, k) => { const c = [[p.x, p.y], [p.x + p.w, p.y], [p.x + p.w, p.y + p.h], [p.x, p.y + p.h], [p.x, p.y]];   // panel outlines
    c.forEach((q, i) => { if (i) segs.push({a: c[i - 1], b: q, edge: 'pnl' + k}); }); });
  const boxes = out.nodes.filter(n => n.kind !== 'junction').map(n => ({x: n.x, y: n.y, w: n.w, h: n.h, node: n.id}));
  const placed = (out.panels || []).map(p => ({x: p.x + 8, y: p.y + 6, w: ((p.title || '').length + 14) * 7.8, h: 22}));   // panel titles
  const hitSeg = (r, sg) => { const x0 = Math.min(sg.a[0], sg.b[0]), x1 = Math.max(sg.a[0], sg.b[0]), y0 = Math.min(sg.a[1], sg.b[1]), y1 = Math.max(sg.a[1], sg.b[1]);
    return x1 >= r.x - 2 && x0 <= r.x + r.w + 2 && y1 >= r.y - 2 && y0 <= r.y + r.h + 2; };
  const over = (r, q, pad = 3) => r.x < q.x + q.w + pad && q.x < r.x + r.w + pad && r.y < q.y + q.h + pad && q.y < r.y + r.h + pad;
  const score = (r, own) => segs.filter(sg => sg.edge !== own.edge && hitSeg(r, sg)).length
    + 4 * boxes.filter(b => b.node !== own.node && over(r, b)).length + 4 * placed.filter(q => over(r, q)).length;
  // part tags
  out.nodes.filter(n => n.label && n.comp != null).forEach(n => {
    const L0 = n.label, fullW = L0.w, finW = (n.fin || '').length * CH + 16, H = 22, g = 6;
    const cands = w => [[L0.x, L0.y], [n.w + g, 0], [n.w + g, (n.h - H) / 2], [n.w + g, n.h - H], [-w - g, 0], [-w - g, (n.h - H) / 2],
      [0, -H - g], [n.w - w, -H - g], [0, n.h + g], [n.w - w, n.h + g], [n.w + g, -H - g], [-w - g, -H - g], [n.w + g, n.h + g], [-w - g, n.h + g]];
    let best = null;
    for (const [w, short] of [[fullW, false], [finW, true]]) {
      for (const [dx, dy] of cands(w)) { const r = {x: n.x + dx, y: n.y + dy, w, h: H}; const sc = score(r, {node: n.id});
        if (!best || sc < best.sc) best = {sc, dx, dy, w, short, r}; if (sc === 0) break; }
      if (best.sc === 0) break;
    }
    n.label = {x: best.dx, y: best.dy, w: best.w, h: H, short: best.short};
    placed.push(best.r);
  });
  // wire numbers: slide along the label's own wire
  out.edges.filter(e => e.label).forEach(e => {
    const w = e.label.w, H = 18, own = {edge: e.id};
    const here = {x: e.label.x, y: e.label.y, w, h: H};
    let best = {sc: score(here, own), r: here, d: 0};
    if (best.sc) e.pts.forEach((p, i) => { if (!i) return; const a = e.pts[i - 1];
      if (a[1] === p[1]) { const x0 = Math.min(a[0], p[0]) + 4, x1 = Math.max(a[0], p[0]) - 4 - w;
        for (let x = x0; x <= x1; x += 8) for (const y of [a[1] - H - 3, a[1] + 3]) { const r = {x, y, w, h: H}, sc = score(r, own), d = Math.hypot(x - here.x, y - here.y);
          if (sc < best.sc || (sc === best.sc && d < best.d)) best = {sc, r, d}; } }
      else if (a[0] === p[0]) { const y0 = Math.min(a[1], p[1]) + 4, y1 = Math.max(a[1], p[1]) - 4 - H;
        for (let y = y0; y <= y1; y += 8) for (const x of [a[0] + 4, a[0] - 4 - w]) { const r = {x, y, w, h: H}, sc = score(r, own), d = Math.hypot(x - here.x, y - here.y);
          if (sc < best.sc || (sc === best.sc && d < best.d)) best = {sc, r, d}; } } });
    e.label.x = best.r.x; e.label.y = best.r.y; placed.push(best.r);
    if (best.sc) console.error('label still crossed:', e.label.text);
  });
}

elk.layout(graph).then(g => {
  const out = {dir: V ? 'v' : 'h', width: g.width, height: g.height, nodes: [], edges: [], straps};
  // ELK reports a compound node's children relative to that node: make every shape absolute
  const flat = [];
  const walk = (list, ox, oy) => list.forEach(c => { c._ax = ox + c.x; c._ay = oy + c.y; flat.push(c); if (c.children) walk(c.children, c._ax, c._ay); });
  walk(g.children, 0, 0);
  out.panels = flat.filter(c => c._kind === 'panel').map(c => ({x: c._ax, y: c._ay, w: c.width, h: c.height, title: c._title, zone: c._zone}));
  flat.filter(c => c._kind !== 'panel').forEach(c => out.nodes.push({id: c.id, kind: c._kind, fin: c._fin, comp: c._comp, text: c._text, texts: c._texts, refs: c._refs,
    x: c._ax, y: c._ay, w: c.width, h: c.height,
    label: c.labels && c.labels[0] ? {x: c.labels[0].x, y: c.labels[0].y, w: c.labels[0].width, h: c.labels[0].height} : null,
    ports: (c.ports || []).map(p => ({id: p.id, x: p.x, y: p.y, pin: p._pin, side: p._side}))}));
  const portAbs = {};
  out.nodes.forEach(n => { portAbs[n.id] = [n.x, n.y]; n.ports.forEach(p => portAbs[p.id] = [n.x + p.x, n.y + p.y]); });
  const frames = [[0, 0], ...out.panels.map(p => [p.x, p.y])];
  g.edges.forEach(e => {
    let pts = [];
    (e.sections || []).forEach(s => { pts.push([s.startPoint.x, s.startPoint.y]); (s.bendPoints || []).forEach(b => pts.push([b.x, b.y])); pts.push([s.endPoint.x, s.endPoint.y]); });
    // edge coordinates may be in a panel's frame: pick the frame that puts both ends on their ports
    const a = portAbs[e.sources[0]], b = portAbs[e.targets[0]];
    let best = [0, 0], bd = Infinity;
    frames.forEach(([fx, fy]) => { const d = (a ? Math.hypot(pts[0][0] + fx - a[0], pts[0][1] + fy - a[1]) : 0) + (b ? Math.hypot(pts.at(-1)[0] + fx - b[0], pts.at(-1)[1] + fy - b[1]) : 0); if (d < bd) { bd = d; best = [fx, fy]; } });
    const [fx, fy] = best; pts = pts.map(([x, y]) => [x + fx, y + fy]);
    if (bd > 4) console.error('edge', e.id, 'ends off its ports by', Math.round(bd));
    out.edges.push({id: e.id, net: e._net, kind: e._kind, pts, junctions: (e.junctionPoints || []).map(j => [j.x + fx, j.y + fy]),
      label: e.labels && e.labels[0] ? {text: e.labels[0].text, x: e.labels[0].x + fx, y: e.labels[0].y + fy, w: e.labels[0].width} : null});
  });
  placeLabels(out);
  fs.writeFileSync(outp, JSON.stringify(out));
  console.log('layout', Math.round(g.width), 'x', Math.round(g.height), out.nodes.length, 'nodes', out.edges.length, 'edges');
}).catch(err => { console.error(err); process.exit(1); });
