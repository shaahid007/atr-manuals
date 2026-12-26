"""Extract S1000D warning/caution texts (CIR) from an ATRnavX Neo4j string store.
Usage: python3 -I extract_cir.py <neostore.propertystore.db.strings> <DATA dir> <out.json>"""
import sys, re, json, glob
R = 128
b = open(sys.argv[1], 'rb').read(); n = len(b) // R
ln = [0]*n; nxt = [0]*n
for i in range(n):
    h = b[i*R:i*R+8]; ln[i] = int.from_bytes(h[1:4], 'big'); nxt[i] = int.from_bytes(h[4:8], 'big') | ((h[0] & 0x0F) << 32)
prev = {}
for i in range(n):
    if ln[i] == 120 and 0 <= nxt[i] < n: prev[nxt[i]] = i
def full(i):
    seen = 0
    while i in prev and seen < 20000: i = prev[i]; seen += 1
    out = bytearray(); k = 0
    while 0 <= i < n and k < 20000:
        out += b[i*R+8:i*R+8+min(ln[i], 120)]
        if ln[i] < 120 or not (0 <= nxt[i] < n): break
        i = nxt[i]; k += 1
    return out.decode('utf-8', 'replace')
specs = {}
heads = set(m.start() // R for m in re.finditer(rb'<(?:warning|caution)Spec ', b))
for h in heads:
    s = full(h)
    for sp in re.findall(r'<(?:warning|caution)Spec\b.*?</(?:warning|caution)Spec>', s, re.S):
        num = re.search(r'IdentNumber="([^"]+)"', sp)
        txt = ' '.join(re.sub(r'<[^>]+>', ' ', p) for p in re.findall(r'<warningAndCautionPara[^>]*>(.*?)</warningAndCautionPara>', sp, re.S))
        txt = re.sub(r'\s+', ' ', txt).strip()
        if num and txt: specs.setdefault(num.group(1), txt)
refs = set()
for f in glob.glob(sys.argv[2] + '/*/*.XML'):
    refs |= set(re.findall(r'(?:warning|caution)IdentNumber="([^"]+)"', open(f, encoding='utf-8', errors='replace').read()))
json.dump(specs, open(sys.argv[3], 'w'), indent=1)
print(len(specs), 'specs; referenced', len(refs), 'resolved', len(refs & set(specs)), 'missing', sorted(refs - set(specs)))
