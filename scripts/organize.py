"""Sort the provider's live channel list into Russ's custom groups.

Usage: python3 -I organize.py streams.json layout.json
Output: layout.json = list of {group, name, stream_id, epg_id, logo}
"""
import json, re, sys, unicodedata
from collections import defaultdict, OrderedDict

src, out = sys.argv[1], sys.argv[2]
data = json.load(open(src))

# ---------- provider category pools ----------
EXTRA_CATS = set()  # Prime, DirecTV and Roku now live only in their own service groups
SERVICE_CATS = {'1689': 'Prime Video Channels', '1985': 'Prime Video Channels', '1988': 'Prime Video Channels',
                '2041': 'DirecTV (AT&T)', '1888': 'The Roku Channel', '2017': 'Tubi',
                '2056': 'Netflix Series', '1886': 'HBO Max Originals', '1056': 'Hulu Originals',
                '1884': 'Disney+ Series', '1885': 'Peacock Originals', '612': 'Paramount+ Originals',
                '1940': 'OnePlay', '1109': 'Cinemania Movies'}
SERVICE_ORDER = ['Prime Video Channels', 'DirecTV (AT&T)', 'The Roku Channel', 'Tubi', 'Netflix Series',
                 'HBO Max Originals', 'Hulu Originals', 'Disney+ Series', 'Peacock Originals',
                 'Paramount+ Originals', 'OnePlay', 'Cinemania Movies']
US_CATS = {'58','491','490','493','598','599','600','601','602','1033','492','603','613',
           '2036','2049','597','604','606','605','1016','1021','1185','2304','2041','1689','1888'}
CA_CATS = {'62','583','584','585','586','588','689','1451','1094'}
UK_CATS = {'47','1141','1961','1244','956','1145','302','676','1062','305','381','306','1143',
           '304','1142','1963','1964','1965','1729','1730','1731','303','1641','1640','978',
           '1728','1727','1726','1811','402'}
IE_CATS = {'238'}
CAFR_CATS = {'576','577','578','579','580','581'}
AU_CATS = {'234','1990','989'}
US247_CATS = {'2057','2058','2059','2060','2061','2062','2063','2064','619'}
UK247_CATS = {'188'}
SKIP_CATS = {
    # non-English
    '2455','2459','1387','2367','656','672','774','548',
    '1231','2279','1572','1440','2376','104','105','2216','115','518','395','556','336','983',
    '415','881','879','878','880','877','875','876','411','662','1210',
    # VOD-style "series/originals" channels and FAST clutter
    '1110','2213','2214','1956',
    '1845','1864','1968','1969','1970','1971','1732',
    # duplicate copies of event packages (identical twin categories)
    '1649','921','929','2221','1086',
}

def norm(s):
    s = unicodedata.normalize('NFKC', s).upper()
    return s

SPANISH = re.compile(r'TELEMUNDO|UNIVISION|UNIM[AÁ]S|TUDN|ESPA[NÑ]OL|\bLATIN|DEPORTES|NOTICIAS|SOMOS|GALAVISION|ESTRELLA|AZTECA|\bCINE\b|\bVIX\b|NATURALEZA|SALVADOR|CANAL SUR|AL HADATH|ZEE TV|INDIA TODAY|NOVELA|PEL[IÍ]CULAS|LUCHA|\bTELE |MUNDO|\bSUR\b|FUTBOL|F[UÚ]TBOL|\(SP\)|\bIT\|')
FRENCH = re.compile(r'\bTVA\b|\bICI\b|\bRDS\b|\bLCN\b|HISTORIA|EVASION|ADDIK|CANAL |\bUNIS\b|TELEMAGINO|T[EÉ]L[EÉ][- ]QU[EÉ]BEC|SERIES\+|PRISE 2|Z T[EÉ]L[EÉ]|\bVRAK|\bCASA\b|ZESTE|SUPER [EÉ]CRAN|AMI T[EÉ]L[EÉ]|\bTFO\b|SAVOIR|\bTV5\b|M[EÉ]T[EÉ]OM[EÉ]DIA|YOOPA|\bMAX\b(?! )|\bOMNI\b|ZEE TV|\bTLN\b|\bATN\b|TELELATINO|MOI ET CIE|ELLE FICTIONS|TV JAPAN|ARTV|EXPLORA|NOOVO|\bV T[EÉ]L[EÉ]|LE CANAL')

