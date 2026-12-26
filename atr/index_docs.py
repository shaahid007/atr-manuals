"""Index supporting PDFs (CMM, SIL, SB, EOs, mod lists, ATR docs) page by page into the manuals SQLite."""
import sqlite3, subprocess, glob, os, re, sys
root = '/mnt/user-data/uploads/ATR'
db = sqlite3.connect(sys.argv[1]); c = db.cursor()
c.executescript("""create table if not exists doc(id integer primary key, kind text, ata text, title text, path text, pages int, words int);
create virtual table if not exists doc_fts using fts5(doc_id unindexed, page unindexed, kind, title, text);""")
c.execute('delete from doc'); c.execute('delete from doc_fts')
kinds = {'CMM': 'CMM', 'SIL': 'SIL', 'SB': 'SB', 'EOs and Supporting Docs': 'EO', 'Mod List': 'MODLIST', 'ATR Docs': 'ATRDOC'}
for folder, kind in kinds.items():
    for p in sorted(glob.glob(f'{root}/{folder}/**/*', recursive=True)):
        if not p.lower().endswith('.pdf'): continue
        info = subprocess.run(['pdfinfo', p], capture_output=True, text=True).stdout
        pages = int((re.findall(r'Pages:\s+(\d+)', info) or ['0'])[0])
        name = os.path.basename(p); rel = os.path.relpath(p, root)
        m = re.search(r'(\d\d)-(\d\d)-(\d\d)', name) or re.search(r'/(\d\d)/', rel)
        ata = m.group(0).strip('/') if m else ''
        title = re.sub(r'\.pdf(\.pdf)?$', '', name, flags=re.I).replace('_', ' ')
        words = 0
        c.execute('insert into doc(kind,ata,title,path,pages,words) values(?,?,?,?,?,0)', (kind, ata, title, rel, pages))
        did = c.lastrowid
        for pg in range(1, pages + 1):
            t = subprocess.run(['pdftotext', '-layout', '-f', str(pg), '-l', str(pg), p, '-'], capture_output=True, text=True).stdout
            words += len(t.split())
            if t.strip(): c.execute('insert into doc_fts values(?,?,?,?,?)', (did, pg, kind, title, t))
        c.execute('update doc set words=? where id=?', (words, did))
        print(kind, pages, 'pages', words, 'words', title[:70])
db.commit()
