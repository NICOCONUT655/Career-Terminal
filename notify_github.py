"""Daily briefing as a GitHub issue: GitHub e-mails it to the repository owner.

No Gmail password or token is stored anywhere: the workflow's temporary GITHUB_TOKEN
creates the issue and GitHub's own notifications deliver it to the e-mail address of
the account (Settings -> Notifications). One issue per day, re-runs never duplicate it,
the previous briefing is closed. Sunday adds a two-week outlook.

Usage : python notify_github.py [--dry-run]
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent
LABEL = 'career-briefing'
MAX_BODY = 60000


def today():
    try:
        return dt.datetime.now(ZoneInfo("Europe/Luxembourg")).date()
    except ZoneInfoNotFoundError:
        return dt.date.today()


def posting(title, url):
    """Direct link to the posting, or the career site with an explicit warning (never a guessed link)."""
    if isinstance(url, dict):
        career = f" · [site carrière]({url['career']})" if url.get('career') else ''
        return f"{title} — {url.get('why', '⚠️ lien direct indisponible')}{career}"
    return f"[{title}]({url})" if url else f"{title} — ⚠️ lien direct indisponible"


def offer_line(row):
    company, title, location, url, deadline = row[:5]
    return f"- **{company}** — {posting(title, url)} — {location or 'lieu ?'}" + (f" — ⏳ {deadline}" if deadline else '')


def build(summary, day, links):
    new_targets = sorted(summary.get('new_match_rows', []), key=lambda r: -(r[5] if len(r) > 5 else 0))
    total_new = sum(summary.get('new_by_company', {}).values())
    initial = total_new > 300
    sunday = day.weekday() == 6
    title = f"Career Terminal — {day:%d/%m/%Y} — "
    title += f"🔴 {len(new_targets)} nouvelle(s) cible(s)" if new_targets else 'aucune nouvelle cible'
    title += ' (inventaire initial)' if initial else (' — récap de la semaine' if sunday else '')
    lines = [f"**{summary.get('matches', 0)}** cibles ouvertes · **{summary.get('new_close', 0)}** nouvelles offres proches 🟠 · "
             f"**{summary.get('new_open', 0)}** nouveaux postes débutants 🟢 · "
             f"**{summary.get('offers', 0)}** offres suivies · doublons : **{summary.get('duplicates', 0)}**", '']
    if initial:
        lines += ['> Premier passage sur de nouvelles entreprises : les nouveautés sont surtout un inventaire.', '']
    lines.append(f"## 🔴 Top 10 des nouvelles cibles ({len(new_targets)})")
    lines += [offer_line(r) for r in new_targets[:10]] or ['- Aucune nouvelle cible aujourd’hui.']
    if len(new_targets) > 10:
        lines.append(f"- … et {len(new_targets) - 10} autre(s) dans l’onglet NOUVELLES du [rapport]({links['report']}).")
    mine = summary.get('selection_deadlines', [])
    if mine:
        lines += ['', f"## ⏰ Tes candidatures et favoris : deadlines sous 21 jours ({len(mine)})"]
        lines += [f"- {d} — {'✅' if kind == 'Postulé' else '⭐'} **{c}** — {posting(t, u)}" for c, t, u, d, kind in mine[:10]]
    deadlines = summary.get('deadline_rows', [])
    if deadlines:
        lines += ['', f"## ⏳ Deadlines dans les 14 jours ({len(deadlines)})"]
        lines += [f"- {d} — **{c}** — {posting(t, u)}" for c, t, u, d in deadlines[:10]]
    terms = [t for t in summary.get('semesters', []) if t[0][-4:].isdigit() and not t[12].startswith('⚫')]
    if terms:
        lines += ['', '## 🎓 Mes semestres']
        lines += [f"- {t[12].split(' ')[0]} **{t[0]}** : {t[3]} candidature(s) envoyée(s), {t[6]} entretien(s), {t[7]} offre(s) · "
                  f"{t[1]} offre(s) 🔴🟠 ouverte(s)" for t in terms]
    block = summary.get('blockers') or {}
    if block.get('where') and block['where'] != '—':
        lines += [f"- 🔎 **Où ça bloque : {block['where']}** — {block['advice']}"]
    changes, soon = summary.get('radar_changes', []), summary.get('radar_soon', [])
    if changes or soon:
        lines += ['', '## 📡 Radar']
        lines += [f"- Page modifiée : **{c}** — {p} — [vérifier]({u})" for c, p, u in changes]
        lines += [f"- {kind} : **{c}** — {p} {cycle} — à surveiller dès le {start}" for c, p, cycle, kind, start in soon]
    failing = summary.get('failing_since', [])
    if failing:
        lines += ['', f"## ⚠️ Sources en panne depuis 3 jours ou plus ({len(failing)})"]
        lines += [f"- {name} — depuis le {since} — {detail}" for name, since, detail in failing[:15]]
    if sunday:
        top = summary.get('top_targets', [])
        lines += ['', f"## 🗓️ Récap du dimanche : les {len(top)} meilleures cibles ouvertes"]
        lines += [offer_line(r) for r in top] or ['- Aucune.']
        lines += ['', '_Pense à mettre à jour ton suivi sur le site (onglet Mes candidatures)._']
    health = summary.get('health', {})
    lines += ['', f"Collecte : {health.get('Collecte terminee', 0)} OK · {health.get('Erreur', 0)} en erreur · "
                  f"{health.get('Veille manuelle', 0)} sans suivi automatique (onglet NON SUIVIES, page Entreprises du site).",
              '', (f"🖥️ [Site]({links['site']}) · " if links.get('site') else '') + f"📊 [Rapport Excel]({links['report']}) · 🗓️ [Calendrier]({links['ics']}) · [Exécution]({links['run']})",
              '', '_Aucune candidature n’est envoyée automatiquement. Vérifiez chaque offre sur la page officielle._']
    return title, '\n'.join(lines)[:MAX_BODY]


def api(method, url, token, payload=None):
    request = urllib.request.Request(url, method=method, data=json.dumps(payload).encode() if payload else None,
                                     headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                              'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'career-terminal'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b'null')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--summary', type=Path, default=ROOT / 'output' / 'briefing.json')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--force', action='store_true', help='publier même si le briefing du jour existe déjà')
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding='utf-8'))
    repo = os.environ.get('GITHUB_REPOSITORY', 'owner/repo')
    server = os.environ.get('GITHUB_SERVER_URL', 'https://github.com')
    branch = os.environ.get('CAREER_STATE_BRANCH', 'etat')
    links = {'report': f'{server}/{repo}/raw/{branch}/rapport/Career_Terminal.xlsx',
             'ics': f'{server}/{repo}/blob/{branch}/rapport/Career_Terminal.ics',
             'run': f"{server}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}",
             'site': f"https://{repo.split('/')[0].lower()}.github.io/{repo.split('/')[-1]}/" if '/' in repo else ''}
    day = today()
    title, body = build(summary, day, links)
    owner = os.environ.get('GITHUB_REPOSITORY_OWNER')
    if owner:
        body = f'@{owner}\n\n' + body
    if args.dry_run:
        print(title, body, sep='\n\n')
        return 0
    token = os.environ['GITHUB_TOKEN']
    base = f'https://api.github.com/repos/{repo}'
    existing = api('GET', f'{base}/issues?labels={LABEL}&state=all&per_page=20', token)
    stamp = f'{day:%d/%m/%Y}'
    if not args.force and any(stamp in issue['title'] for issue in existing):
        print('Briefing déjà publié aujourd’hui.')
        return 0
    try:
        api('POST', f'{base}/labels', token, {'name': LABEL, 'color': '17365D'})
    except urllib.error.HTTPError as error:
        if error.code != 422:
            raise
    issue = api('POST', f'{base}/issues', token, {'title': title, 'body': body, 'labels': [LABEL]})
    for old in existing:
        if old['state'] == 'open':
            api('PATCH', f"{base}/issues/{old['number']}", token, {'state': 'closed', 'state_reason': 'completed'})
    print(f"Briefing publié : {issue['html_url']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
