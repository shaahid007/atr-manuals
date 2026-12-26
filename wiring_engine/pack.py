"""Build the system-pack page data (King Air pack level) for one traced ATR sheet.

    python3 -I pack.py out/x.json out/x.layout.json out/x.png out/pack/index.html

Adds to the engine output: circuit strips (bus -> C/B -> wire -> pin ...), procedures and fault
isolation tasks per FIN from the indexed manuals, what each item does (ATR system description),
flow modes for the schematic, and the original drawing.
"""
import base64, collections, json, os, re, sqlite3, sys

DB = '/home/claude/atr/atr_manuals.sqlite'
src, lay, png, out = sys.argv[1:5]
lay_v = sys.argv[5] if len(sys.argv) > 5 else None          # optional ladder layout (layout.js ... v)
D = json.load(open(src))
L = json.load(open(lay))
db = sqlite3.connect(DB)
T = {t['id']: t for t in D['terminals']}
C = {c['id']: c for c in D['components']}
FIN = {c['fin']: c for c in D['components']}

# ---------------------------------------------------------------- what each item does (ATR SD 24-31-XX-01002-04CA, sheet text)
SD = '24-31-XX-01002-04CA'
# per-sheet notes: role name, what it does, source (edit notes/<sheet>.roles.json to update)
ROLE = {k: tuple(v) for k, v in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'notes', D['icn'].split('-')[3] + '.roles.json'))).items()}

# ---------------------------------------------------------------- tasks per FIN from the indexed manuals
SPEC = {
    '21PA': [['Type', 'Nickel-cadmium'], ['Voltage', '24 V nominal'], ['Capacity', '43 Ah or 44 Ah (1 hour rate)'],
             ['Protection', 'Thermal switch opens above 71 °C (160 °F)'], ['Location', 'Shelf 6, left electronics rack 80VU · zone 213']],
    '23PA': [['Closes when', 'Main bus > 25 V, CHG ON, no start, 7PA not OVRD'], ['Opens on', 'Thermal runaway, high charge current, shunt open line, battery > 71 °C, engine start'],
             ['High current', '> 150 A for 90 s (SD also gives 230 A)'], ['Runaway', '3 A counted twice in two successive 3-minute periods'], ['Controlled by', 'MFC modules 1B and 2B']],
    '22PA': [['Measures', 'Main battery charge and discharge current'], ['Read by', 'MFC 1B / 2B'], ['If sense line opens', 'Charge contactor opens and locks out; CHG reset does not work']],
    '3KG': [['Function', 'Main battery start contactor'], ['Effect', 'MFC holds 23PA open while 3KG is closed'], ['Coil', 'On 80-11-02']],
    '1PA': [['Function', 'DC EMER/ESS/STBY bus transfer'], ['Inputs here', 'A1 from 9PA (DC BUS 1), B3 from 8PA (DC BUS 2)'], ['Outputs', 'A2, B2 to 24-31-12']],
    '9PA': [['Rating', '50 A push-pull'], ['Panel', '127VU · zone 214'], ['Feeds', 'DC EMER/ESS & STBY bus on primary DC BUS 1 power supply']],
    '8PA': [['Rating', '50 A push-pull'], ['Panel', '124VU · zone 214'], ['Feeds', 'DC EMER/ESS & STBY bus on primary DC BUS 2 power supply']],
    '1PP': [['Bus', '28 VDC 1']], '2PP': [['Bus', '28 VDC 2']], '9PP': [['Carries', 'Main battery feeder (wire 1, cable YV200)']],
    '722VT': [['Positions', '1, 2, 3 with shorting links'], ['Feeds', '9 other diagrams']],
    'DC2': [['Ground', 'DC system 2 power supply and distribution'], ['Stud', '930VN · zone 213']],
}

def tasks(fin):
    dash = re.sub(r'^(\d+)([A-Z]+)$', r'\1-\2', fin)
    rows = db.execute("select dmc, folder, info from dm where aircraft like '%72%' and folder in ('MAINTENANCE_PROCEDURE','FAULT_ISOLATION') "
                      "and dmc not like '%ZZZ%' and (' '||fins||' ' like ? or ' '||fins||' ' like ? or text like ?)",
                      (f'% {fin} %', f'% {dash} %', f'%({fin})%')).fetchall()
    return [dict(dmc=r[0], kind='AFI' if r[1] == 'FAULT_ISOLATION' else 'MP', title=r[2]) for r in rows]

