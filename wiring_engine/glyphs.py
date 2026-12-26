"""Glyph reader for ATR CAD wiring sheets.

All ATR AWD/ASD sheets use one stroke font at one size, so instead of trusting
a general OCR engine we learn that font once (bootstrapped from tesseract's
confident words) and classify every character blob by nearest neighbour.
That fixes the classic confusions (9/S, 0/O, 1/I, 2/Z, 8/B) and reads
rotated text, which tesseract mostly misses.
"""
import os, re, subprocess, tempfile, collections
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, 'glyph_model.npz')
BOX = 32            # glyph canvas (px), glyphs are ~17x24 at sheet scale
CHARSET = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.,&+()')


def line_mask(ink, k=45):
    """Long horizontal/vertical strokes (wires, boxes, busbars)."""
    h = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    v = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k)))
    return h | v


def blobs(sheet):
    """Connected components of the ink once long lines are removed."""
    ink = sheet.ink.astype(np.uint8)
    rest = ink & (1 - line_mask(ink))
    n, lab, st, cen = cv2.connectedComponentsWithStats(rest, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if a < 4 or w > 40 or h > 40:
            continue
        out.append(dict(id=i, x=x, y=y, w=w, h=h, area=a))
    return rest, lab, out


def glyph_vec(lab, b, rot=0):
    """Fixed-size, un-scaled picture of one blob (size is a feature: all text is one size)."""
    crop = (lab[b['y']:b['y'] + b['h'], b['x']:b['x'] + b['w']] == b['id']).astype(np.uint8)
    if rot:
        crop = np.rot90(crop, rot)
    h, w = crop.shape
    if h > BOX or w > BOX:
        return None
    c = np.zeros((BOX, BOX), np.float32)
    oy, ox = (BOX - h) // 2, (BOX - w) // 2
    c[oy:oy + h, ox:ox + w] = crop
    c = cv2.GaussianBlur(c, (5, 5), 1.0)
    return c.ravel() / (np.linalg.norm(c) + 1e-6)


CHAR_H_UNITS = 5.75    # cap height of the drawing font in SVG units (24 px at 4.17 px/unit)


def size_ok(ch, w, h, scale):
    """Is a blob of this size plausible for this character, upright?"""
    H = CHAR_H_UNITS * scale
    if ch == '-':
        return h <= 0.25 * H and 0.35 * H <= w <= 0.8 * H
    if ch == '.':
        return h <= 0.3 * H and w <= 0.3 * H
    if ch == '+':
        return 0.35 * H <= h <= 0.8 * H and 0.35 * H <= w <= 0.8 * H and abs(w - h) <= 3
    if ch == ',':
        return 0.2 * H <= h <= 0.5 * H and w <= 0.4 * H
    # round letters (C G O S 0 3 6 8 9) overshoot the cap height by a pixel or two: 1.12 H dropped them
    if ch in '1I':
        return 0.78 * H <= h <= 1.2 * H and w <= 0.6 * H
    if ch in 'WM':          # the widest letters: W is wider than it is tall in this font
        return 0.78 * H <= h <= 1.2 * H and 0.5 * H <= w <= 1.25 * H
    return 0.78 * H <= h <= 1.2 * H and 0.3 * H <= w <= 0.95 * H


# ---------------------------------------------------------------- bootstrap
def _tess_words(img):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'p.png')
        cv2.imwrite(p, img)
        out = subprocess.run(['tesseract', p, 'stdout', '--psm', '11', 'tsv'],
                             capture_output=True, text=True).stdout
    for line in out.splitlines()[1:]:
        r = line.split('\t')
        if len(r) == 12 and r[11].strip():
            yield r[11].strip(), int(r[6]), int(r[7]), int(r[8]), int(r[9]), float(r[10])


def bootstrap(sheets, min_conf=88):
    """Label blobs inside confident tesseract words (blob count must equal letter count)."""
    X, Y = [], []
    for s in sheets:
        rest, lab, bl = blobs(s)
        img = ((1 - rest) * 255).astype(np.uint8)
        for txt, x, y, w, h, conf in _tess_words(img):
            if conf < min_conf or not set(txt) <= CHARSET:
                continue
            inside = sorted([b for b in bl if x - 2 <= b['x'] + b['w'] / 2 <= x + w + 2
                             and y - 2 <= b['y'] + b['h'] / 2 <= y + h + 2], key=lambda b: b['x'])
            if len(inside) != len(txt) or not all(size_ok(ch, b['w'], b['h'], s.scale) for ch, b in zip(txt, inside)):
                continue
            for ch, b in zip(txt, inside):
                v = glyph_vec(lab, b)
                if v is not None:
                    X.append(v); Y.append(ch)
    return np.array(X, np.float32), np.array(Y)


