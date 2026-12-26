"""Teach the glyph model the whole ATR drawing font from many sheets.
A word read on a sheet is trusted when it matches one real label from the manual (lexicon.py), either exactly
or after look-alike swaps; each of its glyphs then becomes a labelled example. Run: selftrain.py harvest|build|eval"""
import sys, json, zlib, collections, random, multiprocessing as mp, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import glyphs, lexicon
from sheet import Sheet

STAGED = json.load(open('staged.json'))
RASTER = [s for s in STAGED if s['kind'] == 'WIRING_DIAGRAM' and s['fmt'] == 'raster']


def split(icn):                      # stable train/test split by ICN
    return 'test' if zlib.crc32(icn.encode()) % 5 == 0 else 'train'


def harvest_one(s):
    try:
        sh = Sheet(s['path'])
        chars, lab = glyphs.read_glyphs(sh, min_score=0.70)
        words = glyphs.group_words(chars, sh.scale)
    except Exception as e:
        return s['icn'], [], str(e)
    out = []
    for w in words:
        t = w['text'].strip('-') if w['text'].count('-') >= 2 else w['text']
        cs = w['chars']
        if t != w['text']:
            while cs and cs[0]['ch'] == '-':
                cs = cs[1:]
            while cs and cs[-1]['ch'] == '-':
                cs = cs[:-1]
        if len(t) < 3 or len(cs) != len(t):
            continue
        real = lexicon.snap(t)
        if not real:
            continue
        if not re.match(r'^\d\d-\d\d-\d\d$', real):
            # FINs: trust a fix only where a letter is involved (O/D, I/1...); digit-for-digit swaps
            # inside FINs were wrong half the time when checked by eye
            if any(a != b and a.isdigit() and b.isdigit() for a, b in zip(t, real)):
                continue
        for ch, c in zip(real, cs):
            v = glyphs.glyph_vec(lab, c, c['rot'])
            if v is not None and glyphs.size_ok(ch, *((c['w'], c['h']) if not c['rot'] else (c['h'], c['w'])), sh.scale):
                out.append((ch, ch != c['ch'], v.astype(np.float16)))
    return s['icn'], out, None


def harvest(n=160):
    train = [s for s in RASTER if split(s['icn']) == 'train']
    random.seed(1); random.shuffle(train)
    X, Y, F = [], [], []
    with mp.Pool(2) as p:
        for icn, out, err in p.imap_unordered(harvest_one, train[:n]):
            for ch, fixed, v in out:
                X.append(v); Y.append(ch); F.append(fixed)
    np.savez_compressed('out/harvest.npz', X=np.array(X), Y=np.array(Y), F=np.array(F))
    c = collections.Counter(Y); f = collections.Counter(y for y, ff in zip(Y, F) if ff)
    print('harvested', len(Y), 'glyphs; per class', sorted(c.items())); print('corrected (model was wrong):', sorted(f.items()))


