"""Apply the actions saved from the site to decisions.csv.

The site opens a pre-filled GitHub issue (JSON block + marker). This script, run by
.github/workflows/actions.yml, processes EVERY open issue carrying the marker that was opened by the
repository owner (so a run queued behind the scanner never loses an earlier request), then closes them
once decisions.csv is pushed. A malformed request changes nothing (decisions.apply validates first).
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import decisions
from notify_github import api

MARKER = '<!-- career-terminal-actions -->'
MAX_ACTIONS = 2000
DONE = Path('actions_traitees.json')


def parse(body):
    match = re.search(r'```json\s*(\[.*?\])\s*```', body or '', re.S)
    if not match:
        raise ValueError('aucun bloc d’actions trouvé')
    actions = json.loads(match[1])
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS or not all(isinstance(a, dict) for a in actions):
        raise ValueError('format d’actions invalide')
    return actions


def requests(repo, owner, token):
    issues = api('GET', f'https://api.github.com/repos/{repo}/issues?state=open&per_page=100&sort=created&direction=asc', token)
    return [i for i in issues if 'pull_request' not in i and MARKER in (i.get('body') or '')
            and i['user']['login'].casefold() == owner.casefold()]


def apply_all(repo, owner, token):
    done = []
    for issue in requests(repo, owner, token):
        try:
            message = f'✅ {decisions.apply(parse(issue["body"]))} modification(s) enregistrée(s).'
        except (ValueError, json.JSONDecodeError) as error:
            message = f'⚠️ Demande refusée, rien n’a été modifié : {error}.'
        done.append({'number': issue['number'], 'message': message})
        print(f"#{issue['number']} {message}")
    DONE.write_text(json.dumps(done, ensure_ascii=False), encoding='utf-8')
    return done


def close_all(repo, token):
    for item in json.loads(DONE.read_text(encoding='utf-8')) if DONE.exists() else []:
        base = f"https://api.github.com/repos/{repo}/issues/{item['number']}"
        api('POST', f'{base}/comments', token, {'body': item['message'] + ' Le site se met à jour dans une minute.'})
        api('PATCH', base, token, {'state': 'closed', 'state_reason': 'completed'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('step', choices=['apply', 'close'])
    args = parser.parse_args()
    repo, token = os.environ['GITHUB_REPOSITORY'], os.environ['GITHUB_TOKEN']
    if args.step == 'apply':
        apply_all(repo, os.environ['GITHUB_REPOSITORY_OWNER'], token)
    else:
        close_all(repo, token)
    return 0


if __name__ == '__main__':
    sys.exit(main())
