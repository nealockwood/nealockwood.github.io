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
:root{color-scheme:light dark;--bg:#f7f5ef;--surface:#fffcf6;--ink:#22231f;--muted:#555a50;--line:#d8d5c9;--accent:#135e52;--wash:#e5efe7;--focus:#085b95;--radius:14px}
@media(prefers-color-scheme:dark){:root{--bg:#171c1a;--surface:#202724;--ink:#f2f3ed;--muted:#bdc6bc;--line:#3d4b43;--accent:#a4dfce;--wash:#263e35;--focus:#9cd2fa}}
*,*::before,*::after{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:var(--accent);text-underline-offset:.18em}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.wrap{max-width:915px;margin:auto;padding:clamp(18px,4vw,52px) clamp(14px,4vw,28px) 56px}
.hero{position:relative;padding:clamp(20px,5vw,40px);border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:var(--radius);background:var(--surface)}
.kicker,.mini,.kind{font:650 .72rem/1.4 ui-monospace,SFMono-Regular,Consolas,monospace;letter-spacing:.075em;text-transform:uppercase}
.kicker{color:var(--accent);margin:0 0 10px}
h1{font:normal clamp(2.2rem,6vw,3.65rem)/1.02 Georgia,serif;letter-spacing:-.045em;margin:0 0 10px}
.summary,.rule,.authors,.empty,.missing{color:var(--muted);margin:.3rem 0 0}
.summary{font-size:1rem}.rule,.empty,.missing{font-size:.84rem}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 28px;align-items:center}
.tabs .mini{color:var(--muted);margin-right:4px}
.tabs a{padding:7px 11px;border:1px solid var(--line);border-radius:999px;text-decoration:none;color:var(--ink);white-space:nowrap;background:var(--surface);font-size:.83rem}
.tabs a[aria-current=page]{color:var(--accent);border-color:var(--accent);background:var(--wash);font-weight:700}
h2{font-size:1.18rem;margin:26px 0 11px;display:flex;align-items:baseline;gap:9px}
.count{color:var(--muted);font:500 .78rem ui-monospace,SFMono-Regular,Consolas,monospace}
.cards{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:12px 15px;min-width:0}
.card.hot{border-inline-start:4px solid var(--accent);padding-inline-start:12px}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:10px}
h3{font-size:1.03rem;line-height:1.33;margin:0;font-weight:680;overflow-wrap:anywhere}
.title{color:var(--ink);text-decoration:none;display:inline}
.title:hover{text-decoration:underline}
.score{flex:none;padding:1px 7px;border-radius:6px;color:var(--accent);background:var(--wash);font:650 .78rem/1.7 ui-monospace,SFMono-Regular,Consolas,monospace;font-variant-numeric:tabular-nums}
.authors{font-size:.84rem;overflow-wrap:anywhere}
.meta{display:flex;gap:5px 10px;align-items:center;flex-wrap:wrap;color:var(--muted);margin-top:5px;font-size:.76rem}
.meta a{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
.kind{letter-spacing:.025em;color:var(--accent)}
.tag{border:1px solid var(--line);border-radius:999px;padding:0 7px}
.why{margin:8px 0 0;color:var(--ink);font-size:.86rem;max-width:80ch}
.why b{color:var(--accent);font-size:.77rem;margin-right:3px}
details{margin-top:6px}summary{color:var(--accent);cursor:pointer;width:fit-content;font-size:.82rem}
.abstract{font-size:.86rem;color:var(--muted);max-width:78ch;margin:7px 0 3px;border-inline-start:2px solid var(--line);padding-inline-start:11px;overflow-wrap:anywhere}
footer{color:var(--muted);font-size:.78rem;border-top:1px solid var(--line);margin-top:34px;padding-top:12px}
@media(max-width:430px){.top{gap:6px}.tabs .mini{flex-basis:100%}.card{padding:11px 12px}}
@media print{.wrap{padding:0}.card{break-inside:avoid}}
"""


def esc(value):
    return html.escape(str(value), quote=True)


def card(item, rubric):
    aid, url = esc(item['id']), esc(item['url'])
    score = item['score']
    max_score = 100 if rubric == 'v1' else 10
    badge = f'<span class="score" aria-label="Score {score} out of {max_score}">{score}/{max_score}</span>' if score is not None else ''
    authors = f'<p class="authors">{esc(item["authors"])}</p>' if item['authors'] else ''
    meta = [f'<span class="kind">{esc(KIND_LABEL[item["kind"]])}</span>',
            f'<a href="{url}">{aid}</a>']
    if item['cats']:
        meta.append(f'<span>{esc(" · ".join(item["cats"]))}</span>')
    if item.get('tag'):
        meta.append(f'<span class="tag">{esc(item["tag"])}</span>')
    why = (f'<p class="why"><b>Why flagged</b> {esc(item["why"])}</p>'
           if item['flag'] and item.get('why') else '')
    ab = (f'<details><summary>Abstract</summary><p class="abstract">{esc(item["abstract"])}</p></details>'
          if item['abstract'] else '<p class="missing">Abstract unavailable</p>')
    cls = 'card hot' if item['flag'] else 'card'
    return (f'<li class="{cls}"><article><div class="top"><h3><a class="title" href="{url}">'
            f'{esc(item["title"])}</a></h3>{badge}</div>{authors}'
            f'<div class="meta">{"".join(meta)}</div>{why}{ab}</article></li>')


def page(day, items, days, rubric):
    def pretty(d, full=False):
        date = valid_day(d)
        return f'{date.strftime("%a %b")} {date.day}' + (f', {date.year}' if full else '')
    current = lambda d: ' aria-current="page"' if d == day else ''
    tabs = ''.join(f'<a{current(d)} href="{d}.html">{pretty(d)}</a>' for d in days)
    # Sort by score globally within both lists; ties retain the source order.
    rank = lambda it: it['score'] if it['score'] is not None else -1
    ranked = sorted(items, key=rank, reverse=True)
    flags = [i for i in ranked if i['flag']]
    rest = [i for i in ranked if not i['flag']]
    if rubric == 'v1':
        rule = 'Interest rubric v1 · 70/100 minimum, with research-fit and usefulness checks.'
    else:
        rule = 'Archive · Previous rubric, 6/10 minimum. Not every listing was scored.'
    counts = {k: sum(i['kind'] == k for i in items) for k in KIND_LABEL}
    labels = f'{counts["new"]} new · {counts["cross"]} cross-lists · {counts["replaced"]} revisions'
    def section(title, rows, empty):
        contents = ('<ol class="cards">' + ''.join(card(i, rubric) for i in rows) + '</ol>'
                    if rows else f'<p class="empty">{empty}</p>')
        return f'<section><h2>{title}<span class="count">{len(rows)}</span></h2>{contents}</section>'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>arXiv Reading Desk · {day}</title><style>{CSS}</style></head>
<body><div class="wrap">
<header class="hero"><p class="kicker">arXiv / Economics</p><h1>Reading Desk</h1>
<p class="summary"><time datetime="{day}">{pretty(day, full=True)}</time> · {len(items)} listings · {len(flags)} flagged</p>
<p class="rule">{labels}</p><p class="rule">{rule}</p></header>
<nav class="tabs" aria-label="Recent reports"><span class="mini">Reports</span>{tabs}</nav>
<main>{section("Flagged for reading", flags, "No listings cleared the threshold.")}
{section("Other listings", rest, "All listings cleared the threshold.")}</main>
<footer>Paper links and abstracts from arXiv. Scores are for reading triage, not a judgment of paper quality.</footer>
</div></body></html>
'''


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
    atomic_write(site / 'index.html', pages[days[0]])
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
