"""Scoped, offline FTIR-Plastics C8 solid-label baseline. No gas predictions."""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import numpy as np

EXPECTED_SHA256='6bb19ed6abe54e6d3734d2170c0ebce15ac839db2ec2521b4c9ab436820adbd7'
CLASSES=('HDPE','LDPE','PET','PP','PS','PVC')
DOI='10.5281/zenodo.10736650'
SOURCE_ARTICLE='10.1016/j.dib.2024.110612'
METADATA_POINTS=1884

def confusion(y,p):
    return np.bincount(6*y+p,minlength=36).reshape(6,6)
def metric(cm):
    recalls=np.diag(cm)/cm.sum(1)
    return dict(n=int(cm.sum()),correct=int(cm.trace()),accuracy=float(cm.trace()/cm.sum()),
                balanced_accuracy=float(recalls.mean()),recall_by_label={k:float(r) for k,r in zip(CLASSES,recalls)},
                confusion_true_rows=cm.tolist())

def run(path):
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=EXPECTED_SHA256:
            raise ValueError('Not the pinned C8 archive member')
    grid=None;ids=set();group=set();fingerprints=[];vectors=[];indices=[];labels=[]
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.reader(f);hdr=next(reader)
        if hdr[:6]!=['IDE','Polymer','Technic','Sample','BR','RST'] or hdr[6::2]!=['Data(x)']*1869 or hdr[7::2]!=['Data(Y)']*1869:
            raise ValueError('Unexpected column contract')
        for row in reader:
            if len(row)!=len(hdr) or row[2]!='FTIR' or row[4:6]!=['32','8']:
                raise ValueError('Unexpected setting or incomplete row')
            i=int(row[3])
            if row[0] in ids or (row[1],i) in group or row[1] not in CLASSES or not 1<=i<=500:
                raise ValueError('Unexpected or duplicated sample identifier')
            ids.add(row[0]);group.add((row[1],i))
            z=np.asarray(row[6:],dtype='<f8');xx,yy=z[::2],z[1::2]
            if not np.all(np.isfinite(z)):
                raise ValueError('Nonfinite acquisition')
            if grid is None:
                grid=xx.copy()
                if not np.all(np.diff(grid)>0):
                    raise ValueError('Nonmonotone wavenumber')
            elif not np.array_equal(xx,grid):
                raise ValueError('Do not silently combine axes')
            dy=np.diff(yy);dy-=dy.mean();n=np.linalg.norm(dy)
            if n<=0:raise ValueError('Uninformative spectrum')
            fingerprints.append(hashlib.sha256(yy.tobytes()).hexdigest())
            vectors.append(dy/n);indices.append(i);labels.append(CLASSES.index(row[1]))
    if len(ids)!=3000 or len(group)!=3000:raise ValueError('Unexpected class/sample coverage')
    counts=collections.Counter(fingerprints)
    duplicates={x for x,k in counts.items() if k>1}
    indices_all=np.asarray(indices); labels_all=np.asarray(labels)
    buckets={}
    for j,h in enumerate(fingerprints):
        if h in duplicates:buckets.setdefault(h,[]).append(j)
    duplicate_stats=dict(
        exact_duplicate_groups=len(buckets),
        rows_removed=int(sum(map(len,buckets.values()))),
        cross_ordinal_fold_duplicate_groups=sum(len({(indices_all[j]-1)//100 for j in rr})>1 for rr in buckets.values()),
        conflicting_label_duplicate_groups=sum(len({labels_all[j] for j in rr})>1 for rr in buckets.values()),
        removed_by_label={c:sum(h in duplicates and lab==i for h,lab in zip(fingerprints,labels)) for i,c in enumerate(CLASSES)}
    )
    keep=np.asarray([counts[h]==1 for h in fingerprints])
    X=np.asarray(vectors)[keep];y=labels_all[keep];ranks=indices_all[keep]
    fingerprints=np.array(fingerprints)[keep]
    if len(fingerprints)!=len(set(fingerprints)):
        raise ValueError('Exact duplicate isolation failed')
    fold_id=(ranks-1)//100
    cm=np.zeros((6,6),dtype=int);baseline=cm.copy();folds=[]
    for k in range(5):
        test=fold_id==k;train=~test
        if set(ranks[test])&set(ranks[train]) or set(np.array(fingerprints)[test])&set(np.array(fingerprints)[train]):
            raise ValueError('Test leakage')
        if min(np.bincount(y[test],minlength=6))<=0 or min(np.bincount(y[train],minlength=6))<=0: raise ValueError('A class disappeared after the duplicate check')
        cent=np.stack([X[train&(y==j)].mean(0) for j in range(6)])
        cent/=np.linalg.norm(cent,axis=1)[:,None]
        pred=(X[test]@cent.T).argmax(1)
        majority=np.bincount(y[train],minlength=6).argmax()
        tab=confusion(y[test],pred)
        cm+=tab;baseline+=confusion(y[test],np.full(test.sum(),majority))
        folds.append(dict(source_ordinal=[100*k+1,100*k+100],
                          fit_rows=int(train.sum()),score=metric(tab)))
    return dict(kind='source-local solid-polymer six-class test, not gas or TG-FTIR',
      source=dict(doi=DOI,paper=SOURCE_ARTICLE,license='CC BY 4.0',
        source_member='FTIR-PLASTIC-c8/FTIR_PLASTIC_c8.csv',sha256=EXPECTED_SHA256,crc32='d6fb4a1e',
        whole_archive_downloaded=False),
      input=dict(rows=3000,classes=CLASSES,unique_source_sample_ids=len(ids),physical_lots_identified=False,
        rows_scored=len(y),no_exact_duplicate_remaining=True,duplicate_audit=duplicate_stats,grid_cm_inverse=[float(grid[0]),float(grid[-1])],
        points=len(grid),archive_metadata_claimed_points=METADATA_POINTS,resolution_setting_cm_inverse=8),
      split='Five held-out contiguous blocks of sample ordinals 1–100, etc.; each block is shared across all class labels. All rows in every exact duplicate group are removed before training or testing. No ordinal crosses folds. Not an independent lab or instrument.',
      algorithm='Center and normalize first differences of transmittance per sample; correlate a test spectrum with six training-only mean templates. No parameter tuning.',
      numpy=np.__version__,solid_baseline=metric(cm),majority_control=metric(baseline),folds=folds,
      gas_phase_recognition_performed=False,source_member_spectra_not_republished=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source_csv',type=Path)
    a=p.parse_args();print(json.dumps(run(a.source_csv),ensure_ascii=False,indent=2))
