"""Rebuild long strings from a Neo4j 4.x dynamic string store (128-byte records) and pull out
S1000D warning/caution specs (the CIR texts that procedures reference by W/C number)."""
import sys, re, json
R = 128
def read(path):
    b = open(path, 'rb').read()
    n = len(b) // R
    def chain(idx):
        out = bytearray(); seen = 0
        while 0 <= idx < n and seen < 5000:
            rec = b[idx*R:(idx+1)*R]
            hb = rec[0]; length = int.from_bytes(rec[1:4], 'big'); nxt = int.from_bytes(rec[4:8], 'big') | ((hb & 0x0F) << 32)
            out += rec[8:8+min(length, 120)]
            if nxt in (0xFFFFFFFFF, 0xFFFFFFFF) or length < 120: break
            idx = nxt; seen += 1
        return out.decode('utf-8', 'replace')
    return b, n, chain
if __name__ == '__main__':
    b, n, chain = read(sys.argv[1])
    specs = {}
    for m in re.finditer(rb'<(warning|caution)Spec id="', b):
        idx = m.start() // R
        if m.start() % R != 8:  # spec must start at the beginning of a record's data
            continue
        s = chain(idx)
        end = s.find('Spec>')
        s = s[:end+5]
        num = re.search(r'(?:warning|caution)IdentNumber="([^"]+)"', s)
        txt = ' '.join(re.sub(r'<[^>]+>', ' ', p).strip() for p in re.findall(r'<warningAndCautionPara>(.*?)</warningAndCautionPara>', s, re.S))
        if num: specs[num.group(1)] = re.sub(r'\s+', ' ', txt).strip()
    json.dump(specs, open(sys.argv[2], 'w'), indent=1)
    print(len(specs), 'specs'); print(list(specs.items())[:4])
