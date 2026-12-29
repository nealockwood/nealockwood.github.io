"""Build the arXiv reading desk from a listing-only digest and independent scores.

Usage:
    arxiv_report.py parse RAW.txt SITE YYYY-MM-DD [--offline]
    arxiv_report.py fill SITE YYYY-MM-DD ABS.json
    arxiv_report.py fillapi SITE [YYYY-MM-DD]
    arxiv_report.py build SITE

V1 score file: {"rubric":"v1","papers":{"2612.01234":{
    "fit":45,"use":15,"evidence":15,"tag":"Monetary transmission","why":"..."}}}
Legacy score maps remain supported for archival display.
"""
import argparse
import datetime
import glob
import html
import json
import os
from pathlib import Path
import re
import tempfile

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

THRESH, NTABS = 70, 5
ID_RE = re.compile(r'(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-zA-Z.-]*/[0-9]{7})')
DATE_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
KIND_LABEL = {'new': 'New', 'cross': 'Cross-list', 'replaced': 'Revision'}
COMPONENTS = {
    'fit': {0, 15, 30, 45, 55},
    'use': {0, 5, 10, 15, 25},
    'evidence': {0, 5, 10, 15, 20},
}
FIELDS = {'fit', 'use', 'evidence', 'why', 'tag'}
BS = '\\\\'


def valid_day(value):
    if not DATE_RE.fullmatch(value):
        raise ValueError('report date must be YYYY-MM-DD')
    return datetime.date.fromisoformat(value)


def clean(value):
    return detex(' '.join(value.split()))


def parse(raw):
    """Extract only public arXiv fields from plain-text arXiv announcements."""
    body = raw.replace('\r\n', '\n').replace('\r', '\n').split('%%%---', 1)[0]
    out = {}
    for block in re.split(r'\n(?:-{20,}|%-%-[%-]*)[ \t]*\n', body):
        m = re.search(r'^' + re.escape(BS) +
                      r'[ \t]*\narXiv:[ \t]*(\S+)(?:[ \t]+(\(\*cross-listing\*\)))?[ \t]*\n(.*)',
                      block, re.S | re.M | re.I)
        if not m:
            continue
        identifier = re.sub(r'v[0-9]+$', '', m.group(1))
        if not ID_RE.fullmatch(identifier):
            continue
        cross = m.group(2) is not None
        parts = re.split(r'\n' + re.escape(BS) + r'[ \t]*\n', m.group(3), maxsplit=1)
        head = parts[0]
        abstract = parts[1].strip() if len(parts) > 1 else ''
        abstract = re.sub(r'\\{2}\s*\(\s*https?://\S+\s*,.*?\)\s*$', '', abstract, flags=re.S).strip()
        # Stop at an arXiv-specific URL or block boundary, not arbitrary mail headers/footers.
        abstract = re.split(r'\n\(\s*https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/', abstract, maxsplit=1)[0]
        fields = {}
        for k, v in re.findall(r'^([A-Za-z-]+): ([^\n]*(?:\n[ \t]+[^\n]+)*)', head, re.M):
            fields[k.casefold()] = ' '.join(v.split())
        revised = 'replaced with revised version' in head.casefold()
        kind = 'replaced' if revised else ('cross' if cross else 'new')
        if not fields.get('title'):
            continue
        item = dict(id=identifier, kind=kind, title=clean(fields['title']),
                    authors=clean(fields.get('authors', '')), cats=fields.get('categories', '').split(),
                    abstract=clean(abstract), url='https://arxiv.org/abs/' + identifier)
        old = out.get(identifier)
        if old is None:
            out[identifier] = item
        elif not old['abstract'] and item['abstract']:
            old['abstract'] = item['abstract']
        if old and old['kind'] == 'cross' and kind == 'new':
            old['kind'] = 'new'
    return list(out.values())


def checked_items(items):
    if not isinstance(items, list) or not items:
        raise ValueError('report contains no listings')
    normalized, seen = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('listing row must be an object')
        aid = item.get('id')
        if not isinstance(aid, str) or not ID_RE.fullmatch(aid):
            raise ValueError('invalid arXiv identifier')
        if aid in seen:
            raise ValueError('duplicate arXiv ID: ' + aid)
        seen.add(aid)
        kind = item.get('kind')
        if kind not in KIND_LABEL:
            raise ValueError('invalid listing type for ' + aid)
        title, authors, abstract = (item.get(k) for k in ('title', 'authors', 'abstract'))
        cats = item.get('cats')
        if (not all(isinstance(v, str) for v in (title, authors, abstract))
                or not title.strip() or not isinstance(cats, list)
                or not all(isinstance(v, str) for v in cats)):
            raise ValueError('invalid listing metadata for ' + aid)
        normalized.append(dict(id=aid, kind=kind, title=title.strip(), authors=authors.strip(),
                               cats=cats, abstract=abstract.strip(),
                               url='https://arxiv.org/abs/' + aid))
    return normalized


