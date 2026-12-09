#!/usr/bin/env python3
"""Fixed Holt v2 auxiliary test: solid-mixture plastic presence, not TG-FTIR.

Data: Zachary Holt, NIR/SWIR Spectral Library of Plastic-Substrate Mixtures,
Zenodo v2, https://doi.org/10.5281/zenodo.14419753 (CC BY 4.0).
This module reads only the exact edition CSV supplied by the caller and emits
aggregate scores. No source data or third-party implementation is bundled.
"""
import argparse
import csv
import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np

SOURCE_SIZE = 6_793_943
SOURCE_SHA256 = "ed266ad79c0307f955ef97a153e9f42aa88ba0dc52a5187348d6608ef4f55e80"


def load_reflectance(path):
    # Bounded read even if the file grows after stat().
    if not path.is_file() or path.stat().st_size != SOURCE_SIZE:
        raise ValueError(f"Expected the Holt v2 regular CSV of exactly {SOURCE_SIZE} bytes.")
    with path.open("rb") as stream:
        raw = stream.read(SOURCE_SIZE + 1)
    if len(raw) != SOURCE_SIZE:
        raise ValueError("CSV size changed or does not match the fixed edition.")
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError("CSV SHA-256 does not match the fixed Holt v2 edition.")
    reader = csv.reader(io.StringIO(raw.decode("utf-8"), newline=""))
    header = next(reader)
    data = np.array(list(reader), dtype="<f8")
    if (data.shape != (1551, 229) or header[0] != "wavelength"
            or len(set(header)) != 229 or not np.isfinite(data).all()):
        raise ValueError("Unexpected Holt v2 CSV shape, headings or values.")
    if not np.array_equal(data[:, 0], np.arange(850, 2401)):
        raise ValueError("Unexpected Holt v2 wavelength grid.")
    return header, data


def evaluate(path):
    h, a = load_reflectance(path)
    subs=('Bu5','W6','TG','C','V','DIW')
    keys={}; rows=[]; excluded=[]; dups=[]
    for i,c in enumerate(h[1:]):
        v=a[:,i+1].copy()
        if re.fullmatch(r'_(PE|PET|PLA|PP|PVC|SBR)_100',c):
            excluded.append([c,'standalone pure plastic reference']); continue
        s,plast,frac=c.split('_')
        if s not in subs:raise ValueError(c)
        if plast=='' and frac=='0': y=0
        elif plast in {'PE','PET','PLA','PP','PVC','SBR'} and 0<float(frac.replace('X','.'))<100:y=1
        else:raise ValueError(c)
        sig=hashlib.sha256(v.tobytes()).hexdigest()
        if sig in keys and keys[sig][0]!=y:raise ValueError('Contradictory label on exact duplicate: '+c)
        if (sig,s) in keys:dups.append(c);continue
        keys[sig]=(y,c); keys[sig,s]=True
        dv=np.diff(v); dv-=dv.mean()
        norm=np.linalg.norm(dv)
        if norm==0:excluded.append([c,'zero centered derivative']);continue
        rows.append((c,s,y,sig,dv/norm))
    def metrics(yy, pp):
        tn,fp,fn,tp=[sum(y==i and p==j for y,p in zip(yy,pp)) for i,j in [(0,0),(0,1),(1,0),(1,1)]]
        tpr=tp/(tp+fn) if tp+fn else None
        tnr=tn/(tn+fp) if tn+fp else None
        return dict(tn=tn,fp=fp,fn=fn,tp=tp,sensitivity=tpr,specificity=tnr,balanced_accuracy=(tpr+tnr)/2 if tpr is not None and tnr is not None else None,n=len(yy))
    results=[]; out=[]
    for s in subs:
        test=[x for x in rows if x[1]==s]; testkeys={x[3] for x in test}
        train0=[x for x in rows if x[1]!=s]
        train=[x for x in train0 if x[3] not in testkeys]
        if any(x[1] == s for x in train):
            raise ValueError("Held-out substrate present in training.")
        if testkeys & {x[3] for x in train}:
            raise ValueError("Exact test spectrum present in training.")
        trainmat=np.array([x[-1] for x in train])
        yy=[x[2] for x in test]
        preds=[]; maj=int(2*sum(x[2] for x in train)>len(train))
        for x in test:
            scores=trainmat @ x[-1]
            j=int(np.argmax(scores));u=train[j]
            preds.append(u[2])
            out.append(dict(truth=x[2],prediction=u[2],majority=maj))
        results.append(dict(substrate=s,train_conditions=len(train),cross_fold_exact_duplicate_exclusions=len(train0)-len(train),baseline=metrics(yy,[maj]*len(test)),correlation_1nn=metrics(yy,preds)))

    return {
        "dataset": {
            "creator": "Zachary Holt",
            "title": "NIR/SWIR Spectral Library of Plastic-Substrate Mixtures",
            "version": "v2",
            "doi": "10.5281/zenodo.14419753",
            "url": "https://doi.org/10.5281/zenodo.14419753",
            "license": "https://creativecommons.org/licenses/by/4.0/",
            "file": "__Mean_Spectra_Reflectance.csv",
            "sha256": SOURCE_SHA256,
            "native_grid_nm": [850, 2400],
            "axis_points": 1551,
            "columns": len(h) - 1,
        },
        "scope": "Plastic presence, not polymer or gas chemistry or concentration. "
                 "Solid-mixture NIR/SWIR, not TG-FTIR. Same DOI only.",
        "method": "Pearson 1NN on first differences; fixed leave-one-substrate-out splits; "
                  "compared to training-fold majority; no tuning.",
        "held_out_condition_means": len(out),
        "independent_batch_count": None,
        "removed_exact_same_label_same_substrate_duplicates": len(dups),
        "excluded_pure_reference_count": sum(x[1] == "standalone pure plastic reference" for x in excluded),
        "excluded_other_condition_count": sum(x[1] != "standalone pure plastic reference" for x in excluded),
        "correlation_1nn": metrics([x["truth"] for x in out], [x["prediction"] for x in out]),
        "majority": metrics([x["truth"] for x in out], [x["majority"] for x in out]),
        "folds": results,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("csv_path", type=Path, help="Path to the byte-identical Holt v2 reflectance CSV.")
    args = cli.parse_args()
    try:
        result = evaluate(args.csv_path)
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