PREFIX = re.compile(r'^\s*(CA EN|CA FR|CA|US|UK|IRL|AU|TV|NOW|VIP|PRIME|AT&T|RK|TUBI|EN|MLB|NBA)\s*:\s*')

QUAL_TOKENS = r'(UHD|FHD|HD|SD|4K|8K|RAW|HEVC|H265|3840P|2160P|1080P|720P|60 ?FPS|50 ?FPS|◉|\(BK\)|BK|\((?:A|B|C|D|E|F|H|S|PC|GT|CA)\)|PLUS HD)'

def quality(n):
    if re.search(r'4K|UHD|3840|2160|8K', n): return 5
    if re.search(r'RAW|FHD|1080|60 ?FPS|50 ?FPS', n): return 4
    if re.search(r'HEVC|H265', n): return 2.5
    if re.search(r'\bHD\b', n): return 3
    if re.search(r'\bSD\b', n): return 1
    return 2

def clean(n):
    n = PREFIX.sub('', n)
    n = re.sub(r'\(([A-Z]{1,2}|PC|GT)\)', ' ', n)
    n = re.sub(r'\b' + QUAL_TOKENS + r'\b', ' ', n)
    n = n.replace('◉', ' ').replace('ᴴᴰ', ' ')
    n = re.sub(r'[\u00b2\u00b3\u00b9\u2070-\u209f\u1d00-\u1dbf]', ' ', n)
    n = re.sub(r'^\s*:\s*', '', n)
    n = re.sub(r'\s+', ' ', n).strip(' -|:.')
    return n

def key(n):
    k = re.sub(r'[^A-Z0-9+]', '', n.replace('&', 'AND'))
    return k

# ---------- topic detectors ----------
NFL_T = 'CARDINALS|FALCONS|RAVENS|BILLS|PANTHERS|BEARS|BENGALS|BROWNS|COWBOYS|BRONCOS|LIONS|PACKERS|TEXANS|COLTS|JAGUARS|CHIEFS|RAIDERS|CHARGERS|RAMS|DOLPHINS|VIKINGS|PATRIOTS|SAINTS|GIANTS|JETS|EAGLES|STEELERS|49ERS|SEAHAWKS|BUCCANEERS|TITANS|COMMANDERS'
NBA_T = 'HAWKS|CELTICS|NETS|HORNETS|BULLS|CAVALIERS|MAVERICKS|NUGGETS|PISTONS|WARRIORS|ROCKETS|PACERS|CLIPPERS|LAKERS|GRIZZLIES|HEAT|BUCKS|TIMBERWOLVES|PELICANS|KNICKS|THUNDER|MAGIC|76ERS|SUNS|TRAIL BLAZERS|KINGS|SPURS|RAPTORS|JAZZ|WIZARDS'
NHL_T = 'DUCKS|COYOTES|BRUINS|SABRES|FLAMES|HURRICANES|BLACKHAWKS|AVALANCHE|BLUE JACKETS|STARS|RED WINGS|OILERS|PANTHERS|KINGS|WILD|CANADIENS|PREDATORS|DEVILS|ISLANDERS|RANGERS|SENATORS|FLYERS|PENGUINS|SHARKS|KRAKEN|BLUES|LIGHTNING|MAPLE LEAFS|CANUCKS|GOLDEN KNIGHTS|CAPITALS|JETS|UTAH HOCKEY|MAMMOTH'
MLB_T = 'DIAMONDBACKS|BRAVES|ORIOLES|RED SOX|CUBS|WHITE SOX|REDS|GUARDIANS|ROCKIES|TIGERS|ASTROS|ROYALS|ANGELS|DODGERS|MARLINS|BREWERS|TWINS|METS|YANKEES|ATHLETICS|PHILLIES|PIRATES|PADRES|SAN FRANCISCO GIANTS|MARINERS|CARDINALS|RAYS|RANGERS|BLUE JAYS|NATIONALS'
TEAM_ONLY = re.compile(r'^(?!ALL |THE )(?:[A-Z.]+ ){1,3}(?:' + '|'.join([NBA_T, NHL_T, MLB_T, NFL_T]) + r')$')
def team_league(c):
    if not TEAM_ONLY.match(c):
        return None
    last = c
    for lg, t in (('NHL', NHL_T), ('NBA', NBA_T), ('MLB', MLB_T), ('NFL', NFL_T)):
        if re.search(r'(?:' + t + r')$', last):
            return lg
    return None