def build(cap=60, keep_old=1, out='glyph_model_v2.npz'):
    old = np.load('glyph_model.npz'); h = np.load('out/harvest_clean2.npz')
    by = collections.defaultdict(list)
    for i, y in enumerate(h['Y']):
        by[y].append(i)
    if keep_old:
        X = [old['X']]; Y = [old['Y']]
    else:                       # old (one-sheet) examples only for characters the harvest lacks
        k = np.array([len(by.get(y, [])) < 30 for y in old['Y']])
        X = [old['X'][k]]; Y = [old['Y'][k]]
    rng = random.Random(2)
    for y, idx in by.items():
        fixed = [i for i in idx if h['F'][i]]; plain = [i for i in idx if not h['F'][i]]
        if len(plain) < 20:            # a rare class learnt only from "fixes" is more likely noise
            fixed = []
        rng.shuffle(fixed); rng.shuffle(plain)
        pick = (fixed[:cap // 2] + plain)[:cap]          # favour the glyphs the old model got wrong
        X.append(h['X'][pick].astype(np.float32)); Y.append(h['Y'][pick])
    X = np.vstack(X); Y = np.concatenate(Y)
    np.savez_compressed(out, X=X, Y=Y)
    print(out, X.shape, sorted(collections.Counter(Y.tolist()).items()))


def eval_one(args):
    s, model = args
    glyphs.MODEL = model; glyphs._model = None
    try:
        glyphs._size_cache.clear()
    except Exception:
        pass
    import text
    try:
        labels, _ = text.read_labels(Sheet(s['path']))
    except Exception as e:
        return None
    r = collections.Counter()
    for l in labels:
        if l['kind'] == 'ata_ref':
            r['ref'] += 1; r['ref_ok'] += l['text'] in lexicon.sheets()
        elif l['kind'] in ('fin', 'panel', 'ground'):
            r['fin'] += 1; r['fin_ok'] += l['text'] in lexicon.fins()
        elif l['kind'] == 'number':
            r['num'] += 1
        elif l['kind'] == 'word':
            r['word'] += 1
    return dict(r)


def evaluate(n=60):
    test = [s for s in RASTER if split(s['icn']) == 'test']
    random.seed(3); random.shuffle(test); test = test[:n]
    for model in sys.argv[3:] or ('glyph_model.npz', 'glyph_model_v2.npz'):
        tot = collections.Counter()
        with mp.Pool(2) as p:
            for r in p.imap_unordered(eval_one, [(s, os.path.abspath(model)) for s in test]):
                if r:
                    tot.update(r)
        print(model, dict(tot), f"refs valid {tot['ref_ok']/max(1,tot['ref']):.1%}  FINs valid {tot['fin_ok']/max(1,tot['fin']):.1%}")




def clean():
    """Drop harvested glyphs whose lexicon label the picture contradicts. The old model reads 6 as 8, and when
    both spellings are real labels the exact (wrong) one wins, so some '8' examples are really 6s."""
    from sklearn.neural_network import MLPClassifier
    src = 'out/harvest_clean.npz' if os.path.exists('out/harvest_clean.npz') else 'out/harvest.npz'
    h = np.load(src); X = h['X'].astype(np.float32); Y = h['Y']; F = h['F']
    rng = np.random.default_rng(1); p = rng.permutation(len(Y)); half = len(p) // 2
    prob = np.zeros(len(Y)); pred = np.empty(len(Y), dtype=Y.dtype)
    for a, b in [(p[:half], p[half:]), (p[half:], p[:half])]:
        c = MLPClassifier((256,), max_iter=60, early_stopping=True, random_state=0).fit(X[a], Y[a])
        P = c.predict_proba(X[b]); k = P.argmax(1)
        pred[b] = c.classes_[k]; prob[b] = P[np.arange(len(b)), k]
    drop = (pred != Y) & (prob > 0.6)
    print('dropping', drop.sum(), collections.Counter(zip(Y[drop].tolist(), pred[drop].tolist())).most_common(12))
    np.savez_compressed('out/harvest_clean.npz', X=h['X'][~drop], Y=Y[~drop], F=F[~drop])


def fix68():
    """Some '8' labels are really 6s (see clean()). In this font a 6 is open at the upper right and an 8 is not:
    measured on the glyph, the two never overlap, so relabel by that."""
    h = np.load('out/harvest_clean.npz'); X = h['X'].astype(np.float32); Y = h['Y'].copy(); F = h['F'].copy()
    def upper_right(v):
        im = v.reshape(32, 32); im = im / im.max()
        ys, xs = np.where(im > 0.3); y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
        H = y1 - y0 + 1; W = x1 - x0 + 1
        return im[y0 + int(0.18 * H):y0 + int(0.42 * H), x0 + int(0.72 * W):x1 + 1].mean()
    i8 = np.where(Y == '8')[0]; f = np.array([upper_right(X[i]) for i in i8]); low = i8[f < 0.36]
    i6 = np.where(Y == '6')[0]; g = np.array([upper_right(X[i]) for i in i6]); high = i6[g > 0.45]
    Y[low] = '6'; F[low] = True; Y[high] = '8'; F[high] = True
    print('relabelled 8->6:', len(low), ' 6->8:', len(high))
    np.savez_compressed('out/harvest_clean2.npz', X=h['X'], Y=Y, F=F)


if __name__ == '__main__':
    a = sys.argv
    if a[1] == 'build':
        build(int(a[2]), int(a[3]), a[4])
    elif a[1] == 'eval':
        evaluate(int(a[2]))
    else:
        {'harvest': harvest, 'clean': clean, 'fix68': fix68}[a[1]](*map(int, a[2:]))
