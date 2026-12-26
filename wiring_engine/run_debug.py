import sys, time, colorsys
sys.path.insert(0, '/home/claude/wiring_engine')
from sheet import Sheet
import text, lines, glyphs
import numpy as np, cv2
t0 = time.time()
s = Sheet(sys.argv[1])
labels, lab = text.read_labels(s)
pitch = glyphs.PITCH_UNITS * s.scale
g = lines.build(s, labels, lab, pitch)
nets, cross = lines.connectivity(g)
print('labels', len(labels), 'rings', len(g['rings']), 'boxes', len(g['boxes']), 'dots', len(g['dots']),
      'nodes', len(g['nodes']), 'edges', len(g['edges']), 'nets', len(nets), 'crossings', len(cross), '%.1fs' % (time.time() - t0))
print('boxes', [(b['x'], b['y'], b['w'], b['h'], b['kind']) for b in g['boxes']])
print('dots', [(round(d['x']), round(d['y'])) for d in g['dots']])
# debug render: each net its own colour
img = cv2.cvtColor((255 - s.ink.astype(np.uint8) * 90), cv2.COLOR_GRAY2BGR)
rng = np.random.default_rng(3)
for k, net in enumerate(sorted(nets, key=lambda n: -sum(g['edges'][i]['len'] for i in n))):
    if sum(g['edges'][i]['len'] for i in net) < 10:
        continue
    r, gg, b = colorsys.hsv_to_rgb(rng.random(), 0.9, 0.85)
    col = (int(b * 255), int(gg * 255), int(r * 255))
    for i in net:
        for (y, x) in g['edges'][i]['path']:
            cv2.circle(img, (x, y), 2, col, -1)
for b in g['boxes']:
    cv2.rectangle(img, (b['x'], b['y']), (b['x'] + b['w'], b['y'] + b['h']), (0, 160, 255) if b['kind'] == 'box' else (200, 200, 0), 2)
for r in g['rings']:
    cv2.circle(img, (int(r['x']), int(r['y'])), 9, (255, 0, 255), 2)
for nid in cross:
    n = g['nodes'][nid]; cv2.drawMarker(img, (int(n['x']), int(n['y'])), (0, 0, 0), cv2.MARKER_TILTED_CROSS, 20, 2)
cv2.imwrite('/tmp/nets.png', img)
cv2.imwrite('/tmp/nets_small.png', cv2.resize(img, None, fx=0.4, fy=0.4, interpolation=cv2.INTER_AREA))
