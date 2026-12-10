"""Excel report: a readable home page, task sheets you sort with the « Action » column, technical sheets at the end."""
import datetime as dt
import json
from collections import Counter

from decisions import ACTIONS, LABELS
from geo import category, clean_location, company_icon
from offers import text_key
from relevance import stars

NAVY, GREEN, RED, ORANGE, GREY, LIGHT = '#17365D', '#1E7B5A', '#C0392B', '#D9822B', '#7F8C8D', '#F3F5F8'
OFFER_COLUMNS = ['Action', 'Entreprise', 'Poste', 'Niveau', 'Lieu', 'Catégorie', 'Pertinence', 'Score', 'Deadline',
                 'Jours', 'Nouveau', 'Publiée', 'Lien', 'Pourquoi', 'Statut', 'ID', 'Semestre']
OFFER_WIDTHS = [17, 30, 60, 12, 22, 19, 12, 7, 11, 7, 11, 11, 10, 55, 20, 14, 13]
CLOSED = {'Fermée confirmée', 'Retirée selon Jobfeed', 'Deadline passée', 'Lien expiré'}
# record fields
(ID, COMPANY, TITLE, LOCATION, SCORE, ROLES, PLACES, CONTRACTS, POSTED, START, DEADLINE, DAYS, FIRST, LAST, STATUS, URL,
 NEW, CHECKED, MATCH, SOURCE, JOB_TYPE, TIER, WHY, TIER_LABEL, PLACE, COUNTRY, CATEGORY, DISPLAY, DECISION, STARS,
 PALIER, LEVEL, FOLLOW, LINK, CAREER, SEMESTER) = range(36)


def build_records(rows, cfg, previous, evidence, today, families=None, paliers=None, follow=None, hidden=None,
                  link_info=None):
    from relevance import TIERS, assess
    from terminal import availability, parse_date, rank
    from decisions import label
    import links
    import semesters
    families, paliers, follow, hidden = families or {}, paliers or {}, follow or {}, hidden or set()
    link_state, pages, careers = link_info or ({}, set(), {})
    records = []
    for r in rows:
        _, roles, places, contracts = rank(r, cfg)
        tier, relevance, why, kind = assess(r, cfg, roles, places)
        checked, manual_status = evidence.get(r['id'], ('', ''))
        status = availability(r, today)
        if r.get('missing_from_feed') and status.startswith('Présumée'):
            status = 'Invérifiable'
        last_seen = parse_date(r.get('last_seen'))
        if (status.startswith('Présumée') and r['company'] in cfg.get('manual_companies', ()) and last_seen
                and (today - last_seen).days > 14):
            status = 'Invérifiable'
        if checked and checked >= str(r.get('last_seen') or '')[:10]:
            if manual_status != 'Ouverte confirmée' or (today - parse_date(checked)).days <= 7:
                status = manual_status
        deadline = parse_date(r.get('deadline'))
        if deadline and deadline < today and status not in CLOSED:
            status = 'Deadline passée'
        link, url = links.status(r['id'], r.get('url'), link_state, pages)
        if link == links.EXPIRED and status not in CLOSED:
            status = 'Lien expiré'
        career = careers.get(r['company']) or links.origin(r.get('url'))
        place, _, country = clean_location(r.get('location'), r.get('title'))
        mine = follow.get(r['id'], {})
        decision = label(mine) or ('Masquer entreprise' if r['company'] in hidden else '')
        records.append([r['id'], r['company'], r['title'], r.get('location'), relevance, ', '.join(roles),
                        ', '.join(places), ', '.join(contracts), parse_date(r.get('posted')),
                        parse_date(r.get('start_date')), deadline, (deadline - today).days if deadline else None,
                        parse_date(r.get('first_seen')), last_seen, status, url,
                        r.get('id') not in previous if previous is not None else False, parse_date(checked),
                        tier == 1, r.get('source') or 'Jobfeed', r.get('job_type'), tier, why,
                        TIERS[tier], place, country, category(r['title']),
                        f"{company_icon(families.get(r['company'], ''))} {r['company']}", decision, stars(relevance),
                        int(paliers.get(r['company']) or (3 if str(r.get('source', '')).startswith('board:') else 1)),
                        kind, mine, link, career,
                        mine.get('semestre') or semesters.guess(r['title'], r.get('start_date'), kind,
                                                                parse_date(r.get('posted')), today)])
    records.sort(key=lambda r: (not r[FOLLOW].get('favori'), r[TIER], -r[SCORE], not r[NEW],
                                r[DAYS] if r[DAYS] is not None else 999, str(r[COMPANY]), str(r[TITLE])))
    return records


