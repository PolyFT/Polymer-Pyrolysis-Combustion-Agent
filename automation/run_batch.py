"""Bounded metadata/endpoint checks. Never execute downloaded code or publish spectra."""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "run_reports"
TODAY = dt.datetime.now(dt.timezone.utc).date()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url, limit=2_000_000):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("HTTPS required")
    req = urllib.request.Request(url, headers={"User-Agent":"PPCA-Agent/1.0 research-metadata", "Accept":"application/json, text/plain, text/html, */*"})
    # Only attach read-only runner credentials to the exact GitHub API host. Never forward to redirects.
    token=os.environ.get("PPCA_GITHUB_TOKEN")
    if token and urllib.parse.urlsplit(url).hostname=="api.github.com":
        req.add_header("Authorization","Bearer "+token)
        opener=urllib.request.build_opener(NoRedirect()).open
    else:
        opener=urllib.request.urlopen
    with opener(req, timeout=12) as response:
        if urllib.parse.urlsplit(response.geturl()).scheme != "https":
            raise ValueError("non-HTTPS redirect")
        return response.status, response.headers.get("Content-Type",""), response.read(limit)


def failure(exc):
    headers=getattr(exc,"headers",None)
    return {"status":"unavailable", "error_type":type(exc).__name__, "http_status":getattr(exc,"code",None),"rate_limit_remaining":headers.get("X-RateLimit-Remaining") if headers else None,"retry_after":headers.get("Retry-After") if headers else None}


def save(name, payload):
    OUT.mkdir(exist_ok=True)
    (OUT / (name + ".json")).write_text(json.dumps({"date_utc":str(TODAY),"run_id":os.environ.get("GITHUB_RUN_ID"),**payload},ensure_ascii=False,indent=2,allow_nan=False))
    print(name, "saved")


def catalog():
    rows = []
    for path in sorted((ROOT / "tool_registry").glob("*.json")):
        rows.extend(json.loads(path.read_text())["tools"])
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate resource ID")
    return sorted(rows,key=lambda row:row["id"])


def audit(shard):
    def probe(row):
        base = {"id":row["id"],"name":row["name"],"registry_status":row.get("status"),"source_url":row.get("source_url")}
        url = row.get("source_url")
        if not url:
            return {**base,"status":"needs_source"}
        parsed = urllib.parse.urlsplit(url)
        try:
            if parsed.hostname == "github.com" and re.fullmatch(r"[\w.-]+/[\w.-]+",parsed.path.strip("/")):
                status, _, body = fetch("https://api.github.com/repos/"+parsed.path.strip("/"))
                meta = json.loads(body)
                return {**base,"status":"metadata_reachable","http_status":status,"repository":meta.get("full_name"),"archived":meta.get("archived"),"pushed_at":meta.get("pushed_at"),"license_hint":(meta.get("license") or {}).get("spdx_id"),"stars":meta.get("stargazers_count")}
            status, mime, _ = fetch(url,4096)
            return {**base,"status":"endpoint_reachable","http_status":status,"content_type":mime}
        except Exception as exc:
            return {**base,**failure(exc)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(probe,catalog()[shard::4]))
    save(f"audit-{shard}",{"note":"Reachability and license hints are not license approval or scientific integration.","records":rows})


def title_review_flags(title):
    """Conservative review hints; never decide relevance or discard a record."""
    if re.search(r"\b(?:galaxy|galaxies|quasar[s]?|astrophysic\w*|galactic nuclei|stellar populations)\b", title, re.IGNORECASE):
        return ["astronomy_title_context"]
    return []


