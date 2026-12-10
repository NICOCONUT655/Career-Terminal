"""Save the « Action » column of the Excel report (trash, applied, favourite, hidden employer) and refresh it.

Double-click trier_et_actualiser.cmd. Your choices go to decisions.csv, which is pushed to your private
repository so the daily cloud report applies them too. Nothing is ever sent to an employer.
"""
import os
import subprocess
import sys
from pathlib import Path

import decisions

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
REPORTS = [OUT / 'Career_Terminal.xlsx', OUT / 'Career_Terminal_Cloud.xlsx']


def run(*args, check=True):
    return subprocess.run(list(args), cwd=ROOT, check=check, capture_output=True, text=True)


def push():
    if not run('git', 'status', '--porcelain', '--', 'decisions.csv').stdout.strip():
        return 'Aucun changement à envoyer.'
    run('git', 'add', 'decisions.csv')
    run('git', '-c', 'user.name=career-terminal', '-c', 'user.email=career-terminal@users.noreply.github.com',
        'commit', '-q', '-m', 'Tri des offres', '--', 'decisions.csv')
    result = run('git', 'push', '-q', 'origin', 'HEAD:main', check=False)
    if result.returncode:
        return 'Tri enregistré sur ce PC, envoi au cloud impossible pour le moment (réessayé au prochain tri).'
    return 'Tri envoyé au cloud : le rapport de demain matin en tiendra compte.'


def main():
    locked = [p for p in REPORTS if (p.parent / ('~$' + p.name)).exists()]
    if locked:
        print('Ferme d’abord Excel (le fichier ' + locked[0].name + ' est ouvert), puis relance.')
        return 1
    actions = []
    for report in REPORTS:
        if report.exists():
            actions += decisions.read_actions(report)
    # Cells pre-filled with your current choice are not changes: only what differs from decisions.csv counts.
    offers, hidden = decisions.read()
    def current(job_id, company):
        return 'Masquer entreprise' if company in hidden and job_id not in offers else offers.get(job_id, ('', ''))[0]
    actions = [a for a in actions if decisions.ACTIONS[a[3]] != current(a[0], a[1])
               and not (decisions.ACTIONS[a[3]] == 'Rétablir' and not current(a[0], a[1]))]
    changed = decisions.merge(actions)
    print(f'{len(actions)} action(s) lue(s), {changed} changement(s) enregistré(s) dans decisions.csv.')
    try:
        print(push())
    except subprocess.CalledProcessError as error:
        print('Envoi au cloud impossible :', (error.stderr or error.stdout or '').strip()[:300])
    sync = run(sys.executable, 'sync_local.py', check=False)
    print('Données cloud récupérées.' if sync.returncode == 0 else 'Données cloud indisponibles : rapport refait avec les données locales.')
    export = subprocess.run([sys.executable, 'terminal.py', 'export'], cwd=ROOT)
    if export.returncode not in (0, 3):
        return export.returncode
    for report in REPORTS[1:]:
        report.unlink(missing_ok=True)  # the refreshed report replaces the cloud copy, avoiding two diverging files
    if os.name == 'nt':
        os.startfile(REPORTS[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())