# ATR CIR part records (rebuilt from the ATRnavX database): description, keyword, CMM, supplier code
CIR = json.load(open('/home/claude/atr/partspec_sheet.json'))
def cir_part(pn):
    recs = CIR.get(pn) or []
    if not recs:
        return {}
    s = recs[0]
    g = lambda rx: (re.search(rx, s, re.S) or [None, None])[1]
    cmm = re.findall(r'(CMM \d{2}-\d{2}-\d{2}(?: \([A-Z0-9]+\))?)', s)
    return dict(descr=g(r'<descrForPart>(.*?)</descrForPart>'), keyword=g(r'<partKeyword>(.*?)</partKeyword>'),
                cage=g(r'manufacturerCodeValue="([^"]+)"'), cmm=sorted(set(cmm)))

for c in D['components']:
    for prt in c['parts']:
        prt.update(cir_part(prt['pn']))
    r = ROLE.get(c['fin'])
    c['role'] = dict(name=r[0], text=r[1], src=r[2]) if r else None
    c['tasks'] = tasks(c['fin']) if c['type'] not in ('panel', 'ground') else []
    c['spec'] = SPEC.get(c['fin'], [])

# ---------------------------------------------------------------- component library roles + system rules
dev_of = collections.defaultdict(list)
for d in D['devices']:
    dev_of[d['comp']].append(d)
LIB = {'battery': 'battery', 'busbar': 'busbar', 'cb': 'cb_pushpull', 'contactor': 'contactor', 'relay': 'relay',
       'shunt': 'shunt', 'terminal_block': 'terminal_strip', 'ground': 'ground', 'panel': 'panel'}
for c in D['components']:
    c['lib'] = LIB.get(c['type'], 'item')
    roles = {}
    devs = dev_of[c['id']]
    main_nets = {n for d in devs for n in d['nets']}
    for t in c['terms']:
        tt = T[t]
        if c['lib'] in ('contactor', 'relay'):
            roles[t] = 'main' if tt['net'] in main_nets else ('coil' if tt['pin'] in ('-', '+', 'X1', 'X2') else 'aux')
        elif c['lib'] == 'shunt':
            roles[t] = 'main' if tt['net'] in main_nets else 'sense'
        elif c['lib'] == 'battery':
            roles[t] = 'main' if tt['pin'] in ('+', '-') and any(tt['net'] == s['net'] for s in D['sources']) or tt['pin'] == '-' else 'aux'
        else:
            roles[t] = 'main'
    c['roles'] = {str(k): v for k, v in roles.items()}
    c['coil_here'] = any(v == 'coil' for v in roles.values())

def net_of(fin, pin):
    c = FIN.get(fin)
    for t in (c['terms'] if c else []):
        if (T[t]['pin'] or '') == pin and T[t]['net'] is not None:
            return T[t]['net']

# System logic for ATA 24-31 (MAIN battery), written from the ATR system description. Expressions use the
# control ids below; every rule names its source so it can be checked and updated.
SYSTEM = dict(
    id='24-31', name='Batteries, DC generation', src=SD,
    controls=[
        dict(id='BAT', label='MAIN BAT', sub='21PA connected', kind='source', fin='21PA', on=True, volts=24),
        dict(id='BUS1', label='DC BUS 1', sub='busbar 1PP', kind='source', fin='1PP', on=True, volts=28),
        dict(id='BUS2', label='DC BUS 2', sub='busbar 2PP', kind='source', fin='2PP', on=True, volts=28),
        dict(id='SEL', label='BAT', sub='selector 7PA', kind='selector', options=['OFF', 'ON', 'OVRD'], value='ON'),
        dict(id='CHG', label='MAIN BAT CHG', sub='pushbutton 35PA', kind='pushbutton', on=True),
        dict(id='START', label='ENG START', sub='start signal', kind='momentary', on=False),
    ],
    # off-sheet feeds: charge supply reaches 23PA pin 2 from DC BUS 2 (SD: MAIN charged from DC BUS 2)
    feeds=[dict(net=net_of('23PA', '2'), when='BUS2', volts=28, label='DC BUS 2 charge supply (off this sheet)')],
    rules=[
        dict(fin='23PA', closed='BUS2 && CHG && !START && SEL != "OVRD"',
             why=[['BUS2', 'main bus 2 above 25 V'], ['CHG', 'CHG pushbutton ON'], ['!START', 'no engine starting signal'],
                  ['SEL != "OVRD"', 'BAT selector 7PA not on OVRD']],
             note='Commanded by the MFC (modules 1B and 2B); coil and control on 24-31-13.'),
        dict(fin='3KG', closed='START', why=[['START', 'engine starting selected']],
             note='Main battery start contactor; coil on 80-11-02. While it is closed the MFC holds 23PA open.'),
    ],
)