def load_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'{path.name}: duplicate JSON key {key}')
            result[key] = value
        return result
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)


def score_items(items, scores):
    if not isinstance(scores, dict):
        raise ValueError('score file must be a JSON object')
    if 'rubric' not in scores:
        # Archive pages predate complete coverage and use a 0–10 scale.
        for item in items:
            row = scores.get(item['id'], {})
            val = row.get('score') if isinstance(row, dict) else None
            item['score'] = val if type(val) is int and 0 <= val <= 10 else None
            item['flag'] = item['score'] is not None and item['score'] >= 6
        return 'legacy'
    if scores.get('rubric') == 'ten-point-v1':
        if set(scores) != {'rubric', 'papers'} or not isinstance(scores['papers'], dict):
            raise ValueError('expected ten-point-v1 with a papers object')
        papers = scores['papers']
        expected = {item['id'] for item in items}
        if expected != papers.keys():
            raise ValueError('ten-point scores must cover every arXiv ID exactly once')
        for item in items:
            row = papers[item['id']]
            if not isinstance(row, dict) or 'score' not in row or set(row) - {'score', 'low_confidence'}:
                raise ValueError('each ten-point row must contain score and optionally low_confidence')
            val = row['score']
            low_confidence = row.get('low_confidence', False)
            if type(low_confidence) is not bool:
                raise ValueError('low_confidence must be a boolean')
            if type(val) is not int or not 0 <= val <= 10:
                raise ValueError('score must be an integer 0–10')
            if not item['abstract'] and val > 3:
                raise ValueError('title-only score must not exceed 3')
            if low_confidence and val < 6:
                raise ValueError('low_confidence requires a relevance score of at least 6')
            item.update(score=val, flag=val >= 6 and not low_confidence, low_confidence=low_confidence)
        return 'ten-point-v1'
    if set(scores) != {'rubric', 'papers'} or scores['rubric'] != 'v1' or not isinstance(scores['papers'], dict):
        raise ValueError('expected v1 rubric with a papers object')
    papers = scores['papers']
    expected = {item['id'] for item in items}
    missing, extra = sorted(expected - papers.keys()), sorted(papers.keys() - expected)
    if missing or extra:
        raise ValueError(f'invalid v1 coverage; missing={missing}, extra={extra}')
    for item in items:
        aid, row = item['id'], papers[item['id']]
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError('invalid score row for ' + aid)
        for key, allowed in COMPONENTS.items():
            if type(row[key]) is not int or row[key] not in allowed:
                raise ValueError(f'invalid {key} bucket for {aid}')
        for key, limit in (('why', 160), ('tag', 40)):
            if not isinstance(row[key], str) or not 1 <= len(row[key].strip()) <= limit:
                raise ValueError(f'invalid {key} text for {aid}')
            if any(ord(c) < 32 or ord(c) == 127 for c in row[key]):
                raise ValueError(f'invalid control character in {key} for {aid}')
        score = sum(row[k] for k in COMPONENTS)
        if not item['abstract'] and score > 39:
            raise ValueError('no-abstract score exceeds 39 for ' + aid)
        item.update(score=score, why=row['why'].strip(), tag=row['tag'].strip(),
                    flag=bool(item['abstract']) and score >= THRESH
                    and row['fit'] >= 30 and row['use'] >= 10)
    return 'v1'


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
    if sc is not None and sc > 10:
        sc = f'{sc / 10:g}'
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

