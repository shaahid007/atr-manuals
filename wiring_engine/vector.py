"""Vector ATR sheets (TechSVG / IGE-XAO): the drawing is real <path>s and the labels are real <text>.
Render the linework (text left out) to the same pixel scale as the raster sheets, and take the labels
straight from the SVG, so the rest of the engine runs unchanged and no letter is ever misread."""
import re, os, subprocess, tempfile, math
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image
import text as T

SCALE = 4.17                 # px per SVG unit, as on the raster sheets
CAP = 0.72                   # cap height / font-size for the Helvetica stand-in
NS = '{http://www.w3.org/2000/svg}'


def _mul(a, b):
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3],
            a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def _parse_transform(s):
    m = (1, 0, 0, 1, 0, 0)
    for op, args in re.findall(r'(\w+)\s*\(([^)]*)\)', s or ''):
        v = [float(x) for x in re.split(r'[\s,]+', args.strip()) if x]
        if op == 'translate':
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif op == 'rotate':
            r = math.radians(v[0]); c, s_ = math.cos(r), math.sin(r)
            t = (c, s_, -s_, c, 0, 0)
            if len(v) == 3:
                t = _mul(_mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif op == 'scale':
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif op == 'matrix':
            t = tuple(v)
        else:                                   # skewX on one stray label: ignore
            continue
        m = _mul(m, t)
    return m


def _apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def svg_texts(svg):
    """Every <text> with its page position: (text, x, y baseline-left, dir unit vector, up unit vector, len, cap)."""
    root = ET.fromstring(re.sub(r'<!DOCTYPE.*?\]>', '', svg, flags=re.S).encode())
    out = []

    def walk(el, m):
        m = _mul(m, _parse_transform(el.get('transform')))
        if el.tag == NS + 'text':
            s = ''.join(el.itertext())
            if not s.strip():
                return
            fs = float(el.get('font-size', 8.14))
            x0, y0 = float(el.get('x', 0)), float(el.get('y', 0))
            L = float(el.get('textLength') or 0) or 0.6 * fs * len(s)
            p = _apply(m, x0, y0); q = _apply(m, x0 + 1, y0); u = _apply(m, x0, y0 - 1)
            d = (q[0] - p[0], q[1] - p[1]); n = math.hypot(*d) or 1; d = (d[0] / n, d[1] / n)
            up = (u[0] - p[0], u[1] - p[1]); n2 = math.hypot(*up) or 1; up = (up[0] / n2, up[1] / n2)
            out.append((s, p[0], p[1], d, up, L * n, CAP * fs * n2))
            return
        for c in el:
            walk(c, m)
    walk(root, (1, 0, 0, 1, 0, 0))
    return out


def labels_from_svg(svg, scale):
    out = []
    for s, px, py, d, up, L, cap in svg_texts(svg):
        adv = L / max(1, len(s))
        rot = 0 if abs(d[0]) >= abs(d[1]) else (-1 if d[1] < 0 else 1)
        for m in re.finditer(r'\S+', s):
            w = m.group(0)
            core = w[1:] if re.match(r'^-[A-Z0-9]{1,3}$', w) else w      # '-W' contact ident -> pin W
            k = T.kind(core)
            a = (px + d[0] * adv * m.start(), py + d[1] * adv * m.start())
            b = (a[0] + d[0] * adv * len(w), a[1] + d[1] * adv * len(w))
            pts = [a, b, (a[0] + up[0] * cap, a[1] + up[1] * cap), (b[0] + up[0] * cap, b[1] + up[1] * cap)]
            xs = [p[0] * scale for p in pts]; ys = [p[1] * scale for p in pts]
            out.append(dict(id=len(out), text=core, raw=w, kind=k, fixed=False, conf=1.0,
                            x=int(min(xs)), y=int(min(ys)), w=max(1, int(max(xs) - min(xs))), h=max(1, int(max(ys) - min(ys))),
                            rot=rot, blobs=[]))
    return out


class VectorSheet:
    def __init__(self, path, scale=SCALE):
        self.path = path
        self.icn = re.search(r'(ICN-[A-Z0-9-]+)', os.path.basename(path)).group(1)
        svg = open(path, encoding='utf-8', errors='replace').read()
        m = re.search(r'viewBox="([\d.\s\-]+)"', svg)
        self.viewbox = [float(v) for v in m.group(1).split()]
        self.scale = scale
        W, H = int(round(self.viewbox[2] * scale)), int(round(self.viewbox[3] * scale))
        lines_only = re.sub(r'<text\b.*?</text>', '', svg, flags=re.S)
        # raster sheets draw every line 3 px wide; match it so the line tracer sees the same thing
        lines_only = re.sub(r'stroke-width="([\d.]+)"', lambda m: f'stroke-width="{max(float(m.group(1)), 0.72):.2f}"', lines_only)
        with tempfile.TemporaryDirectory() as td:
            src, png = os.path.join(td, 'a.svg'), os.path.join(td, 'a.png')
            open(src, 'w', encoding='utf-8').write(lines_only)
            subprocess.run(['rsvg-convert', '-w', str(W), '-h', str(H), '-b', 'white', '-o', png, src],
                           check=True, capture_output=True, timeout=120)
            im = Image.open(png).convert('L')
        self.image = im
        self.gray = np.asarray(im).copy()
        self.ink = self.gray < 128
        self.vector_labels = labels_from_svg(svg, scale)

    @property
    def size(self):
        return self.image.size

    def to_svg_units(self, x, y):
        return x / self.scale, y / self.scale
