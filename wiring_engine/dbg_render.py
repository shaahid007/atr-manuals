import sys, colorsys
sys.path.insert(0, '/home/claude/wiring_engine')
import numpy as np, cv2
def render(R, path, crop=None, zoom=1.0):
    s = R['sheet']; g = R['graph']; E = g['edges']
    img = cv2.cvtColor((255 - s.ink.astype(np.uint8) * 70), cv2.COLOR_GRAY2BGR)
    rng = np.random.default_rng(7)
    for n in R['nets']:
        h = rng.random()
        r, gg, b = colorsys.hsv_to_rgb(h, 1, 0.8)
        col = (int(b * 255), int(gg * 255), int(r * 255))
        for i in n['edges']:
            for (y, x) in E[i]['path']:
                img[max(0,y-1):y+2, max(0,x-1):x+2] = col
        if crop is None:
            continue
    for nd in g['nodes']:
        if nd['ring']: cv2.circle(img, (int(nd['x']), int(nd['y'])), 7, (255, 0, 255), 1)
        if nd['dot']: cv2.circle(img, (int(nd['x']), int(nd['y'])), 9, (0, 0, 0), 2)
    for t in R['terms']:
        cv2.putText(img, f"{t['fin']}:{t['pin']}", (int(t['x']) + 4, int(t['y']) - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 200), 1)
    if crop:
        x0, y0, x1, y1 = crop; img = img[y0:y1, x0:x1]
    if zoom != 1.0:
        img = cv2.resize(img, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA if zoom < 1 else cv2.INTER_NEAREST)
    cv2.imwrite(path, img)
