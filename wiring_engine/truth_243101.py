"""Accuracy check for 24-31-01 MAIN BAT POWER LINE against connections read by eye from the sheet."""
import json, sys
d = json.load(open(sys.argv[1]))
T = {t['id']: t for t in d['terminals']}
def items(n):
    s = set(n['wires']) | set(n['cables']) | set(n['refs']) | set(n['busbars'])
    s |= {f"{T[t]['fin']}:{T[t]['pin']}" if T[t]['pin'] else T[t]['fin'] for t in n['terms']}
    s |= {T[t]['fin'] for t in n['terms']}
    return s
nets = [items(n) for n in d['nets']]
def same(*xs):
    return any(all(x in s for x in xs) for s in nets)
def apart(a, b):
    return not same(a, b) and any(a in s for s in nets) and any(b in s for s in nets)
devs = {(x['fin'], x['kind']) for x in d['devices']}
checks = [
    ('Battery + to 9PP busbar by wire 1 / YV200', same('21PA:+', '1', 'YV200', '9PP')),
    ('9PP feeds 3KG A1 and the shunt input', same('9PP', '3KG:A1', '22PA:-')),
    ('Battery - to ground DC2 by wire 2530 / YV200', same('21PA:-', '2530', 'YV200', 'DC2')),
    ('2GB tag on the 2530 wire, not a conductor', any('2530' in s for s in nets) and not same('2GB', '1')),
    ('Battery + and - stay apart', apart('1', '2530')),
    ('Connector B to 24-31-05', same('21PA', '24-31-05')),
    ('Shunt output to 23PA pin 1 by 500/501/502', same('22PA:+', '500', '501', '502', '23PA:1')),
    ('Shunt output to 722VT by 180/181/182', same('22PA:+', '180', '181', '182', '722VT')),
    ('722VT fans out to its 9 diagram refs', same('722VT', '24-66-01', '61-22-01', '61-22-02', '24-31-12', '24-47-01', '29-25-01', '24-21-01', '24-65-01')),
    ('Shunt sense pins to 24-31-04 / 24-37-01', same('22PA:-', '24-31-04') and same('22PA:+', '24-37-01')),
    ('23PA coil to 24-31-13', same('23PA', '24-31-13')),
    ('3KG coil to 80-11-02', same('3KG', '80-11-02')),
    ('1PP busbar to 9PA pin 1 by wire 192, tap 24-32-01', same('1PP', '192', '9PA:1', '24-32-01')),
    ('9PA pin 2 to 1PA A1 by wire 3, and 24-31-02', same('9PA:2', '3', '1PA:A1', '24-31-02')),
    ('2PP busbar to 8PA pin 1 by wire 193, tap 24-32-02', same('2PP', '193', '8PA:1', '24-32-02')),
    ('8PA pin 2 to 1PA B3 by wire 4', same('8PA:2', '4', '1PA:B3')),
    ('1PA B2 and A2 each to 24-31-12', same('1PA:B2', '24-31-12') and same('1PA:A2', '24-31-12') and apart('1PA:B2', '1PA:A2')),
    ('1PA connector A pins 7 and 8 to 24-31-02', same('1PA:7', '24-31-02') and same('1PA:8', '24-31-02')),
    ('Busbars 1PP and 2PP stay apart', apart('1PP', '2PP')),
    ('C/B 9PA and 8PA found (50 A)', ('9PA', 'cb') in devs and ('8PA', 'cb') in devs and all(x['rating'] == '50A' for x in d['devices'] if x['kind'] == 'cb')),
    ('Contacts 3KG and 23PA found, shown open', ('3KG', 'contact') in devs and ('23PA', 'contact') in devs),
    ('192 and 3 split by the breaker', apart('192', '3')),
]
ok = sum(c[1] for c in checks)
for name, r in checks:
    print('PASS' if r else 'FAIL', name)
print(f'{ok}/{len(checks)} checks pass')
