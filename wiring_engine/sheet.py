"""Load an ATR CSDB sheet (SVG wrapping base64 PNG tiles) into one full-resolution image."""
import base64, io, re, os
import numpy as np
from PIL import Image, ImageFile
ImageFile.LOAD_TRUNCATED_IMAGES = True

TILE = re.compile(r'<g transform="translate\(([\d.\-]+) ([\d.\-]+)\)[^"]*">\s*<image x="([\d.]+)" y="([\d.]+)" '
                  r'width="([\d.]+)" height="([\d.]+)".*?base64,\s*([A-Za-z0-9+/=\s]+)"', re.S)


class Sheet:
    def __init__(self, path):
        self.path = path
        self.icn = re.search(r'(ICN-[A-Z0-9-]+)', os.path.basename(path)).group(1)
        svg = open(path, encoding='utf-8', errors='replace').read()
        m = re.search(r'viewBox="([\d.\s\-]+)"', svg)
        self.viewbox = [float(v) for v in m.group(1).split()] if m else None
        tiles = []
        for tx, ty, x, y, w, h, b in TILE.findall(svg):
            im = Image.open(io.BytesIO(base64.b64decode(re.sub(r'\s', '', b)))).convert('L')
            tiles.append((float(tx) + float(x), float(ty) + float(y), float(w), float(h), im))
        if not tiles:
            raise ValueError('no raster tiles found in ' + path)
        self.scale = tiles[0][4].size[0] / tiles[0][2]          # pixels per SVG unit
        W = int(round(max(a + c for a, b, c, d, _ in tiles) * self.scale))
        H = int(round(max(b + d for a, b, c, d, _ in tiles) * self.scale))
        canvas = Image.new('L', (W, H), 255)
        for a, b, c, d, im in tiles:
            # size from rounded edges, so neighbouring tiles meet exactly (no 1-px white seams)
            x0, y0 = int(round(a * self.scale)), int(round(b * self.scale))
            x1, y1 = int(round((a + c) * self.scale)), int(round((b + d) * self.scale))
            size = (x1 - x0, y1 - y0)
            canvas.paste(im if im.size == size else im.resize(size, Image.NEAREST), (x0, y0))
        # ATR's converter leaves the edge row/column of each tile blank, which cuts every
        # line and letter that crosses a seam. Bridge a seam pixel when both neighbours are ink.
        g = np.asarray(canvas).copy()
        ys = sorted({int(round(b * self.scale)) for a, b, c, d, _ in tiles} - {0})
        xs = sorted({int(round(a * self.scale)) for a, b, c, d, _ in tiles} - {0})
        for y in ys:
            for r in (y - 2, y - 1, y):
                if 1 <= r < g.shape[0] - 1:
                    g[r] = np.minimum(g[r], np.maximum(g[r - 1], g[r + 1]))
        for x in xs:
            for c in (x - 2, x - 1, x):
                if 1 <= c < g.shape[1] - 1:
                    g[:, c] = np.minimum(g[:, c], np.maximum(g[:, c - 1], g[:, c + 1]))
        self.image = Image.fromarray(g)
        self.gray = g
        self.ink = self.gray < 128                                # True where something is drawn

    @property
    def size(self):
        return self.image.size

    def to_svg_units(self, x, y):
        """Pixel position -> position in the original SVG, for deep links that zoom to a spot."""
        return x / self.scale, y / self.scale
