"""Contact sheets of random label reads, to measure accuracy by eye. Usage: eyecheck.py <kind> <n> <seed>
Writes /tmp/eye_<kind>.png (numbered crops, reading printed under each) and /tmp/eye_<kind>.json."""
import sys, os, json, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont
from sheet import Sheet

kind, n, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
RUN = 'out/v2'
staged = {s['icn']: s for s in json.load(open('staged.json'))}
rs = [json.loads(l) for l in open(f'{RUN}/_summary.jsonl')]
rs = [r for r in rs if r['ok'] and staged[r['icn']]['fmt'] == 'raster']
rng = random.Random(seed); rng.shuffle(rs)
picks = []
for r in rs:
    j = json.load(open(f"{RUN}/{r['icn']}.json"))
    L = [l for l in j['labels'] if l['kind'] in kind.split(',')]
    if L:
        picks.append((r['icn'], rng.choice(L)))
    if len(picks) >= n:
        break
font = ImageFont.load_default()
cells = []
for i, (icn, l) in enumerate(picks):
    sh = Sheet(staged[icn]['path']); sc = sh.scale
    x, y, w, h = l['box']
    pad = 14 if kind == 'pin' else 6
    im = sh.image.crop((int((x - pad) * sc), int((y - pad / 2) * sc), int((x + w + pad) * sc), int((y + h + pad / 2) * sc)))
    if l['rot']:
        im = im.rotate(90 if l['rot'] > 0 else -90, expand=True)
    im.thumbnail((230, 90))
    cell = Image.new('RGB', (240, 112), 'white'); cell.paste(im, (5, 2))
    d = ImageDraw.Draw(cell); d.text((5, 96), f"{i}: {l['text']}", fill='red', font=font)
    cells.append(cell)
cols = 4; rows = (len(cells) + cols - 1) // cols
out = Image.new('RGB', (cols * 240, rows * 112), 'white')
for i, c in enumerate(cells):
    out.paste(c, ((i % cols) * 240, (i // cols) * 112))
out.save(f'/tmp/eye_{kind.replace(",", "_")}.png')
json.dump([dict(i=i, icn=icn, text=l['text'], raw=l['raw'], kind=l['kind'], fixed=l['fixed']) for i, (icn, l) in enumerate(picks)],
          open(f'/tmp/eye_{kind.replace(",", "_")}.json', 'w'))
print(len(picks), out.size)
