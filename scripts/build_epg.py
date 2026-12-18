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
saved = os.environ.get('GUIDE_CHANNELS')   # saved lists, for testing the matching without downloads
if saved:
    guide_chans = json.load(gzip.open(saved, 'rt', encoding='utf-8'))
for code in GUIDES:
    if not saved:
        guide_chans[code] = read_channels(code)
    print(f'  {code}: {len(guide_chans.get(code, {}))} channels')

def bare(nm):
    """Guide names look like "CA - GOLF CHANNEL"; drop the country tag."""
    return re.sub(r'^[A-Za-z0-9+]{2,8} - ', '', nm).replace('&amp;', '&').replace('&apos;', "'")

def loose(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

# indexes per guide
idx_id, idx_name, idx_call, idx_loose, idx_local, all_keys = {}, {}, {}, {}, {}, {}
LOCAL_NAME = re.compile(r'^(ABC|CBS|NBC|FOX|CW|PBS|MY|MyNet) ([WK][A-Z]{2,3})(-?DT\d)? (.+) [A-Z]{2}$')
for code, chans in guide_chans.items():
    ii, nn, cc, ll, lo = {}, {}, {}, {}, {}
    for gid, names in chans.items():
        ii[gid.lower()] = gid
        for nm in names + [gid.split('.')[0]]:
            for k in name_keys(nm):
                nn.setdefault(k, gid)
            for cs in call_signs(nm):
                cc.setdefault(cs, gid)
    for gid, names in chans.items():      # second round: never overrides the keys above
        for nm in names:
            for k in name_keys(bare(nm)):
                nn.setdefault(k, gid)
            m = LOCAL_NAME.match(bare(nm))
            if m and not m.group(3):
                lo.setdefault(m.group(1).upper().replace('MYNET', 'MY'), []).append(
                    (re.sub(r'[^A-Z ]', '', norm(m.group(4))).split(), bare(nm)[-2:], gid))
        base = gid.rsplit('.', 1)[0]
        for part in [base] + base.split('-'):
            if len(loose(part)) >= 3:
                ll.setdefault(loose(part), gid)
    idx_id[code], idx_name[code], idx_call[code], idx_loose[code], idx_local[code] = ii, nn, cc, ll, lo

# ---------- renamed channels and provider spellings ----------
# (which groups, pattern on our name, name to look up instead)
RSN = {'GREAT LAKES': 'CLEVELAND', 'SPORTSTIME OHIO': 'CLEVELAND', 'PRIME TICKET': 'SOCAL', 'CAROLINAS': 'CAROLINAS',
       'MID WEST': 'MIDWEST', 'MIDWEST': 'MIDWEST', 'SOUTHWEST': 'SOUTHWEST', 'SOUTHEAST': 'SOUTHEAST', 'SOUTH': 'SOUTH',
       'NORTH': 'NORTH', 'SUN': 'SUN', 'WEST': 'WEST', 'TENNESSEE': 'TENNESSEE'}
ALIASES = [
    # --- UK ---
    ('UK|Ireland', r'^(ALIBI|DAVE|DRAMA|EDEN|YESTERDAY|GOLD)\b ?(\+ ?1)?$', r'U&\1 \2'),
    ('UK|Ireland', r'^(W! - WATCH|WATCH)( \+1)?$', r'U&W\2'),
    ('UK', r'^(SYFY|SKY SCI ?FI)$', 'Sky Sci-Fi'), ('UK', r'^SKY MAX$', 'Sky One'), ('UK', r'^PICK( TV)?$', 'Sky Mix'),
    ('UK', r'^SKY (ACTION|DRAMA|GREATS|THRILLER|COMEDY|FAMILY|HITS|PREMIERE|ANIMATION)$', r'Sky Cinema \1'),
    ('UK', r'^SKY (CINEMA )?SC\W?I?\W?FI.*$', 'Sky Cinema Sci-fi/Horror'), ('UK', r'^SKY CINEMA SELECT.*$', 'Sky Cinema Select'),
    ('UK', r'^HORROR (CHANNEL|XTRA)( \+1)?$', r'Legend Xtra\2'), ('UK', r'^CBS JUSTICE$', 'Legend'),
    ('UK', r'^CBS REALITY( \+1)?$', r'True Crime\1'), ('UK', r'^CBS DRAMA$', 'True Crime Xtra'),
    ('UK', r'^GREAT MOVIES ACTION( \+1)?$', r'GREAT! action\1'), ('UK', r'^ITV ?BE$', 'ITV Quiz'),
    ('UK', r'^NATIONAL GEO$', 'National Geographic Channel'), ('UK', r'^ID( \+1)?$', r'Investigation Discovery\1'),
    ('UK', r'^CRIME INVESTIGATION( \+1)?$', r'Crime + Investigation\1'), ('UK', r'^BBC WORLD NEWS$', 'BBC News Channel'),
    ('UK', r'^SKY NEWS LIVE$', 'Sky News'), ('UK', r'^BBC (CBBC|CBEEBIES)$', r'\1'), ('UK', r'^NICK$', 'Nickelodeon'),
    ('UK', r'^NICK JUNIOR( \+1)?$', r'Nick Jr.\1'), ('UK', r'^NICK JUNIOR TOO$', 'Nick Jr Too'), ('UK', r'^DISNEY JUNIOR$', 'Disney Jr'),
    ('UK', r'^TNT SPORTS?$', 'TNT Sports 1'), ('UK', r'^TNT SPORTS? (\d+|ULTIMATE)\b.*$', r'TNT Sports \1'),
    ('UK', r'^VIAPLAY (?:SPORTS? )?([12])$', r'Premier Sports \1'), ('UK', r'^SKY SPORTS PL$', 'Sky Sports Premier League'),
    ('UK', r'^PARAMOUNT$', '5Action'), ('UK', r'^DAZN$', 'DAZN 1'), ('UK', r'^BEIN SPORTS AU (\d)$', r'beIN SPORTS \1', ['au']),
    ('UK', r'^TALK ?TV$', 'talkSPORT TV'), ('UK', r'^OIREACHTAS$', 'Oireachtas TV'), ('UK', r'^GINX.*$', 'GINX e-Sports'),
    ('UK', r'^BBC RADIO 1XTRA$', 'BBC R1X'), ('UK', r'^BBC RADIO 4 EXTRA$', 'BBC R4 Ex'), ('UK', r'^BBC RADIO 5 LIVE$', 'BBC R5L'),
    ('UK', r'^BBC RADIO 5 LIVE SPORTS EXTRA$', 'BBC R5SX'), ('UK', r'^BBC RADIO 6 MUSIC$', 'BBC 6 Music'),
    ('UK', r'^BBC RADIO ASIAN NETWORK$', 'BBCAsian'), ('UK', r'^BBC RADIO WORLD SERVICE$', 'BBC WS'),
    ('UK', r'^BBC RADIO SCOTLAND FM$', 'BBC R Scot'), ('UK', r'^BBC RADIO NAN GAIDHEAL$', 'BBC R n Gael'),
    ('UK', r'^BBC RADIO (\d|CYMRU( 2)?|FOYLE|LONDON|ULSTER|WALES)$', r'BBC R\1'),
    ('UK', r'^BBC (ONE|TWO) NI$', r'BBC \1 Northern Ireland'), ('UK', r'^ITV (?=[A-Z]{4})(?!SIGNED)(.+)$', r'ITV1 \1'),
    ('UK', r'^BBC ONE YK LI$', 'BBC One Yorkshire & Lincolnshire'), ('UK', r'^BBC ONE EAST YORKSHIRE.*$', 'BBC One Yorkshire & Lincolnshire'),
    ('Ireland', r'^UTV.*$', 'UTV Ireland'),
    # --- Australia ---
    ('Australia', r'^(?:9NOW )?(9GEM|9GO!?|9LIFE|9RUSH|CHANNEL 9)(?: \((?:NSW|LISMORE|NEWCASTLE)\))?$', r'\1 Sydney'),
    ('Australia', r'^(?:9NOW )?(9GEM|9GO!?|9LIFE|9RUSH|CHANNEL 9) \(VIC\)$', r'\1 Melbourne'),
    ('Australia', r'^(?:9NOW )?(9GEM|9GO!?|9LIFE|9RUSH|CHANNEL 9) \((?:QLD|GOLD-COAST)\)$', r'\1 Brisbane'),
    ('Australia', r'^ABC KIDS.*$', 'ABC Kids/ABC TV Plus Sydney'), ('Australia', r'^ABC NEWS.*$', 'ABC News Sydney'),
    ('Australia', r'^CHANNEL ?7 SYDNEY$', 'Channel 7 Sydney'), ('Australia', r'^7 ?BRAVO$', '7Bravo Sydney'),
    ('Australia', r'^(.+) NATIONAL$', r'\1 Sydney'), ('Australia', r'^OPTUS (\d+)$', r'Optus Sport \1'),
    ('Australia', r'^FOX SPORTS 501$', 'FOX CRICKET'), ('Australia', r'^FOX SPORTS 502$', 'FOX LEAGUE'),
    ('Australia', r'^FOX SPORTS 504$', 'Fox Footy'), ('Australia', r'^FOX SPORTS 507$', 'FOX SPORTS MORE'),
    ('Australia', r'^ESPN 1$', 'ESPN'), ('Australia', r'^TVSN.*$', 'TVSN'), ('Australia', r'^BLOOMBERG$', 'Bloomberg Television'),
    ('Australia', r'^(10 BOLD|10 PEACH|10 SHAKE|7TWO|7MATE|7FLIX|SBS|ABC TV)$', r'\1 Sydney'),
    # --- Canada ---
    ('CA', r'^E!( ENTERTAINMENT)?$', 'E! Entertainment Television'), ('CA', r'^(SPACE|SYFY)$', 'SCIFI'),
    ('CA', r'^BNN$', 'BNN Bloomberg'), ('CA', r'^GSN$', 'GAME SHOW NETWORK'), ('CA', r'^GAMETV$', 'GAME TV'),
    ('CA', r'^(HOLLYWOOD SUITE .+)$', r'\1 Movies'), ('CA', r'^OLN$', 'Bravo'), ('CA', r'^TRAVEL AND ESCAPE$', 'T+E'),
    ('CA', r'^ANIMAL PLANET$', 'CTV Wild'), ('CA', r'^DISCOVERY SCIENCE$', 'CTV Nature'), ('CA', r'^DISCOVERY VELOCITY$', 'CTV Speed'),
    ('CA', r'^CRIME \+ INVE.*$', 'CRIME & INVESTIGATION'), ('CA', r'^DIY$', 'Magnolia Network'), ('CA', r'^TELETOON$', 'CARTOON NETWORK'),
    ('CA', r'^(?:THE )?COOKING CHANNEL$', 'COOKING CHANNEL'), ('CA', r'^SPIKE.*$', 'PARAMOUNT NETWORK'), ('CA', r'^NICK$', 'NICKELODEON'),
    ('CA', r'^DISNEY JUNIOR$', 'DISNEY JR'), ('CA', r'^CITYNEWS 24/7$', 'CityNews 24/7 Toronto'), ('CA', r'^CITYNEWS 24/7 WEST$', 'CityNews 24/7 Vancouver'),
    ('CA', r'^CITY ?(?:TV|NEWS)? (TORONTO|MONTREAL|VANCOUVER)\b.*$', r'CITY \1'), ('CA', r'^CITY ?TV (CALGARY|WINNIPEG)$', r'CITY TV \1'),
    ('CA', r'^(CTV|GLOBAL|GLLOBL|CBC) (?:NEWS )?([A-Z]+)(?: NEWS)?$', r'\1 \2'), ('CA', r'^GLOBAL BC$', 'GLOBAL VANCOUVER'),
    ('CA', r'^GLOBAL MARITIMES$', 'GLOBAL HALIFAX'), ('CA', r'^CTV CALARY NEWS$', 'CTV CALGARY'), ('CA', r'^CTV ?2 BARRIE$', 'CTV 2 TORONTO BARRIE'),
    ('CA', r'^SPORTSN ?ET WORLD EXTRA (\d)$', r'SportsNet World Plus \1'), ('CA', r'^ROGERS SPORTSNET ONE$', 'SPORTSNET 1'),
    ('CA', r'^(ABC|CBS|NBC) EAST$', r'\1 East W\1'), ('CA', r'^FOX EAST$', 'Fox East WNYW'), ('CA', r'^NBC WEST$', 'NBC West KNBC'),
    ('CA', r'^PBS EAST$', 'PBS Network Eastern'), ('CA', r'^WGN$', 'WGN 9 CHI'), ('CA', r'^(.+?) (?:CHANNEL )?E(?:AST)?$', r'\1'),
    ('CA FR', r'^RDI$', 'ICI RDI'), ('CA FR', r'^ARTV$', 'ICI ARTV'), ('CA FR', r'^(V|CANAL V|V MONTREAL|V QUEBEC CITY)$', 'V TÉLÉ'),
    ('CA FR', r'^SAVOIR MEDIA$', 'Canal Savoir'), ('CA FR', r'^TVA( MONTREAL WEST)?$', 'TVA MONTREAL'),
    ('CA FR', r'^TVA QUEBEC$', 'TVA QUÉBEC CITY'), ('CA FR', r'^TV ?5 QU[EÉ]BEC$', 'TV5'), ('CA FR', r'^RDS 1$', 'RDS'),
    ('CA FR', r'^MOI ?& ?CIE$', 'TÉMOIN'), ('CA FR', r'^TELETOON.*$', 'TELETOON FR'), ('CA FR', r'^LEGISLATIVE ASSEMBLY OF ONTARIO$', 'Ontario Legislative Assembly'),
    ('CA FR', r'^LE CANAL DE L ASSEMBLEE$', 'ASSEMBLÉE NATIONALE'), ('CA FR', r'^TV ROGERS OTTAWA$', 'RogersTV Ottawa'),
    # --- US ---
    ('US', r'^(?:BALLY|FOX) SPORTS (?:SOUTH(?:EAST)?|SOUTHWEST)? ?\(?(NORTH CAROLINA|TENNESSEE|DALLAS|SAN ANTONIO)\)?.*$', r'FanDuel Sports Network \1'),
    ('US', r'^(?:BALLY|FOX) SPORTS (DETROIT|FLORIDA|INDIANA|KANSAS CITY|NEW ORLEANS|OHIO|OKLAHOMA|WISCONSIN|CINCINNATI|SOCAL)\b.*$', r'FanDuel Sports Network \1'),
    ('US', r'^(?:BALLY|FOX) SPORTS (?:SPORTSTIME OHIO|GREAT LAKES)$', 'FanDuel Sports Network Cleveland'), ('US', r'^FOX SPORTSTIME OHIO$', 'FanDuel Sports Network Cleveland'),
    ('US', r'^(?:BALLY|FOX) SPORTS (?:MIDWEST|MID WEST)( PLUS)?\b.*$', r'FanDuel Sports Network Midwest\1'),
    ('US', r'^(?:BALLY|FOX) SPORTS (NORTH|SOUTH|SOUTHEAST|SOUTHWEST|SUN|WEST)\b(?! PLUS).*$', r'FanDuel Sports Network \1'),
    ('US', r'^(?:BALLY|FOX) SPORTS NORTH PLUS.*$', 'FanDuel Sports Network North Extra'), ('US', r'^(?:BALLY|FOX) SPORTS (?:SOUTH|TENNESSEE) PLUS.*$', 'FanDuel Sports Network Tennessee Extra'),
    ('US', r'^(?:BALLY|FOX) SPORTS PRIME TICKET$', 'FanDuel Sports Network SoCal'), ('US', r'^(?:BALLY|FOX) SPORTS CAROLINAS$', 'FanDuel Sports Network Carolinas'),
    ('US', r'^FOX SPORTS TENNESSEE$', 'FanDuel Sports Network Tennessee'), ('US', r'^FANDUEL MIDWEST$', 'FanDuel Sports Network Midwest'),
    ('US', r'^FOX SPORTS YES.*$', 'YES NETWORK'), ('US', r'^YES NETWORK OVERFLOW$', 'YES 2 Overflow'),
    ('US', r'^CSN (BAY AREA|BOSTON|CALIFORNIA|PHILADELPHIA)$', r'NBC Sports \1'), ('US', r'^(?:CSN|NBC SPORTS) WASHINGTON$', 'Monumental Sports Network'),
    ('US', r'^(?:CSN CHICAGO|NBC SPORTS CHICAGO.*)$', 'Chicago Sports Network'), ('US', r'^MONUMENTAL SPORTS NETWORK ALTERNATE$', 'Monumental Sports Network 2'),
    ('US', r'^NBC SPORTS BAY AREA PLUS.*$', 'NBC Sports Bay Area Plus'), ('US', r'^NBC SPORTS CALIFORNIA PLUS.*$', 'NBC Sports California Plus'),
    ('US', r'^AT&T SPORTSNET PITTSBURGH$', 'Sportsnet Pittsburgh'), ('US', r'^AT&T SPORTSNET ROCKY MOUNTAIN$', 'SPORTSNET ROCKY MOUNTAIN'),
    ('US', r'^(AT&T SPORTSNET SOUTHWEST|SPACE CITY)$', 'Space City Home Network'), ('US', r'^ALTITUDE SPORTS ALTERNATE$', 'Altitude Sports 2'),
    ('US', r'^MSG ALT.*$', 'MSG 2'), ('US', r'^MSG \(ZONE2\)$', 'MSG SN Zone 2'), ('US', r'^MSG SPORTSNET$', 'MSG SN'), ('US', r'^MADISON SQUARE GARDEN$', 'MSG'),
    ('US', r'^MASS?N ?2?$', 'MASN'), ('US', r'^NESN BOSTON$', 'NESN'), ('US', r'^SPORTSNET NEW YORK$', 'SPORTSNET NY'),
    ('US', r'^SPECTRUM SPORTSNET$', 'Spectrum Sportsnet Lakers'), ('US', r'^TVG NETWORK$', 'FanDuel TV'), ('US', r'^TVG NETWORK 2$', 'Fanduel TV Extra'),
    ('US', r'^CBS SPORTS GALAZO NETWORK$', 'CBS Sports Golazo Network'), ('US', r'^STADIUM.*$', 'Stadium'), ('US', r'^SPORTS ILLUSTRATED$', 'SI TV (Sports Illustrated TV)'),
    ('US', r'^PICKLEBALL.*$', 'PickleballTV'), ('US', r'^AFN SPORT$', 'AFN Sports'), ('US', r'^BIG BROTHER (\d)$', r'Big Brother Camera \1'),
    ('US', r'^BIG BROTHER QUAD VIEW$', 'Big Brother Camera Q'), ('US', r'^BIG 12$', 'Big 12 Studios'),
    ('US', r'^NBC (?:E!|E! ENTERTAINMENT) \(WEST\)$', 'E! ENTERTAINMENT WEST'), ('US', r'^NBC E!.*$', 'E! ENTERTAINMENT'),
    ('US', r'^NBC SYFY.*$', 'Syfy'), ('US', r'^NBC USA NETWORK.*$', 'USA Network'),
    ('US', r'^NBC (BRAVO|CNBC|MS NOW|UNIVERSO) \(WEST\)$', r'\1 WEST'), ('US', r'^NBC (BRAVO|CNBC|MS NOW|UNIVERSO)\b.*$', r'\1'), ('US', r'^E!$', 'E! ENTERTAINMENT'),
    ('US', r'^E! \(?WEST\)?$', 'E! ENTERTAINMENT WEST'), ('US', r'^E! \(?EAST\)?$', 'E! ENTERTAINMENT'), ('US', r'^NBC NEW ENGLAND CABLE NEWS.*$', 'NECN'),
    ('US', r'^(ABC|CBS|NBC)(?: \(?EAST\)?)?$', r'\1 East W\1'), ('US', r'^WNBC$', 'NBC East WNBC'), ('US', r'^HALLMARK DRAMA$', 'Hallmark Family'),
    ('US', r'^HALLMARK M ?& ?M$', 'Hallmark Movies & Mysteries'), ('US', r'^HALLMARK MOVIES/MYSTERIES$', 'Hallmark Movies & Mysteries'),
    ('US', r'^(LMN|LIFETIME MOVIE NETWORK)$', 'Lifetime Movies Network'), ('US', r'^MOVIE FAVORITES BY LIFETIME$', 'Lifetime Movie Favorites'),
    ('US', r'^EPIX$', 'MGM+'), ('US', r'^EPIX 2$', 'MGM+ Marquee'), ('US', r'^EPIX HITS$', 'MGM+ Hits'), ('US', r'^EPIX DRIVE IN$', 'MGM+ Drive-In'),
    ('US', r'^MSNBC$', 'MS NOW'), ('US', r'^CNNI$', 'CNN INTERNATIONAL'), ('US', r'^C-SPAN 1$', 'C-SPAN'), ('US', r'^ESPN NEWS$', 'ESPNEWS'),
    ('US', r'^AMERICA(N)? HEROES$', 'AMERICAN HERO CHANNEL'), ('US', r'^SCIENCE$', 'DISCOVERY SCIENCE'), ('US', r'^DIY$', 'Magnolia Network'),
    ('US', r'^SPIKE$', 'PARAMOUNT NETWORK'), ('US', r'^VICELAND$', 'VICE'), ('US', r'^FYI$', 'FYISD'), ('US', r'^FXM$', 'FX Movies'),
    ('US', r'^FX MOVIE CHANNEL$', 'FX Movies'), ('US', r'^FAMILY MOVIE CLASSICS$', 'Family Movie Classics (FMC)'), ('US', r'^WGN ?9?$', 'WGN 9 CHI'),
    ('US', r'^SHOWTIME(?: EAST)?$', 'Paramount+ with Showtime'), ('US', r'^PARAMOUNT\+ WITH SHOWTIME EAST$', 'Paramount+ with Showtime'),
    ('US', r'^SHOWTIME WEST$', 'Paramount+ with Showtime West'), ('US', r'^SHOWTIME BET$', 'SHO*BET'), ('US', r'^STARZ BLACK$', 'STARZ IN BLACK'),
    ('US', r'^A WEALTH OF ENTERTAINMENT.*$', 'AWE'), ('US', r'^ANGELS BROADCAST TELEVISION.*$', 'Angels Broadcast Television'),
    ('US', r'^HOME SHOPPING NETWORK$', 'HSN'), ('US', r'^JEWELRY TV$', 'Jewelry Television'), ('US', r'^EBONY TV$', 'Ebony TV by Lionsgate'),
    ('US', r'^EARTHX$', 'EarthxTV'), ('US', r'^ONE AMERICAN NEWS NETWORK$', 'One America News Network OAN'), ('US', r'^MILITARY HEROES$', 'Military Heroes By History'),
    ('US', r'^COLD CASE FILES$', 'Cold Case Files by A&E'), ('US', r'^CRIME 360$', 'A&E Crime 360'), ('US', r'^OUTSIDE TV$', 'OUTSIDE TELEVISION'),
    ('US', r'^NEWS 12 (CONNECTICUT)$', 'N12 News12 Haven Hartford CT'), ('US', r'^(?:NEW JERSEY 12 NEWS|NEWS 12 NEW JERSEY)$', 'N12 News 12 New Jersey'),
    ('US', r'^NEWS 12 LONG ISLAND$', 'N12 News 12 Long Island'), ('US', r'^THE PRICE IS RIGHT: DREW CAREY$', 'The Price is Right (Drew Carey)'),
    ('US', r'^SYFYHD$', 'Syfy'), ('US', r'^GREAT AMERICAN FAITH & LIVING$', 'Great American Living'), ('US', r'^MOTOR ?TREND$', 'MotorTrend'),
    ('US', r'^(.+?) \(?EAST\)?$', r'\1'),
    ('US', r'^CRIME & INVESTIGATION$', 'CRIME + INVESTIGATION'), ('US', r'^AL JAZEERA ENGLISH$', 'Al Jazeera'),
    ('US', r'^SPECTRUM BAY NEWS 9$', 'Spectrum News Bay News 9'), ('US', r'^CHEDDAR NEWS$', 'CHEDDAR'), ('US', r'^BOSTON 25 NEWS$', '=FOXWFXT.us'),
    ('CA', r'^TMN (\d)$', r'CRAVE \1'), ('CA', r'^VIE$', 'CANAL VIE'), ('CA', r'^KNOWLEDGE KIDS$', 'KNOWLEDGE NETWORK'),
    ('CA FR', r'^(Z TELE|CANAL Z)$', '=Z.ca'),
    ('UK', r'^ITV ?1$', 'ITV1 London'), ('UK', r'^ITV ?1 \+1$', 'ITV1London +1'), ('UK', r'^NOW 90S$', 'NOW 90s & 00s'),
    ('UK', r'^BBC TWO SCOTLAND$', 'BBC Scotland'), ('UK', r'^ITV CENTRAL WEST$', 'ITV1 Central (EAST)'),
    ('UK', r'^SKY SPORTS 1\b.*$', 'Sky Sports Main Event'), ('UK', r'^GREAT MOVIES( \+1)?$', r'GREAT! mystery\1'),
    ('Caribbean', r'^TVJ.*$', 'Television Jamaica'),
    # --- real channels that sit in the sports groups ---
    ('Sports', r'^BTN$', 'Big Ten Network'), ('Sports', r'^(SLING|PRIME|PRIME CA) MLB NETWORK$', 'MLB NETWORK'),
    ('Sports', r'^NBC GOLF( CHANNEL)?$', 'GOLF CHANNEL'), ('Sports', r'^SPORTSNET LA LAKERS$', 'Spectrum Sportsnet Lakers'),
    ('Sports', r'^WILLOW CRICKET.*$', 'Willow'), ('Sports', r'^FORMULA 1 CHANNEL.*$', 'F1 Channel'),
    ('Sports', r'^SKY SPORTS PREMIER LEAGUE.*$', 'Sky Sports Premier League', ['gb']),
]
FALLBACK = {'CA': ['us'], 'UK': ['us'], 'Ireland': [], 'CA FR': [], 'Australia': [], 'US': [], 'Caribbean': []}
PLACEHOLDER = re.compile(r'\b(PPV|REPLAY|RED BUTTON|SUPER SPORTS PACK|LIVE EVENTS|EVENTS?|CHU CHU TV|KARAOKE|EXTRA) ?\d+$|^NO EVENT|^ENDED\b|\d{4}-\d\d-\d\d')
NET_CALL = {'FOX CINCINNATI': 'WXIX', 'ABC BIRMINGHAM': 'WBMA', 'ABC ST PAUL': 'KSTP', 'FOX GREENSBORO': 'WGHP', 'ABC WINSTON SALEM': 'WXLV',
            'CW PIX': 'WPIX', 'CW DETROIT': 'WKBD', 'PBS ARIZONA PHOENIX': 'KAET', 'CW TAMPA': 'WTOG', 'FOX ASHEVILLE': 'WHNS'}
CITY_FIX = {'SEATTLE': 'SEATLE TACOMA', 'NEW YORK': 'NYC', 'ST. ': 'ST ', 'SAINT ': 'ST ', 'WINSTON-SALEM': 'WINSTON SALEM', 'DISCTRICT OF COLUMBIA': 'WASHINGTON',
            'PALM BEACH': 'WEST PALM BEACH', 'BINGHAMPTON': 'BINGHAMTON', 'APLENA': 'ALPENA', 'CHARLES LA': 'LAKE CHARLES'}
STATES = set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())