# ---------------------------------------------------------------- how it works (ATR SD, numbers as written)
HOW = [
    dict(h='Two batteries', p='The ATR 72 DC battery system has a MAIN battery (21PA, 43 Ah or 44 Ah) for engine starting and ground supply, and an EMER battery (72PA, 17 Ah) for emergency supply and propeller feathering. Both are nickel-cadmium, 24 V nominal, on shelf 6 of the left electronics rack 80VU.', mode='batt'),
    dict(h='Charging', p='In flight the batteries are charged at constant potential: MAIN from DC BUS 2, EMER from DC BUS 1. Two Multifunction Computers (MFCs) control the charge contactors (23PA for MAIN) and the protections; modules 1B and 2B look after the MAIN battery.', mode='charge'),
    dict(h='When the charge contactor closes', p='Each MFC closes the charge contactor when the related main bus is above 25 V, the CHG pushbutton is ON, there is no engine starting signal (13KG) and BAT selector 7PA is not on OVRD.', mode='charge'),
    dict(h='Protections that open it', p='Immediate opening and lockout, with FAULT on the CHG pushbutton, BAT CHG FAULT on the MFD and CCAS alerts, on: incipient thermal runaway (3 A counted twice over two successive three-minute periods), high charging current (above 150 A for 90 s, or 230 A for 90 s where the SD gives that value), shunt open line, battery overtemperature above 71 °C (160 °F), and during engine start or crank (ENG START not OFF, START 1 or 2 pressed, 3KG closed, or DC ext pwr contactor 11PG closed).', mode='start'),
    dict(h='Resetting', p='Cycle the related CHG pushbutton. This does not reset a shunt open line (the MFC sensing line is interrupted) or a charge contactor disagree (contacts locked open or closed).', mode=None),
    dict(h='On the ground', p='MAIN battery, through the HOT MAIN BAT BUS, supplies the DC ESS BUS. On the ground only, the main battery can supply the DC GND HDLG BUS when external power is not in use.', mode='batt'),
]

# ---------------------------------------------------------------- IPD order per FIN, from ATR's IPD data modules
# The IASL package (DQA7 / DQA4) is already cut to the fleet's MSNs; inside it, alternates carry part-based
# applicability ("FOR PART ..."), so the first item listed with partStatus pst01 is shown as the main P/N.
XMLZIP = {'ATR72': '/mnt/user-data/uploads/ATR/ATRNavX Standalone/LOGS_C_Tech_RNXS_ATR72_01-Jan-2025_DQA7/data/XML.zip',
          'ATR42': '/mnt/user-data/uploads/ATR/ATRNavX Standalone/LOGS_C_Tech_RNXS_ATR42_01-Jan-2025_DQA4/data/XML.zip'}
