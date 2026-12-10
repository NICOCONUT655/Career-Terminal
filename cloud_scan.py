"""Daily scan of the automatic sources in coverage.csv, within a time budget.

Companies are processed in batches, least recently collected first, so that a budget
overrun only postpones the oldest-pending companies to the next run.
Usage : python cloud_scan.py [--budget-minutes 20] [--batch 25] [--only NAME ...]
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from coverage import read_coverage

ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / 'vendor' / 'jobfeed'
STATE = Path(os.environ.get('CAREER_STATE', ROOT / 'state'))
OUT = Path(os.environ.get('CAREER_OUTPUT', ROOT / 'output'))
SCAN_STATE = STATE / 'scan_state.json'
VERIFY = 'verify_state.json'
ERROR_LINE = re.compile(r'^  error: (.+?): (.*)$', re.M)
SUMMARY = re.compile(r'^scan: (\d+) new roles stored, (\d+) firms checked, (\d+) errors$', re.M)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def plan(coverage, state, only=None):
    """Automatic targets, least recently attempted first, personal list first on ties."""
    rows = [r for r in coverage if r['mode'] == 'auto' and r['cible_jobfeed']]
    if only:
        rows = [r for r in rows if r['cible_jobfeed'] in only or r['entreprise'] in only]
    seen = {}
    for row in rows:
        seen.setdefault(row['cible_jobfeed'], row)
    return sorted(seen.values(), key=lambda r: (state.get(r['cible_jobfeed'], {}).get('attempt', ''), r['palier']))


def classify(names, output, verify, started, returncode):
    errors = dict(ERROR_LINE.findall(output))
    clean = verify.get('last_clean_scan', {})
    degraded = set(verify.get('degraded', []))
    result = {}
    for name in names:
        if name in errors:
            result[name] = ('Erreur', errors[name][:200])
        elif name in degraded:
            result[name] = ('Couverture incertaine', 'Volume nettement inférieur à l’historique : les offres connues sont conservées.')
        elif clean.get(name, '') >= started:
            count = verify.get('last_unique_counts', {}).get(name)
            result[name] = ('Collecte terminee', f'{count} annonces lues sur le flux public.')
        elif returncode == 'timeout':
            result[name] = ('Timeout', 'Lot interrompu par la limite de temps.')
        else:
            result[name] = ('Non concluant', 'Collecte non confirmée. Voir scan.log.')
    return result


def run_batch(names, timeout, log):
    cmd = [sys.executable, '-u', str(ROOT / 'safe_jobfeed.py'), '--no-tag', '--all', '--include-unverified',
           '--workers', '6']
    for name in names:
        cmd += ['--company', name]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(('TAG_', 'ANTHROPIC_', 'OPENAI_', 'SMTP_', 'NOTIFY_', 'CAREER_GMAIL', 'GH_', 'GITHUB_TOKEN'))}
    env.update(JOBS_DB=str(STATE / 'jobs.db'), JOBS_STRICT_FILTER='0', PYTHONUTF8='1')
    try:
        proc = subprocess.run(cmd, cwd=UPSTREAM, env=env, capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=timeout)
        output, code = proc.stdout + proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as error:
        output = (error.stdout or b'').decode('utf-8', 'replace') if isinstance(error.stdout, bytes) else (error.stdout or '')
        code = 'timeout'
    log.write(output)
    log.flush()
    return output, code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget-minutes', type=float, default=20)
    parser.add_argument('--batch', type=int, default=25)
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    STATE.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    if not (UPSTREAM / 'targets.json').is_file():
        raise SystemExit('Jobfeed absent.')
    if (STATE / VERIFY).exists():
        shutil.copyfile(STATE / VERIFY, UPSTREAM / VERIFY)
    state = load_json(SCAN_STATE, {})
    queue = plan(read_coverage(), state, args.only)
    deadline = time.monotonic() + args.budget_minutes * 60
    totals = {}
    with (OUT / 'scan.log').open('a', encoding='utf-8') as log:
        for start in range(0, len(queue), args.batch):
            remaining = deadline - time.monotonic()
            if remaining < 90:
                break
            names = [r['cible_jobfeed'] for r in queue[start:start + args.batch]]
            started = now()
            print(f'Lot {start // args.batch + 1} : {len(names)} entreprises ({int(remaining)} s restantes)', flush=True)
            output, code = run_batch(names, remaining, log)
            verify = load_json(UPSTREAM / VERIFY, {})
            for name, (status, detail) in classify(names, output, verify, started, code).items():
                entry = state.setdefault(name, {})
                entry.update(attempt=started, status=status, detail=detail)
                if status == 'Collecte terminee':
                    entry['success'] = started
                    entry.pop('fail_since', None)
                else:
                    entry.setdefault('fail_since', started)
                totals[status] = totals.get(status, 0) + 1
                log.write(f'\n--- {started} | {name} ---\ncareer-terminal: '
                          + json.dumps([status, code if code != 'timeout' else '', detail], ensure_ascii=False) + '\n')
            if (UPSTREAM / VERIFY).exists():
                shutil.copyfile(UPSTREAM / VERIFY, STATE / VERIFY)
            tmp = SCAN_STATE.with_suffix('.tmp')
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8')
            tmp.replace(SCAN_STATE)
    pending = len(queue) - sum(totals.values())
    print('Bilan : ' + ', '.join(f'{k} {v}' for k, v in sorted(totals.items())) + f', reportées {pending}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
