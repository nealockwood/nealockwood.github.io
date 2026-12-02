"""Daily arXiv report.
  python3 arxiv_report.py parse RAW.txt SITE DATE   -> SITE/data/DATE.json (listings)
  python3 arxiv_report.py fill SITE DATE ABS.json   -> merge {"id": "abstract"} into SITE/data/DATE.json
  python3 arxiv_report.py fillapi SITE               -> fill missing abstracts in SITE/data/*.json from the arXiv API (run by GitHub Action)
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

API = 'https://export.arxiv.org/api/query?max_results=200&id_list='

def _get(url, data=None):
    import urllib.request
    req = urllib.request.Request(url, data=data, headers={'User-Agent': 'arxiv-daily-report (github.com/nealockwood)', 'Content-Type': 'application/json'})
    return urllib.request.urlopen(req, timeout=30).read()

def arxiv_abstracts(ids, batch=50, tries=3):
    """Abstracts from the arXiv API (3s between calls, retries), then Semantic Scholar for anything left."""
    import time, xml.etree.ElementTree as ET
    ns, out = {'a': 'http://www.w3.org/2005/Atom'}, {}
    for k in range(0, len(ids), batch):
        for t in range(tries):
            time.sleep(3 if t == 0 else 20 * t)
            try:
                root = ET.fromstring(_get(API + ','.join(ids[k:k + batch])))
                break
            except Exception as e:
                print('arXiv API failed:', e)
                root = None
        for e in (root.findall('a:entry', ns) if root is not None else []):
            if e.find('a:summary', ns) is not None:
                out[re.sub(r'v\d+$', '', e.find('a:id', ns).text.rsplit('/abs/', 1)[-1])] = e.find('a:summary', ns).text
    left = [i for i in ids if i not in out]
    for t in range(3):  # Semantic Scholar's shared pool often answers 429
        if not left:
            break
        try:
            time.sleep(15 * t)
            res = json.loads(_get('https://api.semanticscholar.org/graph/v1/paper/batch?fields=abstract',
                                  json.dumps({'ids': ['arXiv:' + i for i in left]}).encode()))
            out.update({i: r['abstract'] for i, r in zip(left, res) if r and r.get('abstract')})
            break
        except Exception as e:
            print('Semantic Scholar failed:', e)
    left = [i for i in ids if i not in out]
    for k in range(0, len(left), 40):  # OpenAlex, via arXiv DOIs; abstract stored as an inverted index
        try:
            q = '|'.join('10.48550/arxiv.' + i for i in left[k:k + 40])
            res = json.loads(_get(f'https://api.openalex.org/works?per-page=50&select=doi,abstract_inverted_index&filter=doi:{q}'))
            for w in res['results']:
                inv = w.get('abstract_inverted_index')
                if inv:
                    pos = sorted((p, word) for word, ps in inv.items() for p in ps)
                    out[w['doi'].lower().rsplit('arxiv.', 1)[-1]] = ' '.join(word for _, word in pos)
        except Exception as e:
            print('OpenAlex failed:', e)
    return out

def fill(items, abs_):
    for i in items:
        if not i['abstract'] and abs_.get(i['id']):
            i['abstract'] = detex(' '.join(abs_[i['id']].split()))
    return [i['id'] for i in items if not i['abstract']]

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
:root{color-scheme:dark;--bg:#0b0d10;--card:#13161b;--ink:#e6e8eb;--mute:#8a919c;--line:#22262d;--acc:#7aa2f7;--chip:#1b1f26}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 Inter,-apple-system,system-ui,'Segoe UI',sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:860px;margin:0 auto;padding:32px 18px 72px}
header h1{font-size:1.5rem;font-weight:600;letter-spacing:-.01em;margin:0 0 4px}header p{margin:0;color:var(--mute);font-size:13px}
nav{display:flex;gap:6px;flex-wrap:wrap;margin:20px 0 28px;font-size:13px}
nav a{padding:6px 12px;border:1px solid var(--line);border-radius:8px;text-decoration:none;color:var(--mute);background:var(--card)}
nav a:hover{color:var(--ink);border-color:#3a404a}nav a.on{color:var(--ink);border-color:var(--acc);box-shadow:inset 0 -2px 0 var(--acc)}
h2{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--mute);margin:36px 0 12px}
.p{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:10px 0}
.p.f{border-color:#2c3a55;box-shadow:inset 3px 0 0 var(--acc)}
.t{font-size:1.02rem;font-weight:600;color:var(--ink);text-decoration:none}.t:hover{color:var(--acc)}
.a{color:var(--mute);font-size:.88rem;margin:3px 0}
.m{font-size:12px;color:var(--mute);display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:4px}.m a{color:var(--acc);text-decoration:none}
.s{color:var(--acc);font-weight:600;border:1px solid #2c3a55;padding:0 7px;border-radius:5px}.c{background:var(--chip);border:1px solid var(--line);padding:0 7px;border-radius:5px}
.ab{margin:10px 0 2px;width:var(--abw,68ch);min-width:min(240px,100%);max-width:100%;resize:horizontal;overflow:auto;padding-left:12px;border-left:2px solid var(--line);font-size:.86rem;line-height:1.55;color:#b4bac4;text-align:justify;hyphens:auto}
.wctl{display:flex;align-items:center;gap:8px;margin-top:10px;font-size:12px;color:var(--mute)}.wctl input{accent-color:var(--acc);width:180px}
details summary{cursor:pointer;font-size:12px;color:var(--acc);margin-top:6px;list-style:none}details summary::-webkit-details-marker{display:none}
details summary::before{content:'\\25B8  '}details[open] summary::before{content:'\\25BE  '}
"""

