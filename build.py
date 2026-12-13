"""Build a static Feedcheck site from public GitHub data."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
OUT = HERE / '_site'
REPO = 'xai-org/x-algorithm'
RANKER = 'vm-ranker/params.rs'
HOME = 'home-mixer/params/param.rs'
TRACK = {
    RANKER: {
        'ContentDedupEnabled': 'Remove repeated content',
        'ContentDedupUseMd5': 'Match identical media files',
        'ExcludeIneligibleEngagementHeads': 'Omit flagged engagement signals',
        'NegativityDemotionEnabled': 'Negativity demotion',
        'UserDebiasEnabled': 'Adjust for viewer habits',
        'EnableAuthorDiversity': 'Same-author adjustment',
        'AuthorDiversityDecay': 'Same-author decay',
        'AuthorDiversityFloor': 'Same-author floor',
        'FavoriteWeight': 'Like weight',
        'ReplyWeight': 'Reply weight',
        'QuoteWeight': 'Quote weight',
        'RetweetWeight': 'Repost weight',
        'ShareViaCopyLinkWeight': 'Copy post link weight',
        'OpenLinkWeight': 'Open external link weight',
        'ClickWeight': 'Post click weight',
        'ContClickDwellTimeWeight': 'Time after click weight',
        'ReportWeight': 'Report weight',
        'MuteAuthorWeight': 'Mute author weight',
        'BlockAuthorWeight': 'Block author weight',
        'NotInterestedWeight': 'Not interested weight',
        'BidirectionalFollowReplyWeightBoost': 'Mutual follow reply adjustment',
    },
    HOME: {
        'VMRankerSendContentDedupInputs': 'Send repeated-content information',
        'VMRankerSendEngagementIneligible': 'Send engagement flags',
        'ColdStartFollowerCap': 'Cold start follower ceiling',
        'ColdStartImpressionThreshold': 'Cold start Home view cutoff',
        'ColdStartMaxPostAgeSecs': 'Cold start age limit in seconds',
        'EnableViewerColdStart': 'Cold start by viewer',
        'EnableColdStartThompsonSampling': 'Sample cold start candidates',
        'RescoreCachedPostsOnExplicitRefresh': 'Rescore cached posts on refresh',
    },
}
# A changed source file suspends the associated interpretation until checked.
# The numeric timeline remains useful while an interpretation awaits review.
LOGIC = {
    'cold': ('home-mixer/scorers/author_cold_start.rs',
             '3fc9d0fcf3c5636a175e8b3ab3196dc869e46808e9da898add0de4038e6f698a', 240, 388),
    'repeat': ('vm-ranker/scoring/content_dedup.rs',
               '1ec886cbc95a24344f7e833614d4613eef58da6e2687de1a466ca78b171bc156', 14, 85),
    'bait': ('vm-ranker/scoring/value_model.rs',
             '72979e0e2991a1a3a8f052cd7cc8a18b3cc7da8685c3aab1d1be323534d53adf', 189, 239),
}
PATTERN = re.compile(r'param!\(\s*(\w+)\s*,\s*(?:bool|[ifu]\d+)\s*,\s*"[^"]+"\s*,\s*'
                     r'(true|false|-?\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*,?\s*\)')


def get(host, path):
    conn = http.client.HTTPSConnection(host, timeout=18)
    try:
        headers = {'User-Agent': 'Promptitative-Feedcheck/1'}
        # Use only the job's read-only token for commit metadata on shared runners.
        if host == 'api.github.com' and os.environ.get('FEEDCHECK_ACTIONS_TOKEN'):
            headers['Authorization'] = 'Bearer ' + os.environ['FEEDCHECK_ACTIONS_TOKEN']
        conn.request('GET', path, headers=headers)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError(f'{host} returned HTTP {reply.status}')
        data = reply.read(3000001)
        if len(data) > 3000000 or not data:
            raise ValueError('Incomplete public source')
        return data
    finally:
        conn.close()


def raw(sha, path):
    return get('raw.githubusercontent.com', f'/{REPO}/{sha}/{path}')


def revision(sha):
    if not re.fullmatch('[a-f0-9]{40}', sha):
        raise ValueError('Invalid source revision')
    return sha


def parse(source, path):
    # Keep line breaks for immutable source permalinks. Never execute upstream text.
    code = re.sub(r'//[^\n]*|/\*.*?\*/', lambda m: '\n'*m[0].count('\n'), source, flags=re.S)
    found = {}
    for match in PATTERN.finditer(code):
        key, literal = match.groups()
        if key not in TRACK[path]:
            continue
        if key in found:
            raise ValueError(f'Ambiguous setting {key}')
        value = json.loads(literal.replace('_', ''))
        found[key] = [value, code.count('\n', 0, match.start())+1]
    if not found:
        raise ValueError(f'No tracked settings in {path}')
    for name in TRACK[path]:
        if name not in found and re.search(r'param!\(\s*'+name+r'\s*,', code):
            raise ValueError(f'Unsupported format for {name}')
    return found


def history(now):
    endpoint = f'/repos/{REPO}/commits?sha=main&per_page=100'
    commits = json.loads(get('api.github.com', endpoint))
    cutoff = now - timedelta(days=30)
    chain = []
    for c in commits:
        stamp = datetime.fromisoformat(c['commit']['committer']['date']).astimezone(timezone.utc)
        sha = revision(c['sha'])
        if chain and chain[-1]['parent'] != sha:
            raise ValueError('Nonlinear history. Check source before comparing.')
        if stamp >= cutoff and len(c['parents']) != 1:
            raise ValueError('Expected a single parent for each comparison')
        chain.append(dict(sha=sha, date=stamp.isoformat(), parent=revision(c['parents'][0]['sha'])))
        if stamp < cutoff:
            return list(reversed(chain))
    raise ValueError('Missing baseline before the 30-day window')


def changes(before, after):
    events = []
    for names in TRACK.values():
        for name in names:
            old = before.get(name)
            new = after.get(name)
            if old is new or (old and new and type(old[0]) is type(new[0]) and old[0] == new[0]):
                continue
            events.append(dict(key=name, old=old, new=new,
                               kind='added' if not old else 'removed' if not new else 'changed'))
    return events


def store(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf-8') as temp:
        temp.write(text)
    Path(temp.name).replace(path)
    path.chmod(0o644)


def snapshot(now):
    chain = history(now)
    head = chain[-1]['sha']
    fields = {k: [v, path] for path, names in TRACK.items() for k, v in names.items()}
    prev, checks = None, []
    for point in chain:
        sha = point['sha']
        source = {k: pair for path in TRACK for k, pair in parse(raw(sha, path).decode(), path).items()}
        if prev is not None:
            checks.append({**point, 'events': changes(prev, source)})
        prev = source
    missing = fields.keys() - prev.keys()
    if missing:
        raise ValueError('Latest source missing ' + ', '.join(sorted(missing)))
    for name, (v, line) in prev.items():
        if name.startswith('ColdStart') and (type(v) is not int or v < 0):
            raise ValueError('Unexpected threshold')
        if (name.endswith(('Enabled', 'Md5')) or name.startswith(('VMRanker','Enable','Exclude','Rescore'))) and type(v) is not bool:
            raise ValueError('Unexpected switch')
    reviews = {}
    for name, (path, digest, first, last) in LOGIC.items():
        reviews[name] = {'path':path, 'range':f'L{first}-L{last}',
                         'ok':sha256(raw(head, path)).hexdigest() == digest}
    return dict(asOf=now.isoformat(), since=(now-timedelta(days=30)).isoformat(), head=head,
                fields=fields, current=prev, reviews=reviews, checks=list(reversed(checks)))


def render(data):
    template = (HERE / 'template.html').read_text()
    marker = '/* SNAPSHOT */null'
    if template.count(marker) != 1:
        raise ValueError('Expected one snapshot marker')
    payload = json.dumps(data, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')
    return template.replace(marker, payload)


def main():
    data = snapshot(datetime.now(timezone.utc).replace(microsecond=0))
    page = render(data)
    OUT.mkdir(exist_ok=True)
    for asset in ['card.png', 'mark.svg', 'example.html']:
        (OUT / asset).write_bytes((HERE / asset).read_bytes())
    store(OUT / 'index.html', page)
    print(data['asOf'], data['head'], len(data['checks']), 'public revisions')
    for key, review in data['reviews'].items():
        if not review['ok']:
            print('Withholding interpretation pending review of', key)


if __name__ == '__main__':
    main()
