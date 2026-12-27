"""Local import of explicit EI records from MassBank text or MSP files.

Never infers EI from GC alone. Unknown/ambiguous metadata is skipped.
Output is a local cache, not authorization for redistribution.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

EI = re.compile(r"\b(?:EI|electron[ -]ioni[sz]ation|electron[ -]impact)\b",re.I)
NON_EI = re.compile(r"\b(?:ESI|APCI|APPI|MALDI|CI|chemical[ -]ioni[sz]ation|MS/MS|MS[2-9][0-9]*|MSn)\b",re.I)


def peaks(lines):
    result=[]
    for line in lines:
        for part in line.strip().split(";"):
            fields=part.strip().split()
            if len(fields)>=2:
                try:
                    mz, intensity=float(fields[0]),float(fields[1])
                    if 0 < mz < float("inf") and 0 <= intensity < float("inf"):
                        result.append([mz,intensity])
                except ValueError:
                    continue
    return result


def massbank_text(text, source_file="", *, allow_ei_b=False):
    fields={}
    peak_lines=[]
    in_peaks=False
    for line in text.splitlines():
        if line.startswith("PK$PEAK:"):
            in_peaks=True
            continue
        if line.startswith("//"):
            break
        if in_peaks and line.startswith((" ","\t")):
            peak_lines.append(line)
            continue
        in_peaks=False
        if ":" in line and not line.startswith((" ","\t")):
            key,value=line.split(":",1)
            fields.setdefault(key.strip(),[]).append(value.strip())
    # Require the exact MassBank subtags, not IONIZATION_ENERGY or inferred GC.
    modes = [v.split(maxsplit=1)[1].strip().upper() for v in fields.get("AC$MASS_SPECTROMETRY",[]) if len(v.split(maxsplit=1)) == 2 and v.split()[0].upper() == "IONIZATION"]
    levels = [v.split(maxsplit=1)[1].strip().upper() for v in fields.get("AC$MASS_SPECTROMETRY",[]) if len(v.split(maxsplit=1)) == 2 and v.split()[0].upper() == "MS_TYPE"]
    # Some older MassBank records declare EI only in the controlled instrument type.
    # Keep this opt-in and never override contradictory or malformed explicit tags.
    if allow_ei_b:
        tags = fields.get("AC$MASS_SPECTROMETRY", [])
        explicit = [v for v in tags if v.upper().split()[:1] == ["IONIZATION"]]
        if (fields.get("AC$INSTRUMENT_TYPE") != ["EI-B"] or
                (explicit and explicit != ["IONIZATION EI"])):
            return None
        if not explicit and not modes:
            modes = ["EI"]
    if set(modes) != {"EI"} or set(levels) != {"MS"}:
        return None
    p=peaks(peak_lines)
    if not p or not any(intensity > 0 for _, intensity in p) or not fields.get("ACCESSION"):
        return None
    return {"source":"MassBank","record_id":fields["ACCESSION"][0],"ionization":"EI","metadata":fields,"peaks":p,
            "reference_type":"unreviewed","license":fields.get("LICENSE",[]),"source_file":source_file}


def massbank(path):
    return massbank_text(path.read_text(encoding="utf-8",errors="replace"),path.name)


def msp(path):
    fields={}
    peak_lines=[]
    remaining=0
    def finish():
        # MoNA MSP exports put key=value metadata in quoted Comments fields.
        # Read exact keys only, never infer EI from GC, polarity, energy or arbitrary prose.
        meta={}
        for k,values in fields.items():
            key=k.lower().replace("_"," ").strip()
            meta.setdefault(key,[]).extend(values)
            if key in {"comment","comments"}:
                for value in values:
                    pairs=re.findall(r'"([^"=]+)=([^"]*)"',value)
                    if not pairs:
                        single=re.fullmatch(r'\s*(Spectrum_type)\s*=\s*([^";]+)\s*',value,re.I)
                        if single:
                            pairs=[single.groups()]
                    for name,val in pairs:
                        meta.setdefault(name.lower().replace("_"," ").strip(),[]).append(val.strip())
        mode=" ".join(v for k in ("ionization","ionization mode","ionization type","spectrum type","spectral type","instrument type","ms type","ms level") for v in meta.get(k,[]))
        levels=[v.strip().lower().replace(" ","") for k in ("ms level","ms type") for v in meta.get(k,[])]
        if any(v not in {"ms","ms1","1"} for v in levels):
            return None
        p=peaks(peak_lines)
        # Reject incomplete records rather than silently accepting a partial spectrum.
        counts=meta.get("num peaks",[])+meta.get("numpeaks",[])
        if len(counts)!=1 or not counts[0].isdigit() or int(counts[0])!=len(p):
            return None
        if EI.search(mode) and not NON_EI.search(mode) and any(intensity > 0 for _, intensity in p):
            kinds={v.strip().lower() for v in meta.get("spectrum type",[])+meta.get("spectral type",[])}
            experimental=bool(kinds & {"experimental ei spectrum","experimental"})
            predicted=bool(kinds & {"predicted ei spectrum","predicted","in silico","in-silico","computed"})
            ref="experimental_reported" if experimental and not predicted else "predicted_reported" if predicted and not experimental else "unreviewed"
            return {"source":"MSP","record_id":(meta.get("accession") or meta.get("db#") or meta.get("name") or ["unknown"])[0],"ionization":"EI","metadata":fields.copy(),"normalized_metadata":meta,"peaks":p,
                    "reference_type":ref,"license":meta.get("license",[]),"source_file":path.name}
    with path.open(encoding="utf-8",errors="replace") as file:
        for line in file:
            line=line.strip()
            if not line:
                item=finish()
                if item: yield item
                fields,peak_lines={},[]
                remaining=0
                continue
            if remaining>0:
                peak_lines.append(line)
                remaining-=len(peaks([line]))
                continue
            if ":" in line:
                key,value=line.split(":",1)
                fields.setdefault(key.strip(),[]).append(value.strip())
                if key.strip().lower().replace(" ","")=="numpeaks":
                    try: remaining=max(0,int(value))
                    except ValueError: remaining=0
        item=finish()
        if item: yield item


def convert(kind,source,output):
    source=Path(source)
    output=Path(output)
    if not source.exists(): raise FileNotFoundError(source)
    if output.exists(): raise FileExistsError("Refusing to overwrite output")
    output.parent.mkdir(parents=True,exist_ok=True)
    count=0
    with output.open("x",encoding="utf-8") as f:
        if kind=="massbank":
            if not source.is_dir(): raise ValueError("MassBank input must be an extracted record directory")
            records=(massbank(p) for p in sorted(source.rglob("*.txt")))
        else:
            if not source.is_file(): raise ValueError("MSP input must be a file")
            records=msp(source)
        for record in records:
            if record:
                f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n")
                count+=1
    print(json.dumps({"explicit_ei_records":count,"note":"Metadata retained; license and experimental/ predicted status need independent review. Zero means no parsed explicit EI, not no EI in source."}))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("format",choices=["massbank","msp"])
    p.add_argument("source")
    p.add_argument("output")
    a=p.parse_args()
    convert(a.format,a.source,a.output)