def card(it, flagged):
    sc = it.get('score')
    meta = [f'<span class="c">{html.escape(c)}</span>' for c in it['cats']]
    if it['kind'] != 'new':
        meta.insert(0, f"<span>{'revised' if it['kind']=='replaced' else 'cross-list'}</span>")
    meta.insert(0, f'<a href="{it["url"]}">{it["id"]}</a>')
    if flagged:
        meta.append(f'<span class="s">{sc}/10</span>')
    out = [f'<div class="p{" f" if flagged else ""}"><a class="t" href="{it["url"]}">{html.escape(it["title"])}</a>',
           f'<div class="a">{html.escape(it["authors"])}</div><div class="m">{" ".join(meta)}</div>']
    if it['abstract']:
        ab = f'<p class="ab">{html.escape(it["abstract"])}</p>'
        out.append(f'<details{" open" if flagged else ""}><summary>Abstract</summary>{ab}</details>')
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
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}}</script><script async src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script></head>
<body><div class="wrap"><header><h1>arXiv econ, {nice(day)}</h1><p>{len(items)} listings: {n['new']} new, {n['cross']} cross-lists, {n['replaced']} revisions. {len(flagged)} flagged (score &ge; {THRESH}).</p>
<label class="wctl">Abstract width <input id="abw" type="range" min="40" max="120" value="68"></label></header>
<nav>{tabs}</nav>{''.join(body)}</div><script>(function(){{var r=document.getElementById('abw'),d=document.documentElement;function set(v,clear){{d.style.setProperty('--abw',v+'ch');if(clear)document.querySelectorAll('.ab').forEach(function(e){{e.style.width=''}})}}
try{{var v=localStorage.getItem('abw');if(v){{r.value=v;set(v)}}}}catch(e){{}}
r.addEventListener('input',function(){{set(r.value,true);try{{localStorage.setItem('abw',r.value)}}catch(e){{}}}})}})();</script></body></html>"""

def build(site):
    # only days that have been scored get a page
    days = sorted({os.path.basename(p)[:10] for p in glob.glob(f'{site}/data/????-??-??.scores.json')}, reverse=True)[:NTABS]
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
        miss = [i['id'] for i in items if not i['abstract']]
        miss = fill(items, arxiv_abstracts(miss)) if miss else []
        json.dump(items, open(f'{site}/data/{day}.json', 'w'), indent=1, ensure_ascii=False)
        print(len(items), 'listings;', len(miss), 'missing abstracts' + (': ' + API + ','.join(miss) if miss else ''))
    elif cmd == 'fill':
        site, day, absf = sys.argv[2:5]
        p = f'{site}/data/{day}.json'
        items = json.load(open(p))
        miss = fill(items, json.load(open(absf)))
        json.dump(items, open(p, 'w'), indent=1, ensure_ascii=False)
        print(len(miss), 'still missing', miss)
    elif cmd == 'fillapi':  # fill missing abstracts from the arXiv API for every saved day
        site = sys.argv[2]
        for p in sorted(glob.glob(f'{site}/data/????-??-??.json')):
            items = json.load(open(p))
            miss = [i['id'] for i in items if not i['abstract']]
            if miss:
                left = fill(items, arxiv_abstracts(miss))
                json.dump(items, open(p, 'w'), indent=1, ensure_ascii=False)
                print(p, len(miss) - len(left), 'filled,', len(left), 'still missing')
    elif cmd == 'build':
        print('built', build(sys.argv[2]))
