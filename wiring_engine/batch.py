"""Run the engine over every staged wiring sheet. Resumable: skips sheets already in the summary.

    python3 -I batch.py [workers]
Writes out/all/<ICN>.json and one line per sheet in out/all/_summary.jsonl.
"""
import json, os, sys, time, signal, collections, traceback
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, 'out', os.environ.get('RUN', 'all'))
SUM = os.path.join(OUT, '_summary.jsonl')


class Timeout(Exception):
    pass


def _alarm(*_):
    raise Timeout()


def one(r):
    import engine
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(180)
    t0 = time.time()
    rec = dict(icn=r['icn'], ac=r['ac'], kind=r['kind'])
    try:
        data, s = engine.run(r['path'], r['ac'])
        signal.alarm(0)
        json.dump(data, open(os.path.join(OUT, r['icn'] + '.json'), 'w'), separators=(',', ':'))
        st = collections.Counter(c['status'].split(' ')[0] for c in data['atr_checks'])
        rec.update(ok=True, stats=data['stats'], checks=dict(st), prefix=data['wire_prefix'],
                   dms=[d['dmc'] for d in data['data_modules']],
                   refs=sorted({x for n in data['nets'] for x in n['refs']}),
                   fins=sorted({c['fin'] for c in data['components']}),
                   with_parts=sum(1 for c in data['components'] if c['parts']),
                   types=dict(collections.Counter(c['type'] for c in data['components'])))
    except Timeout:
        rec.update(ok=False, err='timeout 180 s')
    except Exception as e:
        signal.alarm(0)
        rec.update(ok=False, err=f'{type(e).__name__}: {e}'[:300], tb=traceback.format_exc()[-800:])
    rec['secs'] = round(time.time() - t0, 1)
    return rec


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    rows = [r for r in json.load(open(os.path.join(HERE, 'staged.json'))) if r['kind'] == 'WIRING_DIAGRAM']
    done = set()
    if os.path.exists(SUM):
        done = {json.loads(l)['icn'] for l in open(SUM)}
    todo = [r for r in rows if r['icn'] not in done]
    print(f'{len(done)} done, {len(todo)} to run', flush=True)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    with Pool(n, maxtasksperchild=40) as pool, open(SUM, 'a') as f:
        for i, rec in enumerate(pool.imap_unordered(one, todo), 1):
            f.write(json.dumps(rec) + '\n'); f.flush()
            if i % 50 == 0:
                print(i, 'sheets', flush=True)
    print('finished', flush=True)