def page(day, items, days, rubric):
    cutoff = 7 if rubric == 'v1' else 6
    flagged = sorted([i for i in items if i['flag']], key=lambda i: -i['score'])
    low_confidence = sorted([i for i in items if i.get('low_confidence')], key=lambda i: -i['score'])
    rest = [i for i in items if not i['flag'] and not i.get('low_confidence')]
    nice = lambda d: datetime.date.fromisoformat(d).strftime('%a %b %-d')
    tabs = ''.join(f'<a class="{"on" if d == day else ""}" href="{d}.html">{nice(d)}</a>' for d in days)
    n = {k: sum(i['kind'] == k for i in items) for k in ('new', 'cross', 'replaced')}
    body = [f'<h2>Flagged ({len(flagged)})</h2>' + (''.join(card(i, True) for i in flagged) or '<p>Nothing cleared the bar today.</p>')]
    if low_confidence:
        body.append(f'<h2>Relevant, but low confidence ({len(low_confidence)})</h2>'
                    + ''.join(card(i, False) for i in low_confidence))
    for k, lab in (('new', 'New'), ('cross', 'Cross-lists'), ('replaced', 'Revisions')):
        xs = [i for i in rest if i['kind'] == k]
        if xs:
            body.append(f'<h2>{lab} ({len(xs)})</h2>' + ''.join(card(i, False) for i in xs))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>arXiv econ {day}</title><style>{CSS}</style>
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}}</script><script async src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script></head>
<body><div class="wrap"><header><h1>arXiv econ, {nice(day)}</h1><p>{len(items)} listings: {n['new']} new, {n['cross']} cross-lists, {n['replaced']} revisions. {len(flagged)} flagged (score &ge; {cutoff}).</p>
<label class="wctl">Abstract width <input id="abw" type="range" min="40" max="120" value="68"></label></header>
<nav>{tabs}</nav>{''.join(body)}</div><script>(function(){{var r=document.getElementById('abw'),d=document.documentElement;function set(v,clear){{d.style.setProperty('--abw',v+'ch');if(clear)document.querySelectorAll('.ab').forEach(function(e){{e.style.width=''}})}}
try{{var v=localStorage.getItem('abw');if(v){{r.value=v;set(v)}}}}catch(e){{}}
r.addEventListener('input',function(){{set(r.value,true);try{{localStorage.setItem('abw',r.value)}}catch(e){{}}}})}})();</script></body></html>"""

def atomic_write(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as tmp:
        tmp.write(contents)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def write_json(path, contents):
    atomic_write(path, json.dumps(contents, indent=1, ensure_ascii=False) + '\n')


def build(site):
    site = Path(site)
    days = sorted({p.name[:10] for p in (site / 'data').glob('????-??-??.scores.json')
                   if DATE_RE.fullmatch(p.name[:10])}, reverse=True)[:NTABS]
    if not days:
        raise ValueError('no scored reports found')
    pages = {}
    for day in days:
        valid_day(day)
        items = checked_items(load_json(site / 'data' / f'{day}.json'))
        rubric = score_items(items, load_json(site / 'data' / f'{day}.scores.json'))
        pages[day] = page(day, items, days, rubric)
    # Do not touch the current report until the whole visible archive validates.
    for day, contents in pages.items():
        atomic_write(site / f'{day}.html', contents)
    atomic_write(site / 'index.html', pages[days[0]].replace(f'href="{days[0]}.html"', 'href="index.html"', 1))
    return days


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command', required=True)
    p = sub.add_parser('parse')
    p.add_argument('raw', type=Path)
    p.add_argument('site', type=Path)
    p.add_argument('day')
    p.add_argument('--offline', action='store_true')
    p = sub.add_parser('fill')
    p.add_argument('site', type=Path)
    p.add_argument('day')
    p.add_argument('abstracts', type=Path)
    p = sub.add_parser('fillapi')
    p.add_argument('site', type=Path)
    p.add_argument('day', nargs='?')
    p = sub.add_parser('build')
    p.add_argument('site', type=Path)
    args = cli.parse_args()
    try:
        data = args.site / 'data'
        day = getattr(args, 'day', None)
        if day is not None:
            valid_day(day)
        if args.command == 'parse':
            items = checked_items(parse(args.raw.read_text(encoding='utf-8-sig')))
            missing = [i['id'] for i in items if not i['abstract']]
            if missing and not args.offline:
                missing = fill(items, arxiv_abstracts(missing))
            write_json(data / f'{day}.json', items)
            print(f'{len(items)} listings; {len(missing)} without abstract')
        elif args.command == 'fill':
            path = data / f'{day}.json'
            items = checked_items(load_json(path))
            left = fill(items, load_json(args.abstracts))
            write_json(path, items)
            print(f'{len(left)} still without abstract')
        elif args.command == 'fillapi':
            paths = ([data / f'{day}.json'] if day else
                     sorted(data.glob('????-??-??.json')))
            for path in paths:
                # Preserve historical fields (and Git diffs) on enrichment.
                items = load_json(path)
                checked_items(items)
                miss = [i['id'] for i in items if not i['abstract']]
                if miss:
                    left = fill(items, arxiv_abstracts(miss))
                    if len(left) != len(miss):
                        write_json(path, items)
                    print(f'{path.name}: {len(miss) - len(left)} filled; {len(left)} still without abstract')
        else:
            print('built', ', '.join(build(args.site)))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        cli.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
