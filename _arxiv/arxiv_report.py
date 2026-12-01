"""Daily arXiv report.
  python3 arxiv_report.py parse RAW.txt SITE DATE   -> SITE/data/DATE.json (listings)
  python3 arxiv_report.py build SITE                 -> SITE/index.html + SITE/YYYY-MM-DD.html for last 5 days
Scores live in SITE/data/DATE.scores.json: {"2611.38545": {"score": 7}}; flag if score >= THRESH.
"""
import sys, re, json, glob, os, html, datetime

THRESH, NTABS = 6, 5
ACC = {"'": "\u0301", '`': "\u0300", '"': "\u0308", '^': "\u0302", '~': "\u0303", 'c': "\u0327", 'v': "\u030c", 'u': "\u0306"}

def detex(s):
    s = re.sub(r"\\([\'`\"^~])\{?\\?([A-Za-z])\}?|\\([cvu])\{\\?([A-Za-z])\}", lambda m: (m.group(2) or m.group(4)) + ACC[m.group(1) or m.group(3)], s)
    s = re.sub(r'\\(?:textit|textbf|emph)\{([^}]*)\}', r'\1', re.sub(r'\\cite\w*\{[^}]*\}', '[cite]', s))
    s = s.replace('\\oe', '\u0153').replace('\\ss', '\u00df').replace('\\o ', '\u00f8')
    return __import__('unicodedata').normalize('NFC', s.replace('{', '').replace('}', '') if '$' not in s else s)

def parse(raw):
    body = raw.split('%%%---')[0]
    items = []
    for block in re.split(r'\n(?:-{20,}|%-%-[%-]*)\n', body):
        m = re.search(r'^\\\\\narXiv:(\S+)( \(\*cross-listing\*\))?\n(.*)', block, re.S | re.M)
        if not m:
            continue
        aid, cross, rest = m.group(1), bool(m.group(2)), m.group(3)
        parts = rest.split('\n\\\\\n')
        head = parts[0]
        abstract = parts[1].strip() if len(parts) > 1 else ''
        abstract = re.sub(r'\\\\ \( https?://\S+ ,.*?\)\s*$', '', abstract).strip()
        f = {}
        for k, v in re.findall(r'^([A-Za-z-]+): (.*(?:\n  .*)*)', head, re.M):
            f[k] = ' '.join(v.split())
        replaced = 'replaced with revised version' in head
        items.append(dict(id=aid, kind='replaced' if replaced else ('cross' if cross else 'new'),
                          title=detex(f.get('Title', '')), authors=detex(f.get('Authors', '')),
                          cats=f.get('Categories', '').split(), comments=f.get('Comments', ''),
                          abstract=detex(' '.join(abstract.split())), url=f'https://arxiv.org/abs/{aid}'))
    return items

CSS = """
*{box-sizing:border-box}body{margin:0;background:#fff;color:#111;font:16px/1.5 Georgia,'Times New Roman',serif}
.wrap{max-width:820px;margin:0 auto;padding:24px 16px 64px}
header h1{font-size:1.5rem;margin:0 0 4px}header p{margin:0;color:#555;font-size:14px}
nav{display:flex;gap:4px;flex-wrap:wrap;margin:16px 0 24px;font-size:14px;border-bottom:1px solid #ccc}
nav a{padding:6px 12px;text-decoration:none;color:#333;border:1px solid transparent;border-bottom:none;margin-bottom:-1px}
nav a.on{border-color:#ccc;background:#fff;color:#111;font-weight:600}
h2{font-size:1.1rem;margin:32px 0 8px;border-bottom:1px solid #ccc;padding-bottom:4px}
.p{padding:12px 0;border-bottom:1px solid #e5e5e5}
.t{font-size:1.05rem;font-weight:600;color:#111;text-decoration:none}.t:hover{text-decoration:underline}
.a{color:#444;font-size:.92rem;margin:2px 0}
.m{font-size:13px;color:#666;display:flex;gap:8px;flex-wrap:wrap;margin-top:2px}.m a{color:#666}
.ab{margin:6px 0 0;font-size:.95rem}
"""

def card(it, flagged):
    sc = it.get('score')
    meta = [f'<span class="c">{html.escape(c)}</span>' for c in it['cats']]
    if it['kind'] != 'new':
        meta.insert(0, f"<span>{'revised' if it['kind']=='replaced' else 'cross-list'}</span>")
    meta.insert(0, f'<a href="{it["url"]}">{it["id"]}</a>')
    out = [f'<div class="p"><a class="t" href="{it["url"]}">{html.escape(it["title"])}</a>',
           f'<div class="a">{html.escape(it["authors"])}</div><div class="m">{" ".join(meta)}</div>']
    if it['abstract']:
        out.append(f'<p class="ab">{html.escape(it["abstract"])}</p>')
    return ''.join(out) + '</div>'

def page(day, items, days):
    flagged = sorted([i for i in items if (i.get('score') or 0) >= THRESH], key=lambda i: -i['score'])
    rest = [i for i in items if i not in flagged]
    nice = lambda d: datetime.date.fromisoformat(d).strftime('%a %b %-d')
    tabs = ''.join(f'<a class="{"on" if d == day else ""}" href="{d}.html">{nice(d)}</a>' for d in days)
    n = {k: sum(i['kind'] == k for i in items) for k in ('new', 'cross', 'replaced')}
    body = [f'<h2>Flagged ({len(flagged)})</h2>' + (''.join(card(i, True) for i in flagged) or '<p>Nothing cleared the bar today.</p>')]
    for k, lab in (('new', 'New'), ('cross', 'Cross-lists'), ('replaced', 'Revisions')):
        xs = [i for i in rest if i['kind'] == k]
        if xs:
            body.append(f'<h2>{lab} ({len(xs)})</h2>' + ''.join(card(i, False) for i in xs))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>arXiv econ {day}</title><style>{CSS}</style>
<script>window.MathJax={{tex:{{inlineMath:[['$','$']]}}}}</script><script async src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script></head>
<body><div class="wrap"><header><h1>arXiv econ, {nice(day)}</h1><p>{len(items)} listings: {n['new']} new, {n['cross']} cross-lists, {n['replaced']} revisions. {len(flagged)} flagged (score &ge; {THRESH}).</p></header>
<nav>{tabs}</nav>{''.join(body)}</div></body></html>"""

def build(site):
    days = sorted({os.path.basename(p)[:10] for p in glob.glob(f'{site}/data/????-??-??.json')}, reverse=True)[:NTABS]
    for d in days:
        items = json.load(open(f'{site}/data/{d}.json'))
        sp = f'{site}/data/{d}.scores.json'
        sc = json.load(open(sp)) if os.path.exists(sp) else {}
        for i in items:
            i.update(sc.get(i['id'], {}))
        h = page(d, items, days)
        open(f'{site}/{d}.html', 'w').write(h)
        if d == days[0]:
            open(f'{site}/index.html', 'w').write(h.replace(f'href="{d}.html"', 'href="index.html"', 1))
    return days

if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'parse':
        raw, site, day = sys.argv[2:5]
        os.makedirs(f'{site}/data', exist_ok=True)
        items = parse(open(raw).read())
        json.dump(items, open(f'{site}/data/{day}.json', 'w'), indent=1, ensure_ascii=False)
        print(len(items), 'listings')
    elif cmd == 'build':
        print('built', build(sys.argv[2]))
