"""Point a free DuckDNS subdomain at your host (optional helper).

Usage:
  set DUCKDNS_DOMAIN=tsunami-india
  set DUCKDNS_TOKEN=your-token
  python scripts/set_duckdns.py
"""

import os
import urllib.request
import urllib.parse

domain = os.environ.get("DUCKDNS_DOMAIN", "").strip()
token = os.environ.get("DUCKDNS_TOKEN", "").strip()
ip = os.environ.get("DUCKDNS_IP", "").strip()  # optional; omit to keep current IP

if not domain or not token:
    raise SystemExit("Set DUCKDNS_DOMAIN and DUCKDNS_TOKEN")

params = {"domains": domain, "token": token}
if ip:
    params["ip"] = ip
url = "https://www.duckdns.org/update?" + urllib.parse.urlencode(params)
if not url.startswith("https://"):
    raise SystemExit("insecure URL")
with urllib.request.urlopen(url, timeout=30) as r:  # nosec B310 - https validated
    print("DuckDNS response:", r.read().decode().strip())
