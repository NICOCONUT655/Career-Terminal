"""McGill semesters: which term an offer (or an application) is for.

Fall = September–December, Winter = January–April, Summer = May–August.
Detection, from the most to the least reliable: season + year in the title, start date, season alone (next
occurrence after the posting date). Full-time graduate roles go to « Temps plein ». Otherwise « À préciser »:
nothing is guessed beyond that, and the semester can always be corrected by hand.
"""
import datetime as dt
import re

TARGETS = ['Fall 2026', 'Winter 2027', 'Summer 2027', 'Fall 2027', 'Winter 2028', 'Summer 2028']
FULL_TIME, UNKNOWN = 'Temps plein', 'À préciser'
SEASONS = [('Summer', r'summer|été|ete|sommer|estate|verano'), ('Fall', r'fall|autumn|automne|herbst|autunno|otoño'),
           ('Winter', r'winter|hiver|inverno|invierno')]
MONTHS = [(1, r'jan(?:uary|vier|uar)?'), (2, r'feb(?:ruary|ruar)?|f[ée]v(?:rier)?'), (3, r'mar(?:ch|s|z)?|m[äa]rz'),
          (4, r'apr(?:il)?|avr(?:il)?'), (5, r'may|mai'), (6, r'june?|juin|juni'), (7, r'july?|juil(?:let)?|juli'),
          (8, r'aug(?:ust)?|ao[uû]t'), (9, r'sep(?:t(?:ember)?)?|sept(?:embre)?'), (10, r'oct(?:ober|obre)?|okt(?:ober)?'),
          (11, r'nov(?:ember|embre)?'), (12, r'dec(?:ember)?|d[ée]c(?:embre)?|dez(?:ember)?')]
MONTH = re.compile(r'(?<![a-z])(' + '|'.join(p for _, p in MONTHS) + r')\.?(?![a-z])\s*(?:[-–/]\s*[a-zé]+\.?\s*)?[\s,\']*(20[2-3]\d|\d\d)?(?!\d)')
VALID = re.compile(r'(Fall|Winter|Summer) 20\d\d|' + FULL_TIME + '|' + UNKNOWN)


def of_date(day):
    """Semester containing a date."""
    season = 'Winter' if day.month <= 4 else 'Summer' if day.month <= 8 else 'Fall'
    return f'{season} {day.year}'


def start_of(label):
    season, year = label.split()
    return dt.date(int(year), {'Winter': 1, 'Summer': 5, 'Fall': 9}[season], 1)


def guess(title, start_date=None, level='', posted=None, today=None):
    text = ' '.join(str(title or '').casefold().split())
    # « Class of 2028 » / « 2028 graduates » is the graduation year, not the term of the role
    text = re.sub(r'(?:class of|graduating(?: in)?|grads?|graduates?|diplômés?|promo(?:tion)?)\s*(?:\w+\s)?20[2-3]\d|'
                  r'(?:\w+\s)?20[2-3]\d\s*(?:grads?|graduates?|graduation|diplômés?)', ' ', text)
    years = [int(y) for y in re.findall(r'\b(20[2-3]\d)\b', text)]
    season = next((name for name, pattern in SEASONS if re.search(r'(?<![a-z])(?:' + pattern + r')(?![a-z])', text)), None)
    if season and years:
        return f'{season} {years[0]}'
    month = MONTH.search(text)
    if month and (month.group(2) or years):
        number = next(n for n, pattern in MONTHS if re.fullmatch(pattern, month.group(1)))
        year = int(month.group(2)) if month.group(2) else years[0]
        year = year + 2000 if year < 100 else year
        if 2020 <= year <= 2039:
            return of_date(dt.date(year, number, 1))
    if isinstance(start_date, str):
        try:
            start_date = dt.date.fromisoformat(start_date[:10])
        except ValueError:
            start_date = None
    if start_date:  # a start date already past means « as soon as possible »
        return of_date(max(start_date, (today or dt.date.today()) + dt.timedelta(days=30)))
    if season:  # « Summer Analyst » without a year: the next such season after the posting
        base = posted if isinstance(posted, dt.date) else (today or dt.date.today())
        for year in (base.year, base.year + 1):
            if start_of(f'{season} {year}') > base:
                return f'{season} {year}'
    if years and re.search(r'intern|summer|analyst program', text) and not re.search(r'off[\s-]?cycle|seasonal|working student|werkstudent', text):
        return f'Summer {years[0]}'  # « 2028 Internship Program »: the usual summer internship cycle
    if level in ('Graduate', 'Entry level') and not re.search(r'intern|stage|placement|co-?op|off[\s-]?cycle', text):
        return FULL_TIME
    return UNKNOWN


