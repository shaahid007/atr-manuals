"""Collect ATR's own pin-to-pin links from the fault-isolation data modules (wiringPossibleCause)
into atr_manuals.sqlite table afi_link. These are the 'ATR data' confidence level for the netlist."""
import re, sqlite3, sys, zipfile

DB = '/home/claude/atr/atr_manuals.sqlite'
PKG = {
    'ATR72': '/mnt/user-data/uploads/ATR/ATRNavX Standalone/LOGS_C_Tech_RNXS_ATR72_01-Jan-2025_DQA7/data/XML.zip',
    'ATR42': '/mnt/user-data/uploads/ATR/ATRNavX Standalone/LOGS_C_Tech_RNXS_ATR42_01-Jan-2025_DQA4/data/XML.zip',
}
WPC = re.compile(r'<wiringPossibleCause\b.*?</wiringPossibleCause>', re.S)
END = re.compile(r'<wiringPossibleCause(From|To)>\s*<functionalItemRef functionalItemNumber="([^"]*)"[^>]*/>\s*'
                 r'(?:<contactIdentification contactIdent="([^"]*)"\s*/>)?', re.S)
DMC = re.compile(r'(ATR-A-[0-9A-Z]{2}-[0-9A-Z]{2}-[0-9A-Z]{2}-[0-9A-Z]{5}-421A)')


def fin_compact(f):
    """'22-PA' -> '22PA'; '1-UA-1-A' -> '1UA1A' (base item is the first two parts: 1UA)."""
    return f.replace('-', '')


def fin_base(f):
    p = f.split('-')
    return ''.join(p[:2]) if len(p) >= 2 else f.replace('-', '')


def build():
    db = sqlite3.connect(DB)
    db.execute('drop table if exists afi_link')
    db.execute('create table afi_link (aircraft, dmc, from_fin, from_base, from_pin, to_fin, to_base, to_pin)')
    n = 0
    for ac, path in PKG.items():
        z = zipfile.ZipFile(path)
        for name in z.namelist():
            if '-421A-' not in name:
                continue
            m = DMC.search(name)
            dmc = m.group(1) if m else name
            t = z.read(name).decode('utf-8', 'replace')
            for w in WPC.findall(t):
                ends = {k: (f, (p or '').strip()) for k, f, p in END.findall(w)}
                if 'From' in ends and 'To' in ends:
                    (ff, fp), (tf, tp) = ends['From'], ends['To']
                    db.execute('insert into afi_link values (?,?,?,?,?,?,?,?)',
                               (ac, dmc, fin_compact(ff), fin_base(ff), fp, fin_compact(tf), fin_base(tf), tp))
                    n += 1
    db.execute('create index if not exists afi_link_f on afi_link(from_base)')
    db.execute('create index if not exists afi_link_t on afi_link(to_base)')
    db.commit()
    return n


if __name__ == '__main__':
    print(build(), 'links')
