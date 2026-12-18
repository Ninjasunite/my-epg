"""Build Russ's custom EPG (and optional playlists) from layout.json.

Steps:
  1. Download the iptv-epg.org country guides.
  2. Link each channel in layout.json to a guide channel (by guide ID, then by name, then by call sign).
  3. Write out/epg.xml.gz: our channel IDs, real schedules where found, and name blocks
     for event, PPV and 24/7 channels so nothing shows "No information".
  4. If IPTV_ACCOUNTS is set, write one playlist per TV to out/playlists/<name>.m3u.

Usage: python3 scripts/build_epg.py layout.json out
Env:
  EPG_URL          public link of the finished guide (written into the playlists)
  IPTV_ACCOUNTS    one TV per line: "name server username password" (kept in GitHub Secrets)
  GUIDE_DIR        optional folder with already downloaded guide files (for testing)
"""
import gzip, json, os, re, sys, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET

LAYOUT, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
GUIDES = ['ca', 'us', 'gb', 'au', 'nz', 'jm']
GUIDE_URL = 'https://iptv-epg.org/files/epg-{}.xml.gz'

# Which guides to search for each of our groups.
def guides_for(group):
    head = group.split(' | ')[0]
    return {'CA': ['ca'], 'CA FR': ['ca'], 'US': ['us'], 'UK': ['gb'], 'Ireland': ['gb'],
            'Australia': ['au', 'nz'], 'Caribbean': ['jm', 'us']}.get(head, GUIDES)

def is_event(group):
    return group == 'PPV' or group.startswith('Events | ') or '24/7' in group

# ---------- name keys ----------
NOISE = r'\b(UHD|FHD|HD|SD|4K|8K|RAW|HEVC|HDTV|TV|CHANNEL|NETWORK|THE|CANADA|CA|US|USA|UK|AU|FEED|DT)\b'
def norm(s):
    s = unicodedata.normalize('NFKD', s)
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).upper()
    return s

def name_keys(name):
    n = norm(name).replace('&', ' AND ').replace('+', ' PLUS ')
    n = re.sub(r'\(([^)]*)\)', r' \1 ', n)
    full = re.sub(r'[^A-Z0-9]', '', n)
    short = re.sub(r'[^A-Z0-9]', '', re.sub(NOISE, ' ', n))
    keys = {k for k in (full, short) if len(k) >= 2}
    # "TSN 1" == "TSN1", "BBC ONE" == "BBC 1"
    for k in list(keys):
        keys.add(k.replace('ONE', '1').replace('TWO', '2').replace('THREE', '3').replace('FOUR', '4'))
    return keys

NOT_CALL = {'WEST', 'WILD', 'WIRE', 'WISH', 'WORD', 'KIDS', 'WORK', 'KING', 'WOOD', 'WOLF', 'WINE', 'WEEK', 'KICK', 'KNOW'}
def call_signs(text):
    out = set()
    for m in re.finditer(r'\b([WK][A-Z]{2,3})(?:-?(?:DT|TV|LD|CD)\d?)?\b', norm(text)):
        if m.group(1) not in NOT_CALL:
            out.add(m.group(1))
    return out

# ---------- load guides ----------
def open_guide(code):
    local = os.environ.get('GUIDE_DIR')
    if local:
        for name in (f'epg-{code}.xml.gz', f'epg-{code}.xml'):
            p = os.path.join(local, name)
            if os.path.exists(p):
                return gzip.open(p) if p.endswith('.gz') else open(p, 'rb')
        return None
    try:
        req = urllib.request.Request(GUIDE_URL.format(code), headers={'User-Agent': 'my-epg-builder'})
        return gzip.open(urllib.request.urlopen(req, timeout=300))
    except Exception as e:
        print(f'  ! could not download guide {code}: {e}')
        return None

def read_channels(code):
    """Return {guide_id: [display names]} for one country guide."""
    f = open_guide(code)
    chans = {}
    if not f:
        return chans
    for ev, el in ET.iterparse(f, events=('end',)):
        if el.tag == 'channel':
            chans[el.get('id')] = [d.text or '' for d in el.findall('display-name')]
            el.clear()
        elif el.tag == 'programme':
            break  # channels come first in XMLTV files
    return chans

print('Reading guide channel lists...')
guide_chans = {}  # code -> {id: names}
for code in GUIDES:
    guide_chans[code] = read_channels(code)
    print(f'  {code}: {len(guide_chans[code])} channels')

# indexes per guide
idx_id, idx_name, idx_call = {}, {}, {}
for code, chans in guide_chans.items():
    ii, nn, cc = {}, {}, {}
    for gid, names in chans.items():
        ii[gid.lower()] = gid
        for nm in names + [gid.split('.')[0]]:
            for k in name_keys(nm):
                nn.setdefault(k, gid)
            for cs in call_signs(nm):
                cc.setdefault(cs, gid)
    idx_id[code], idx_name[code], idx_call[code] = ii, nn, cc

