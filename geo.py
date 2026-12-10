"""Clean locations (one name per city, country flag) and job categories."""
import re
import unicodedata

# canonical city, ISO country, aliases (lowercase, accents removed)
CITIES = [
    ('New York', 'US', ['new york', 'nyc', 'manhattan', 'new york city']), ('Jersey City', 'US', ['jersey city']),
    ('Chicago', 'US', ['chicago']), ('Boston', 'US', ['boston']), ('San Francisco', 'US', ['san francisco']),
    ('Houston', 'US', ['houston']), ('Dallas', 'US', ['dallas']), ('Charlotte', 'US', ['charlotte']),
    ('Greenwich', 'US', ['greenwich']), ('Stamford', 'US', ['stamford']), ('Miami', 'US', ['miami']),
    ('Philadelphia', 'US', ['philadelphia', 'bala cynwyd']), ('Los Angeles', 'US', ['los angeles']),
    ('Washington', 'US', ['washington, dc', 'washington dc']), ('Austin', 'US', ['austin']),
    ('Toronto', 'CA', ['toronto']), ('Montréal', 'CA', ['montreal']), ('Vancouver', 'CA', ['vancouver']),
    ('Calgary', 'CA', ['calgary']), ('London', 'GB', ['london', 'londres', 'londra', 'canary wharf']),
    ('Edinburgh', 'GB', ['edinburgh']), ('Paris', 'FR', ['paris', 'parigi', 'la defense', 'montrouge', 'puteaux', 'courbevoie']),
    ('Lyon', 'FR', ['lyon']), ('Luxembourg', 'LU', ['luxembourg']), ('Bruxelles', 'BE', ['brussels', 'bruxelles']),
    ('Amsterdam', 'NL', ['amsterdam']), ('Rotterdam', 'NL', ['rotterdam']), ('Frankfurt', 'DE', ['frankfurt', 'francfort', 'francoforte']),
    ('Munich', 'DE', ['munich', 'munchen']), ('Düsseldorf', 'DE', ['dusseldorf']), ('Hamburg', 'DE', ['hamburg']),
    ('Genève', 'CH', ['geneva', 'geneve', 'genf']), ('Zurich', 'CH', ['zurich']), ('Lugano', 'CH', ['lugano']),
    ('Zug', 'CH', ['zug']), ('Milan', 'IT', ['milan', 'milano']), ('Madrid', 'ES', ['madrid']),
    ('Lisbonne', 'PT', ['lisbon', 'lisboa']), ('Dublin', 'IE', ['dublin']), ('Copenhague', 'DK', ['copenhagen']),
    ('Stockholm', 'SE', ['stockholm']), ('Oslo', 'NO', ['oslo']), ('Vienne', 'AT', ['vienna', 'wien']),
    ('Varsovie', 'PL', ['warsaw', 'warszawa']), ('Bucarest', 'RO', ['bucharest', 'bucuresti']),
    ('Prague', 'CZ', ['prague', 'praha']), ('Dubaï', 'AE', ['dubai']), ('Abu Dhabi', 'AE', ['abu dhabi']),
    ('Doha', 'QA', ['doha']), ('Riyad', 'SA', ['riyadh']), ('Hong Kong', 'HK', ['hong kong', 'kowloon']),
    ('Singapour', 'SG', ['singapore', 'singapour']), ('Tokyo', 'JP', ['tokyo']), ('Shanghai', 'CN', ['shanghai']),
    ('Pékin', 'CN', ['beijing']), ('Sydney', 'AU', ['sydney']), ('Melbourne', 'AU', ['melbourne']),
    ('Mumbai', 'IN', ['mumbai']), ('Bangalore', 'IN', ['bangalore', 'bengaluru']), ('São Paulo', 'BR', ['sao paulo']),
    ('Mexico', 'MX', ['mexico city', 'ciudad de mexico']), ('Séoul', 'KR', ['seoul']), ('Taipei', 'TW', ['taipei']),
    ('Johannesburg', 'ZA', ['johannesburg']), ('Tel Aviv', 'IL', ['tel aviv']),
]
COUNTRIES = {
    'US': ['united states', 'usa', 'u.s.'], 'CA': ['canada'], 'GB': ['united kingdom', 'uk', 'england'],
    'FR': ['france'], 'LU': ['luxembourg'], 'BE': ['belgium', 'belgique'], 'NL': ['netherlands', 'nederland'],
    'DE': ['germany', 'deutschland', 'allemagne'], 'CH': ['switzerland', 'suisse', 'schweiz'], 'IT': ['italy', 'italia'],
    'ES': ['spain', 'espana'], 'IE': ['ireland'], 'PL': ['poland', 'polska'], 'RO': ['romania', 'rumanien'],
    'AE': ['united arab emirates', 'uae'], 'HK': ['hong kong'], 'SG': ['singapore', 'sgp'], 'JP': ['japan'],
    'CN': ['china'], 'AU': ['australia'], 'IN': ['india'], 'BR': ['brazil', 'brasil'], 'MX': ['mexico'],
    'PH': ['philippines'], 'MY': ['malaysia', 'mys'], 'TW': ['taiwan'], 'KR': ['korea'], 'ZA': ['south africa'],
    'SE': ['sweden'], 'NO': ['norway'], 'DK': ['denmark'], 'AT': ['austria'], 'CZ': ['czech'], 'PT': ['portugal'],
}
COUNTRY_NAMES = {'US': 'États-Unis', 'CA': 'Canada', 'GB': 'Royaume-Uni', 'FR': 'France', 'LU': 'Luxembourg',
                 'BE': 'Belgique', 'NL': 'Pays-Bas', 'DE': 'Allemagne', 'CH': 'Suisse', 'IT': 'Italie', 'ES': 'Espagne',
                 'IE': 'Irlande', 'PL': 'Pologne', 'RO': 'Roumanie', 'AE': 'Émirats', 'HK': 'Hong Kong',
                 'SG': 'Singapour', 'JP': 'Japon', 'CN': 'Chine', 'AU': 'Australie', 'IN': 'Inde', 'BR': 'Brésil',
                 'MX': 'Mexique', 'PH': 'Philippines', 'MY': 'Malaisie', 'TW': 'Taïwan', 'KR': 'Corée',
                 'ZA': 'Afrique du Sud', 'SE': 'Suède', 'NO': 'Norvège', 'DK': 'Danemark', 'AT': 'Autriche',
                 'CZ': 'Tchéquie', 'PT': 'Portugal'}