def lookup(name, codes):
    for code in codes:
        for k in sorted(name_keys(name), key=len, reverse=True):
            if k in idx_name[code]:
                return code, idx_name[code][k]
    return None

def by_alias(ch, codes):
    head = ch['group'].split(' | ')[0]
    for heads, pat, rep, *only in ALIASES:
        if head in heads.split('|') and re.search(pat, ch['name']):
            alt = re.sub(pat, rep, ch['name']).strip()
            if alt.startswith('='):          # a guide ID given outright
                code = next((c for c in GUIDES if alt[1:] in guide_chans.get(c, {})), None)
                if code:
                    return code, alt[1:]
                continue
            if alt and alt != ch['name']:
                hit = lookup(alt, only[0] if only else codes)
                if hit:
                    return hit
    return None

def by_loose_id(ch, codes):
    pid = (ch.get('epg_id') or '')
    base = loose(pid.rsplit('.', 1)[0]) if '.' in pid else loose(pid)
    if len(base) < 3 or base in ('foxsports', 'bbc1', 'bbc2'):   # the provider reuses these on many channels
        return None
    for code in codes:
        if base in idx_loose[code]:
            return code, idx_loose[code][base]
        if re.fullmatch(r'[wk][a-z]{2,3}(dt\d)?', base) and base[:4].upper().rstrip('D') in idx_call[code]:
            return code, idx_call[code][base[:4].upper().rstrip('D')]
    return None