LEAGUES = [
    ('NFL',        r'\bNFL\b|RED ?ZONE|SUNDAY TICKET'),
    ('NBA',        r'\bW?NBA\b|LEAGUE PASS'),
    ('NHL',        r'\bNHL\b'),
    ('MLB',        r'\bMLB\b|\bMILB\b'),
    ('College',    r'\bNCAA|BIG TEN|\bBTN\b|SEC NETWORK|ACC NETWORK|PAC[- ]?12|MARCH MADNESS|FLO COLLEGE|\bNFHS\b|LONGHORN'),
    ('Soccer',     r'\bEPL\b|PREMIER LEAGUE|\bUEFA\b|LA LIGA|SERIE A|\bMLS\b|\bSPFL\b|^CHAMP:|^L1:|^L2:|FA PLAYER|SCOTTISH CUP|LIGUE 1|NATIONAL LEAGUE|BUNDESLIGA|\bFIFA\b|FOOTBALL|SOCCER|CHAMPIONS LEAGUE|CARABAO'),
    ('Fighting',   r'\bUFC\b|\bWWE\b|\bAEW\b|BOXING|\bFITE\b|TRILLER|\bMMA\b|\bXFC\b|COMBAT|FIGHT'),
    ('Golf',       r'\bGOLF\b|\bPGA\b|MASTERS|DP WORLD|\bLIV\b'),
    ('Tennis',     r'TENNIS|\bATP\b|\bWTA\b'),
    ('Motorsport', r'\bF1\b|FORMULA|NASCAR|SUPERCROSS|\bMXGP|RALLY|DIRTVISION|TT RACES|INDYCAR|MOTOGP|FLO ?RACING|MOTORSPORT'),
    ('Cricket & Rugby', r'CRICKET|WILLOW|RUGBY|\bNRL\b|\bAFL\b|SUPER LEAGUE'),
]
SPORTS_NET = re.compile(r'\bRDS|TVA SPORTS|ESPN|\bFS1\b|\bFS2\b|FOX SPORTS|\bTSN\b|SPORTSNET|SKY SPORT|TNT SPORT|BEIN|CBS SPORTS|NBC SPORTS|BALLY|FANDUEL|YES NETWORK|\bMSG|\bNESN\b|\bMASN\b|ROOT SPORTS|ALTITUDE|MARQUEE|SPECTRUM SPORTS|PREMIER SPORTS|OPTUS|\bKAYO|\bDAZN|STADIUM|MONUMENTAL|SPORTSMAN|OUTDOOR CHANNEL|CSN |\bTVG\b|ELEVEN SPORTS|FUBO SPORTS|OLYMPIC|SPORTS NETWORK|TEAM USA|SUPERSPORT|PREMIER SPORT|SPORT\b|SPORTS\b|GAMETV|PICKLEBALL|FANTASY SPORTS')
NEWS = re.compile(r'\bLCN\b|\bRDI\b|\bRDS INFO|NOUVELLES|\bCNN|FOX NEWS|MSNBC|MS NOW|\bCNBC|BLOOMBERG|C-?SPAN|\bCPAC\b|\bNEWS|NEWSMAX|NEWSNATION|WEATHER|AL JAZEERA|YAHOO FINANCE|FOX BUSINESS|CHEDDAR|SCRIPPS|LIVENOW|\bTRT WORLD|THE FIRST|PARLIAMENT|PARLAMENT|GB NEWS|\bRT\b|EURONEWS|FRANCE 24|\bDW\b|\bNHK|\bCGTN|TODAY ALL DAY|COURT TV|LAW & CRIME')
KIDS = re.compile(r'CARTOON|DISNEY|\bNICK|BOOMERANG|\bBABY|PBS KIDS|TREEHOUSE|\bYTV\b|TELETOON|FAMILY JR|CBEEBIES|CBBC|SKY KIDS|\bPOP\b|TINY POP|CITV|DUCK ?TV|METV TOONS|UNIVERSAL KIDS|JUNIOR|\bKIDS|TOONS|RTE JR|\bJR\b')
MOVIES = re.compile(r'CINEPOP|SUPER [EÉ]CRAN|\bHBO|CINEMAX|SHOWTIME|STARZ|ENCORE|MGM|\bEPIX|\bTMC\b|MOVIE|CINEMA|\bFLIX|\bTCM\b|SUNDANCE|\bIFC\b|CRAVE|\bTMN\b|SUPER CHANNEL|FILM4|FILM 4|TALKING PICTURES|SILVER SCREEN|HALLMARK M|\bBOX OFFICE\b|\bFX MOVIE|SCREEN|FILM')
DOCS = re.compile(r'DISCOVERY|HISTORY|NAT ?GEO|NATIONAL GEOGRAPHIC|ANIMAL PLANET|SCIENCE|SMITHSONIAN|\bHGTV|\bFOOD|COOKING|TRAVEL|\bTLC\b|\bDIY\b|MAGNOLIA|\bID\b|INVESTIGATION|CRIME|LOVE NATURE|CURIOSITY|DOCU|NATURE|\bAHC\b|\bH2\b|DESTINATION AMERICA|MOTOR ?TREND|PURSUIT|WAYPOINT|THIS OLD HOUSE|QUEST|YESTERDAY|EDEN|BLAZE|HOME|GARDEN|DOGS|PETS|TASTE|FYI')
MUSIC = re.compile(r'\bMUSIC|\bMUCH|\bVH1|\bCMT\b|BET JAMS|REVOLT|STINGRAY|CLUBLAND|\bKISS\b|CAPITAL|KERRANG|\bMTV ?(80|90|00|LIVE|HITS|BASE|MUSIC|CLASSIC|ROCKS|DANCE)|\bTRACE|\bMAGIC\b|\bHEART\b|\bBOX HITS|NOW 70|NOW 80|NOW 90|AXS TV')
US_NETS = ['ABC', 'CBS', 'NBC', 'FOX', 'CW', 'PBS']
NATIONAL_WORDS = re.compile(r'NEWS|SPORT|BUSINESS|WEATHER|MS NOW|BRAVO|FAMILY|KIDS|LIFE|SPARK|SOAP|EAST|WEST|PACIFIC|CENTRAL|MOUNTAIN|DEPORTES|SOUL|ONE$|^CBS$|^NBC$|^ABC$|^FOX$|^CW$|^PBS$')

