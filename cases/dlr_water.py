"""Inspect one public DLR FTIR acquisition pair, never promote these spectra to a TG library."""
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

SOURCE = 'https://doi.org/10.5281/zenodo.14756766'
MD5 = '395e506d638ca513850aa6d3e9c6b6d2'


def inspect(path):
    with path.open('rb') as f:
        if file_digest(f,'md5').hexdigest()!=MD5:
            raise ValueError('DLR publisher checksum mismatch')
        f.seek(0)
        print('Archive SHA256',file_digest(f,'sha256').hexdigest())
    with ZipFile(path) as z:
        names = z.namelist()
        print('Inventory',json.dumps(names)[:3500])
        for ext in ('.asc','info.dat'):
            entries = [n for n in names if n.lower().endswith(ext) and 'offcorr' not in n.lower()]
            if len(entries)!=22:
                raise ValueError('unexpected DLR inventory')
            for name in sorted(entries)[:2]:
                if z.getinfo(name).file_size>90000000:
                    raise ValueError('unexpected member size')
                raw=z.read(name)
                print('Member',json.dumps(name),sha256(raw).hexdigest(),
                      json.dumps(raw[:180 if ext=='.asc' else 1000].decode('latin1')))
        print('DLR water vapor, CC BY 4.0',SOURCE,'metadata review only')


if __name__=='__main__':
    inspect(Path(sys.argv[1]))