# ---------- match ----------
layout = json.load(open(LAYOUT))
links = {}   # our id -> (code, guide id)
stats = {'by_id': 0, 'by_name': 0, 'by_call': 0, 'none': 0, 'events': 0}
for ch in layout:
    our = f"c{ch['stream_id']}"
    ch['tvg_id'] = our
    if is_event(ch['group']):
        stats['events'] += 1
        continue
    hit = None
    pid = (ch.get('epg_id') or '').lower()
    for code in guides_for(ch['group']):
        if pid and pid in idx_id[code]:
            hit = (code, idx_id[code][pid]); stats['by_id'] += 1; break
    if not hit:
        for code in guides_for(ch['group']):
            for k in sorted(name_keys(ch['name']), key=len, reverse=True):
                if k in idx_name[code]:
                    hit = (code, idx_name[code][k]); break
            if hit:
                stats['by_name'] += 1; break
    if not hit and 'Local' in ch['group']:
        for code in guides_for(ch['group']):
            for cs in call_signs(ch['name']):
                if cs in idx_call[code]:
                    hit = (code, idx_call[code][cs]); break
            if hit:
                stats['by_call'] += 1; break
    if hit:
        links[our] = hit
    else:
        stats['none'] += 1
print('Matching:', stats)

# lists for tuning the matching (saved next to the guide)
json.dump({code: chans for code, chans in guide_chans.items()},
          gzip.open(os.path.join(OUT, 'guide_channels.json.gz'), 'wt', encoding='utf-8'))
json.dump([{'stream_id': ch['stream_id'], 'name': ch['name'], 'group': ch['group'], 'epg_id': ch.get('epg_id', '')}
           for ch in layout if not is_event(ch['group']) and ch['tvg_id'] not in links],
          open(os.path.join(OUT, 'unmatched.json'), 'w'), indent=0)

# guide id -> list of our ids, per guide
wanted = {}
for our, (code, gid) in links.items():
    wanted.setdefault(code, {}).setdefault(gid, []).append(our)

# ---------- write EPG ----------
now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
def ts(dt):
    return dt.strftime('%Y%m%d%H%M%S +0000')

WIN_START, WIN_END = ts(now - timedelta(hours=3)), ts(now + timedelta(days=3))
def keep_window(el):
    # keep only shows from 3 hours ago to 3 days ahead, so TVs load the guide fast
    return (el.get('stop') or '') >= WIN_START and (el.get('start') or '') <= WIN_END

epg_path = os.path.join(OUT, 'epg.xml.gz')
matched_with_data = set()
with gzip.open(epg_path, 'wt', encoding='utf-8', compresslevel=9) as out:
    out.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="my-epg">\n')
    for ch in layout:
        logo = f'<icon src="{escape(ch["logo"], {chr(34): "&quot;"})}"/>' if ch.get('logo') else ''
        out.write(f'<channel id="{ch["tvg_id"]}"><display-name>{escape(ch["name"])}</display-name>{logo}</channel>\n')

    # real schedules, copied under our channel IDs
    for code in GUIDES:
        targets = wanted.get(code)
        if not targets:
            continue
        f = open_guide(code)
        if not f:
            continue
        for ev, el in ET.iterparse(f, events=('end',)):
            if el.tag != 'programme':
                if el.tag == 'channel':
                    el.clear()
                continue
            ours = targets.get(el.get('channel'))
            if ours and keep_window(el):
                for our in ours:
                    el.set('channel', our)
                    out.write(ET.tostring(el, encoding='unicode').strip() + '\n')
                    matched_with_data.add(our)
            el.clear()

    # name blocks for everything without a schedule
    for ch in layout:
        if ch['tvg_id'] in matched_with_data:
            continue
        hours = 2 if is_event(ch['group']) else 3
        title = escape(ch['name'])
        sub = escape(ch['title'])
        start = now - timedelta(hours=6)
        while start < now + timedelta(hours=48):
            end = start + timedelta(hours=hours)
            out.write(f'<programme start="{ts(start)}" stop="{ts(end)}" channel="{ch["tvg_id"]}">'
                      f'<title>{title}</title><desc>{sub}</desc></programme>\n')
            start = end
    out.write('</tv>\n')

real = len(matched_with_data)
print(f'Guide written: {epg_path}')
print(f'  channels: {len(layout)}, with real schedules: {real}, with name blocks: {len(layout) - real}')
json.dump({'built': now.isoformat(), 'stats': stats, 'real_schedules': real, 'channels': len(layout)},
          open(os.path.join(OUT, 'report.json'), 'w'), indent=1)

# ---------- playlists (only when logins are provided as secrets) ----------
accounts = [l.split() for l in os.environ.get('IPTV_ACCOUNTS', '').splitlines() if l.strip()]
if accounts:
    epg_url = os.environ.get('EPG_URL', '')
    pdir = os.path.join(OUT, 'playlists')
    os.makedirs(pdir, exist_ok=True)
    for acc in accounts:
        if len(acc) != 4:
            print('  ! skipped an account line that does not have 4 parts')
            continue
        tv, server, user, pw = acc
        server = server.rstrip('/')
        if not server.startswith('http'):
            server = 'http://' + server
        lines = [f'#EXTM3U url-tvg="{epg_url}" x-tvg-url="{epg_url}"']
        for ch in layout:
            name = ch['name'].replace(',', ' ')
            lines.append(f'#EXTINF:-1 tvg-id="{ch["tvg_id"]}" tvg-name="{name}" tvg-logo="{ch.get("logo", "")}" '
                         f'group-title="{ch["title"]}",{name}')
            lines.append(f'{server}/live/{user}/{pw}/{ch["stream_id"]}.ts')
        open(os.path.join(pdir, f'{tv}.m3u'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
        print(f'  playlist written for {tv}')
