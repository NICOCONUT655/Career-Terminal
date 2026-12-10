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
    for module in list(sys.modules.values()):
        if getattr(module, '__name__', '').startswith(('scrapers', 'jobfeed')) and hasattr(module, 'curl_get'):
            module.curl_get = _refuse
    return jobfeed_main


if __name__ == '__main__':
    sys.path.insert(0, os.getcwd())
    for key in [k for k in os.environ if k.startswith(('TAG_', 'ANTHROPIC_', 'OPENAI_', 'SMTP_', 'NOTIFY_'))]:
        del os.environ[key]
    main = install_guards()
    sys.argv[0] = 'jobfeed'
    main.main()