def league_of(n):
    for name, pat in LEAGUES:
        if re.search(pat, n):
            return name
    return None

def us_local_net(c):
    """Return the network if this is a local US affiliate."""
    for net in US_NETS:
        if re.search(r'\b' + net + r'\b|\b' + net + r'\d', c):
            rest = re.sub(r'\b' + net + r'\b', '', c).strip()
            rest = re.sub(r'\b(EAST|WEST|NETWORK)\b', '', rest).strip(' ()-')
            if not rest:
                return None
            if re.search(r'NEWS NOW|NEWS LIVE|SPORTS|BUSINESS|WEATHER|MS NOW|BRAVO|SPARK|SOAP|FAMILY|KIDS|LIFE\b|SOUL|MOVIE|CLASSIC|DEPORTES|COMEDY|DRAMA|REALITY|PLUS|LX', c):
                return None
            return net
    return None

LOCAL_CA = re.compile(r'^(CBC|CTV|CTV 2|GLOBAL|GLBL|GLOBL|GLLOBL|CITY ?TV|CITY|CHCH|CHEK|CJON|NTV)\b.*\b(VANCOUVER|TORONTO|MONTREAL|OTTAWA|CALGARY|EDMONTON|WINNIPEG|REGINA|SASKATOON|HALIFAX|ST\.? JOHN|CHARLOTTETOWN|FREDERICTON|MONCTON|VICTORIA|KELOWNA|LONDON|KITCHENER|WINDSOR|SUDBURY|TIMMINS|THUNDER BAY|LETHBRIDGE|RED DEER|PRINCE ALBERT|YORKTON|ATLANTIC|BC|ALBERTA|OKANAGAN|SASKATCHEWAN|MANITOBA|QUEBEC|BARRIE|PETERBOROUGH|KINGSTON|NORTH BAY|SAULT|MONTERAY|YELLOWKNIFE|IQALUIT|WHITEHORSE|SYDNEY|SAINT JOHN|HAMILTON|NEWFOUNDLAND|NORTH|NORTHERN)')