def by_prefix(ch, codes):
    """Regional feeds: "BBC ONE YORKS" -> "BBC One Yorkshire", "CBC REGINA" -> "CBC Regina Saskatchewan"."""
    names = [ch['name']]
    for heads, pat, rep, *only in ALIASES:
        if ch['group'].split(' | ')[0] in heads.split('|') and re.search(pat, ch['name']):
            names.append(re.sub(pat, rep, ch['name']))
    for nm in names:
        k = re.sub(r'[^A-Z0-9]', '', norm(nm))
        if len(k) < 8:
            continue
        for code in codes:
            best = None
            for gk, gid in idx_name[code].items():
                if len(gk) >= 8 and (gk.startswith(k) or k.startswith(gk)) and abs(len(gk) - len(k)) <= 22:
                    if best is None or abs(len(gk) - len(k)) < best[0]:
                        best = (abs(len(gk) - len(k)), gid)
            if best:
                return code, best[1]
    return None

def by_named_call(ch, codes):
    """A station named outright: "NBC 5 (KING) SEATTLE", "LANSING, MI WILX NBC 10", "KTLA LOS ANGELES"."""
    n = norm(ch['name'])
    found = re.findall(r'\(\s*([WK][A-Z]{2,3})\s*\)', n) + re.findall(r', [A-Z]{2} ([WK][A-Z]{2,3})\b', n)
    found += [c for c in re.findall(r'^([WK][A-Z]{3})\b', n) + re.findall(r'\bMY \d+ ([WK][A-Z]{3})\b', n) if c not in NOT_CALL]
    for code in codes:
        for cs in found:
            if cs in idx_call[code]:
                return code, idx_call[code][cs]
    return None

