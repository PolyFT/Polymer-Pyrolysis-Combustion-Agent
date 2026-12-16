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


def inspect(path):
    if path.exists():
        verify(path)
    with ZipFile(Archive(path)) as z:
        names=z.namelist()
        print('Inventory',json.dumps(names)[:3500],flush=True)
        for ext in ('info.dat','.asc'):
            entries = [n for n in names if n.lower().endswith(ext) and 'offcorr' not in n.lower()]
            if len(entries)!=22:
                raise ValueError('unexpected DLR inventory')
            for name in sorted(entries)[:2]:
                if z.getinfo(name).file_size>90000000:
                    raise ValueError('unexpected member size')
                raw=z.read(name)
                print('Member',json.dumps(name),sha256(raw).hexdigest(),
                      json.dumps(raw[:220 if ext=='.asc' else 1100].decode('latin1')),flush=True)
        print('DLR water vapor, CC BY 4.0',SOURCE,'metadata review only')


if __name__=='__main__':
    inspect(Path(sys.argv[1]))
