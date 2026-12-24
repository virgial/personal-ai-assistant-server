"""Which DNS records this server needs, and whether they are live."""
import base64
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import dns.exception
import dns.resolver
import dns.reversename

HOSTS = ["mail", "webmail", "mcp", "manage", "auth", "docs", "search"]
# Stalwart also lists names that nginx does not serve
NOT_SERVED = ("mta-sts.", "_mta-sts.", "autoconfig.", "autodiscover.",
              "ua-auto-config.", "_ua-auto-config.")

# Ask public resolvers: Docker's own DNS answers mail.<domain> with nginx's
# internal address, and the outside view is what matters.
resolver = dns.resolver.Resolver(configure=False)
resolver.nameservers = ["1.1.1.1", "9.9.9.9"]
resolver.lifetime = 5


def stalwart_zone(domain: str, password: str) -> str:
    """The zone file Stalwart generates, including the DKIM public keys."""
    body = {"using": ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"],
            "methodCalls": [["x:Domain/get", {"ids": None}, "c"]]}
    req = urllib.request.Request(f"https://mail.{domain}/jmap/",
                                 data=json.dumps(body).encode())
    login = base64.b64encode(f"admin:{password}".encode()).decode()
    req.add_header("Authorization", f"Basic {login}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as resp:
        name, result, _ = json.loads(resp.read())["methodResponses"][0]
    if name == "error":
        raise RuntimeError(result.get("description") or result.get("type"))
    for entry in result["list"]:
        if entry["name"] == domain:
            return entry["dnsZoneFile"]
    raise RuntimeError(f"{domain} does not exist in Stalwart yet")


def parse_zone(zone: str) -> list[tuple[str, str, str]]:
    """Zone file text to (name, type, value), without trailing dots on names."""
    records = []
    joined = re.sub(r"\(\s*(.*?)\s*\)", lambda m: " ".join(m[1].split("\n")), zone, flags=re.S)
    for line in joined.splitlines():
        match = re.match(r"(\S+)\.\s+IN\s+(\S+)\s+(.+)", line.strip())
        if match:
            name, rtype, value = match.groups()
            if rtype == "TXT":
                value = "".join(re.findall(r'"([^"]*)"', value))
            records.append((name, rtype, value.strip()))
    return records


def basic_records(domain: str) -> list[tuple[str, str, str]]:
    """What is known before Stalwart is set up: everything except DKIM."""
    return [
        (domain, "MX", f"10 mail.{domain}."),
        (domain, "TXT", "v=spf1 mx -all"),
        (f"_dmarc.{domain}", "TXT",
         f"v=DMARC1; p=reject; rua=mailto:postmaster@{domain}"),
    ]


def purpose(name: str, rtype: str, value: str) -> str:
    if rtype == "TXT":
        for prefix, label in (("v=spf1", "SPF"), ("v=DKIM", "DKIM"), ("v=DMARC1", "DMARC"),
                              ("v=TLSRPT", "TLS reports")):
            if value.startswith(prefix):
                return label
    return {"MX": "MX", "SRV": "Mail app setup"}.get(rtype, rtype)


def lookup(name: str, rtype: str) -> list[str]:
    try:
        answer = resolver.resolve(name, rtype)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    if rtype == "TXT":
        return [b"".join(r.strings).decode(errors="replace") for r in answer]
    return [r.to_text() for r in answer]


def normal(value: str) -> str:
    return re.sub(r"\s*;\s*", ";", value.strip().rstrip(";")).lower()


def check(name: str, rtype: str, value: str) -> tuple[str, str]:
    """(status, what is live now); status is ok, missing, different or unknown."""
    try:
        live = lookup(name, rtype)
    except dns.exception.DNSException as e:
        return "unknown", type(e).__name__
    if rtype == "TXT":  # other TXT records on the same name are fine
        tag = re.split(r"[;\s]", value)[0].lower()
        live = [v for v in live if re.split(r"[;\s]", v.strip())[0].lower() == tag]
    if not live:
        return "missing", ""
    if value.startswith("v=DKIM"):  # base64 is case sensitive
        same = [re.sub(r"\s", "", v).rstrip(";") for v in live] == [re.sub(r"\s", "", value)]
    else:
        same = [normal(v) for v in live] == [normal(value)]
    return ("ok" if same else "different"), " | ".join(live)


def address_rows(domain: str) -> list[dict]:
    """A records plus reverse DNS, judged by the address mail.<domain> has now."""
    def addresses(host):
        try:
            return lookup(f"{host}.{domain}", "A")
        except dns.exception.DNSException:
            return None
    with ThreadPoolExecutor(len(HOSTS)) as pool:
        found = dict(zip(HOSTS, pool.map(addresses, HOSTS)))
    ip = (found["mail"] or [None])[0]
    rows = []
    for host, live in found.items():
        status = ("unknown" if live is None else "missing" if not live
                  else "ok" if live == [ip] else "different")
        rows.append({"purpose": "Address", "type": "A", "name": host,
                     "value": ip or "public IP address of this server",
                     "status": status, "live": ", ".join(live or [])})
    if ip:
        name = dns.reversename.from_address(ip).to_text()
        status, live = check(name, "PTR", f"mail.{domain}.")
        rows.append({"purpose": "Reverse DNS", "type": "PTR", "name": ip,
                     "value": f"mail.{domain}", "status": status, "live": live})
    return rows


def overview(domain: str, password: str) -> dict:
    error = ""
    try:
        records = [r for r in parse_zone(stalwart_zone(domain, password))
                   if not r[0].startswith(NOT_SERVED)]
    except Exception as e:  # shown on the page; the rest is still useful
        error, records = str(e), basic_records(domain)
    with ThreadPoolExecutor(8) as pool:
        checks = list(pool.map(lambda r: check(*r), records))
    rows = []
    for (name, rtype, value), (status, live) in zip(records, checks):
        short = "@" if name == domain else name.removesuffix(f".{domain}")
        rows.append({"purpose": purpose(name, rtype, value), "type": rtype,
                     "name": short, "value": value, "status": status, "live": live})
    order = ["MX", "SPF", "DKIM", "DMARC"]
    main = sorted((r for r in rows if r["purpose"] in order),
                  key=lambda r: order.index(r["purpose"]))
    return {"error": error, "groups": [
        ("Mail: required", main),
        ("Addresses: required", address_rows(domain)),
        ("Optional", [r for r in rows if r["purpose"] not in order])]}