US_STATES = re.compile(r',\s*(ny|nj|ct|il|ma|ca|tx|fl|pa|oh|nc|ga|wa|co|az|ut|mn|wi|de|mo|va|md|tn|or|mi)\b', re.I)
MULTI = re.compile(r'^\s*(\d+)\s+locations?\b|multiple locations|various locations', re.I)

CATEGORIES = [
    ('Sales & Trading', r'sales\s*(&|and)\s*trading|\btrad(er|ing)\b|market making|ficc|equities|fixed income|global markets|flow'),
    ('Structuration', r'structur'),
    ('Quant', r'\bquant|strats?\b|systematic|algorithmic'),
    ('Recherche', r'research|recherche|analyste? financ|equity analyst'),
    ('M&A / Advisory', r'investment banking|\bm&a\b|mergers|advisory|corporate finance|ecm|dcm|capital markets|leveraged finance|coverage'),
    ('Gestion d’actifs', r'asset management|portfolio|gestion d.actifs|wealth|investment analyst|fund'),
    ('Private Markets', r'private (equity|credit|markets|debt)|infrastructure|real estate|venture'),
    ('Matières premières', r'commodit|energy|power|gas|oil|metals|agri|freight|shipping'),
    ('Risque', r'\brisk|risque|valuation|product control'),
]
FAMILY_ICON = [('reassur', '🛡️'), ('assur', '🛡️'), ('banque', '🏦'), ('bank', '🏦'), ('prop trading', '📈'), ('trading', '📈'), ('market', '📈'), ('commodit', '🛢️'), ('negoce', '🛢️'), ('petrol', '🛢️'),
               ('energie', '⚡'), ('energeticien', '⚡'), ('energy', '⚡'), ('entreprise', '🏭'), ('corporate', '🏭'), ('gestion', '💼'), ('asset', '💼'), ('hedge', '📊'),
               ('hfs', '📊'), ('private', '🏛️'), ('pension', '🏛️'), ('fonds', '🏛️'), ('infrastructure', '🔗'),
               ('structur', '🧩'), ('courtier', '🧩'), ('mdb', '🌐'), ('central', '🌐'), ('consult', '🧭'), ('vie', '🌍')]


def _plain(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').casefold()) if not unicodedata.combining(c))


def flag(code):
    return ''.join(chr(0x1F1E6 + ord(c) - ord('A')) for c in code) if code and len(code) == 2 else ''


def _find_cities(text):
    found = []
    for city, country, aliases in CITIES:
        for alias in aliases:
            match = re.search(r'(?<![a-z])' + re.escape(alias) + r'(?![a-z])', text)
            if match:
                found.append((match.start(), city, country))
                break
    return [(city, country) for _, city, country in sorted(found)]


def clean_location(location, title=''):
    """Return (display label, city, country code). Unknown values keep their original text."""
    raw = ' '.join(str(location or '').split())
    text = _plain(raw)
    cities = _find_cities(text) or _find_cities(_plain(title))
    if cities:
        city, country = cities[0]
        extra = len(cities) - 1
        multi = MULTI.search(raw)
        if multi and multi.group(1):
            extra = max(extra, int(multi.group(1)) - 1)
        return f'{flag(country)} {city}' + (f' +{extra}' if extra > 0 else ''), city, country
    if MULTI.search(raw):
        return '📍 Plusieurs lieux', '', ''
    for code, aliases in COUNTRIES.items():
        if any(re.search(r'(?<![a-z])' + re.escape(a) + r'(?![a-z])', text) for a in aliases):
            return f'{flag(code)} {COUNTRY_NAMES[code]}', '', code
    if US_STATES.search(raw):
        return f"{flag('US')} {raw.split(',')[0].strip().title()}", raw.split(',')[0].strip().title(), 'US'
    return (raw[:40] if raw else '❔ Non précisé'), '', ''


def category(title):
    text = _plain(title)
    for name, pattern in CATEGORIES:
        if re.search(pattern, text):
            return name
    return 'Autre'


def company_icon(family):
    text = _plain(family)
    return next((icon for key, icon in FAMILY_ICON if key in text), '🏢')
