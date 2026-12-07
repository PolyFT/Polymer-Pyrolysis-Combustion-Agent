"""MassBank 2026.11: verified release census, no raw spectra published."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from integrations.open_spectra import massbank_text

DOI="10.5281/zenodo.24082491"
SIZE=249795019
MD5="d82fe03140b1d86f1cddf59577ef5bad"
SAMPLE="https://raw.githubusercontent.com/MassBank/MassBank-data/2026.11/Empa_Air_Pollution/MSBNK-Empa_Air_Pollution-EAP__BENZENE.txt"
ARCHIVE="https://zenodo.org/api/records/24082491/files/MassBank%2FMassBank-data-2026.11.zip/content"
KEY=re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")


def retrieve(url):
    return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"PPCA-Agent research data verification"}),timeout=60)


def sample():
    with retrieve(SAMPLE) as response:
        content=response.read(1_000_001)
    if len(content)>1_000_000: raise ValueError("unexpected sample size")
    r=massbank_text(content.decode("utf-8"),"official sample")
    if not r or r["record_id"]!="MSBNK-Empa_Air_Pollution-EAP__BENZENE": raise ValueError("wrong sample")
    p=r["peaks"]
    declared=int(r["metadata"]["PK$NUM_PEAK"][0])
    bp=max(p,key=lambda x:x[1])[0]
    if declared!=len(p) or len(p)!=62 or abs(bp-78.04651)>0.001: raise ValueError("peak verification failed")
    return {"status":"real_record_parser_passed","record_id":r["record_id"],"peak_count":len(p),"base_peak_mz":bp,"sha256":hashlib.sha256(content).hexdigest(),"source_url":SAMPLE,"record_license":r["license"],"note":"One measured reference parser test, not independent identification accuracy."}


def hash_file(p):
    h=hashlib.md5(usedforsecurity=False)
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()


def download(p):
    total=0
    with retrieve(ARCHIVE) as response,p.open("xb") as f:
        while chunk:=response.read(1024*1024):
            total+=len(chunk)
            if total>SIZE: raise ValueError("archive exceeds expected size")
            f.write(chunk)
    if total!=SIZE: raise ValueError("archive size mismatch")


def census(p,local_output=None):
    from rdkit.Chem.inchi import InchiToInchiKey
    if p.stat().st_size!=SIZE or hash_file(p)!=MD5: raise ValueError("release checksum or size mismatch")
    seen=set()
    identities=set()
    stats=Counter()
    licenses=Counter()
    elements=Counter()
    out=local_output.open("x",encoding="utf-8") if local_output else None
    try:
        with zipfile.ZipFile(p) as z:
            for info in z.infolist():
                if not info.filename.lower().endswith(".txt") or info.is_dir(): continue
                stats["text_entries"]+=1
                if info.file_size>5_000_000:
                    stats["oversize_skipped"]+=1
                    continue
                raw=z.read(info)
                text=raw.decode("utf-8",errors="replace")
                if not text.startswith("ACCESSION:"): continue
                stats["record_entries"]+=1
                r=massbank_text(text,info.filename)
                if not r: continue
                stats["parsed_explicit_EI_MS1"]+=1
                if r["record_id"] in seen:
                    stats["duplicate_accession"]+=1
                    continue
                seen.add(r["record_id"])
                meta=r["metadata"]
                n=meta.get("PK$NUM_PEAK",[])
                if n!=[str(len(r["peaks"]))]:
                    stats["peak_count_mismatch"]+=1
                    continue
                if not any(i>0 for _,i in r["peaks"]):
                    stats["no_positive_intensity"]+=1
                    continue
                stats["valid_EI_MS1_records"]+=1
                licenses.update([";".join(r["license"]) or "missing"])
                inchi=meta.get("CH$IUPAC",[""])[0]
                key=InchiToInchiKey(inchi) if inchi.startswith("InChI=1S/") else ""
                if key and KEY.fullmatch(key):
                    identities.add(key)
                    stats["records_with_standard_identity"]+=1
                    r["standard_inchikey"]=key
                else:
                    stats["records_without_standard_identity"]+=1
                formula=meta.get("CH$FORMULA",[""])[0]
                for e in set(re.findall(r"[A-Z][a-z]?",formula)): elements[e]+=1
                conditions=meta.get("AC$MASS_SPECTROMETRY",[])
                if any(re.fullmatch(r"IONIZATION_ENERGY\s+70(?:\.0+)?\s*eV",s,re.I) for s in conditions): stats["explicit_70_eV_records"]+=1
                if min(m for m,_ in r["peaks"])<=15: stats["min_reported_peak_mz_le_15"]+=1
                if out:
                    r["release_doi"]=DOI
                    r["source_sha256"]=hashlib.sha256(raw).hexdigest()
                    out.write(json.dumps(r,ensure_ascii=False,allow_nan=False)+"\n")
    finally:
        if out: out.close()
    return {"status":"census_completed","doi":DOI,"release":"2026.11","archive_md5":MD5,"stats":dict(stats),"unique_standard_inchikeys":len(identities),"record_license_counts":dict(licenses),"formula_element_record_counts":dict(elements),"note":"Explicit EI/MS1 records, not all independently confirmed standards. Full InChIKey dedup only when standard InChI provided. Missing identities excluded, derivatives/measurement conditions not merged. Peak minima are not instrument acquisition limits."}


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path)
    ap.add_argument("--download",action="store_true")
    ap.add_argument("--local-output",type=Path)
    a=ap.parse_args()
    if a.archive and a.download: ap.error("choose one archive source")
    result={"sample":sample()}
    if a.archive: result["census"]=census(a.archive,a.local_output)
    elif a.download:
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"massbank.zip"
            download(p)
            result["census"]=census(p,a.local_output)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
