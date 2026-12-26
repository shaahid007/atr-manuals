"""Roll up a batch run: quality metrics against the manual's own vocabulary, FIN index, cross-sheet links.
Usage: analyze.py <run dir under out/> [baseline summary for a same-sheets comparison]"""
import json, collections, statistics as st, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lexicon

RUN = sys.argv[1] if len(sys.argv) > 1 else 'all'
OUT = f'out/{RUN}'
rs = [json.loads(l) for l in open(f'{OUT}/_summary.jsonl')]
staged = {s['icn']: s for s in json.load(open('staged.json'))}
SHEETS, FINS = lexicon.sheets(), lexicon.fins()


def metrics(icn):
    j = json.load(open(f'{OUT}/{icn}.json'))
    T, C, N, L = j['terminals'], j['components'], j['nets'], j['labels']
    fins = [c['fin'] for c in C if c.get('fin')]
    refs = [r for n in N for r in n['refs']]
    chk = collections.Counter(c['status'].split(' ')[0] for c in j['atr_checks'])
    return j, dict(comps=len(C), terms=len(T), nets=len(N), labels=len(L),
                   pin_rate=sum(1 for t in T if t['pin']) / max(1, len(T)),
                   net_rate=sum(1 for t in T if t['net'] is not None) / max(1, len(T)),
                   fins=len(fins), fins_ok=sum(f in FINS for f in fins),
                   refs=len(refs), refs_ok=sum(r in SHEETS for r in refs),
                   wires=sum(len(n['wires']) for n in N), **{'chk_' + k: v for k, v in chk.items()})


def main():
    M = collections.Counter(); per = {}
    fin_index = collections.defaultdict(set); wire_index = collections.defaultdict(set)
    edges = collections.Counter()
    for r in rs:
        fmt = staged[r['icn']]['fmt']
        M[f'{fmt}:{"ok" if r["ok"] else "fail"}'] += 1
        if not r['ok']:
            M['err:' + (r.get('err') or '')[:40]] += 1
            continue
        j, m = metrics(r['icn']); m['fmt'] = fmt; per[r['icn']] = m
        sn = lexicon.sheet_no(r['icn'])
        for c in j['components']:
            if c.get('fin') and c['fin'] in FINS:
                fin_index[c['fin']].add(sn)
        for n in j['nets']:
            for w in n['wires']:
                wire_index[w].add(sn)
            for ref in n['refs']:
                if ref in SHEETS and ref != sn:
                    edges[(sn, ref)] += 1
    print('== run', dict(M))
    for fmt in ('raster', 'vector'):
        P = [p for p in per.values() if p['fmt'] == fmt]
        if not P:
            continue
        S = lambda k: sum(p[k] for p in P)
        print(f'== {fmt}: {len(P)} sheets; median comps {st.median(p["comps"] for p in P)}, terms {st.median(p["terms"] for p in P)}, '
              f'nets {st.median(p["nets"] for p in P)}; pins read {st.mean(p["pin_rate"] for p in P):.0%}, '
              f'terminals on a net {st.mean(p["net_rate"] for p in P):.0%}')
        print(f'   FINs real {S("fins_ok")}/{S("fins")} = {S("fins_ok")/max(1,S("fins")):.1%};  sheet refs real {S("refs_ok")}/{S("refs")} = {S("refs_ok")/max(1,S("refs")):.1%}')
        chk = collections.Counter()
        for p in P:
            chk.update({k[4:]: v for k, v in p.items() if k.startswith('chk_')})
        print('   AFI pin-to-pin checks', dict(chk))
    linked = {a for a, b in edges} | {b for a, b in edges}
    print(f'== link graph: {len(edges)} sheet-to-sheet links over {len(linked)} sheets; FIN index {len(fin_index)} FINs; wire index {len(wire_index)} wire numbers')
    if len(sys.argv) > 2:
        base = {json.loads(l)['icn']: json.loads(l) for l in open(sys.argv[2])}
        same = [i for i in per if i in base and base[i]['ok']]
        bdir = os.path.dirname(sys.argv[2]) or 'out'
        bOUT = 'out/all'
        old = collections.Counter(); new = collections.Counter()
        for i in same:
            j = json.load(open(f'{bOUT}/{i}.json'))
            fins = [c['fin'] for c in j['components'] if c.get('fin')]; refs = [r for n in j['nets'] for r in n['refs']]
            old.update(fins=len(fins), fins_ok=sum(f in FINS for f in fins), refs=len(refs), refs_ok=sum(r in SHEETS for r in refs),
                       wires=sum(len(n['wires']) for n in j['nets']), nets=len(j['nets']),
                       terms=len(j['terminals']), pins=sum(1 for t in j['terminals'] if t['pin']))
            p = per[i]
            new.update(fins=p['fins'], fins_ok=p['fins_ok'], refs=p['refs'], refs_ok=p['refs_ok'], wires=p['wires'], nets=p['nets'],
                       terms=p['terms'], pins=round(p['pin_rate'] * p['terms']))
        print(f'== same {len(same)} sheets, before -> after')
        for k in ('fins_ok', 'fins', 'refs_ok', 'refs', 'wires', 'nets', 'terms', 'pins'):
            print(f'   {k:8s} {old[k]:6d} -> {new[k]:6d}')
        print(f'   FINs real {old["fins_ok"]/old["fins"]:.1%} -> {new["fins_ok"]/new["fins"]:.1%};  refs real {old["refs_ok"]/old["refs"]:.1%} -> {new["refs_ok"]/new["refs"]:.1%}')
    json.dump(dict(per=per, fin_index={f: sorted(s) for f, s in fin_index.items()},
                   wire_index={w: sorted(s) for w, s in wire_index.items()},
                   edges=[[a, b, n] for (a, b), n in edges.items()]), open(f'{OUT}/_analysis.json', 'w'))


main()
