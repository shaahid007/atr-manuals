"""What labels on an ATR wiring sheet can be: built from the manual itself (sheet list, IPD, AFI, DM text).
Used to (1) teach the glyph model from verified reads and (2) snap misread labels to real ones."""
import sqlite3, json, re, collections, functools, os

DB = '/home/claude/atr/atr_manuals.sqlite'
WIRING = '/home/claude/atr/pull/wiring_icns.json'

# look-alikes of the ATR drawing font, as the glyph model confuses them
CONF = {
    '6': '85G', '8': '6B930', '5': '6S', '3': '8', '9': '8', '0': '8OD', '1': 'I7', '7': '1', '2': 'Z',
    'S': '5', 'I': '1', 'O': '0D', 'D': '0O', 'B': '8', 'G': '6', 'Z': '2',
}
DIGIT = {'S': '5', 'I': '1', 'O': '0', 'D': '0', 'B': '8', 'G': '6', 'Z': '2', 'L': '1', 'T': '7'}


def sheet_no(icn):
    g = icn.split('-')[3]
    return f'{g[0:2]}-{g[2:4]}-{g[4:6]}'


@functools.lru_cache(None)
def sheets():
    w = json.load(open(WIRING))
    return frozenset(sheet_no(r['icn']) for L in w.values() for r in L if r['kind'] == 'WIRING_DIAGRAM')


@functools.lru_cache(None)
def fins():
    db = sqlite3.connect(DB)
    v = set()
    for (f,) in db.execute('select fins from dm where fins is not null'):
        v.update(x.replace('-', '').upper() for x in f.split())
    for (f,) in db.execute('select distinct fin from ipd'):
        if f:
            v.add(f.replace('-', '').upper())
    for row in db.execute('select from_base, to_base, from_fin, to_fin from afi_link'):
        v.update(x.upper() for x in row if x)
    for (t,) in db.execute('select text from dm'):
        v.update(re.findall(r'\b\d{1,4}V[UNTRS]\b', t))
    v.update(f'DC{i}' for i in range(1, 40))
    vf = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vector_fins.json')
    if os.path.exists(vf):                     # FINs printed on the vector sheets: exact text from ATR
        v.update(json.load(open(vf)))
    return frozenset(x for x in v if re.match(r'^\d{1,4}[A-Z]{2}\d?$|^\d{1,4}[A-Z]{3}$|^\d{3}V[UNTRS]$|^DC\d{1,2}$', x))


def by_len(words):
    d = collections.defaultdict(list)
    for w in words:
        d[len(w)].append(w)
    return d


@functools.lru_cache(None)
def _index():
    return by_len(sheets()), by_len(fins())


def candidates(t, maxdiff=None):
    """Real labels t could be a misread of: same length, every difference a known look-alike.
    Returns (ndiff, word) sorted by ndiff."""
    S, F = _index()
    out = []
    is_ref = re.match(r'^[\dA-Z]{2}-[\dA-Z]{2}-[\dA-Z]{2}$', t)
    if maxdiff is None:
        maxdiff = 1 if (is_ref or len(t) <= 5) else 2
    if is_ref:
        # a sheet number is all digits: a letter in it can only be its one digit look-alike
        t = ''.join(DIGIT.get(c, c) for c in t)
        if not re.match(r'^\d\d-\d\d-\d\d$', t):
            return []
    pool = S.get(len(t), []) if is_ref else F.get(len(t), [])
    for w in pool:
        n = 0
        for a, b in zip(t, w):
            if a != b:
                if b not in CONF.get(a, ''):
                    n = 99; break
                n += 1
                if n > maxdiff:
                    break
        if n <= maxdiff:
            out.append((n, w))
    return sorted(out)


def snap(t):
    """Best unique real label for t, or None. Exact hits win; otherwise the one candidate with fewest swaps."""
    c = candidates(t)
    if not c:
        return None
    if c[0][0] == 0:
        return c[0][1]
    best = [w for n, w in c if n == c[0][0]]
    return best[0] if len(best) == 1 else None
