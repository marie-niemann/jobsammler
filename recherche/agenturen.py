"""Einmalige Prüfung von Model-/Commercial-Agenturen: gibt es sie, sitzen sie in Berlin, wie bewirbt man sich?"""

import html as H
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
import yaml

HERE = Path(__file__).resolve().parent
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (compatible; jobsammler/1.0; private Recherche)"
S.headers["Accept-Language"] = "de-DE,de;q=0.9,en;q=0.5"
ROBOTS = {}
LINKS = re.compile(r"bewerb|become|be-a-model|new-?face|apply|join|scout|casting|kontakt|contact|impressum|imprint|about|"
                   r"ueber|über|agentur|agency|commercial|best-?ager|character|charakter|silver|classic|women|frauen|sprecher|moderator", re.I)
CATS = re.compile(r"commercial|best ?ager|character|charakter|silver|classic|curve|tv|testimonial|werbung|moderat|sprecher|"
                  r"30\+|40\+|50\+|women|frauen|men|männer|influencer|talent|schauspiel|komparse|actor|actress", re.I)
KEYS = re.compile(r"bewerb|apply|become|new face|newface|scout|casting|polaroid|e-?mail|@|berlin|gebühr|kosten|fee|"
                  r"kostenlos|free of charge|mindestens|alter|age|größe|height|commercial|best ager|charakter|character", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+\s?(?:@|\[at\]|\(at\))\s?[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def allowed(url):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in ROBOTS:
        rp = RobotFileParser()
        try:
            r = S.get(base + "/robots.txt", timeout=15)
            if r.status_code in (401, 403):
                rp.disallow_all = True
            elif r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
        except Exception:  # noqa: BLE001
            rp.allow_all = True
        ROBOTS[base] = rp
    return ROBOTS[base].can_fetch("jobsammler", url)


def get(url):
    time.sleep(0.8)
    if not allowed(url):
        return None, "robots.txt verbietet"
    try:
        return S.get(url, timeout=20), ""
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)[:120]


def text_of(h):
    t = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", h)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", t)
    t = H.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t\xa0]+", " ", t)
    return re.sub(r"\s*\n\s*", "\n", t)


def analyse(h):
    t = text_of(h)
    mails = set(re.findall(r"mailto:([^\"'?>\s]+)", h, re.I)) | {re.sub(r"\s?(\[at\]|\(at\))\s?", "@", m) for m in EMAIL.findall(t)}
    lines = [l.strip() for l in t.split("\n") if l.strip()]
    snips = []
    for i, l in enumerate(lines):
        if KEYS.search(l) and len(l) < 300:
            c = " / ".join(lines[max(0, i - 1):i + 2])[:300]
            if c not in snips:
                snips.append(c)
    berlin = sorted(set(re.findall(r"[^\n]{0,60}\b1\d{4} Berlin\b[^\n]{0,20}", t)))[:3]
    cats = sorted({m.group(0).lower() for m in CATS.finditer(" ".join(lines[:400]))})
    return {"emails": sorted(e.strip(".,;") for e in mails if "@" in e)[:12], "berlin_adresse": berlin, "kategorien": cats,
            "stellen": snips[:20]}


OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = """[out:json][timeout:90];
area["name"="Berlin"]["admin_level"="4"]->.a;
nwr(area.a)["name"~"model|casting|talent|komparsen|sprecher|moderator|faces|gesichter|typen|agentur für darsteller|schauspielagentur",i];
out tags center;"""


def from_osm():
    """Agenturen in Berlin aus OpenStreetMap (offizielle Overpass-Schnittstelle), nur mit Website."""
    els = None
    hdr = {"User-Agent": "jobsammler/1.0 (einmalige private Abfrage; github.com/marie-niemann/jobsammler)", "Accept": "*/*"}
    for server in (OVERPASS, "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"):
        try:
            r = requests.post(server, data={"data": QUERY}, headers=hdr, timeout=120)
            r.raise_for_status()
            els = r.json().get("elements", [])
            print("Overpass ok:", server, len(els))
            break
        except Exception as exc:  # noqa: BLE001
            print("Overpass fehlgeschlagen:", server, exc)
    if els is None:
        return [], []
    found, raw = [], []
    for e in els:
        t = e.get("tags", {})
        web = t.get("website") or t.get("contact:website") or t.get("url") or ""
        raw.append({"name": t.get("name"), "website": web, "office": t.get("office"), "shop": t.get("shop"),
                    "craft": t.get("craft"), "addr": " ".join(filter(None, [t.get("addr:street"), t.get("addr:housenumber"), t.get("addr:postcode")]))})
        if web:
            if not web.startswith("http"):
                web = "https://" + web
            found.append([f"OSM: {t.get('name')}", web])
    return found, raw


def main():
    out = {}
    cands = yaml.safe_load((HERE / "agenturen.yaml").read_text(encoding="utf-8"))
    osm, raw = from_osm()
    out["_osm_roh"] = raw
    seen = {urlparse(u).netloc.replace("www.", "") for _, u in cands}
    for name, url in osm:
        if urlparse(url).netloc.replace("www.", "") not in seen:
            seen.add(urlparse(url).netloc.replace("www.", ""))
            cands.append([name, url])
    for name, url in cands:
        print("prüfe", name, flush=True)
        r, err = get(url)
        if r is None:
            out[name] = {"start": url, "fehler": err}
            continue
        h = r.text[:2_000_000]
        t = re.search(r"(?is)<title[^>]*>(.*?)</title>", h)
        d = re.search(r'(?is)<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', h)
        res = {"start": url, "status": r.status_code, "final": r.url,
               "titel": H.unescape(re.sub(r"\s+", " ", t.group(1))).strip()[:150] if t else "",
               "beschreibung": H.unescape(d.group(1)).strip()[:300] if d else "",
               "seiten": {"start": analyse(h)}}
        links = []
        for href, lab in re.findall(r"""(?is)<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""", h):
            full = urljoin(r.url, href.strip())
            if full.startswith("http") and urlparse(full).netloc == urlparse(r.url).netloc:
                lab = re.sub(r"<[^>]+>", " ", lab).strip()
                if LINKS.search(urlparse(full).path + " " + lab):
                    links.append(full)
        for c in list(dict.fromkeys(links))[:7]:
            r2, err2 = get(c)
            if r2 is None or r2.status_code != 200:
                res["seiten"][c] = {"fehler": err2 or f"HTTP {r2.status_code if r2 is not None else ''}"}
                continue
            res["seiten"][c] = analyse(r2.text[:2_000_000])
        out[name] = res
    (HERE / "agenturen_ergebnis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("fertig")


if __name__ == "__main__":
    main()
