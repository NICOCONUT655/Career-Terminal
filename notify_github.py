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


def build(summary, day, links):
    new_matches = summary.get('new_match_rows', [])
    total_new = sum(summary.get('new_by_company', {}).values())
    initial = total_new > 300
    title = f"Career Terminal — {day:%d/%m/%Y} — "
    title += (f"{len(new_matches)} PRIORITAIRE(S) — " if new_matches else '') + f"{total_new} nouvelle(s) offre(s)"
    if initial:
        title += ' (inventaire initial)'
    lines = [f"**{summary.get('matches', 0)}** offres correspondent aux trois critères (métier, lieu, contrat) "
             f"sur **{summary.get('offers', 0)}** suivies. Doublons : **{summary.get('duplicates', 0)}**.", '']
    if initial:
        lines += ['> Premier passage sur de nouvelles entreprises : les « nouvelles » offres sont surtout un inventaire.', '']
    lines.append(f"## 🔔 Nouvelles correspondances prioritaires ({len(new_matches)})")
    lines += [f"- **{c}** — [{t}]({u}) — {loc or 'lieu ?'}" + (f" — deadline {d}" if d else '')
              for c, t, loc, u, d in new_matches[:60]] or ['- Aucune aujourd’hui.']
    deadlines = summary.get('deadline_rows', [])
    lines += ['', f"## ⏳ Deadlines connues dans les 14 jours ({len(deadlines)})"]
    lines += [f"- {d} — **{c}** — [{t}]({u})" for c, t, u, d in deadlines[:40]] or ['- Aucune deadline connue.']
    changes = summary.get('radar_changes', [])
    soon = summary.get('radar_soon', [])
    lines += ['', '## 📡 Radar des ouvertures']
    lines += [f"- Page modifiée : **{c}** — {p} — [vérifier]({u})" for c, p, u in changes]
    lines += [f"- {kind} : **{c}** — {p} {cycle} — à surveiller dès le {start}" for c, p, cycle, kind, start in soon]
    if not changes and not soon:
        lines.append('- Aucun signal dans les 30 prochains jours.')
    if day.weekday() == 6:
        lines += ['', '## 🗓️ Perspectives de la semaine',
                  f"- {len(deadlines)} deadline(s) dans les 14 jours, {len(soon)} ouverture(s) estimée(s) dans les 30 jours.",
                  '- Pensez à reporter vos candidatures et contrôles dans Career_Terminal_Controle.xlsx.']
    by_company = sorted(summary.get('new_by_company', {}).items(), key=lambda item: -item[1])
    lines += ['', '<details><summary>Nouvelles offres par entreprise</summary>', '']
    lines += [f"- {c} : {n}" for c, n in by_company[:80]] or ['- Aucune.']
    lines += ['', '</details>', '', '## Collecte']
    lines += [f"- {status} : {count}" for status, count in sorted(summary.get('health', {}).items())]
    lines += ['', f"📊 [Rapport Excel]({links['report']}) · [Calendrier .ics]({links['ics']}) · [Exécution]({links['run']})",
              '', '_Aucune candidature n’est envoyée automatiquement. Vérifiez chaque offre sur la page officielle._']
    body = '\n'.join(lines)
    return title, body[:MAX_BODY]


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
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding='utf-8'))
    repo = os.environ.get('GITHUB_REPOSITORY', 'owner/repo')
    server = os.environ.get('GITHUB_SERVER_URL', 'https://github.com')
    branch = os.environ.get('CAREER_STATE_BRANCH', 'etat')
    links = {'report': f'{server}/{repo}/raw/{branch}/rapport/Career_Terminal.xlsx',
             'ics': f'{server}/{repo}/blob/{branch}/rapport/Career_Terminal.ics',
             'run': f"{server}/{repo}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"}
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
    if any(stamp in issue['title'] for issue in existing):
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