def order(label):
    """Sort key: targets in calendar order, then other terms, then full time, then unknown."""
    if label in TARGETS:
        return (0, TARGETS.index(label))
    if label and VALID.fullmatch(label) and label not in (FULL_TIME, UNKNOWN):
        return (1, start_of(label).toordinal())
    return (2, 0) if label == FULL_TIME else (3, 0)


TESTS, INTERVIEW, OFFER, REFUSED, WITHDRAWN, TODO = {'Online Assessment', 'HireVue'}, 'Entretien', 'Offre reçue', 'Refusé', 'Retiré', 'À postuler'
BOARD_COLUMNS = ['Semestre', 'Offres ouvertes 🔴🟠', 'À postuler', 'Candidatures envoyées', 'Sans réponse', 'Tests (OA / HireVue)',
                 'Entretiens', 'Offres reçues', 'Refus', 'Retirées', 'Taux de réponse', 'État', 'Conseil']


def board(apps, open_counts, today=None):
    """apps: [(semester, status)] of the offers I follow; open_counts: {semester: open 🔴🟠 offers I have not handled}.

    One row per McGill target semester (always shown), then other terms, « Temps plein » and « À préciser » when used.
    Every number comes from my own follow-up: nothing is estimated."""
    today = today or dt.date.today()
    labels = sorted(set(TARGETS) | {s for s, _ in apps} | {s for s, n in open_counts.items() if n and s in (FULL_TIME, UNKNOWN)},
                    key=order)
    rows = []
    for label in labels:
        statuses = [status for semester, status in apps if semester == label]
        todo = statuses.count(TODO)
        sent = len(statuses) - todo
        waiting = statuses.count('Postulé')
        tests = sum(1 for s in statuses if s in TESTS)
        interviews, offers, refused, withdrawn = (statuses.count(x) for x in (INTERVIEW, OFFER, REFUSED, WITHDRAWN))
        answered = tests + interviews + offers + refused
        rate = round(100 * answered / (sent - withdrawn)) if sent - withdrawn > 0 else None
        opened = open_counts.get(label, 0)
        started = label not in (FULL_TIME, UNKNOWN) and start_of(label) <= today
        if offers:
            state, advice = '✅ Couvert', 'Offre reçue : ce semestre est couvert.'
        elif label == FULL_TIME:
            state, advice = '—', 'Postes à temps plein (graduate / analyst) : pour après le diplôme, hors semestres de stage.'
        elif label == UNKNOWN:
            state, advice = '❔', 'Semestre non détecté : choisis-le dans « Mes candidatures » pour que les chiffres soient justes.'
        elif started:
            state, advice = '⚫ Commencé', 'Ce semestre a déjà commencé.'
        elif tests or interviews:
            state = '🟡 En cours'
            advice = (f'{interviews} entretien(s) en cours : prépare-les à fond.' if interviews
                      else f'{tests} test(s) en ligne : fais-les vite, ils ont souvent un délai.')
        else:
            state = '🔴 À couvrir'
            months = (start_of(label).year - today.year) * 12 + start_of(label).month - today.month if label != FULL_TIME else 0
            if not sent and opened:
                advice = f'Aucune candidature envoyée alors que {opened} offre(s) 🔴🟠 sont ouvertes : commence par les deadlines.'
            elif not sent:
                advice = (f'Encore très peu d’offres publiées, normal à {months} mois du début : surveille le Radar.'
                          if months > 6 else 'Aucune offre 🔴🟠 ouverte pour l’instant : élargis aux 🟢 et au Radar.')
            elif sent < 10:
                advice = f'{sent} candidature(s) seulement : volume encore faible pour en tirer une conclusion, continue.'
            elif rate is not None and rate < 15:
                advice = (f'{rate} % de réponses sur {sent} candidatures : beaucoup de silences. Revois CV / lettre, '
                          'postule dans les premiers jours après publication et privilégie les 🔴.')
            else:
                advice = f'{rate} % de réponses sur {sent} candidatures : continue au même rythme.'
        if todo and not offers and not started:
            advice += f' {todo} offre(s) « À postuler » en attente.'
        rows.append([label, opened, todo, sent, waiting, tests, interviews, offers, refused, withdrawn,
                     f'{rate} %' if rate is not None else '—', state, advice])
    return rows
