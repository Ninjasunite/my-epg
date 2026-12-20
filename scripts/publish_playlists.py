"""Put each person's playlist in its own private gist.

- The first line of IPTV_ACCOUNTS is you: your playlist stays in your main gist (GIST_ID),
  so your current link keeps working.
- Everyone else gets their own secret gist, made automatically the first time.
- Your main gist also gets links.txt with every person's playlist link, so you can send them out.
- Nothing secret is printed in the public run log (no logins, no gist IDs).

Env: GIST_TOKEN, GIST_ID, IPTV_ACCOUNTS. Playlists are read from out/playlists/<name>.m3u
"""
import json, os, shutil, subprocess, sys, tempfile, urllib.request

TOKEN = os.environ['GIST_TOKEN'].strip()
MAIN = os.environ['GIST_ID'].strip().rstrip('/').split('/')[-1]  # accepts the code or the full link
names = [l.split()[0] for l in os.environ.get('IPTV_ACCOUNTS', '').splitlines() if len(l.split()) == 4]
PL = 'out/playlists'

if not names:
    sys.exit('No playlists: every IPTV_ACCOUNTS line needs 4 parts: name server username password')
for n in names:
    if not os.path.exists(f'{PL}/{n}.m3u'):
        sys.exit(f'Playlist for {n} was not built')

def api(method, path, body=None):
    req = urllib.request.Request('https://api.github.com' + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': f'token {TOKEN}', 'Accept': 'application/vnd.github+json',
                                          'User-Agent': 'my-epg'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def git(*args, cwd=None):
    r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        # hide the token if git echoes the address
        sys.exit('git failed: ' + (r.stderr or r.stdout).replace(TOKEN, '***')[-400:])
    return r.stdout

def sync(gist_id, files, keep_only_m3u=None):
    """Copy files {name: text or path} into a gist and push."""
    d = tempfile.mkdtemp()
    git('clone', '-q', f'https://x-access-token:{TOKEN}@gist.github.com/{gist_id}.git', d)
    if keep_only_m3u is not None:
        for f in os.listdir(d):
            if f.endswith('.m3u') and f not in keep_only_m3u:
                os.remove(os.path.join(d, f))
    for name, src in files.items():
        if isinstance(src, str) and os.path.exists(src):
            shutil.copy(src, os.path.join(d, name))
        else:
            open(os.path.join(d, name), 'w', encoding='utf-8').write(src)
    git('config', 'user.name', 'epg-bot', cwd=d)
    git('config', 'user.email', 'epg-bot@users.noreply.github.com', cwd=d)
    git('add', '-A', cwd=d)
    if subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=d).returncode:
        git('commit', '-q', '-m', 'Playlist update', cwd=d)
        git('push', '-q', cwd=d)
    return d

try:
    login = api('GET', '/user')['login']
except Exception:
    login = 'wrap-pay'

# read the name -> gist map kept in your main gist
people = {}
try:
    f = api('GET', f'/gists/{MAIN}')['files'].get('people.json')
    if f and f.get('content'):
        people = json.loads(f['content'])
except Exception as e:
    sys.exit(f'Could not open your main gist (check GIST_ID and GIST_TOKEN): {type(e).__name__}')

owner, others = names[0], names[1:]
for n in others:
    if n not in people:
        g = api('POST', '/gists', {'description': f'{n} TV playlist', 'public': False,
                                   'files': {f'{n}.m3u': {'content': '#EXTM3U\n'}}})
        people[n] = g['id']
        print(f'Made a new private gist for {n}')
    sync(people[n], {f'{n}.m3u': f'{PL}/{n}.m3u'})
    print(f'Updated playlist for {n}')

def link(gid, n):
    return f'https://gist.githubusercontent.com/{login}/{gid}/raw/{n}.m3u?type=.m3u8'

lines = ['Playlist links (send each person only their own):', '']
lines.append(f'{owner}: {link(MAIN, owner)}')
for n in others:
    lines.append(f'{n}: {link(people[n], n)}')
lines += ['', 'Guide link for everyone:', 'https://raw.githubusercontent.com/Ninjasunite/my-epg/epg/epg.xml.gz']

sync(MAIN, {f'{owner}.m3u': f'{PL}/{owner}.m3u', 'people.json': json.dumps(people, indent=1),
            'links.txt': '\n'.join(lines) + '\n'}, keep_only_m3u={f'{owner}.m3u'})
print(f'Updated playlist for {owner} and links.txt')