def discover(shard):
    cfg = json.loads((ROOT/"automation/topics.json").read_text())
    rows = {}
    queries = []
    deferred_reason = None
    for topic in cfg["groups"][shard]:
        # Use relevance-first retrieval, not global citation/date ranking. Rank only within topical candidates.
        for scope, recent in [("all_time",False),("recent",True)]:
            if deferred_reason is not None:
                queries.append({"topic":topic,"scope":scope,"status":"deferred","reason":deferred_reason})
                continue
            params = {"query.title":topic,"rows":str(cfg["per_query"]),"select":"DOI,title,published,is-referenced-by-count,container-title,URL"}
            if recent:
                params["filter"]="from-pub-date:"+str(TODAY.year-2)+"-01-01"
            try:
                # Anonymous list queries: conservatively stay below one request/second.
                # The workflow also serializes discovery shards.
                time.sleep(1.1)
                _,_,body = fetch("https://api.crossref.org/works?"+urllib.parse.urlencode(params))
                items = json.loads(body)["message"]["items"]
                for item in items:
                    doi = item.get("DOI","").lower()
                    if not doi:
                        continue
                    if doi not in rows:
                        rows[doi] = {"doi":doi,"title":(item.get("title") or [""])[0],"published":item.get("published"),"journal":(item.get("container-title") or [""])[0],"citation_count":item.get("is-referenced-by-count"),"citation_source":"Crossref","citation_date":str(TODAY),"topics":[]}
                    if topic not in rows[doi]["topics"]:
                        rows[doi]["topics"].append(topic)
                queries.append({"topic":topic,"scope":scope,"status":"ok","count":len(items)})
            except Exception as exc:
                details = failure(exc)
                queries.append({"topic":topic,"scope":scope,**details})
                if details["http_status"] in (403, 429):
                    # Do not retry or continue this shard against a blocked/limited service.
                    deferred_reason = "provider_http_" + str(details["http_status"])
    # Broad title signal only; no final relevance claim. Keep unflagged records for manual review.
    for row in rows.values():
        title=row["title"].lower()
        row["title_review_flags"]=title_review_flags(row["title"])
        row["title_domain_signal"]=bool(re.search(r"mass spectr|electron.ionization|gc.ms|spectral|infrared|ftir|pyrolys|combustion|flame|chemical kinetics|reaction mechanism|chemical structure|molecular spectr|multivariate curve|chemistry",title))
    ranked=sorted(rows.values(),key=lambda r:(r["title_domain_signal"],r.get("citation_count") or 0),reverse=True)
    save(f"discover-{shard}",{"queries":queries,"records":ranked,"note":"Relevance-first candidate retrieval, citation ranking within results, title signal and separate non-exclusion review flags only. Deferred queries were not attempted; no full-text or final relevance claims."})


def smoke_endpoints():
    endpoints = {
      "pubchem_ethanol":"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/702/property/MolecularFormula,InChIKey/JSON",
      "massbank_release":"https://api.github.com/repos/MassBank/MassBank-data/releases/latest",
      "massbank_zenodo":"https://zenodo.org/api/records/24082491",
      "mona_download_page":"https://mona.fiehnlab.ucdavis.edu/downloads/",
      "mona_sample":"https://mona.fiehnlab.ucdavis.edu/rest/spectra?size=1&page=0"
    }
    rows=[]
    for name,url in endpoints.items():
        try:
            status,mime,body=fetch(url)
            evidence={}
            if name=="pubchem_ethanol":
                p=json.loads(body)["PropertyTable"]["Properties"][0]
                if p["MolecularFormula"]!="C2H6O": raise ValueError("formula mismatch")
                evidence={"formula":p["MolecularFormula"]}
            elif name=="massbank_release":
                data=json.loads(body); evidence={"tag":data["tag_name"],"asset_count":len(data.get("assets",[]))}
            elif name=="massbank_zenodo":
                data=json.loads(body); evidence={"doi":data.get("doi"),"license":data.get("metadata",{}).get("license"),"files":[{"key":f.get("key"),"size":f.get("size"),"checksum":f.get("checksum")} for f in data.get("files",[])]}
            elif name=="mona_sample":
                data=json.loads(body); evidence={"json_type":type(data).__name__}
            rows.append({"id":name,"status":"response_checked","http_status":status,"content_type":mime,**evidence})
        except Exception as exc:
            rows.append({"id":name,**failure(exc)})
    save("endpoints",{"records":rows,"note":"Only metadata published; no raw spectra retained. MoNA sample is not an EI validation."})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=["audit","discover","endpoints"])
    p.add_argument("--shard",type=int,choices=range(4),default=0)
    args=p.parse_args()
    if args.task=="audit": audit(args.shard)
    elif args.task=="discover": discover(args.shard)
    else: smoke_endpoints()