LEAGUE_EVENT_CATS = {'597':'NFL','1501':'NFL','605':'NBA','1016':'NBA','2094':'NBA','1243':'NBA','2303':'NBA',
    '604':'NHL','1503':'NHL','1591':'NHL','606':'MLB','1185':'MLB','1192':'MLB','2302':'MLB',
    '688':'College','1014':'College','2461':'College','961':'College','1928':'College','2096':'College',
    '402':'Motorsport','2253':'Motorsport','2254':'Motorsport','1112':'Motorsport','925':'Motorsport','1926':'Motorsport','1866':'Motorsport','1455':'Motorsport','1994':'Motorsport',
    '1992':'Golf','1206':'Golf','1927':'Tennis',
    '1039':'Cricket & Rugby','1138':'Cricket & Rugby','927':'Cricket & Rugby','1113':'Cricket & Rugby','1131':'Cricket & Rugby',
    '952':'Soccer','1865':'Soccer','2406':'Soccer','755':'Soccer','768':'Soccer','769':'Soccer','766':'Soccer','767':'Soccer',
    '930':'Soccer','976':'Soccer','977':'Soccer','1614':'Soccer','1497':'Soccer','607':'Soccer','2301':'Soccer','1151':'Soccer','1073':'Soccer','1375':'Soccer','2377':'Soccer'}

PPV_CATS = {'2222','1139','926','903','380'}
SERVICES = [('ESPN+', r'ESPN\+|ESPN PLUS|ESPN PLAY'), ('DAZN', r'DAZN'), ('Peacock', r'PEACOCK'),
    ('Paramount+', r'PARAMOUNT'), ('Flo', r'\bFLO|FLSP'), ('Max', r'\bMAX\b|HBO MAX|B/R'),
    ('Apple TV', r'APPLE'), ('TSN+', r'TSN\+'), ('Sportsnet+', r'SPORTSNET'), ('Fubo', r'FUBO'),
    ('Fox One', r'FOX ONE'), ('Stan', r'STAN\b'), ('Prime Video', r'AMAZON|PRIME'), ('Netflix', r'NETFLIX'),
    ('Disney+', r'DISNEY\+'), ('Sky & TNT', r'SKY SPORTS\+|TNT SPORTS EVENT|SKY STORE'), ('BBC', r'BBC'),
    ('CBC', r'^CBC'), ('Viaplay', r'VIAPLAY'), ('Victory+', r'VICTORY'), ('FIFA+', r'FIFA\+'),
    ('GAA & Irish', r'GAA|LOI TV|SETANTA|CLUBBER|NIFL|ULSTER|TYRONE'), ('Rogers', r'ROGERS')]
_svc_cache = {}
def service_of(cat):
    if cat in _svc_cache:
        return _svc_cache[cat]
    names = [norm(x['name']) for x in data if str(x['category_id']) == cat]
    best, hits = 'Other', 0
    for svc, pat in SERVICES:
        h = sum(1 for n in names if re.search(pat, n))
        if h > hits:
            best, hits = svc, h
    _svc_cache[cat] = best
    return best