def by_city(ch, codes):
    """US locals: "ABC 9 [CHARLOTTE]" -> the guide's "ABC WSOC Charlotte NC"."""
    m = re.search(r'Local (ABC|CBS|NBC|FOX|CW|PBS)', ch['group'])
    if not m:
        return None
    net, n = m.group(1), norm(ch['name'])
    if call_signs(n):
        return None          # it names a station, and the call sign pass did not find that station
    for a, b in CITY_FIX.items():
        n = n.replace(a, b)
    n = re.sub(r'C[^A-Z ]TY|\d+', ' ', n)
    n = re.sub(r'\b(' + net + r'|NET|NEWS|XTRA|BAY|AREA|TV)\b', ' ', n)
    words = list(dict.fromkeys(re.sub(r'[^A-Z ]', ' ', n).split()))
    state = next((w for w in words[1:] if w in STATES), None)
    want = [w for w in words if w not in STATES or w == words[0]]
    if not want:
        return None
    for code in codes:
        cs = NET_CALL.get(net + ' ' + ' '.join(want))
        if cs and cs in idx_call[code]:
            return code, idx_call[code][cs]
        hits = []
        for cities, st, gid in idx_local[code].get(net, []):
            if set(want) <= set(cities) and (not state or state == st):
                hits.append((cities[:len(want)] != want, len(cities), gid))
        hits.sort()
        if hits and (not hits[0][0] or len(hits) == 1):
            return code, hits[0][2]
    return None

