"""Import reviewed offer links copied from official pages or vacancy alerts."""
import csv
import datetime as dt
import hashlib
from urllib.parse import urlsplit

from offers import normalized_url

SOURCE_HOSTS = {
    'J.P. Morgan': {'jpmc.fa.oraclecloud.com', 'www.jpmorganchase.com'},
    'HSBC': {'portal.careers.hsbc.com', 'hsbc.eightfold.ai'},
    'Goldman Sachs': {'higher.gs.com'},
    'BNP Paribas': {'group.bnpparibas', 'bwelcome.hr.bnpparibas'},
    'Société Générale': {'careers.societegenerale.com', 'socgen.taleo.net'},
    'Business France': {'mon-vie-via.businessfrance.fr'},
}


def read_import(path, today):
    if not path.exists():
        return []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        result = []
        for line, item in enumerate(csv.DictReader(stream), 2):
            company = item['company'].strip()
            employer = item.get('employer', '').strip()
            url = normalized_url(item['url'])
            title = item['title'].strip()
            observed = dt.date.fromisoformat(item['observed_on'])
            deadline = item.get('deadline', '').strip()
            parts = urlsplit(url)
            if (not title or observed > today or parts.scheme != 'https' or
                    parts.hostname not in SOURCE_HOSTS.get(company, set()) or parts.path == '/' or
                    (company == 'Business France' and not employer)):
                raise ValueError(f'Import officiel, ligne {line} : vérifiez la date, le titre, la banque et le lien.')
            if deadline:
                deadline = dt.date.fromisoformat(deadline).isoformat()
            result.append({
                'id': 'manual-' + hashlib.sha256(url.encode()).hexdigest()[:24],
                'company': employer if company == 'Business France' else company,
                'title': title,
                'url': url,
                'location': item.get('location', '').strip(),
                'deadline': deadline,
                'job_type': item.get('job_type', '').strip() or ('VIE' if company == 'Business France' else ''),
                'official_id': item.get('official_id', '').strip(),
                'first_seen': observed.isoformat(),
                'last_seen': observed.isoformat(),
                'source': 'business-france' if company == 'Business France' else 'official-manual',
                'delisted_at': None,
            })
    return result