def assign(ch):
    raw = norm(ch['name'])
    cat = str(ch['category_id'])
    if cat in SKIP_CATS or raw.strip().startswith('#') or raw.count('#') >= 3:
        return None
    if SPANISH.search(raw) or re.match(r'^\s*IT:', raw):
        return None
    c = clean(raw)
    if not c:
        return None

    if cat in SERVICE_CATS:
        if re.search(r'\bINFO$', c):
            return None
        return f'Service | {SERVICE_CATS[cat]}', c, True

    if cat in US247_CATS or cat in UK247_CATS:
        country = 'UK' if cat in UK247_CATS else 'US'
        return f'{country} | 24/7', re.sub(r'^24/7:?\s*', '', c), True

    country = ('US' if cat in US_CATS else 'CA' if cat in CA_CATS else 'UK' if cat in UK_CATS
               else 'CA FR' if cat in CAFR_CATS else 'Ireland' if cat in IE_CATS else 'Australia' if cat in AU_CATS else None)

    if country is None:
        # event / PPV packages
        lg = LEAGUE_EVENT_CATS.get(cat)
        if lg:
            return f'Sports | {lg}', c, False
        if cat in PPV_CATS:
            return 'PPV', c, False
        if 'CARIB' in raw or '(JM)' in raw:
            return 'Events | ESPN Caribbean', c, False
        return f'Events | {service_of(cat)}', c, False

    if country == 'CA' and FRENCH.search(c) and not re.search(r'\bOMNI\b|ZEE TV|\bTLN\b|\bATN\b|TELELATINO|TV JAPAN', c):
        country = 'CA FR'
    elif country == 'CA' and FRENCH.search(c):
        return None
    if 'TRINIDAD' in c or 'CARIB' in c:
        return 'Caribbean', c, True

    if cat == '1021':
        return 'Sports | NHL', c, True
    if c.startswith('BBC RADIO') or ' RADIO ' in f' {c} ':
        return f'{country} | Music', c, True
    lg = league_of(c) or team_league(c)
    if lg:
        return f'Sports | {lg}', c, True
    if country in ('Ireland', 'Australia'):
        return (f'{country} | Sports' if SPORTS_NET.search(c) else f'{country}'), c, True
    if SPORTS_NET.search(c) and not NEWS.search(c.replace('SPORTS NEWS', '')) or 'SPORTS NEWS' in c:
        return f'{country} | Sports', c, True
    if country == 'US':
        net = us_local_net(c)
        if net:
            return f'US | Local {net}', c, True
        if cat == '2049':
            return 'US | Local Other', c, True
    if country == 'CA' and LOCAL_CA.search(c):
        return 'CA | Local', c, True
    if country == 'UK' and re.search(r'^(BBC ONE|BBC TWO|BBC 1|BBC 2) [A-Z]', c) and not re.search(r'\bHD$|\+1$|4K', c):
        return 'UK | Regional', c, True
    if country == 'UK' and re.search(r'^(BBC ONE|BBC 1|ITV ?1?|STV|UTV)\b.+', c) and not re.search(r'HD$|\+1$', c) and re.search(r'LONDON|NORTH|SOUTH|EAST|WEST|WALES|SCOTLAND|IRELAND|YORKSHIRE|MIDLANDS|ANGLIA|BORDER|TYNE|CHANNEL ISLANDS|OXFORD|CUMBRIA|MERIDIAN|GRANADA|CENTRAL|TEES', c):
        return 'UK | Regional', c, True
    if NEWS.search(c):
        return f'{country} | News', c, True
    if KIDS.search(c) and 'ADULT SWIM' not in c:
        return f'{country} | Kids', c, True
    if MOVIES.search(c):
        return f'{country} | Movies', c, True
    if MUSIC.search(c):
        return f'{country} | Music', c, True
    if DOCS.search(c):
        return f'{country} | Docs & Lifestyle', c, True
    return f'{country} | Entertainment', c, True

# ---------- sports split ----------
SPORT_FAMILIES = {
    'US': [('ESPN', r'ESPN'), ('Fox Sports', r'FOX SPORTS|\bFS1\b|\bFS2\b|FOX SOCCER|BIG TEN|\bBTN\b'),
           ('Bally / FanDuel Regional', r'BALLY|FANDUEL|\bFDSN'),
           ('Regional Sports', r'\bCSN |CHICAGO SPORTS|SPORTSNET NEW YORK|SPORTSNET PITTSBURGH|NBC SPORTS [A-Z]|NBCS|\bMSG|\bNESN|\bMASN|ROOT SPORTS|ALTITUDE|MARQUEE|YES NETWORK|SPECTRUM SPORTS|MONUMENTAL|SPACE CITY|\bCHSN|\bSNY\b|\bKUNP|ATTSN|AT&T SPORTS|\bSN LA|ARIZONA|WISCONSIN|UTAH|DETROIT|FLORIDA|SUN|SOUTHWEST|NORTH|MIDWEST|OHIO|SOUTH|WEST|SAN DIEGO|NEW ORLEANS|OKLAHOMA|INDIANA|KANSAS'),
           ('beIN & DAZN', r'BEIN|DAZN')],
    'CA': [('Rogers Super Sports Pack', r'SUPER SPORTS|ROGERS')],
    'UK': [('Sky Sports', r'SKY SPORT'), ('TNT Sports', r'TNT SPORT|\bBT SPORT'), ('DAZN', r'DAZN')],
}
SLOT_NAMES = {'NFL': 'NFL | Games', 'NBA': 'NBA | League Pass', 'NHL': 'NHL | Games', 'MLB': 'MLB | Games',
              'College': 'College | Games', 'Soccer': 'Soccer | Matches', 'Motorsport': 'Motorsport | Races',
              'Fighting': 'Fighting | Events', 'Golf': 'Golf | Events', 'Tennis': 'Tennis | Matches',
              'Cricket & Rugby': 'Cricket & Rugby | Matches'}
SLOT_PAT = re.compile(r'\b\d{1,3}\s*$|^\W*\d{1,3}\b|LEAGUE PASS|GAME ?PASS|MLB\.?TV|MILB|EVENT|MATCH|GAME \d|PPV|\bLIVE\b|NO EVENT|:')

