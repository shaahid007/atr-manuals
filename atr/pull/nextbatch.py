import json, os, sys
d = json.load(open('wiring_icns.json'))
amm = json.load(open('amm_icns.json'))
B = '/mnt/user-data/uploads/ATR/ATRNavX Standalone'
def staged(r):
    p = r['pc'].split('\\'); pk = p[3]; grp = p[7]
    return os.path.exists(f"{B}/{pk}/data/csdb/csdb/{grp}/{r['icn']}/{r['icn']}.SVG")
have72 = set(r['icn'] for r in d['ATR72'])
a72 = d['ATR72']; a42 = [r for r in d['ATR42'] if r['icn'] not in have72]
W = lambda L: [r for r in L if r['kind'] == 'WIRING_DIAGRAM']
S = lambda L: [r for r in L if r['kind'] != 'WIRING_DIAGRAM']
order = (W(a72) + W(a42) + [r for r in amm if r['ac'] == 'ATR72'] + S(a72) + S(a42) + [r for r in amm if r['ac'] == 'ATR42'])
todo = [r for r in order if not staged(r)]
done = len(order) - len(todo)
fails = set(json.load(open('fails.json'))) if os.path.exists('fails.json') else set()
todo = [r for r in todo if r['pc'] not in fails]
print(f'{done}/{len(order)} staged; {len(todo)} left; {len(fails)} failed', file=sys.stderr)
print(json.dumps([r['pc'] for r in todo[:50]]))