def _hamming(a, b):
    return sum(x != y for x, y in zip(a, b)) if len(a) == len(b) else 99


def seed_from_lexicon(sheet, lexicon):
    """Label blobs from known words: tesseract finds the word, the lexicon supplies its spelling.
    Used once per font to teach letters tesseract never reads confidently (K . / etc.)."""
    X, Y = [], []
    rest, lab, bl = blobs(sheet)
    base = ((1 - rest) * 255).astype(np.uint8)
    lex = sorted(set(lexicon))
    seen = set()
    for sc in (1.0, 1.5):
        img = cv2.resize(base, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
        for txt, x, y, w, h, conf in _tess_words(img):
            t = re.sub(r'^[^A-Za-z0-9+&]+|[_,;:\\]+$', '', txt).upper()
            cands = [l for l in lex if _hamming(t, l) <= max(1, len(l) // 4)]
            if len(cands) != 1:
                continue
            word = cands[0]
            x, y, w, h = x / sc, y / sc, w / sc, h / sc
            inside = sorted([b for b in bl if x - 3 <= b['x'] + b['w'] / 2 <= x + w + 3
                             and y - 3 <= b['y'] + b['h'] / 2 <= y + h + 3], key=lambda b: b['x'])
            if len(inside) != len(word) or not all(size_ok(ch, b['w'], b['h'], sheet.scale) for ch, b in zip(word, inside)):
                continue
            for ch, b in zip(word, inside):
                if b['id'] in seen:
                    continue
                v = glyph_vec(lab, b)
                if v is not None:
                    X.append(v); Y.append(ch); seen.add(b['id'])
    return np.array(X, np.float32).reshape(-1, BOX * BOX), np.array(Y)


def seed_plus(sheet):
    """'+' signs (battery / shunt polarity) are never in tesseract's confident words: find them by shape."""
    X, Y = [], []
    rest, lab, bl = blobs(sheet)
    for b in bl:
        if not size_ok('+', b['w'], b['h'], sheet.scale):
            continue
        m = (lab[b['y']:b['y'] + b['h'], b['x']:b['x'] + b['w']] == b['id'])
        h, w = m.shape
        if m[h // 2 - 1:h // 2 + 2].any(axis=0).all() and m[:, w // 2 - 1:w // 2 + 2].any(axis=1).all() \
                and not m[:h // 4, :w // 4].any() and not m[-h // 4:, -w // 4:].any():
            X.append(glyph_vec(lab, b)); Y.append('+')
    return X, Y


def build_model(sheets, lexicons=None):
    X, Y = bootstrap(sheets)
    for s in sheets:
        xp, yp = seed_plus(s)
        if xp:
            X = np.vstack([X, np.array(xp, np.float32)]); Y = np.concatenate([Y, np.array(yp)])
    for s, lex in zip(sheets, lexicons or []):
        if lex:
            x2, y2 = seed_from_lexicon(s, lex)
            X = np.vstack([X, x2]); Y = np.concatenate([Y, y2])
    np.savez_compressed(MODEL, X=X, Y=Y)
    global _model
    _model = None; _size_cache.clear()
    return X, Y


def _size_mask(w, h, scale):
    X, Y = model()
    key = (w, h, round(scale, 2))
    if key not in _size_cache:
        ok_ch = {c for c in set(Y.tolist()) if size_ok(c, w, h, scale)}
        _size_cache[key] = np.isin(Y, list(ok_ch))
    return _size_cache[key]


_size_cache = {}
_model = None
def model():
    global _model
    if _model is None:
        m = np.load(MODEL)
        _model = (m['X'], m['Y'])
    return _model


def classify(lab, b, scale, k=3, alts=None):
    """Best (char, score, rot) over upright and both 90-degree rotations.
    If alts is a dict it receives the best answer for each rotation."""
    X, Y = model()
    best = None
    for rot in (0, 1, -1):
        v = glyph_vec(lab, b, rot)
        if v is None:
            continue
        w, h = (b['w'], b['h']) if rot == 0 else (b['h'], b['w'])
        ok = _size_mask(w, h, scale)
        if not ok.any():
            continue
        sims = np.where(ok, X @ v, -1.0)
        idx = np.argpartition(-sims, k)[:k]
        votes = collections.Counter()
        for i in idx:
            votes[Y[i]] += sims[i]
        ch, _ = votes.most_common(1)[0]
        sc = float(max(sims[i] for i in idx if Y[i] == ch))
        if alts is not None:
            alts[rot] = (str(ch), sc)
        if rot:
            sc -= 0.02          # prefer upright when it is a tie
        if best is None or sc > best[1]:
            best = (str(ch), sc, rot)
    return best


# ---------------------------------------------------------------- words
def read_glyphs(sheet, min_score=0.80):
    rest, lab, bl = blobs(sheet)
    chars = []
    for b in bl:
        alts = {}
        r = classify(lab, b, sheet.scale, alts=alts)
        if r and r[1] >= min_score:
            ch, sc, rot = r
            chars.append(dict(b, ch=ch, score=sc, rot=rot, alts=alts,
                              cx=b['x'] + b['w'] / 2, cy=b['y'] + b['h'] / 2))
    return chars, lab


PITCH_UNITS = 5.08     # monospace character pitch in SVG units (21.2 px at 4.17 px/unit)


def group_words(chars, scale, join=1.35):
    """Chain characters into words along their reading direction (monospace font:
    use centre-to-centre pitch, not bbox gaps, so narrow letters like 1 and I don't split words).
    Vertical words are chained first and their direction (rot +1/-1) decided afterwards by vote,
    because symmetric glyphs such as '-' read the same both ways."""
    pitch = PITCH_UNITS * scale
    tol = 0.35 * pitch
    words = []
    for vertical in (False, True):
        cs = [c for c in chars if bool(c['rot']) == vertical]
        a, p, lo, ext = ('cx', 'cy', 'x', 'w') if vertical else ('cy', 'cx', 'y', 'h')
        cs.sort(key=lambda c: c[p])
        used = [False] * len(cs)

        def same_line(last, d):
            if d['ch'] in '.,-' or last['ch'] in '.,-':      # small glyphs: inside the band of the other
                big, small = (last, d) if d['ch'] in '.,-' else (d, last)
                return big[lo] - 3 <= small[a] <= big[lo] + big[ext] + 3
            return abs(d[a] - last[a]) <= tol

        for i, c in enumerate(cs):
            if used[i]:
                continue
            grp = [c]; used[i] = True
            while True:
                last = grp[-1]; nxt = None
                for j in range(len(cs)):
                    if used[j]:
                        continue
                    d = cs[j]
                    if d[p] - last[p] > join * pitch:
                        break
                    if 0.5 * pitch <= d[p] - last[p] and same_line(last, d):
                        nxt = j; break
                if nxt is None:
                    break
                used[nxt] = True; grp.append(cs[nxt])
            rot = 0
            if vertical:
                vote = sum((g['alts'].get(1, ('', 0))[1] - g['alts'].get(-1, ('', 0))[1]) for g in grp)
                rot = 1 if vote > 0 else -1
                for g in grp:
                    if g['rot'] != rot and rot in g['alts']:
                        g['ch'], g['score'] = g['alts'][rot]; g['rot'] = rot
                if rot == -1:      # rotated CCW on the page: reads bottom-to-top
                    grp = grp[::-1]
            text = ''.join(g['ch'] for g in grp)
            x0 = min(g['x'] for g in grp); y0 = min(g['y'] for g in grp)
            x1 = max(g['x'] + g['w'] for g in grp); y1 = max(g['y'] + g['h'] for g in grp)
            words.append(dict(text=text, x=x0, y=y0, w=x1 - x0, h=y1 - y0, rot=rot,
                              conf=round(min(g['score'] for g in grp), 3), chars=grp))
    return [w for w in words if any(ch.isalnum() or ch in '+&-' for ch in w['text'])
            and not (w['rot'] and len(w['text']) == 1)]
