"""Labels on a sheet: read with the glyph model, normalised, typed, and grouped into label blocks."""
import re, itertools
import numpy as np, cv2
import glyphs

PATTERNS = [                                   # order matters
    ('ata_ref', re.compile(r'^\d{2}-\d{2}-\d{2}$')),          # continuation on another diagram
    ('panel',   re.compile(r'^\d{3}V[UNTRS]$')),               # 123VU panel, 930VN ground, 722VT terminal block
    ('panel_zone', re.compile(r'^\d{3}V[UNTRS]\d{3}$')),       # 120VU214
    ('fin',     re.compile(r'^\d{1,4}[A-Z]{2}\d?$')),          # 21PA, 1PP, 3KG, 2GB
    ('fin',     re.compile(r'^\d{1,4}[A-Z]{3}$')),             # 7HAD: FIN 7HA, connector D
    ('cable',   re.compile(r'^[A-Z]{2}\d{3}$')),               # YV200 feeder
    ('ground',  re.compile(r'^DC\d{1,2}$')),                   # DC2 ground stud
    ('pin',     re.compile(r'^([A-Z]\d{1,2}|[A-Z]|[+-])$')),
    ('number',  re.compile(r'^\d{1,5}$')),
    ('bus_name', re.compile(r'^\d{2}V[AD]C,\d$')),
]

CONFUSE = {'I': '1', '1': 'I', 'O': '0D', '0': 'OD', 'D': 'O0', 'S': '5', '5': 'S', 'Z': '2', '2': 'Z',
           'B': '8', '8': 'B', 'G': '6', '6': 'G'}

VOCAB = set("""CNTOR RLY RELAY C/B BUSBAR- BUSBAR SHUNT- SHUNT MAIN BAT BATTERY-MAIN BATTERY STARTING ON
CHARGE DC AC EMER/ESS EMER/ESS/ ESS EMER STBY BUS PRIM BUS1/PWR BUS2/PWR PWR SPLY XFR PNL CTR AC/DC
GND GROUND DK8 GAUGE WIRE WIRES SW SWITCH CTL CONT DIODE FUSE GEN TRU INV HOT ENG NOTE CNTOR-""".split())


def kind(t):
    for k, rx in PATTERNS:
        if rx.match(t):
            return k
    return 'word'


def _variants(t):
    """Look-alike swaps: one swap for short labels, two for long ones."""
    maxswap = 1 if len(t) <= 4 else 2
    idx = [i for i, c in enumerate(t) if c in CONFUSE]
    for n in range(1, min(maxswap, len(idx)) + 1):
        for comb in itertools.combinations(idx, n):
            for repl in itertools.product(*[CONFUSE[t[i]] for i in comb]):
                s = list(t)
                for i, r in zip(comb, repl):
                    s[i] = r
                yield n, ''.join(s)


def normalise(t):
    """Fix look-alike letters using what the label can be. Returns (text, kind, fixed?)."""
    t = t.strip()
    core = t.strip('-') if re.search(r'\d{2}-\d{2}-\d{2}', t) else t
    k = kind(core)
    if k not in ('word', 'pin'):
        return core, k, core != t
    if k == 'word':
        if core in VOCAB:
            return core, 'word', False
        best = None
        has_digit = any(c.isdigit() for c in core)
        for n, v in _variants(core):
            kv = kind(v)
            if v in VOCAB or (has_digit and kv not in ('word', 'pin')):
                if best is None or n < best[0]:
                    best = (n, v, kv)
        if best:
            return best[1], best[2], True
    return core, k, core != t


def snap_to_manual(t, k, fixed):
    """A sheet number or FIN that the manual never uses is a misread: swap look-alikes to reach the one
    real label it can be. Sheet numbers may change any digit; FINs only where a letter is involved,
    because digit-for-digit swaps inside FINs proved wrong about half the time when checked by eye."""
    import lexicon
    if k == 'ata_ref' and t not in lexicon.sheets():
        s = lexicon.snap(t)
        if s:
            return s, k, True
    elif k in ('fin', 'panel') and t not in lexicon.fins():
        s = lexicon.snap(t)
        if s and not any(a != b and a.isdigit() and b.isdigit() for a, b in zip(t, s)):
            return s, kind(s), True
    return t, k, fixed


