"""Prepare notifications with stable event IDs and an explicit send step."""
import argparse
import datetime as dt
import hashlib
import json
import os
import smtplib
import sqlite3
import ssl
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from terminal import OUT, STATE, load_rows, parse_date
from offers import normalized_url


def local_day():
    try:
        return dt.datetime.now(ZoneInfo('Europe/Luxembourg')).date()
    except ZoneInfoNotFoundError:
        # Windows does not usually provide IANA data. The scheduled job uses Linux.
        return dt.date.today()


def build_message(address, report, today, rows, health, new_ids):
    message = EmailMessage()
    message['From'] = address
    message['To'] = address
    message['Subject'] = f'Career Terminal — {today:%d/%m/%Y}'
    message['Message-ID'] = f'<career-terminal.{today.isoformat()}@career-terminal.local>'
    deadlines = []
    new = []
    for row in rows:
        deadline = parse_date(row.get('deadline'))
        if not row.get('delisted_at') and deadline and 0 <= (deadline - today).days <= 7:
            deadlines.append((deadline, row['company'], row['title']))
        if row['id'] in new_ids and not row.get('delisted_at'):
            new.append(f"{row['company']} — {row['title']} — {normalized_url(row.get('url'))}")
    lines = [
        f'{len(new)} nouvelles offres dans cet export.',
        *new[:12],
        '',
        f'{len(deadlines)} deadlines connues dans les 7 jours.',
        *(f'{date:%d/%m} — {company} — {title}' for date, company, title in sorted(deadlines)[:12]),
        '',
        *[f'{company} — {status}' for company, _, status, _, _ in health],
        '',
        'Le rapport joint indique la date de chaque observation.',
    ]
    message.set_content('\n'.join(lines))
    if report.stat().st_size >= 18_000_000:
        raise ValueError('Classeur trop volumineux pour la pièce jointe.')
    message.add_attachment(report.read_bytes(), maintype='application',
                           subtype='vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename=report.name)
    return message


def reserve(ledger, key, owner):
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS delivery (key TEXT PRIMARY KEY, status TEXT NOT NULL, owner TEXT)')
        if 'owner' not in {row[1] for row in db.execute('PRAGMA table_info(delivery)')}:
            db.execute('ALTER TABLE delivery ADD COLUMN owner TEXT')
        result = db.execute('INSERT OR IGNORE INTO delivery VALUES (?, ?, ?)', (key, 'pending', owner))
        return result.rowcount == 1


def send_reserved(ledger, key, owner, deliver):
    with closing(sqlite3.connect(ledger)) as db:
        with db:
            claim = db.execute(
                "UPDATE delivery SET status='sending' WHERE key=? AND owner=? AND status='pending'",
                (key, owner))
        if claim.rowcount == 0:
            return False
        deliver()
        with db:
            db.execute('UPDATE delivery SET status=? WHERE key=?', ('sent', key))
        return True


def send_once(ledger, key, deliver):
    return reserve(ledger, key, 'local') and send_reserved(ledger, key, 'local', deliver)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', type=Path, default=OUT / 'Career_Terminal.xlsx')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--send', action='store_true')
    modes.add_argument('--reserve-cloud', action='store_true')
    modes.add_argument('--send-reserved', action='store_true')
    args = parser.parse_args()
    from terminal import DB, ROOT, scan_health
    cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    health = scan_health(cfg['companies'], OUT / 'scan.log')
    rows = []
    canonical = DB.with_name(DB.stem + '-canonical.db')
    if canonical.exists():
        with closing(sqlite3.connect(canonical.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            rows = [json.loads(payload) for payload, in db.execute('SELECT payload FROM offers')]
    else:
        rows = load_rows(DB)
    today = local_day()
    ledger = STATE / 'delivery.db'
    key = f'briefing:{today.isoformat()}'
    run = os.environ.get('GITHUB_RUN_ID')
    attempt = os.environ.get('GITHUB_RUN_ATTEMPT')
    owner = f'{run}:{attempt}'
    if (args.reserve_cloud or args.send_reserved) and not (run and attempt):
        parser.error('Réservation cloud disponible uniquement dans GitHub Actions.')
    if args.reserve_cloud:
        reserve(ledger, key, owner)
        return
    address = os.environ.get('CAREER_GMAIL_ADDRESS', 'preview@example.invalid')
    summary = OUT / 'briefing.json'
    new_ids = set()
    if summary.exists():
        data = json.loads(summary.read_text(encoding='utf-8'))
        digest = hashlib.sha256(args.report.read_bytes()).hexdigest()
        if data['sha256'] == digest:
            new_ids = set(data['new_ids'])
    message = build_message(address, args.report, today, rows, health, new_ids)
    if not (args.send or args.send_reserved):
        dest = OUT / 'Morning_Career_Briefing.eml'
        dest.write_bytes(message.as_bytes())
        print(dest)
        return
    password = os.environ.get('CAREER_GMAIL_APP_PASSWORD')
    if not password or address == 'preview@example.invalid':
        parser.error('Configurez les secrets Gmail avant tout envoi.')
    with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=30, context=ssl.create_default_context()) as smtp:
        smtp.login(address, password.replace(' ', ''))
        deliver = lambda: smtp.send_message(message)
        delivered = send_reserved(ledger, key, owner, deliver) if args.send_reserved else send_once(ledger, key, deliver)
    print('Briefing envoyé.' if delivered else 'Un envoi a déjà été tenté pour cette journée.')


if __name__ == '__main__':
    main()
