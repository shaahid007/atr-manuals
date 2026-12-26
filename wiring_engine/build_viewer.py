"""Engine JSON + sheet PNG -> one self-contained viewer page."""
import base64, json, sys
src, png, lay, out = sys.argv[1:5]
d = json.load(open(src))
for n in d['nets']:
    n['paths'] = [[[round(x, 1), round(y, 1)] for x, y in p] for p in n['paths']]
d['layout'] = json.load(open(lay))
for e in d['layout']['edges']:
    e['pts'] = [[round(x, 1), round(y, 1)] for x, y in e['pts']]
d['wire_list'] = d['redraw']['wire_list']
del d['redraw']
d['labels'] = [dict(raw=l['raw'], text=l['text'], fixed=l['fixed']) for l in d['labels'] if l['fixed']]
for c in d['components']:
    c['parts'] = [dict(pn=p['pn'], ipd_ref=p['ipd_ref']) for p in c['parts']]
d['atr_checks'] = [dict(a=c['a'], b=c['b'], status=c['status']) for c in d['atr_checks']]
seen = set(); d['atr_checks'] = [c for c in d['atr_checks'] if not ((c['a'], c['b'], c['status']) in seen or seen.add((c['a'], c['b'], c['status'])))]
data = json.dumps(d, separators=(',', ':')).replace('</', '<\\/')
img = 'data:image/png;base64,' + base64.b64encode(open(png, 'rb').read()).decode()
dm = (d['data_modules'] or [{}])[0]
title = f"{dm.get('title', '')} {dm.get('info', '')}".strip() or 'Wiring diagram'
html = open('/home/claude/wiring_engine/viewer_template.html').read()
html = html.replace('__TITLE__', title).replace('__DATA__', data).replace('__IMG__', img)
open(out, 'w').write(html)
print(len(html), 'bytes ->', out)