# ---------- match ----------
layout = json.load(open(LAYOUT))
links = {}   # our id -> (code, guide id)
how = {}     # our id -> which rule linked it
stats = {'by_id': 0, 'by_name': 0, 'by_call': 0, 'by_alias': 0, 'by_loose_id': 0, 'by_region': 0, 'by_city': 0,
         'by_other_guide': 0, 'none': 0, 'events': 0}
for ch in layout:
    our = f"c{ch['stream_id']}"
    ch['tvg_id'] = our
    if is_event(ch['group']):
        stats['events'] += 1
        continue
    codes = guides_for(ch['group'])
    head = ch['group'].split(' | ')[0]
    hit = rule = None
    pid = (ch.get('epg_id') or '').lower()
    for code in codes:
        if pid and pid in idx_id[code]:
            hit, rule = (code, idx_id[code][pid]), 'by_id'; break
    if not hit:
        hit, rule = lookup(ch['name'], codes), 'by_name'
    if not hit and 'Local' in ch['group']:
        for code in codes:
            for cs in call_signs(ch['name']):
                if cs in idx_call[code]:
                    hit, rule = (code, idx_call[code][cs]), 'by_call'; break
            if hit:
                break
    if not hit and not PLACEHOLDER.search(ch['name']):
        more = codes + [c for c in FALLBACK.get(head, []) if c not in codes]
        local = 'Local' in ch['group'] or 'Regional' in ch['group']
        for rule, fn, cs in (('by_alias', by_alias, more), ('by_call', by_named_call, more if head in ('US', 'CA') else []),
                             ('by_loose_id', by_loose_id, codes),
                             ('by_city', by_city, codes), ('by_region', by_prefix, codes if local else []),
                             ('by_other_guide', lambda c, k: lookup(c['name'], k), more[len(codes):] if not local else [])):
            hit = fn(ch, cs) if cs else None
            if hit:
                break
    if hit:
        links[our] = hit
        how[our] = rule
        stats[rule] += 1
    elif ch['group'].startswith('Sports | ') or PLACEHOLDER.search(ch['name']):
        ch['event_style'] = True      # numbered game feeds: no real guide exists, show event blocks
        stats['events'] += 1
    else:
        stats['none'] += 1
