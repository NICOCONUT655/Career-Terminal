"""Relevance tiers: nothing is hidden, offers are only ranked.

🔴 Cible  : métier + lieu + contrat early-career, ni séniorité ni fonction exclue, année cohérente.
🟠 Proche : contrat early-career sans exclusion ni année incohérente, avec le métier ou le lieu.
🟢 Ouvert : poste débutant hors de tes métiers/lieux (tu jettes à la poubelle ce qui ne te plaît pas).
⚪ Hors cible : manager/sénior, pas de signal débutant ou année hors cycle (seulement dans HISTORIQUE).
"""
import re
import unicodedata

TIERS = {1: '🔴 Cible', 2: '🟠 Proche', 3: '🟢 Ouvert', 4: '⚪ Hors cible'}
DEFAULT_EARLY = ['intern', 'internship', 'stage', 'stagiaire', 'off-cycle', 'off cycle', 'summer analyst',
                 'summer internship', 'industrial placement', 'placement', 'graduate',
                 'new analyst', 'analyst program', 'analyst programme', 'trainee', 'traineeship', 'working student',
                 'werkstudent', 'vie', 'v.i.e', 'volontariat international', 'international volunteer', 'alternance',
                 'alternant', 'apprenti', 'apprentice', 'apprenticeship', 'campus', 'early career', 'early careers',
                 'entry level', 'entry-level', 'junior', 'spring week', 'insight program', 'student', 'jeune diplome',
                 'new grad', 'rotational program', 'analyst']
# Never shown in the work sheets: seniority / management (the user does not want manager jobs).
SENIORITY = ['vice president', 'vp', 'avp', 'svp', 'director', 'executive director', 'managing director', 'head of',
             'head', 'senior', 'sr', 'lead', 'principal', 'chief', 'experienced', 'expert', 'partner', 'manager',
             'managers', 'supervisor', 'superviseur', 'responsable', 'directeur', 'directrice', 'chef', 'summer associate',
             'mba', 'phd', 'post-doc', 'postdoc', 'professional', 'specialist ii', 'iii', 'iv']
# Functions far from markets: allowed in 🟢 Ouvert (you trash what you dislike), never 🔴/🟠.
DEFAULT_EXCLUDE = ['engineer', 'engineering', 'software engineer', 'developer', 'devops', 'it support', 'cyber',
                   'cybersecurity', 'sap', 'compliance', 'kyc', 'aml', 'audit', 'auditor', 'legal', 'lawyer',
                   'paralegal', 'hr', 'human resources', 'recruiter', 'payroll', 'accountant', 'accounting', 'tax',
                   'facilities', 'receptionist', 'secretary', 'administrative', 'driver', 'technician', 'electrician',
                   'operator', 'mechanic', 'nurse', 'customer service', 'call center', 'teller']
LEVELS = [('VIE', r'\bv\.?i\.?e\b|volontariat international|international volunteer'),
          ('Alternance', r'alternan|apprenti|apprentice|werkstudent|working student|dual study'),
          ('Stage', r'intern|stage|stagiaire|off[\s-]?cycle|placement|summer analyst|spring week|insight|trainee|praktik'),
          ('Graduate', r'graduate|new grad|jeune dipl|analyst program|rotational|new analyst|early career|campus'),
          ('Entry level', r'entry[\s-]?level|junior|\banalyst\b|student')]
GRADUATE_WORDS = re.compile(r'graduate|new analyst|analyst program|full[\s-]?time|jeune dipl', re.I)
YEAR = re.compile(r'(?<!\d)(20[2-9]\d)(?!\d)')


def _norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').casefold()) if not unicodedata.combining(c))


def found(text, keywords):
    text = _norm(text)
    return [k for k in keywords
            if re.search(r'(?<!\w)' + re.escape(_norm(k)) + (r'\w*' if k == 'intern' else r'(?!\w)'), text)]


def eligible_years(title, graduation_year):
    """Internships: the last two summers before graduation; graduate jobs: the graduation year or the next."""
    years = {int(y) for y in YEAR.findall(title or '')}
    if not years or not graduation_year:
        return None, years
    allowed = {graduation_year, graduation_year + 1} if GRADUATE_WORDS.search(title) else {graduation_year - 1, graduation_year}
    return bool(years & allowed), years


def level(text):
    """Stage / Alternance / VIE / Graduate / Entry level, or '' when the title gives no early-career signal."""
    text = _norm(text)
    return next((name for name, pattern in LEVELS if re.search(pattern, text)), '')


def zone(row, cfg):
    """True inside your preferred zones, False outside, None when unknown. Only a bonus: nothing is excluded."""
    zones = cfg.get('zones')
    if not zones:
        return None
    from geo import clean_location
    _, city, country = clean_location(row.get('location'), row.get('title'))
    if not country:
        return None
    if country == 'US':
        return city in zones.get('us_cities', ()) if city else None
    return country in zones.get('countries', ())


def assess(row, cfg, roles, places):
    """Return (tier, score /100, reasons, level)."""
    title = row.get('title') or ''
    blob = ' '.join(str(row.get(k) or '') for k in ('title', 'job_type', 'seniority'))
    kind = level(blob)
    early = found(blob, cfg.get('early_keywords', DEFAULT_EARLY))
    senior = found(title, SENIORITY)
    excluded = found(title, cfg.get('exclude_keywords', DEFAULT_EXCLUDE))
    year_ok, years = eligible_years(title, cfg.get('graduation_year'))
    reasons = []
    if not places and zone(row, cfg):
        places = ['zone préférée']  # preferred countries / cities count as a location match (never an exclusion)
    # 0–100 : métier 35, lieu 20, contrat débutant 25, année du bon cycle 20 (10 si aucune année n'est indiquée)
    score = 35 * bool(roles) + 20 * bool(places) + 25 * bool(kind) + {True: 20, None: 10, False: 0}[year_ok]
    if senior:
        score = max(0, score - 60)
        reasons.append('niveau : ' + ', '.join(senior[:2]))
    if excluded:
        score = max(0, score - 30)
        reasons.append('fonction : ' + ', '.join(excluded[:2]))
    if year_ok is False:
        reasons.append('année ' + '/'.join(map(str, sorted(years))) + ' hors cycle ' + str(cfg.get('graduation_year')))
    if roles:
        reasons.insert(0, 'métier : ' + ', '.join(roles[:2]))
    if places:
        reasons.insert(1 if roles else 0, 'lieu : ' + places[0])
    if kind:
        reasons.append('niveau : ' + kind + (f' ({early[0]})' if early else ''))
    eligible = bool(kind) and not senior and year_ok is not False
    if eligible and not excluded and roles and places:
        tier = 1
    elif eligible and not excluded and (roles or places):
        tier = 2
    elif eligible:
        tier = 3
    else:
        tier = 4
    return tier, min(score, 100), ' · '.join(reasons), kind


def stars(score):
    """Score bands, easier to sort and read than raw points."""
    level = 5 if score >= 90 else 4 if score >= 75 else 3 if score >= 55 else 2 if score >= 35 else 1
    return '★' * level + '☆' * (5 - level)
