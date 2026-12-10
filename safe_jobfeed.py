"""Run Jobfeed with every protection-bypass path disabled.

Started from the jobfeed-upstream directory by cloud_scan.py:
    python <root>/safe_jobfeed.py --no-tag --all --include-unverified --company A --company B

- curl_cffi (TLS/JA3 impersonation) and Playwright (headless browser) are replaced by
  stubs that refuse any use, so a connector relying on them fails instead of bypassing.
- scrapers._http.curl_get (system curl with a browser fingerprint) is disabled.
- Description enrichment (one extra request per offer), the tagging pass (LLM) and
  e-mail alerts are disabled: the cloud run makes only the listing requests.
"""
import os
import sys
import types


class Refused(RuntimeError):
    pass


def _refuse(*_args, **_kwargs):
    raise Refused('Accès non standard désactivé par la politique de collecte Career Terminal.')


class _Stub(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _refuse


def install_guards():
    for name in ('curl_cffi', 'curl_cffi.requests', 'playwright', 'playwright.sync_api'):
        stub = _Stub(name)
        stub.__path__ = []
        sys.modules[name] = stub
    sys.modules['curl_cffi'].requests = sys.modules['curl_cffi.requests']
    sys.modules['playwright'].sync_api = sys.modules['playwright.sync_api']
    from scrapers import _http
    _http.curl_get = _refuse
    from jobfeed import main as jobfeed_main, notify
    jobfeed_main._enrich_new_jobs = lambda *args, **kwargs: None
    jobfeed_main.tag_jobs = lambda *args, **kwargs: None
    notify.send_alert = lambda *args, **kwargs: False
    jobfeed_main.scrape_heavy_targets = guarded_heavy_targets
    for module in list(sys.modules.values()):
        if getattr(module, '__name__', '').startswith(('scrapers', 'jobfeed')) and hasattr(module, 'curl_get'):
            module.curl_get = _refuse
    return jobfeed_main


def guarded_heavy_targets(targets):
    """Same contract as jobfeed.main.scrape_heavy_targets, but each child process also runs
    behind these guards (the upstream child imports Jobfeed without them)."""
    import json
    import subprocess
    from jobfeed import main as jobfeed_main
    results = []
    for company in targets:
        try:
            proc = subprocess.run([sys.executable, os.path.abspath(__file__), '--heavy-company', company['name']],
                                  capture_output=True, text=True, timeout=jobfeed_main.HEAVY_TIMEOUT, cwd=os.getcwd())
        except subprocess.TimeoutExpired:
            results.append((company, [], f'TimeoutError: heavy scrape exceeded {jobfeed_main.HEAVY_TIMEOUT}s'))
            continue
        try:
            payload = json.loads(proc.stdout)
            results.append((company, payload.get('jobs', []), payload.get('error')))
        except (ValueError, TypeError):
            tail = (proc.stderr or proc.stdout or '').strip()[-200:]
            results.append((company, [], f'HeavyScrapeError: {tail or "no output"}'))
    return results


def heavy_child(name):
    import json
    main = install_guards()
    company = next((c for c in main.load_targets() if c.get('name') == name), None)
    if company is None:
        json.dump({'jobs': [], 'error': f'unknown company: {name}'}, sys.stdout)
        return
    jobs, error = main.scrape_company(company)
    json.dump({'jobs': jobs, 'error': error}, sys.stdout)


if __name__ == '__main__':
    sys.path.insert(0, os.getcwd())
    for key in [k for k in os.environ if k.startswith(('TAG_', 'ANTHROPIC_', 'OPENAI_', 'SMTP_', 'NOTIFY_'))]:
        del os.environ[key]
    if len(sys.argv) == 3 and sys.argv[1] == '--heavy-company':
        heavy_child(sys.argv[2])
        sys.exit(0)
    main = install_guards()
    sys.argv[0] = 'jobfeed'
    main.main()