def offer_row(r):
    return [LABELS.get(r[DECISION], ''), r[DISPLAY], r[TITLE], r[LEVEL], r[PLACE], r[CATEGORY], r[STARS], r[SCORE],
            r[DEADLINE], r[DAYS], '● NOUVEAU' if r[NEW] else '', r[POSTED], link_cell(r), r[WHY], r[STATUS], r[ID],
            r[SEMESTER]]


def link_cell(r):
    """(url, text) for the « Lien » column: the posting itself, or the career site with the reason."""
    import links
    if r[URL] and r[LINK] != links.EXPIRED:
        return r[URL], 'Postuler ↗ ✅' if r[LINK] == links.VERIFIED else 'Postuler ↗'
    text = '⛔ Expiré · site carrière' if r[LINK] == links.EXPIRED else '⚠️ Indisponible · site carrière'
    return (r[CAREER], text) if r[CAREER] else ('', 'Lien direct indisponible')


class Book:
    def __init__(self, workbook):
        self.wb = workbook
        f = workbook.add_format
        self.f = {
            'banner': f({'bold': True, 'font_size': 22, 'font_color': 'white', 'bg_color': NAVY, 'valign': 'vcenter', 'indent': 1}),
            'subtitle': f({'italic': True, 'font_color': GREY, 'font_size': 10, 'indent': 1}),
            'section': f({'bold': True, 'font_size': 13, 'font_color': NAVY, 'bottom': 2, 'bottom_color': NAVY}),
            'tile_value': f({'bold': True, 'font_size': 24, 'align': 'center', 'valign': 'vcenter', 'bg_color': LIGHT, 'font_color': NAVY}),
            'tile_label': f({'font_size': 9, 'align': 'center', 'valign': 'top', 'bg_color': LIGHT, 'font_color': GREY, 'text_wrap': True}),
            'date': f({'num_format': 'dd/mm/yyyy', 'align': 'center'}),
            'link': f({'font_color': '#0563C1', 'underline': 1, 'align': 'center'}),
            'new': f({'bold': True, 'font_color': GREEN}),
            'stars': f({'font_color': '#C9A227', 'align': 'center'}),
            'soon': f({'bg_color': '#FADBD8', 'font_color': RED, 'bold': True}),
            'near': f({'bg_color': '#FDEBD0', 'font_color': ORANGE}),
            'trash': f({'font_color': '#A6A6A6', 'font_strikeout': True}),
            'applied': f({'bg_color': '#E2F0D9'}),
            'fav': f({'bg_color': '#FFF2CC'}),
            'nav': f({'font_color': '#0563C1', 'underline': 1}),
            'text': f({}),
        }
        self.tables = 0

    def table(self, ws, top, headers, rows, widths=None, link_cols=(), style='Table Style Medium 2',
              empty='Aucune ligne', left=0, special=None):
        """Excel table with filters, banded rows, real dates and clickable links."""
        special = special or {}
        self.tables += 1
        rows = rows or [[empty] + [''] * (len(headers) - 1)]
        ws.add_table(top, left, top + len(rows), left + len(headers) - 1,
                     {'name': f'Tableau{self.tables}', 'style': style, 'columns': [{'header': h} for h in headers]})
        for i, width in enumerate(widths or []):
            ws.set_column(left + i, left + i, width)
        for i, row in enumerate(rows, top + 1):
            for j, value in enumerate(row):
                cell = left + j
                if value is None or value == '':
                    continue
                if isinstance(value, tuple):
                    value, text = value
                    if not value.startswith(('http://', 'https://')):
                        ws.write_string(i, cell, text)
                        continue
                    try:
                        ws.write_url(i, cell, value, self.f['link'], text)
                    except ValueError:
                        ws.write_string(i, cell, value[:255])
                elif j in link_cols and isinstance(value, str) and value.startswith(('http://', 'https://')):
                    try:
                        ws.write_url(i, cell, value, self.f['link'], 'Ouvrir ↗')
                    except ValueError:
                        ws.write_string(i, cell, value[:255])
                elif isinstance(value, dt.date):
                    ws.write_datetime(i, cell, dt.datetime.combine(value, dt.time()), self.f['date'])
                elif isinstance(value, bool):
                    ws.write_string(i, cell, 'Oui' if value else '')
                elif isinstance(value, (int, float)):
                    ws.write_number(i, cell, value)
                else:
                    text = str(value)[:32767]
                    ws.write_string(i, cell, text, self.f['new'] if text == '● NOUVEAU' else special.get(j, self.f['text']))
        return top + len(rows)

    def offers(self, name, records, tab=None, empty='Aucune offre', note=None):
        ws = self.wb.add_worksheet(name)
        if tab:
            ws.set_tab_color(tab)
        ws.freeze_panes(1, 3)
        ws.set_row(0, 22)
        last = self.table(ws, 0, OFFER_COLUMNS, [offer_row(r) for r in records], OFFER_WIDTHS, link_cols=(12,),
                          empty=empty, special={6: self.f['stars']})
        ws.set_column(15, 15, 14, None, {'hidden': True})
        if records:
            ws.data_validation(1, 0, last, 0, {'validate': 'list', 'source': list(ACTIONS),
                                               'input_title': 'Trier cette offre',
                                               'input_message': 'Choisis une action, enregistre, ferme Excel puis '
                                                                'double-clique sur trier_et_actualiser.cmd'})
            for value, fmt in [('🗑 Poubelle', 'trash'), ('🚫 Masquer l’entreprise', 'trash'),
                               ('✅ Postulé', 'applied'), ('⭐ Favori', 'fav')]:
                ws.conditional_format(1, 0, last, 14, {'type': 'formula', 'criteria': f'=$A2="{value}"', 'format': self.f[fmt]})
            ws.conditional_format(1, 9, last, 9, {'type': 'cell', 'criteria': 'between', 'minimum': 0, 'maximum': 7,
                                                  'format': self.f['soon']})
            ws.conditional_format(1, 9, last, 9, {'type': 'cell', 'criteria': 'between', 'minimum': 8, 'maximum': 14,
                                                  'format': self.f['near']})
            ws.conditional_format(1, 7, last, 7, {'type': 'data_bar', 'bar_color': '#63A58B', 'bar_solid': True,
                                                  'min_type': 'num', 'min_value': 0, 'max_type': 'num', 'max_value': 100})
        if note:
            ws.write_comment(0, 0, note, {'x_scale': 2, 'y_scale': 1.4})
        return ws