def refine(group, name, dedupe):
    head, _, sub = group.partition(' | ')
    if head in SPORT_FAMILIES and sub == 'Sports':
        for fam, pat in SPORT_FAMILIES[head]:
            if re.search(pat, name):
                return f'{head} | Sports {fam}'
        return group
    if head == 'Sports':
        lg = sub
        if not dedupe or (SLOT_PAT.search(name) and not re.search(r'NETWORK|\bTV\b|CHANNEL|REDZONE|RED ZONE|ZONE', name)):
            return f'Sports | {SLOT_NAMES[lg]}'
    return group

_assign = assign
CARIB_JM = {'TVJ', 'CVM', 'JNN', 'TVJ SPORTS'}
CARIB_SPORTS = {'FLOWSPORTS', 'RUSH SPORTS', 'RUSH SPORTS 2', 'RUSH SPORTS 3', 'RUSH SPORTS PRIME', 'TVJ SPORTS'}
CARIB = {'CCN TV6', 'CNC3', 'TELE CURACAO', 'IETV', 'CBC TV 8', 'SYNERGY TV', 'TOBAGO UPDATES', 'TTT', 'ZNS TV',
         'WESN', 'SANKHYA TV', 'TV JAAGRITI', 'TROPICAL'}
NICE = {'FLOWSPORTS': 'FLOW SPORTS', 'CNC3': 'CNC3 TRINIDAD', 'CCN TV6': 'TV6 TRINIDAD', 'TTT': 'TTT TRINIDAD',
        'CBC TV 8': 'CBC TV8 BARBADOS', 'ZNS TV': 'ZNS BAHAMAS', 'JNN': 'JNN JAMAICA NEWS'}
def assign(ch):
    if str(ch['category_id']) == '772':
        n = norm(ch['name']).replace('AMP:', '').strip()
        if n in CARIB_JM and n not in CARIB_SPORTS:
            return 'Jamaica', NICE.get(n, n), True
        if n in CARIB_SPORTS:
            return ('Jamaica | Sports' if n == 'TVJ SPORTS' else 'Caribbean | Sports'), NICE.get(n, n), True
        if n in CARIB:
            return 'Caribbean', NICE.get(n, n), True
        return None
    r = _assign(ch)
    if not r:
        return r
    g, n, d = r
    return refine(g, n, d), n, d

# ---------- assign + dedupe ----------
NOT_CALL = {'WEST','WILD','WIRE','WISH','WORD','KIDS','WARE','WAYS','WEEK','WINE','WOLF','WOOD','WORK','KICK','KING','KNOW'}
def local_key(group, name):
    for m in re.finditer(r'\b([WK][A-Z]{2,3})\b', name):
        if m.group(1) not in NOT_CALL or '(' + m.group(1) + ')' in name:
            return (group, 'CALL' + m.group(1))
    return (group, key(name))

buckets = OrderedDict()
for pass_extra in (False, True):
    for ch in data:
        is_extra = str(ch['category_id']) in EXTRA_CATS
        if is_extra != pass_extra:
            continue
        r = assign(ch)
        if not r:
            continue
        group, name, dedupe = r
        if not name:
            continue
        if group.startswith('US | Local'):
            k = local_key(group, name)
        else:
            k = (group, key(name)) if dedupe else (group, 'id%s' % ch['stream_id'])
        if is_extra and k not in buckets:
            continue
        buckets.setdefault(k, []).append((ch, name))

layout = []
for (group, _), items in buckets.items():
    def score(it):
        ch, _ = it
        return (quality(norm(ch['name'])), 1 if ch['epg_channel_id'] and ch['epg_channel_id'] != 'TS' else 0)
    best, name = max(items, key=score)
    epg = best['epg_channel_id'] if best['epg_channel_id'] not in ('', 'TS') else ''
    if not epg:
        for ch, _ in items:
            if ch['epg_channel_id'] and ch['epg_channel_id'] != 'TS':
                epg = ch['epg_channel_id']; break
    layout.append({'group': group, 'name': name, 'stream_id': best['stream_id'],
                   'epg_id': epg, 'logo': best.get('stream_icon') or '',
                   'q': quality(norm(best['name'])), 'num': best['num']})

COUNTRY_ORDER = ['CA', 'CA FR', 'US', 'UK', 'Ireland', 'Australia', 'Jamaica', 'Caribbean']
SUB_ORDER = ['Entertainment', 'Local', 'Regional', 'News', 'Sports', 'Movies', 'Kids', 'Docs & Lifestyle', 'Music', '24/7']
LEAGUE_ORDER = ['NFL', 'NBA', 'NHL', 'MLB', 'College', 'Soccer', 'Fighting', 'Golf', 'Tennis', 'Motorsport', 'Cricket & Rugby']

