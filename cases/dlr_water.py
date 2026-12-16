"""Read selected DLR water vapor measurements from the public publisher archive."""
from hashlib import file_digest, sha256
import json
import io
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from zipfile import ZipFile

SOURCE = 'https://doi.org/10.5281/zenodo.14756766'
URL = 'https://zenodo.org/records/14756766/files/H2O_measurements_700-2000cm-1.zip?download=1'
SIZE = 243871730
MD5 = '395e506d638ca513850aa6d3e9c6b6d2'


class Archive(io.RawIOBase):
    """Fetch only the central directory and selected members if HTTP ranges are available."""
    def __init__(self,path):
        self.pos = 0
        self.path = path
        self.blocks = {}

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self,offset,whence=0):
        self.pos = [0,self.pos,SIZE][whence] + offset
        if self.pos<0:
            raise OSError('invalid offset')
        return self.pos

    def read(self,n=-1):
        start = self.pos
        stop = SIZE if n<0 else min(SIZE,start+n)
        if start>=stop:
            return b''
        self.pos = stop
        if not self.path.exists():
            for (a,b),data in self.blocks.items():
                if a<=start and b>=stop:
                    return data[start-a:stop-a]
            a,b = (SIZE-65536,SIZE) if start>=SIZE-65536 else (start,min(SIZE,stop+4096))
            req = Request(URL,headers={'Range':f'bytes={a}-{b-1}'})
            with urlopen(req,timeout=80) as response:
                if response.status==206:
                    if response.headers.get('Content-Range')!=f'bytes {a}-{b-1}/{SIZE}':
                        raise ValueError('unexpected byte range')
                    data=response.read(b-a+1)
                    if len(data)!=b-a:
                        raise ValueError('short range')
                    self.blocks[a,b]=data
                    return data[start-a:stop-a]
                if response.status!=200:
                    raise ValueError('unexpected response')
                with self.path.open('xb') as f:
                    f.write(response.read(SIZE+1))
                verify(self.path)
        with self.path.open('rb') as f:
            f.seek(start)
            return f.read(stop-start)


def verify(path):
    with path.open('rb') as f:
        if path.stat().st_size!=SIZE or file_digest(f,'md5').hexdigest()!=MD5:
            raise ValueError('DLR publisher checksum mismatch')
        f.seek(0)
        print('Archive SHA256',file_digest(f,'sha256').hexdigest())


# Each pair is fixed by its original filenames and SHA256. No duplicated corrected variants.
PAIRS = {
    '10_FTS_H2O_trans_294.2_15.34_40.1785': (
        'a05dfd88641890eedbbd60dcd9860ef1074c4acf02d0d92e550cd32fde9cd254',
        'd5c3d5930ea6e0c9db57463c37cf5192540614daf2134d72f9ae25b3015115ec'),
    '11_FTS_H2O_trans_294.2_20.05_14.5677': (
        '3328e44c42989d286c3862bf83d702e6c8ccc87e8314077726b2914f0c3ae865',
        'b6077dbd4f58c2d67c5c2bc2486b00011f290b1682cf1caac19407983b73aa05')
}


def read_pair(z, name):
    import numpy as np
    files = [name+'.asc',name+'_info.dat']
    pair = []
    for filename, checksum in zip(files, PAIRS[name]):
        if z.namelist().count(filename)!=1 or z.getinfo(filename).file_size>90000000:
            raise ValueError('missing or oversized DLR member')
        raw = z.read(filename)
        if sha256(raw).hexdigest()!=checksum:
            raise ValueError('unverified archive member')
        pair.append(raw)
    filename,*lines = pair[1].decode('ascii').splitlines()
    meta = dict(line.split('=',1) for line in lines)
    if filename!=files[0] or meta['target']!='H2O' or meta['temperature']!='294.2 K':
        raise ValueError('unmatched measurement conditions')
    w,t = np.loadtxt(io.BytesIO(pair[0]),unpack=True)
    if (not np.isfinite([w,t]).all() or not np.all(np.diff(w)>0)
            or w[0]>1350 or w[-1]<1900):
        raise ValueError('invalid spectrum')
    print('Acquisition',filename,meta['temperature'],meta['partPressure'],meta['absPath'],
          'points',len(w),'nonpositive',int((t<=0).sum()),'above unity',int((t>1).sum()))
    return w,t,meta


def compare(path,out=None):
    import numpy as np
    from integrations.paper_methods import rank
    if path.exists():
        verify(path)
    with ZipFile(Archive(path)) as z:
        (w1,t1,m1),(w2,t2,m2) = [read_pair(z,n) for n in PAIRS]
    # Compare only positive, non-saturated signals. Never impute, clip or extrapolate.
    # Match to the nearest recorded point within half the larger local sampling step.
    sel = np.flatnonzero((w1>=1350)&(w1<=1900))
    ref = w1[sel]
    j = np.searchsorted(w2,ref)
    j = np.where(abs(w2[j-1]-ref)<abs(w2[j]-ref),j-1,j)
    a,b = t1[sel],t2[j]
    ok = ((abs(w2[j]-ref)<=.00048)&(a>.05)&(b>.05)&(a<=1)&(b<=1))
    # Discard any repeated nearest-neighbor indices rather than counting one sample twice.
    ok &= np.r_[True,np.diff(j)>0]
    if ok.sum()<1000:
        raise ValueError('too few usable paired points')
    axis = ref[ok]
    absorption = -np.log10(np.vstack([a[ok],b[ok]]))
    names = list(PAIRS)
    scored = rank('ftir_correlation',axis,absorption[1],absorption[:1],names[:1])
    if scored['status']!='scored':
        raise ValueError('undefined correlation')
    result = dict(source=SOURCE,authors='Röske, Birk and Wagner (DLR)',license='CC BY 4.0',
                  scope='water_positive_QC_only',query=names[1],reference=names[0],
                  available=len(sel),paired=int(ok.sum()),excluded=int(len(sel)-ok.sum()),
                  method=scored['method'],pearson=scored['hits'][0]['score'],
                  conditions=[m1,m2],members=PAIRS,accuracy=None)
    if out:
        with out.open('xb') as f:
            np.savez_compressed(f,wn1=axis,wn2=w2[j[ok]],absorbance=absorption,
                                provenance=json.dumps(result))
    print('DLR water',json.dumps(result,ensure_ascii=False))
    return result


if __name__=='__main__':
    compare(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else None)