print('Matching:', stats)

# lists for tuning the matching (saved next to the guide)
json.dump({code: chans for code, chans in guide_chans.items()},
          gzip.open(os.path.join(OUT, 'guide_channels.json.gz'), 'wt', encoding='utf-8'))
json.dump([{'stream_id': ch['stream_id'], 'name': ch['name'], 'group': ch['group'], 'epg_id': ch.get('epg_id', '')}
           for ch in layout if not is_event(ch['group']) and not ch.get('event_style') and ch['tvg_id'] not in links],
          open(os.path.join(OUT, 'unmatched.json'), 'w'), indent=0)
json.dump([{'name': ch['name'], 'group': ch['group'], 'rule': how[ch['tvg_id']], 'guide': links[ch['tvg_id']][1]}
           for ch in layout if ch['tvg_id'] in links], open(os.path.join(OUT, 'matched.json'), 'w'), indent=0)
# ---------- shareable guide: works with the provider's own playlist, no custom playlist needed ----------
# Players match a guide by the provider's guide ID first, then by channel name. So every linked channel is
# listed under each provider ID its copies carry, plus once by name for the copies that carry no ID.
pid_guides = {}   # provider id -> set of guide channels its channels were linked to
for ch in layout:
    if ch['tvg_id'] in links:
        for _, pid in ch.get('members', []):
            if pid:
                pid_guides.setdefault(pid, set()).add(links[ch['tvg_id']])
