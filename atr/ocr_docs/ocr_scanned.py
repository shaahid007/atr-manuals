import sqlite3, subprocess, os, glob, sys
db = sqlite3.connect('/home/claude/atr/atr_manuals.sqlite'); c = db.cursor()
rows = c.execute("select id,title,path,pages from doc where words < pages*40").fetchall()
for did, title, rel, pages in rows:
    src = os.path.join('/mnt/user-data/uploads/ATR', rel)
    words = 0
    for pg in range(1, pages + 1):
        base = f'/home/claude/atr/ocr_docs/d{did}_p{pg}'
        subprocess.run(['pdftoppm', '-r', '200', '-gray', '-png', '-f', str(pg), '-l', str(pg), '-singlefile', src, base], check=True)
        subprocess.run(['tesseract', base + '.png', base, '--psm', '3'], capture_output=True)
        t = open(base + '.txt', encoding='utf-8', errors='replace').read()
        os.remove(base + '.png')
        words += len(t.split())
        if t.strip(): c.execute('insert into doc_fts values(?,?,?,?,?)', (did, pg, 'OCR', title, t))
    c.execute('update doc set words=? where id=?', (words, did)); db.commit()
    print(title, pages, 'pages ->', words, 'words (OCR)')