def group_rank(g):
    if g == 'PPV':
        return (1.5, 0, 0, g)
    if g.startswith('Service | '):
        return (1.2, SERVICE_ORDER.index(g[10:]), 0, g)
    if g.startswith('Events | '):
        return (3, 0, 0, g)
    if g.startswith('Sports | '):
        lg, _, part = g[9:].partition(' | ')
        return (2, LEAGUE_ORDER.index(lg), 1 if part else 0, g)
    head, _, sub = g.partition(' | ')
    if head == 'CA FR': ci = 1
    else: ci = COUNTRY_ORDER.index(head)
    si = next((i for i, s in enumerate(SUB_ORDER) if sub.startswith(s)), -1) if sub else -2
    FAM_ORDER = ['Sports', 'Sports ESPN', 'Sports Fox Sports', 'Sports Bally / FanDuel Regional', 'Sports Regional Sports',
                 'Sports beIN & DAZN', 'Sports Sky Sports', 'Sports TNT Sports', 'Sports DAZN', 'Sports Rogers Super Sports Pack']
    if sub in FAM_ORDER:
        si = si + FAM_ORDER.index(sub) / 100
    return (1, ci, si, g)

def item_rank(it):
    if it['group'] == 'PPV' or it['group'].startswith('Events | ') or it['group'].startswith('Sports | ') and not it['epg_id']:
        return (0, int(it['num'] or 0), '')
    return (1, 0, it['name'])

layout.sort(key=lambda it: (group_rank(it['group']), item_rank(it)))
json.dump(layout, open(out, 'w'), indent=1, ensure_ascii=False)

counts = OrderedDict()
for it in layout:
    counts.setdefault(it['group'], [0, 0])
    counts[it['group']][0] += 1
    counts[it['group']][1] += 1 if it['epg_id'] else 0
for g, (n, e) in counts.items():
    print(f'{g:28s} {n:5d}  guide:{e}')
print('TOTAL', len(layout), 'with guide', sum(1 for i in layout if i['epg_id']))

# ---------- emoji display names ----------
FLAGS = {'CA': '🇨🇦 CA', 'CA FR': '⚜️ CA FR', 'US': '🇺🇸 US', 'UK': '🇬🇧 UK', 'Ireland': '🇮🇪 Ireland',
         'Australia': '🇦🇺 Australia', 'Jamaica': '🇯🇲 Jamaica', 'Caribbean': '🌴 Caribbean'}
SUBS = {'Entertainment': '🎭 Entertainment', 'News': '📰 News', 'Sports': '🏟️ Sports', 'Movies': '🎬 Movies',
        'Kids': '🧸 Kids', 'Docs & Lifestyle': '🌍 Docs & Lifestyle', 'Music': '🎵 Music', '24/7': '🔁 24/7',
        'Regional': '📍 Regional'}
LEAGUE_EMOJI = {'NFL': '🏈', 'NBA': '🏀', 'NHL': '🏒', 'MLB': '⚾', 'College': '🎓', 'Soccer': '⚽',
                'Fighting': '🥊', 'Golf': '⛳', 'Tennis': '🎾', 'Motorsport': '🏎️', 'Cricket & Rugby': '🏉'}

FREE_TV = {'Prime Video Channels', 'DirecTV (AT&T)', 'The Roku Channel', 'Tubi'}
def pretty(g):
    if g.startswith('Service | '):
        name = g[10:]
        return ('📡 ' if name in FREE_TV else '🍿 ') + name
    if g == 'PPV':
        return '💰 PPV Events'
    if g.startswith('Sports | '):
        lg, _, part = g[9:].partition(' | ')
        return f'{LEAGUE_EMOJI[lg]} {lg}' + (f' | {part}' if part else '')
    if g.startswith('Events | '):
        return f'📺 Events | {g[9:]}'
    head, _, sub = g.partition(' | ')
    h = FLAGS.get(head, head)
    if not sub:
        return h
    if sub.startswith('Sports '):
        return f'{h} | 🏟️ {sub[7:]}'
    if sub.startswith('Local'):
        return f'{h} | 📍 {sub}'
    return f'{h} | {SUBS.get(sub, sub)}'

for it in layout:
    it['title'] = pretty(it['group'])
json.dump(layout, open(out, 'w'), indent=1, ensure_ascii=False)
