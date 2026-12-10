"""Build a public-field-only SQLite seed and restore private report state."""
import argparse
import gzip
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

DB_FIELDS = ('id', 'company', 'title', 'url', 'first_seen', 'last_seen',
             'location', 'loc_city', 'loc_country', 'posted', 'start_date',
             'deadline', 'delisted_at', 'delisted_by_age', 'area', 'desk', 'job_type', 'seniority')
FILES = {'jobs.db', 'jobs-canonical.db', 'exported_ids.json', 'delivery.db'}
MAX_BUNDLE_BYTES = 35_000_000


def seed(source, previous, destination):
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as raw:
        columns = {row[1] for row in raw.execute('PRAGMA table_info(seen_jobs)')}
        selected = ','.join(field if field in columns else f'NULL AS {field}' for field in DB_FIELDS)
        records = raw.execute(f'SELECT {selected} FROM seen_jobs').fetchall()
    temporary = destination.with_suffix('.tmp.db')
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute(f'CREATE TABLE seen_jobs ({",".join(DB_FIELDS)})')
            db.executemany(f'INSERT INTO seen_jobs VALUES ({",".join("?" for _ in DB_FIELDS)})', records)
        with ZipFile(destination, 'x', compression=ZIP_DEFLATED) as bundle:
            bundle.write(temporary, 'jobs.db')
            if previous.exists():
                ids = json.loads(previous.read_text(encoding='utf-8'))
                available = {str(record[0]) for record in records}
                bundle.writestr('exported_ids.json', json.dumps([job_id for job_id in ids if job_id in available]))
    finally:
        temporary.unlink(missing_ok=True)


def restore(bundle_path, state):
    with ZipFile(bundle_path) as bundle:
        entries = bundle.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) != len(names) or not names <= FILES or 'jobs.db' not in names:
            raise ValueError('Contenu de sauvegarde inattendu.')
        if sum(entry.file_size for entry in entries) > MAX_BUNDLE_BYTES:
            raise ValueError('Sauvegarde trop volumineuse pour le pilote cloud.')
        state.mkdir(exist_ok=True)
        for entry in entries:
            target = state / entry.filename
            with bundle.open(entry) as reader, target.open('xb') as writer:
                shutil.copyfileobj(reader, writer)
        with closing(sqlite3.connect((state / 'jobs.db').resolve().as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise ValueError('Base SQLite corrompue.')


PACKED_DBS = ('jobs.db', 'jobs-canonical.db')
PACKED_FILES = ('exported_ids.json', 'scan_state.json', 'verify_state.json', 'radar_watch.json', 'link_state.json', 'boards.json', 'delivery.db')
MAX_PACKED_BYTES = 90_000_000


def compact(source, destination):
    """Copy a Jobfeed DB without descriptions and search index (both rebuilt on demand)."""
    temporary = destination.with_suffix('.tmp')
    temporary.unlink(missing_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as src, \
            closing(sqlite3.connect(temporary)) as dst:
        src.backup(dst)
        tables = {row[0] for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'job_descriptions' in tables:
            dst.execute('DELETE FROM job_descriptions')
        if 'job_search' in tables:
            dst.execute("INSERT INTO job_search(job_search) VALUES ('delete-all')")
        dst.commit()
        dst.execute('VACUUM')
    temporary.replace(destination)


def offers_count(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError(f'Base SQLite corrompue : {path.name}')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='offers'").fetchone():
            # merged duplicates stay known through their redirect: offers + redirects never decreases
            count = db.execute('SELECT COUNT(*) FROM offers').fetchone()[0]
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='redirects'").fetchone():
                count += db.execute('SELECT COUNT(*) FROM redirects').fetchone()[0]
            return count
        return db.execute('SELECT COUNT(*) FROM seen_jobs').fetchone()[0]


def pack(state, target):
    """state/ -> target/ (gzip databases + small JSON files) after integrity checks.

    The canonical store only grows: a lower count than the previous pack means data loss,
    so nothing is written and the previous state stays published."""
    target.mkdir(parents=True, exist_ok=True)
    meta_path = target / 'meta.json'
    previous = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {}
    counts = {name: offers_count(state / name) for name in PACKED_DBS if (state / name).exists()}
    if 'jobs.db' not in counts:
        raise ValueError('jobs.db absent : sauvegarde refusée.')
    for name, count in counts.items():
        if name == 'jobs-canonical.db' and count < previous.get('counts', {}).get(name, 0):
            raise ValueError(f'{name} : {count} offres contre {previous["counts"][name]} : sauvegarde refusée.')
    for name in PACKED_DBS:
        if not (state / name).exists():
            continue
        compacted = target / (name + '.tmp')
        if name == 'jobs.db':
            compact(state / name, compacted)
        else:
            shutil.copyfile(state / name, compacted)
        data = compacted.read_bytes()
        compacted.unlink()
        packed = gzip.compress(data, 9, mtime=0)
        if len(packed) > MAX_PACKED_BYTES:
            raise ValueError(f'{name} dépasse {MAX_PACKED_BYTES} octets compressés : prévoir un archivage.')
        (target / (name + '.gz')).write_bytes(packed)
    for name in PACKED_FILES:
        if (state / name).exists():
            shutil.copyfile(state / name, target / name)
    meta_path.write_text(json.dumps({'counts': counts}, indent=1), encoding='utf-8')
    return counts


def unpack(source, state):
    """target/ -> state/, refusing to overwrite an existing local database."""
    state.mkdir(exist_ok=True)
    for name in PACKED_DBS:
        packed = source / (name + '.gz')
        if packed.exists():
            with (state / name).open('xb') as stream:
                stream.write(gzip.decompress(packed.read_bytes()))
            offers_count(state / name)
    for name in PACKED_FILES:
        if (source / name).exists():
            shutil.copyfile(source / name, state / name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['seed', 'restore', 'pack', 'unpack'])
    parser.add_argument('bundle', type=Path, help='ZIP (seed/restore) ou dossier (pack/unpack)')
    parser.add_argument('--state', type=Path, default=Path('state'))
    args = parser.parse_args()
    state = args.state
    if args.action == 'seed':
        seed(state / 'jobs.db', state / 'exported_ids.json', args.bundle)
    elif args.action == 'restore':
        restore(args.bundle, state)
    elif args.action == 'pack':
        print(pack(state, args.bundle))
    else:
        unpack(args.bundle, state)