share_channels = []   # (share id, [display names], logo)
share_wanted = {}     # code -> guide id -> [share ids]
seen_pid = set()
for ch in layout:
    link = links.get(ch['tvg_id'])
    if not link:
        continue
    members = ch.get('members') or [[ch['name'], ch.get('epg_id', '')]]
    ids = []
    for pid in dict.fromkeys(p for _, p in members if p):
        if len(pid_guides.get(pid, ())) == 1 and pid not in seen_pid:     # skip IDs the provider reuses on different channels
            seen_pid.add(pid)
            share_channels.append((pid, list(dict.fromkeys(n for n, p in members if p == pid)), ch.get('logo', '')))
            ids.append(pid)
    unnamed = list(dict.fromkeys(n for n, p in members if not p or len(pid_guides.get(p, ())) != 1))
    if unnamed:
        share_channels.append(('n' + ch['tvg_id'], unnamed, ch.get('logo', '')))
        ids.append('n' + ch['tvg_id'])
    share_wanted.setdefault(link[0], {}).setdefault(link[1], []).extend(ids)
print(f'Shareable guide: {len(share_channels)} channel entries')

if os.environ.get('MATCH_ONLY'):
    raise SystemExit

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
share_path = os.path.join(OUT, 'epg-share.xml.gz')
matched_with_data = set()
QUOT = {chr(34): '&quot;'}
with gzip.open(epg_path, 'wt', encoding='utf-8', compresslevel=9) as out, \
     gzip.open(share_path, 'wt', encoding='utf-8', compresslevel=9) as share:
    out.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="my-epg">\n')
    share.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="my-epg-share">\n')
    for sid, names, logo in share_channels:
        icon = f'<icon src="{escape(logo, QUOT)}"/>' if logo else ''
        share.write(f'<channel id="{escape(sid, QUOT)}">' + ''.join(f'<display-name>{escape(n)}</display-name>' for n in names) + icon + '</channel>\n')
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
            gid = el.get('channel')
            ours = targets.get(gid)
            if ours and keep_window(el):
                for our in ours:
                    el.set('channel', our)
                    out.write(ET.tostring(el, encoding='unicode').strip() + '\n')
                    matched_with_data.add(our)
                for sid in share_wanted.get(code, {}).get(gid, ()):
                    el.set('channel', sid)
                    share.write(ET.tostring(el, encoding='unicode').strip() + '\n')
            el.clear()

    # name blocks for everything without a schedule
    for ch in layout:
        if ch['tvg_id'] in matched_with_data:
            continue
        hours = 2 if is_event(ch['group']) or ch.get('event_style') else 3
        title = escape(ch['name'])
        sub = escape(ch['title'])
        start = now - timedelta(hours=6)
        while start < now + timedelta(hours=48):
            end = start + timedelta(hours=hours)
            out.write(f'<programme start="{ts(start)}" stop="{ts(end)}" channel="{ch["tvg_id"]}">'
                      f'<title>{title}</title><desc>{sub}</desc></programme>\n')
            start = end
    out.write('</tv>\n')
    share.write('</tv>\n')

