"""Reference-spectrum baseline; coefficients are signal contributions, not concentrations."""
import json
import numpy as np
from scipy.optimize import nnls


def fit_reference(observed, reference, ids):
    """Observed: time x channel; reference: channel x candidate, same calibrated grid."""
    x, s = np.asarray(observed, float), np.asarray(reference, float)
    if x.ndim != 2 or s.ndim != 2 or x.shape[1] != s.shape[0] or len(ids) != s.shape[1]:
        raise ValueError('incompatible shapes')
    if min(*x.shape, *s.shape) == 0 or len(set(ids)) != len(ids):
        raise ValueError('empty input or duplicate candidate IDs')
    if not np.isfinite(x).all() or not np.isfinite(s).all() or (s < 0).any():
        raise ValueError('nonfinite input or negative reference')
    norms = np.linalg.norm(s, axis=0)
    if (norms == 0).any():
        raise ValueError('zero reference column')
    a = np.array([nnls(s / norms, row)[0] / norms for row in x])
    residual = x - a @ s.T
    rank = int(np.linalg.matrix_rank(s / norms))
    return {'candidate_ids': list(ids), 'coefficients': a, 'residual': residual,
            'relative_residual': float(np.linalg.norm(residual) / max(np.linalg.norm(x), 1e-15)),
            'reference_rank': rank, 'condition_number': float(np.linalg.cond(s / norms)),
            'rank_deficient': rank < s.shape[1]}


def normalize_smiles(smiles):
    from rdkit import Chem
    from rdkit.Chem import rdMolDescriptors
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError('invalid SMILES')
    return {'smiles': Chem.MolToSmiles(mol, isomericSmiles=True),
            'inchikey': Chem.MolToInchiKey(mol), 'formula': rdMolDescriptors.CalcMolFormula(mol),
            'charge': Chem.GetFormalCharge(mol),
            'radical_electrons': sum(a.GetNumRadicalElectrons() for a in mol.GetAtoms())}


def smoke_test():
    # Artificial, dimensionless profiles. Not reference spectra of real molecules.
    s = np.array([[1.,0.,0.],[0.5,1.,0.],[0.,0.5,0.],[0.,0.,1.]])
    a = np.array([[1.,0.2,0.],[0.4,1.,0.6],[0.,0.5,1.]])
    x = a @ s.T
    partial = fit_reference(x, s[:,:2], ['A','B'])
    full = fit_reference(x, s, ['A','B','C'])
    duplicate = fit_reference(x, s[:,[0,0,2]], ['A','A_alt','C'])
    err = float(np.max(np.abs(full['coefficients'] - a)))
    assert err < 1e-10 and full['relative_residual'] < 1e-10
    assert partial['relative_residual'] > 0.1 and duplicate['rank_deficient']
    ethanol = normalize_smiles('OCC')
    assert ethanol['formula'] == 'C2H6O' and ethanol['smiles'] == 'CCO'
    return {'synthetic_only': True, 'partial_relative_residual': partial['relative_residual'],
            'full_relative_residual': full['relative_residual'], 'max_coefficient_error': err,
            'collinear_warning_detected': duplicate['rank_deficient'], 'rdkit_identity': ethanol}


if __name__ == '__main__':
    print(json.dumps(smoke_test(), indent=2))