def export(rows, cfg, health, path, previous, applications, redirects, targets, radar_auto=(), page_watch=None,
           duplicates=(), coverage=(), scan_state=None, decisions_path=None, link_path=None):
    import xlsxwriter
    import decisions as decisions_module
    from radar import COLUMNS as RADAR_COLUMNS, read_radar
    from terminal import ROOT, company_catalog, parse_date
    page_watch, scan_state = page_watch or {}, scan_state or {}
    today = dt.date.today()
    follow, company_follow = decisions_module.load(decisions_path or decisions_module.PATH)
    follow = {redirects.get(job_id, job_id): value for job_id, value in follow.items()}
    hidden = {name for name, value in company_follow.items() if value.get('masque')}
    evidence = {}
    for job_id, (_, _, status, checked) in applications.items():
        canonical_id = redirects.get(job_id, job_id)
        if checked and checked >= evidence.get(canonical_id, ('', ''))[0]:
            old_date, old_status = evidence.get(canonical_id, ('', ''))
            evidence[canonical_id] = (checked, 'Invérifiable' if checked == old_date and status != old_status else status)
    for job_id, (status, *_rest) in applications.items():
        canonical_id = redirects.get(job_id, job_id)
        if status in {'Envoyée', 'Entretien', 'Offre', 'Refusée'} and not follow.get(canonical_id, {}).get('statut'):
            follow.setdefault(canonical_id, {})['statut'] = 'Postulé'
    families = {c['entreprise']: c['famille'] for c in coverage}
    paliers = {c['entreprise']: c['palier'] for c in coverage}
    import links
    link_state = links.load(link_path) if link_path else links.load()
    pages = links.known_pages(targets, coverage)
    careers = {}
    for row_cov in coverage:
        target = targets.get(row_cov.get('cible_jobfeed')) or targets.get(row_cov['entreprise']) or {}
        careers.setdefault(row_cov['entreprise'], links.career_links(row_cov['entreprise'], target, row_cov)['career'])
    records = build_records(rows, cfg, previous, evidence, today, families, paliers, follow, hidden,
                            (link_state, pages, careers))
    companies = set(cfg['companies'])

    def is_open(r):
        return r[STATUS].startswith('Présumée') or r[STATUS] == 'Ouverte confirmée'

    active = [r for r in records if (r[COMPANY] in companies or str(r[SOURCE]).startswith('board:')) and is_open(r) and r[TIER] <= 3
              and not r[FOLLOW].get('masque') and r[COMPANY] not in hidden
              and r[FOLLOW].get('statut', '') in ('', 'À postuler')]
    core = [r for r in active if r[PALIER] < 3]
    targets_list = [r for r in core if r[TIER] == 1]
    close = [r for r in core if r[TIER] == 2]
    discovery = [r for r in active if r[PALIER] == 3 and r[TIER] <= 2]
    wider = [r for r in active if r[TIER] == 3]
    new = [r for r in active if r[NEW] and r[TIER] <= 2]
    deadlines = sorted([r for r in active if r[DAYS] is not None and 0 <= r[DAYS] <= 30 and r[TIER] <= 2],
                       key=lambda r: r[DAYS])
    vie = [r for r in active if r[LEVEL] == 'VIE' or r[SOURCE] == 'business-france']
    applied = sorted([r for r in records if r[FOLLOW].get('statut') in decisions_module.SUBMITTED],
                     key=lambda r: (r[DAYS] is None, r[DAYS] if r[DAYS] is not None else 0))
    favourites = sorted([r for r in records if r[FOLLOW].get('favori') and is_open(r)],
                        key=lambda r: (r[DAYS] is None, r[DAYS] if r[DAYS] is not None else 0, -r[SCORE]))
    trash = [r for r in records if r[FOLLOW].get('masque') or r[COMPANY] in hidden]
    closed = [r for r in records if r[STATUS] in CLOSED]
    unverified = [r for r in records if r[STATUS] in {'Invérifiable', 'À vérifier (ancienneté)'}]
    keys = [(text_key(r[COMPANY]), text_key(r[TITLE]), text_key(r[PLACE])) for r in records]
    counts = Counter(keys)
    similar = [r for r, k in zip(records, keys) if all(k) and counts[k] > 1]
    failing = [h for h in health if h[2] in ('Erreur', 'Timeout', 'Non concluant')]
    programmes = read_radar(ROOT / 'radar.csv')
    radar_soon = [r for r in radar_auto if r[5] and -30 <= (r[5] - today).days <= 60]

    import semesters
    by_id = {r[ID]: r for r in records}
    tracked = []  # every offer I follow with a status, even when it is no longer published
    for job_id, mine in follow.items():
        if not mine.get('statut'):
            continue
        r = by_id.get(job_id)
        tracked.append([mine.get('semestre') or (r[SEMESTER] if r else semesters.UNKNOWN), mine['statut'],
                        mine.get('etape_refus', '') if mine['statut'] == 'Refusé' else '',
                        r[DISPLAY] if r else mine.get('entreprise', ''), r[TITLE] if r else mine.get('poste') or '(offre)',
                        r[PLACE] if r else mine.get('lieu', ''), parse_date(mine.get('date_candidature')),
                        mine.get('prochaine_action', ''), link_cell(r) if r else (mine.get('url') or '')])
    tracked.sort(key=lambda t: (semesters.order(t[0]), decisions_module.STATUSES.index(t[1])
                                if t[1] in decisions_module.STATUSES else 99, str(t[3])))
    apps_info = [(t[0], t[1], t[2], t[6]) for t in tracked]
    semester_rows = semesters.board(apps_info, Counter(r[SEMESTER] for r in active if r[TIER] <= 2), today)
    blocking = semesters.blockers(apps_info, today)

    def short(r):
        return [r[STARS], r[DISPLAY], r[TITLE], r[LEVEL], r[PLACE], r[DEADLINE], link_cell(r)]

    with xlsxwriter.Workbook(str(path), {'strings_to_formulas': False, 'strings_to_urls': False, 'in_memory': True}) as wb:
        book = Book(wb)
        f = book.f
        wb.set_properties({'title': 'Career Terminal', 'comments': 'Rapport généré automatiquement'})

        # ---------- ACCUEIL
        home = wb.add_worksheet('ACCUEIL')
        home.set_tab_color(NAVY)
        home.hide_gridlines(2)
        home.set_column(0, 0, 2)
        for col, width in enumerate([12, 28, 56, 12, 20, 12, 10], 1):
            home.set_column(col, col, width)
        home.set_row(0, 40)
        home.merge_range(0, 0, 0, 7, 'CAREER TERMINAL', f['banner'])
        home.merge_range(1, 0, 1, 7, f"Rapport du {today:%d/%m/%Y} · {len(active):,} offres débutantes ouvertes · "
                                     f"{len([h for h in health if h[2] == 'Collecte terminee'])} employeurs collectés · "
                                     f"diplomation {cfg.get('graduation_year')}".replace(',', ' '), f['subtitle'])
        tiles = [('🔴 Cibles', len(targets_list), 'CIBLES'), ('🆕 Nouvelles', len(new), 'NOUVELLES'),
                 ('🟠 Proches', len(close), 'PROCHES'), ('⏳ Deadlines ≤ 14 j', sum(1 for r in deadlines if r[DAYS] <= 14), 'DEADLINES'),
                 ('✅ Postulées', len(applied), 'POSTULÉES'), ('⭐ Favoris', len(favourites), 'FAVORIS'),
                 ('🔎 Découverte', len(discovery), 'DÉCOUVERTE'), ('🟢 Ouverts (autres métiers)', len(wider), 'OUVERTS'),
                 ('🌍 VIE', len(vie), 'VIE')]
        spans = [(1, 2), (3, 3), (4, 7)]
        for i, (label, value, sheet_name) in enumerate(tiles):
            first, last_col = spans[i % 3]
            top_row = 3 + 4 * (i // 3)
            home.set_row(top_row, 34)
            for r_, content, fmt in [(top_row, value, f['tile_value']), (top_row + 1, label, f['tile_label'])]:
                if first == last_col:
                    home.write(r_, first, content, fmt)
                else:
                    home.merge_range(r_, first, r_, last_col, content, fmt)
            home.write_url(top_row + 2, first, f"internal:'{sheet_name}'!A1", f['nav'], 'Voir l’onglet →')
        row = 15
        notes = []
        if failing:
            notes.append(f'⚠ {len(failing)} source(s) en erreur au dernier passage : voir SANTÉ SOURCES.')
        if duplicates:
            notes.append(f'⚠ {len(duplicates)} doublon(s) détecté(s) : voir le journal.')
        for note in notes:
            home.merge_range(row, 1, row, 7, note, f['soon'])
            row += 1
        row += 1
        headers = ['Pertinence', 'Entreprise', 'Poste', 'Niveau', 'Lieu', 'Deadline', 'Lien']
        sections = [('⏰ Tes candidatures et favoris : prochaines deadlines',
                     [short(r) for r in (applied + favourites) if r[DAYS] is not None and r[DAYS] >= 0][:10],
                     'Marque des offres ✅ Postulé ou ⭐ Favori pour les suivre ici'),
                    ('🔴 Top 15 des cibles', [short(r) for r in targets_list[:15]], 'Aucune cible pour le moment'),
                    ('⏳ Deadlines des 30 prochains jours', [short(r) for r in deadlines[:12]], 'Aucune deadline connue')]
        for title, data, empty in sections:
            home.merge_range(row, 1, row, 7, title, f['section'])
            row = book.table(home, row + 1, headers, data, link_cols=(6,), empty=empty, left=1,
                             special={0: f['stars']}) + 2
        home.merge_range(row, 1, row, 7, '📡 Radar : ouvertures attendues (60 jours)', f['section'])
        row = book.table(home, row + 1, ['Type', 'Entreprise', 'Programme', 'Cycle', 'Surveiller dès', 'Jusqu’au', 'Source'],
                         [[r[3], r[0], r[1], r[2], r[5], r[6], r[8]] for r in sorted(radar_soon, key=lambda r: r[5])[:12]],
                         link_cols=(6,), empty='Aucune ouverture attendue dans les 60 jours', left=1) + 2
        home.merge_range(row, 1, row, 7, '🧭 Mode d’emploi', f['section'])
        for i, text in enumerate([
                'TRIER : dans la colonne « Action », choisis 🗑 Poubelle, ✅ Postulé, ⭐ Favori ou 🚫 Masquer l’entreprise.',
                'Enregistre, ferme Excel, puis double-clique sur « trier_et_actualiser.cmd » : le tri est sauvegardé (PC + cloud) et le rapport se régénère.',
                '🗑 et 🚫 disparaissent des onglets (voir CORBEILLE ; ↩ Rétablir pour annuler). ✅ part dans POSTULÉES, ⭐ dans FAVORIS.',
                'Niveau = Stage, Alternance, VIE, Graduate ou Entry level. Les postes manager/sénior ne sont jamais présentés.',
                'Pertinence ★★★★★ = métier + lieu + niveau débutant + année du bon cycle. La colonne « Pourquoi » explique la note.',
                '🔴 CIBLES : tout y est · 🟠 PROCHES : il manque le métier ou le lieu · 🟢 OUVERTS : autres métiers débutants · 🔎 DÉCOUVERTE : employeurs hors liste.',
                'Les offres à deadline passée sont retirées des onglets de travail ; tout reste dans HISTORIQUE.',
                'Aucune candidature n’est envoyée automatiquement. Vérifie toujours l’offre sur la page officielle (« Ouvrir ↗ »).'], row + 1):
            home.merge_range(i, 1, i, 7, text, f['text'])

        # ---------- SEMESTRES
        sem = wb.add_worksheet('SEMESTRES')
        sem.set_tab_color('#7030A0')
        sem.hide_gridlines(2)
        sem.set_row(0, 34)
        sem.merge_range(0, 0, 0, 13, 'SEMESTRES McGILL : où j’en suis', f['banner'])
        sem.merge_range(1, 0, 1, 13, 'Chaque candidature est rangée dans le semestre qu’elle vise (détecté dans l’offre, '
                                     'modifiable sur le site, onglet Mes candidatures). Tous les chiffres viennent de ton suivi.',
                        f['subtitle'])
        last = book.table(sem, 3, semesters.BOARD_COLUMNS, semester_rows,
                          [13, 12, 10, 12, 11, 12, 10, 10, 8, 9, 10, 16, 13, 95])
        sem.merge_range(last + 2, 0, last + 2, 13, '🔎 Où ça bloque (toutes candidatures confondues)', f['section'])
        b = blocking
        last = book.table(sem, last + 3, ['Étape', 'Candidatures', 'Part des envoyées', 'Perdues à cette étape'],
                          [[label, value, f'{round(100 * value / b["sent"])} %' if b['sent'] else '—', loss]
                           for label, value, loss in [
                               ('Envoyées', b['sent'], ''),
                               ('Test ou entretien obtenu (CV passé)', b['reached_test'],
                                f"{b['lost_cv']} (dont {b['silences']} silence(s) > {semesters.SILENCE_DAYS} j)"),
                               ('Entretien obtenu', b['reached_interview'], b['lost_test']),
                               ('Offre reçue', b['offers'], b['lost_interview'])]])
        sem.merge_range(last + 1, 0, last + 1, 13, f"Diagnostic : {b['where']} — {b['advice']}", f['text'])
        sem.merge_range(last + 3, 0, last + 3, 13, '📋 Mes candidatures par semestre', f['section'])
        book.table(sem, last + 4, ['Semestre', 'Statut', 'Étape du refus', 'Entreprise', 'Poste', 'Lieu', 'Candidature',
                                   'Prochaine action', 'Lien'],
                   tracked, link_cols=(8,), empty='Aucune candidature suivie : marque une offre ✓ sur le site ou ✅ Postulé ici.')

        alerts = wb.add_worksheet('NON SUIVIES')
        alerts.set_tab_color(ORANGE)
        notes_perso = {}
        try:
            import csv as csv_module
            with (ROOT / 'entreprises_perso.csv').open(encoding='utf-8-sig', newline='') as stream:
                notes_perso = {row['entreprise']: row.get('note', '') for row in csv_module.DictReader(stream)}
        except OSError:
            pass
        broken = {h[0] for h in health if h[2] in ('Erreur', 'Timeout', 'Non concluant')}
        alert_rows = {}
        for row_cov in coverage:
            if row_cov['mode'] == 'auto' and row_cov['entreprise'] not in broken:
                continue
            target = targets.get(row_cov['cible_jobfeed']) or targets.get(row_cov['entreprise']) or {}
            why = (row_cov['raison'] if row_cov['mode'] != 'auto' else 'Collecte en panne au dernier passage.')
            alert_rows.setdefault(row_cov['entreprise'], [row_cov['entreprise'], row_cov['famille'], why,
                                                          row_cov.get('site') or target.get('career_url') or '',
                                                          target.get('grad_scheme_url') or '',
                                                          notes_perso.get(row_cov['entreprise'], '')])
        alerts.write(0, 0, f'{len(alert_rows)} employeurs sans suivi automatique : va sur leur site carrière '
                           '(et crée une alerte e-mail quand le site le propose).', f['section'])
        book.table(alerts, 1, ['Entreprise', 'Zone / famille', 'Pourquoi pas de suivi', 'Site carrière', 'Page étudiants', 'Vérification'],
                   sorted(alert_rows.values(), key=lambda a: (a[1], a[0])), [30, 30, 60, 12, 12, 60], link_cols=(3, 4))

        # ---------- feuilles de travail
        tip = 'Colonne Action : trie l’offre. Filtres et tris : flèches des en-têtes.'
        book.offers('CIBLES', targets_list, RED, 'Aucune cible pour le moment', tip)
        book.offers('PROCHES', close, ORANGE, note=tip)
        book.offers('NOUVELLES', new, GREEN, 'Aucune nouvelle offre pertinente depuis le dernier rapport', tip)
        book.offers('DEADLINES', deadlines, RED, 'Aucune deadline connue dans les 30 jours', tip)
        book.offers('POSTULÉES', applied, GREEN, 'Aucune candidature : choisis ✅ Postulé dans la colonne Action', tip)
        if applications:
            tracked, by_id = {}, {r[ID]: r for r in records}
            for original_id, (status, notes, verification, checked) in applications.items():
                item = tracked.setdefault(redirects.get(original_id, original_id), [[], [], [], [], []])
                for column, value in enumerate([original_id, status, notes, verification, checked]):
                    if value and value not in item[column]:
                        item[column].append(value)
            suivi = wb.add_worksheet('SUIVI')
            suivi.set_tab_color(GREEN)
            suivi.freeze_panes(1, 0)
            book.table(suivi, 0, ['Entreprise', 'Poste', 'Candidature', 'Notes', 'Contrôle', 'Contrôlé le', 'Deadline', 'Lien', 'ID'],
                       [[by_id[c][DISPLAY] if c in by_id else '', by_id[c][TITLE] if c in by_id else '(offre introuvable)',
                         ' / '.join(v[1]), '\n'.join(v[2]), ' / '.join(v[3]), parse_date(max(v[4])) if v[4] else None,
                         by_id[c][DEADLINE] if c in by_id else None, by_id[c][URL] if c in by_id else '', c]
                        for c, v in tracked.items()], [28, 55, 14, 50, 18, 12, 11, 10, 22], link_cols=(7,))
        book.offers('FAVORIS', favourites, '#C9A227', 'Aucun favori : choisis ⭐ Favori dans la colonne Action', tip)
        book.offers('OUVERTS', wider, '#70AD47', 'Aucun autre poste débutant', tip)
        book.offers('DÉCOUVERTE', discovery, '#5B9BD5', 'Aucune offre pertinente chez les employeurs hors liste', tip)
        book.offers('VIE', vie, GREEN, 'Aucun VIE ouvert détecté', tip)

        radar = wb.add_worksheet('RADAR')
        radar.set_tab_color(NAVY)
        radar.freeze_panes(1, 0)
        book.table(radar, 0, ['Type', 'Entreprise', 'Programme', 'Cycle', 'Ouverture observée', 'Surveiller dès',
                              'Jusqu’au', 'Base', 'Source'],
                   [[r[3], r[0], r[1], r[2], r[4], r[5], r[6], r[7], r[8]] for r in radar_auto],
                   [20, 26, 18, 8, 14, 14, 12, 70, 10], link_cols=(8,), empty='Le radar se remplit au fil des ouvertures observées')


        book.offers('TOUTES', active, GREY, note=tip)

        # ---------- feuilles techniques (onglets gris)
        def technical(name, headers, data, widths, link_cols=()):
            ws = wb.add_worksheet(name)
            ws.set_tab_color('#BFBFBF')
            ws.freeze_panes(1, 0)
            book.table(ws, 0, headers, data, widths, link_cols=link_cols, style='Table Style Light 1')
            return ws

        book.offers('CORBEILLE', trash, '#BFBFBF', 'Corbeille vide', 'Choisis ↩ Rétablir pour récupérer une offre.')
        technical('SANTÉ SOURCES', ['Entreprise', 'Dernière tentative (UTC)', 'Résultat', 'En panne depuis', 'Détail'],
                  [[h[0], h[1], h[2], h[5] if len(h) > 5 else '', h[4]] for h in
                   sorted(health, key=lambda h: (h[2] == 'Collecte terminee', h[2] == 'Veille manuelle', h[0]))],
                  [30, 24, 22, 16, 90])
        stats = wb.add_worksheet('STATISTIQUES')
        stats.set_tab_color('#BFBFBF')
        per_company = Counter(r[COMPANY] for r in active)
        per_target = Counter(r[COMPANY] for r in targets_list)
        per_close = Counter(r[COMPANY] for r in close)
        ranking = sorted(per_company, key=lambda c: (-per_target[c], -per_close[c], -per_company[c]))
        book.table(stats, 0, ['Entreprise', 'Cibles', 'Proches', 'Débutants ouverts'],
                   [[c, per_target[c], per_close[c], per_company[c]] for c in ranking], [30, 10, 10, 16],
                   style='Table Style Light 1')
        if ranking:
            chart = wb.add_chart({'type': 'bar', 'subtype': 'stacked'})
            shown = min(25, len(ranking))
            for column, color in [(1, RED), (2, ORANGE)]:
                chart.add_series({'name': ['STATISTIQUES', 0, column], 'categories': ['STATISTIQUES', 1, 0, shown, 0],
                                  'values': ['STATISTIQUES', 1, column, shown, column], 'fill': {'color': color}, 'gap': 40})
            chart.set_title({'name': 'Top 25 employeurs : cibles et offres proches'})
            chart.set_y_axis({'reverse': True})
            chart.set_size({'width': 760, 'height': 620})
            stats.insert_chart('F2', chart)
        technical('COUVERTURE', ['Entreprise', 'Famille', 'Cible Jobfeed', 'ATS', 'Palier', 'Mode', 'Raison', 'Site'],
                  [[c['entreprise'], c['famille'], c['cible_jobfeed'], c['ats'], c['palier'], c['mode'], c['raison'],
                    c.get('site', '')] for c in coverage], [30, 32, 34, 18, 7, 9, 60, 10], link_cols=(7,))
        for name, data in [('FERMÉES', closed), ('À VÉRIFIER', unverified), ('SIMILAIRES', similar), ('HISTORIQUE', records)]:
            book.offers(name, data, '#BFBFBF')
        technical('VEILLE PAGES', ['Entreprise', 'Programme', 'État', 'Signaux', 'Dernier changement', 'Contrôlée le',
                                   'Commentaire', 'Source'],
                  [[e.get('company'), e.get('programme'), e.get('status'), e.get('signals', ''), parse_date(e.get('changed')),
                    parse_date(e.get('checked')), e.get('detail', ''), url] for url, e in page_watch.items()],
                  [22, 28, 16, 14, 14, 12, 50, 10], link_cols=(7,))
        status_label = {'watch': 'À surveiller', 'announced': 'Annoncée', 'open': 'Ouverture observée',
                        'historical': 'Historique', 'estimated': 'Estimation'}
        technical('CALENDRIER', ['Entreprise', 'Programme', 'Région', 'Cycle', 'État', 'Ouverture officielle',
                                 'Fenêtre du', 'Fenêtre au', 'Deadline', 'Rolling', 'Vérifié le', 'Source', 'Notes'],
                  [[status_label.get(p[k], p[k]) if k == 'status' else p[k] for k in RADAR_COLUMNS] for p in programmes],
                  [24, 30, 10, 8, 16, 14, 12, 12, 11, 8, 11, 10, 60], link_cols=(11,))
        technical('CATALOGUE', ['Entreprise', 'Famille', 'ATS Jobfeed', 'Site carrière', 'Page Graduate', 'État'],
                  company_catalog(targets), [30, 32, 18, 12, 12, 24], link_cols=(3, 4))
        technical('RÉGLAGES', ['Paramètre', 'Valeur'],
                  [[k, json.dumps(v, ensure_ascii=False)[:32000]] for k, v in cfg.items() if k != 'company_details'],
                  [30, 120])
        home.activate()
    return ({r[ID] for r in records}, [r[ID] for r in new], programmes, targets_list, records,
            {'applied': applied, 'favourites': favourites, 'active': active, 'semesters': semester_rows, 'blockers': blocking})
