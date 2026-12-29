# polite_fetch.py
# Downloads pages politely: it follows robots.txt and waits between requests.

import time
import urllib.parse
import urllib.robotparser
from typing import Optional

import requests

DEFAULT_DELAY_SEC = 1.0
ROBOTS_TIMEOUT_SEC = 20
UA = "BiologyResearchExplorer/1.0"

def host_from_url(url: str) -> str:
    return urllib.parse.urlparse(url).netloc

_rp_cache = {}

def load_robots(base: str) -> urllib.robotparser.RobotFileParser:
    """Download a site's robots.txt. If we can't read the rules, block the site."""
    rp = urllib.robotparser.RobotFileParser()
    robots_url = f"{base}/robots.txt"
    try:
        r = requests.get(robots_url, headers={"User-Agent": UA}, timeout=ROBOTS_TIMEOUT_SEC)
    except requests.RequestException as error:
        print(f"WARNING: blocking {base}: could not load robots.txt ({type(error).__name__})")
        rp.disallow_all = True
        return rp

    if r.status_code == 200:
        rp.parse(r.text.splitlines())
    elif r.status_code == 404:
        rp.allow_all = True   # the site has no robots.txt, so there are no rules
    else:
        print(f"WARNING: blocking {base}: robots.txt returned status {r.status_code}")
        rp.disallow_all = True
    return rp

def allowed_by_robots(url: str, user_agent: str = UA) -> bool:
    base = f"{urllib.parse.urlparse(url).scheme}://{host_from_url(url)}"
    if base not in _rp_cache:
        _rp_cache[base] = load_robots(base)
    return _rp_cache[base].can_fetch(user_agent, url)

_last_fetch = {}

def polite_get(url: str, timeout: int = 20) -> Optional[requests.Response]:
    if not allowed_by_robots(url):
        return None
    host = host_from_url(url)
    last = _last_fetch.get(host, 0.0)
    wait = max(0.0, DEFAULT_DELAY_SEC - (time.time() - last))
    if wait > 0:
        time.sleep(wait)
    headers = {"User-Agent": UA}
    try:
        r = requests.get(url, headers=headers, timeout=timeout)
        _last_fetch[host] = time.time()
        if r.status_code == 200:
            return r
        return None
    except Exception:
        return None
