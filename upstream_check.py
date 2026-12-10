"""Weekly check: has Jobfeed (the collection engine) changed upstream since our pinned copy?

Nothing is downloaded or installed automatically (supply-chain safety): when the upstream
commit differs, a single GitHub issue asks for a reviewed update of vendor/jobfeed.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

from notify_github import api

ROOT = Path(__file__).resolve().parent
UPSTREAM = 'https://github.com/mcs0002/jobfeed'
TITLE = 'Mise à jour Jobfeed disponible'


def pinned():
    text = (ROOT / 'vendor' / 'jobfeed' / 'PROVENANCE.txt').read_text(encoding='utf-8')
    return re.search(r'[0-9a-f]{40}', text)[0]


def latest():
    output = subprocess.run(['git', 'ls-remote', UPSTREAM, 'HEAD'], capture_output=True, text=True, timeout=60, check=True)
    return output.stdout.split()[0]


def main():
    current, upstream = pinned(), latest()
    if current == upstream:
        print('Jobfeed à jour.')
        return 0
    repo, token = os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_TOKEN']
    base = f'https://api.github.com/repos/{repo}'
    if any(TITLE in issue['title'] for issue in api('GET', f'{base}/issues?state=open&per_page=50', token)):
        print('Rappel déjà ouvert.')
        return 0
    body = (f'Le moteur de collecte a évolué en amont.\n\n- Version utilisée : `{current}`\n- Dernière version : `{upstream}`\n'
            f'- Différences : {UPSTREAM}/compare/{current}...{upstream}\n\n'
            'Une mise à jour peut réparer des connecteurs cassés. Elle doit être relue (pas de mise à jour automatique) : '
            'demandez-la à votre assistant, puis fermez ce ticket.')
    api('POST', f'{base}/issues', token, {'title': TITLE, 'body': body})
    print('Rappel créé.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