def ipd_items(fin, dmcs):
    import zipfile
    try: z = zipfile.ZipFile(XMLZIP[D['aircraft']])
    except Exception: return []
    names = z.namelist()
    fid = re.sub(r'^(\d+)([A-Z]+)$', r'\1-\2', fin)
    out = []
    for dmc in dmcs:
        nm = next((n for n in names if '-' + dmc + '-' in n and 'MAINTENANCE_IPD' in n), None)
        if not nm: continue
        x = z.read(nm).decode('utf-8', 'replace')
        for csn in re.finditer(r'<catalogSeqNumber\b.*?</catalogSeqNumber>', x, re.S):
            if f'functionalItemNumber="{fid}"' not in csn.group(0): continue
            for isn in re.finditer(r'<itemSeqNumber\b([^>]*)>(.*?)</itemSeqNumber>', csn.group(0), re.S):
                at, body = isn.group(1), isn.group(2)
                pn = re.search(r'<partRef partNumberValue="([^"]+)" manufacturerCodeValue="([^"]+)"', body)
                if pn: out.append(dict(pn=pn.group(1), cage=pn.group(2), status=(re.search(r'partStatus="([^"]+)"', at) or [0, ''])[1],
                                       qty=(re.search(r'<quantityPerNextHigherAssy>(\d+)<', body) or [0, ''])[1].lstrip('0')))
    return out

db = sqlite3.connect('/home/claude/atr/atr_manuals.sqlite')
TAILS = []
for msn, reg, model in db.execute("select distinct msn, reg, model from product where aircraft=? order by msn", (D['aircraft'],)):
    sbs = [dict(sb=k, status=v) for k, v in db.execute("select prop, value from product where msn=? and prop like 'SB-24-%' order by prop", (msn,))]
    TAILS.append(dict(reg=reg, msn=msn, model=model, sbs=sbs))

for c in D['components']:
    items = ipd_items(c['fin'], sorted({p_['dmc'] for p_ in c['parts'] if p_.get('dmc')}))
    order = [i['pn'] for i in items]
    main = next((i['pn'] for i in items if i['status'] == 'pst01'), order[0] if order else None)
    seen, parts = set(), []
    for p_ in sorted(c['parts'], key=lambda q: (q['pn'] != main, order.index(q['pn']) if q['pn'] in order else 99)):
        if p_['pn'] in seen: continue
        seen.add(p_['pn'])
        it = next((i for i in items if i['pn'] == p_['pn']), {})
        p_.update(main=p_['pn'] == main, qty=it.get('qty'))
        parts.append(p_)
    c['parts'] = parts

dm = (D['data_modules'] or [{}])[0]
pack = dict(D)
pack.update(layout=L, wire_list=D['redraw']['wire_list'], system=SYSTEM, how=HOW, sd=SD,
            tails=TAILS)
pack['redraw_edges'] = D['redraw']['edges']
if lay_v:
    pack['layout_v'] = json.load(open(lay_v))
for lay_ in [pack['layout']] + ([pack['layout_v']] if lay_v else []):
    for e in lay_['edges']:
        e['pts'] = [[round(x, 1), round(y, 1)] for x, y in e['pts']]
del pack['redraw']
for n in pack['nets']:
    n['paths'] = [[[round(x, 1), round(y, 1)] for x, y in p] for p in n['paths']]
for e in pack['layout']['edges']:
    e['pts'] = [[round(x, 1), round(y, 1)] for x, y in e['pts']]
pack['labels'] = [dict(raw=l['raw'], text=l['text'], fixed=l['fixed']) for l in D['labels'] if l['fixed']]
pack['atr_checks'] = list({(c['a'], c['b'], c['status']): dict(a=c['a'], b=c['b'], status=c['status'], dmc=c['dmc']) for c in D['atr_checks']}.values())
for c in pack['components']:
    c['parts'] = [{k: p_.get(k) for k in ('pn', 'ipd_ref', 'dmc', 'descr', 'keyword', 'cage', 'cmm', 'main', 'qty')} for p_ in c['parts']]
data = json.dumps(pack, separators=(',', ':')).replace('</', '<\\/')
img = 'data:image/png;base64,' + base64.b64encode(open(png, 'rb').read()).decode()
title = f"{dm.get('info', 'Wiring').title()}"
html = open('/home/claude/wiring_engine/smart_template.html').read()
html = html.replace('__TITLE__', 'ATR APP · ' + title).replace('__DATA__', data).replace('__IMG__', img)
open(out, 'w').write(html)
print(len(html), 'bytes')