def read_labels(sheet, min_score=0.85):
    if getattr(sheet, 'vector_labels', None) is not None:      # vector sheet: exact labels from the SVG
        return sheet.vector_labels, np.zeros(sheet.gray.shape, np.int32)
    chars, lab = glyphs.read_glyphs(sheet, min_score=min_score)
    words = glyphs.group_words(chars, sheet.scale)
    ink = sheet.ink
    def free_standing(w):
        # a lone '-', '1' or 'I' that touches other ink is a piece of line, not a label
        b = w['chars'][0]
        m = np.zeros((b['h'] + 6, b['w'] + 6), np.uint8)
        m[3:-3, 3:-3] = (lab[b['y']:b['y'] + b['h'], b['x']:b['x'] + b['w']] == b['id'])
        ring = cv2.dilate(m, np.ones((5, 5), np.uint8)).astype(bool) & ~m.astype(bool)
        y0, x0 = b['y'] - 3, b['x'] - 3
        if y0 < 0 or x0 < 0:
            return True
        win = ink[y0:y0 + m.shape[0], x0:x0 + m.shape[1]]
        return not (win & ring[:win.shape[0], :win.shape[1]]).any()
    words = [w for w in words if len(w['text']) > 1 or w['text'] not in '-1I+' or free_standing(w)]
    out = []
    for i, w in enumerate(words):
        t, k, fixed = normalise(w['text'])
        t, k, fixed = snap_to_manual(t, k, fixed)
        cs = w['chars']
        if k == 'ata_ref':
            # '-24-31-02': the leading/trailing dash is the end of the wire, not part of the label
            while cs and cs[0]['ch'] == '-':
                cs = cs[1:]
            while cs and cs[-1]['ch'] == '-':
                cs = cs[:-1]
            if len(cs) != len(w['chars']):
                fixed = False
        x0 = min(c['x'] for c in cs); y0 = min(c['y'] for c in cs)
        x1 = max(c['x'] + c['w'] for c in cs); y1 = max(c['y'] + c['h'] for c in cs)
        out.append(dict(id=i, text=t, raw=w['text'], kind=k, fixed=fixed and t != w['text'].strip('-'), conf=w['conf'],
                        x=x0, y=y0, w=x1 - x0, h=y1 - y0, rot=w['rot'],
                        blobs=[c['id'] for c in cs]))
    return out, lab


def blocks(labels, scale):
    """Group horizontal labels into text lines, and lines into left-aligned blocks
    (designator + description + panel + zone, the way ATR writes them under a symbol)."""
    pitch = glyphs.PITCH_UNITS * scale
    H = glyphs.CHAR_H_UNITS * scale
    hz = sorted([l for l in labels if l['rot'] == 0], key=lambda l: (l['y'], l['x']))
    lines = []
    for l in hz:
        for ln in lines:
            last = ln[-1]
            if abs(l['y'] - last['y']) < 0.4 * H and 0 < l['x'] - (last['x'] + last['w']) < 3.6 * pitch:
                ln.append(l); break
        else:
            lines.append([l])
    lines = [dict(text=' '.join(x['text'] for x in ln), x=ln[0]['x'], y=min(x['y'] for x in ln),
                  x1=max(x['x'] + x['w'] for x in ln), y1=max(x['y'] + x['h'] for x in ln), labels=ln)
             for ln in lines]
    lines.sort(key=lambda L: (L['y'], L['x']))
    out = []
    for L in lines:
        for b in out:
            last = b['lines'][-1]
            if abs(L['x'] - b['x']) <= 0.6 * pitch and 0 < L['y'] - last['y'] <= 1.6 * H:
                b['lines'].append(L); break
        else:
            out.append(dict(x=L['x'], lines=[L]))
    for b in out:
        b['y'] = b['lines'][0]['y']
        b['x1'] = max(L['x1'] for L in b['lines']); b['y1'] = b['lines'][-1]['y1']
        b['text'] = ' / '.join(L['text'] for L in b['lines'])
    return lines, out


def describe_block(b):
    """Turn a label block into a component record if it starts with a FIN."""
    first = b['lines'][0]['labels'][0]
    if first['kind'] not in ('fin', 'panel', 'panel_zone'):
        return None
    rec = dict(fin=first['text'], desc=[], panel=None, zone=None)
    toks = [l for L in b['lines'] for l in L['labels']][1:]
    for l in toks:
        if l['kind'] == 'panel' and not rec['panel']:
            rec['panel'] = l['text']
        elif l['kind'] == 'panel_zone':
            rec['panel'], rec['zone'] = l['text'][:5], l['text'][5:]
        elif l['kind'] == 'number' and len(l['text']) == 3 and not rec['zone']:
            rec['zone'] = l['text']
        else:
            rec['desc'].append(l['text'])
    rec['desc'] = ' '.join(rec['desc'])
    return rec
