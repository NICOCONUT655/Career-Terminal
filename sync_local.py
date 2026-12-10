"""Bring the cloud state (branch « etat ») to this PC, after a dated backup of state/.

Usage : python sync_local.py            (download and replace the local databases)
        python sync_local.py --publish  (first deployment only: publish the local state to the cloud)
The control workbook, the official import file and personal notes are never touched or sent.
"""
import argparse
import datetime as dt
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cloud_state import pack, unpack

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state'
BACKUPS = ROOT.parent / 'Sauvegardes'
LOCAL_ONLY = ('import_officiel.csv',)


def git(*args, cwd=ROOT, capture=False):
    result = subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=capture)
    return result.stdout if capture else None


def backup():
    target = BACKUPS / dt.datetime.now().strftime('%Y-%m-%d_%H%M%S_state')
    shutil.copytree(STATE, target)
    print(f'Sauvegarde locale : {target}')
    # only the automatic copies made by this script rotate (10 kept); any other backup folder is never touched
    for old in sorted(BACKUPS.glob('????-??-??_??????_state'))[:-10]:
        shutil.rmtree(old)
    return target


def download():
    git('fetch', '--depth', '1', 'origin', 'etat')
    names = git('ls-tree', '-r', '--name-only', 'FETCH_HEAD', capture=True).decode().split()
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        for name in names:
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(git('show', f'FETCH_HEAD:{name}', capture=True))
        fresh = folder / 'restored'
        unpack(folder / 'state', fresh)
        if STATE.exists():
            backup()
            for name in LOCAL_ONLY:
                if (STATE / name).exists():
                    shutil.copyfile(STATE / name, fresh / name)
        for item in fresh.iterdir():
            shutil.copyfile(item, STATE / item.name) if STATE.exists() else None
        if not STATE.exists():
            shutil.copytree(fresh, STATE)
        report = folder / 'rapport' / 'Career_Terminal.xlsx'
        if report.exists():
            (ROOT / 'output').mkdir(exist_ok=True)
            shutil.copyfile(report, ROOT / 'output' / 'Career_Terminal_Cloud.xlsx')
    for name in ('jobs.db-wal', 'jobs.db-shm'):
        (STATE / name).unlink(missing_ok=True)
    print('État cloud installé dans state/. Rapport cloud : output/Career_Terminal_Cloud.xlsx')


def publish():
    """First deployment: create the « etat » branch from the local databases."""
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder) / 'etat'
        git('worktree', 'add', '--detach', str(work))
        try:
            git('checkout', '-q', '--orphan', 'etat-initial', cwd=work)
            git('rm', '-rq', '--cached', '.', cwd=work)
            for item in work.iterdir():
                if item.name != '.git':
                    shutil.rmtree(item) if item.is_dir() else item.unlink()
            print(pack(STATE, work / 'state'))
            git('add', '-A', cwd=work)
            git('-c', 'user.name=career-terminal', '-c', 'user.email=career-terminal@users.noreply.github.com',
                'commit', '-q', '-m', f'État initial du {dt.date.today()}', cwd=work)
            git('push', 'origin', 'HEAD:refs/heads/etat', cwd=work)
        finally:
            git('worktree', 'remove', '--force', str(work))
            subprocess.run(['git', 'branch', '-D', 'etat-initial'], cwd=ROOT, capture_output=True)
    print('État initial publié sur la branche etat.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    publish() if args.publish else download()
    sys.exit(0)
