"""Mark every reading on every sheet as exact / verified / probable / unverified, against ATR's own data,
and write the review list (everything not exact or verified). Usage: verify.py <run dir under out/>

exact       vector sheet: the text is in the file, nothing was read off a picture
verified    raster read that is, unchanged, a real sheet number or a FIN the manual uses (IPD / AFI / AMM)
probable    raster read that became a real sheet number / FIN only after a look-alike swap (6/8, O/D ...)
unverified  no independent check exists yet (wire numbers, pins, words) or the read matches nothing real
"""
import json, sys, os, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lexicon

RUN = f"out/{sys.argv[1] if len(sys.argv) > 1 else 'v3'}"
staged = {s['icn']: s for s in json.load(open('staged.json'))}
SHEETS, FINS = lexicon.sheets(), lexicon.fins()
KINDS = {'fin': 'FIN', 'panel': 'FIN', 'ground': 'FIN', 'ata_ref': 'sheet ref', 'number': 'wire no.', 'pin': 'pin'}


def status(l, vector):
    if vector:
        return 'exact'
    k = l['kind']
    if k in ('fin', 'panel', 'ground'):
        if l['text'] in FINS:
            return 'probable' if l['fixed'] else 'verified'
        return 'unverified'
    if k == 'ata_ref':
        if l['text'] in SHEETS:
            return 'probable' if l['fixed'] else 'verified'
        return 'unverified'
    return 'unverified'


def main():
    tally = collections.defaultdict(collections.Counter)
    review = []
    sheets = 0
    for line in open(f'{RUN}/_summary.jsonl'):
        r = json.loads(line)
        if not r['ok']:
            continue
        sheets += 1
        vector = staged[r['icn']]['fmt'] == 'vector'
        j = json.load(open(f"{RUN}/{r['icn']}.json"))
        for l in j['labels']:
            k = KINDS.get(l['kind'])
            if not k:
                continue
            s = status(l, vector)
            tally[k][s] += 1
            if s in ('probable', 'unverified'):
                review.append(dict(icn=r['icn'], kind=k, text=l['text'], raw=l['raw'], status=s, box=l['box'], rot=l['rot']))
    print(f'{sheets} sheets')
    for k, c in tally.items():
        n = sum(c.values())
        print(f'  {k:9s} {n:6d}  ' + '  '.join(f'{s} {c[s]/n:.0%}' for s in ('exact', 'verified', 'probable', 'unverified')))
    json.dump(review, open(f'{RUN}/_review.json', 'w'))
    print('review list:', len(review), 'items;', collections.Counter(x['kind'] for x in review))


main()
