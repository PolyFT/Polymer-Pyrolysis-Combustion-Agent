"""Published methods on compatible, aligned spectra. No downloads or model calls."""
import numpy as np
from integrations.baseline import fit_reference

METHODS = {
    'ei_weighted': dict(doi='10.1016/1044-0305(94)87009-8', implementation='formula',
                        metric='weighted_normalized_dot_product_squared',
                        intensity_power=.6, mz_power=3, domain='Py-GC/MS'),
    'ftir_correlation': dict(doi='10.18287/0134-2452-2015-39-4-614-621',
                             implementation='formula', metric='Pearson r',
                             domain='TG-FTIR'),
    'tg_nnls': dict(doi='10.6028/jres.124.018', implementation='pymcr.regressors.NNLS',
                    source='https://github.com/usnistgov/pyMCR/blob/ad49381573c27a1e3502589f62f1817c988dcb13/pymcr/regressors.py',
                    domain='TG-FTIR or TG-MS', metric='relative_residual'),
}


def rank(method, grid, y, spectra, ids):
    """Score one spectrum against aligned rows. Leave degenerate correlations undefined."""
    if method not in ('ei_weighted', 'ftir_correlation'):
        raise ValueError('unknown ranking method')
    if not ids:
        return dict(method=method, hits=[], status='no_compatible_reference')
    grid, y, spectra = (np.asarray(a, float) for a in (grid, y, spectra))
    if (grid.ndim != 1 or y.shape != grid.shape or spectra.shape != (len(ids),len(y))
            or len(ids) != len(set(ids)) or not all(np.isfinite(a).all() for a in (grid,y,spectra))
            or np.any(grid <= 0) or np.any(np.diff(grid) <= 0) or np.any(y < 0) or np.any(spectra < 0)):
        raise ValueError('need finite nonnegative spectra on the same increasing grid')
    if method == 'ei_weighted':
        if np.any(grid != np.floor(grid)):
            raise ValueError('expected nominal m/z')
        params = METHODS[method]
        weights = (grid/grid.max())**params['mz_power']
        obs = y**params['intensity_power'] * weights
        lib = spectra**params['intensity_power'] * weights
    else:
        if len(grid) < 3 or np.ptp(y) == 0:
            return dict(method=method, hits=[], status='undefined')
        obs = y - y.mean()
        lib = spectra - spectra.mean(axis=1,keepdims=True)
        lib[np.ptp(spectra,axis=1)==0] = 0
    norms = np.linalg.norm(lib,axis=1) * np.linalg.norm(obs)
    valid = np.flatnonzero(norms > 0)
    scores = np.clip((lib[valid] @ obs)/norms[valid], -1, 1)
    if method == 'ei_weighted':
        scores = scores**2
    hits = [dict(id=ids[valid[i]], score=float(scores[i]))
            for i in np.argsort(-scores,kind='stable')[:5]]
    return dict(method=method, hits=hits, status='scored' if hits else 'undefined')


def resolve(series, basis, ids):
    """Time x channel data and component x channel unit-norm rows. Never concentrations."""
    if (not ids or len(set(ids)) != len(ids) or basis.ndim != 2 or series.ndim != 2
            or basis.shape != (len(ids), series.shape[1]) or not len(series)
            or not np.isfinite(series).all() or not np.isfinite(basis).all()
            or np.any(basis < 0) or np.any(series < 0)
            or np.linalg.matrix_rank(basis) != len(ids)):
        raise ValueError('invalid or non-identifiable mixture')
    try:
        import pymcr
        from pymcr.regressors import NNLS
    except ModuleNotFoundError as exc:
        if exc.name != 'pymcr':
            raise
        fit = fit_reference(series, basis.T, ids)
        backend = 'scipy.optimize.nnls'
        coefficients = fit['coefficients']
    else:
        model = NNLS()
        model.fit(basis.T, series.T)
        coefficients = model.coef_
        backend = 'pymcr.regressors.NNLS/' + pymcr.__version__
    if (coefficients.shape != (len(series),len(ids)) or
            not np.isfinite(coefficients).all() or np.any(coefficients < 0)):
        raise ValueError('invalid NNLS output')
    error = np.linalg.norm(series-coefficients @ basis, axis=1)
    residual = float(np.linalg.norm(error) / max(1e-15, np.linalg.norm(series)))
    return dict(method='tg_nnls', backend=backend, relative_residual=residual,
                residual_by_scan=error.tolist(),
                profiles={key:v.tolist() for key,v in zip(ids,coefficients.T)})
