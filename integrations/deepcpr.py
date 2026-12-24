"""Optional DeepCPR profile inference on a bounded, host-selected GC segment."""
from hashlib import sha256
import numpy as np

from integrations.paper_methods import resolve
from integrations.qualitative import prepare, screen

SHA256 = '6d64c62e901063d87a74ce18dd83028a3719912d56ace1436a43622b671c9a4b'


def encode(x, grid):
    if (x.ndim != 2 or not 5 <= len(x) <= 128 or grid.shape != (x.shape[1],)
            or not np.all(np.isfinite(x)) or np.any(x < 0) or not np.any(x)
            or not np.all(np.isfinite(grid)) or np.any(grid != np.floor(grid))
            or np.any(grid < 1) or np.any(grid > 800) or np.any(np.diff(grid) <= 0)):
        raise ValueError('need 5-128 nonempty GC scans, nominal m/z 1-800')
    # Upstream judge_min(integer)-based offset and ceil-centering. PPCA blank correction.
    offset = (129-len(x))//2
    batch = np.zeros((1,128,1,800), dtype=np.float32)
    batch[0,offset:offset+len(x),0,:][:,grid.astype(int)-1] = x/x.max()
    return batch, offset


def predict(model, batch):
    raw = model.read_bytes()
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError('unverified DeepCPR weights')
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(raw, sess_options=options, providers=['CPUExecutionProvider'])
    input_spec, = session.get_inputs()
    output, = session.run(None,{input_spec.name:batch})
    if output.shape != (1,128,1,5) or not np.isfinite(output).all():
        raise ValueError('unexpected DeepCPR result')
    return np.clip(output[0,:,0,:],0,None), ort.__version__


def segment(path, run, library, origin, elements, model, start, stop):
    mode, t, grid, signals, refs, s, excluded = prepare(path,run,library,origin)
    if mode!='Py-GC/MS' or not 0 <= start < stop <= len(t):
        raise ValueError('select one valid GC segment')
    x = signals[start:stop]
    dt = np.diff(t[start:stop])
    if not len(dt) or not np.allclose(dt,dt[0],rtol=.01,atol=1e-8):
        raise ValueError('requires uniform scan spacing')
    batch, offset = encode(x,grid)
    pred, version = predict(model,batch)
    curves = pred[offset:offset+len(x)].T.astype(float)
    out = dict(doi='10.1021/acs.analchem.6c04440', source='DeepCPR v1.2.0',
               sha256=SHA256, runtime='onnxruntime-cpu/'+version, scan_range=[start,stop],
               interpretation='diagnostic_only_same_acquisition', profile_cutoff=.003,
               preprocessing='PPCA blank and noise correction', excluded=excluded,
               status='unresolved', components=[], model_profiles=curves.tolist())
    keep = np.flatnonzero(curves.max(axis=1)>.003)
    if not len(keep):
        return dict(out,reason='no_active_profile')
    basis = curves[keep]/np.linalg.norm(curves[keep],axis=1,keepdims=True)
    if (np.linalg.matrix_rank(basis)<len(keep) or
            np.any(np.triu(basis@basis.T,1) >= .985)):
        return dict(out,reason='nonidentifiable_profiles')
    # Solve each m/z against predicted time profiles, without using library spectra.
    ids = ['profile-'+str(j) for j in keep]
    fit = resolve(x.T,basis,ids)
    out.update(backend=fit['backend'],relative_residual=fit['relative_residual'])
    for key, curve in zip(ids,basis):
        spectrum = np.asarray(fit['profiles'][key])
        if not np.any(spectrum):
            continue
        apex = start+int(np.argmax(curve))
        evidence = screen(spectrum,grid,refs,s,mode,run,elements)
        out['components'].append(dict(profile=key,scan=apex,rt_min=float(t[apex]),
            estimated_ei=[[float(m),float(v)] for m,v in zip(grid,spectrum) if v>0],
            library_screen=evidence))
    if out['components']:
        out['status']='diagnostic'
    return out