real = len(matched_with_data)
print(f'Guide written: {epg_path}')
print(f'Shareable guide written: {share_path} ({os.path.getsize(share_path) // 1048576} MB)')
print(f'  channels: {len(layout)}, with real schedules: {real}, with name blocks: {len(layout) - real}')
json.dump({'built': now.isoformat(), 'stats': stats, 'real_schedules': real, 'channels': len(layout), 'share_entries': len(share_channels)},
          open(os.path.join(OUT, 'report.json'), 'w'), indent=1)

# ---------- playlist template for the share page (no logins: "@@" stands for server/live/user/pass) ----------
share_epg = os.environ.get('EPG_URL', '')
tl = [f'#EXTM3U url-tvg="{share_epg}" x-tvg-url="{share_epg}"']
for ch in layout:
    nm = ch['name'].replace(',', ' ')
    tl.append(f'#EXTINF:-1 tvg-id="{ch["tvg_id"]}" tvg-name="{nm}" tvg-logo="{ch.get("logo", "")}" group-title="{ch["title"]}",{nm}')
    tl.append(f'@@/{ch["stream_id"]}.ts')
open(os.path.join(OUT, 'playlist-template.m3u'), 'w', encoding='utf-8').write('\n'.join(tl) + '\n')
print('Playlist template written')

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
