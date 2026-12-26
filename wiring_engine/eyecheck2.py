"""Eye check of fresh reads, two models side by side on the same labels.
Usage: eyecheck2.py <kinds> <n> <seed> <modelA> [modelB]   -> /tmp/eye2_<kinds>.png + .json
Each crop is captioned 'i: A-reading | B-reading' (B = what model B read at the same spot, '·' if nothing)."""
import sys, os, json, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont
import glyphs, text, selftrain
from sheet import Sheet

kinds, n, seed = sys.argv[1].split(','), int(sys.argv[2]), int(sys.argv[3])
models = sys.argv[4:]
test = [s for s in selftrain.RASTER if selftrain.split(s['icn']) == 'test']
rng = random.Random(seed); rng.shuffle(test)


def read(sh, model):
    glyphs.MODEL = os.path.abspath(model); glyphs._model = None; glyphs._size_cache.clear()
    return text.read_labels(sh)[0]


def overlap(a, b):
    return not (a['x'] + a['w'] < b['x'] or b['x'] + b['w'] < a['x'] or a['y'] + a['h'] < b['y'] or b['y'] + b['h'] < a['y'])


cells, rec = [], []
font = ImageFont.load_default()
for s in test:
    if len(cells) >= n:
        break
    sh = Sheet(s['path'])
    LA = read(sh, models[0])
    LB = read(sh, models[1]) if len(models) > 1 else []
    cand = [l for l in LA if l['kind'] in kinds]
    if not cand:
        continue
    for l in rng.sample(cand, min(2, len(cand))):
        b = [m['text'] for m in LB if overlap(l, m)]
        x, y, w, h = l['x'], l['y'], l['w'], l['h']
        pad = 60 if 'pin' in kinds else 25
        im = sh.image.crop((x - pad, y - 12, x + w + pad, y + h + 12))
        if l['rot']:
            im = im.rotate(90 if l['rot'] > 0 else -90, expand=True)
        im.thumbnail((230, 80))
        cell = Image.new('RGB', (240, 100), 'white'); cell.paste(im, (5, 2))
        cap = f"{len(cells)}: {l['text']}" + (f" | {' '.join(b) or '·'}" if len(models) > 1 else '')
        ImageDraw.Draw(cell).text((5, 86), cap, fill='red', font=font)
        cells.append(cell); rec.append(dict(i=len(rec), icn=s['icn'], a=l['text'], b=b, kind=l['kind'], raw=l['raw']))
cols = 4; rows = (len(cells) + cols - 1) // cols
out = Image.new('RGB', (cols * 240, rows * 100), 'white')
for i, c in enumerate(cells):
    out.paste(c, ((i % cols) * 240, (i // cols) * 100))
tag = '_'.join(kinds)
out.save(f'/tmp/eye2_{tag}.png'); json.dump(rec, open(f'/tmp/eye2_{tag}.json', 'w'))
print(len(cells))
