"""Synthetic controls only. Measured records remain outside version control."""
import hashlib
import unittest

import numpy as np

from cases.cross_source_ei import paired, parse_query, retrieve, summarize
from integrations.open_spectra import massbank_text
from integrations.qualitative import review_gc_repeats, screen


class CrossSource(unittest.TestCase):
    def setUp(self):
        self.raw = ('ACCESSION: TEST\nLICENSE: CC BY-NC-SA\nAC$INSTRUMENT_TYPE: EI-B\n'
                    'AC$MASS_SPECTROMETRY: ION_MODE POSITIVE\n'
                    'AC$MASS_SPECTROMETRY: MS_TYPE MS\n'
                    'AC$MASS_SPECTROMETRY: IONIZATION_ENERGY 70 eV\n'
                    'PK$NUM_PEAK: 2\nPK$PEAK: m/z int. rel.int.\n  30 10 999\n  45 5 499\n//\n')
        self.ref = dict(kind='MS', id='A', name='control', origin='measured',
                        acquisition='ref-1', source='fixture', phase='gas', license='fixture',
                        reviewed=True, ms_level=1, ionization='EI', energy_ev=70,
                        profile=[[30.,10.], [45.,5.]])

    def test_instrument_requires_opt_in(self):
        self.assertIsNone(massbank_text(self.raw))
        self.assertEqual(massbank_text(self.raw, allow_ei_b=True)['ionization'], 'EI')
        for item in ('CI-B','GC','EI-B/CI-B'):
            self.assertIsNone(massbank_text(self.raw.replace('EI-B',item), allow_ei_b=True))
        for tag in ['IONIZATION ESI','IONIZATION CI','IONIZATION','ionization CI']:
            self.assertIsNone(massbank_text('AC$MASS_SPECTROMETRY: '+tag+'\n'+self.raw,
                                           allow_ei_b=True))

    def test_wrong_energy_and_checksum(self):
        raw = self.raw.replace('70 eV','75 eV').encode()
        with self.assertRaisesRegex(ValueError, 'checksum'):
            parse_query(raw, 'TEST.txt', '0'*64)
        row, reason = parse_query(raw, 'TEST.txt', hashlib.sha256(raw).hexdigest())
        self.assertIsNone(row)
        self.assertIn('energy', reason)

    def test_self_reference_and_rescaled_copy(self):
        same = dict(sha256='fixture', record_id='fixture')
        with self.assertRaisesRegex(ValueError,'self reference'):
            paired(same, [same])
        with self.assertRaisesRegex(ValueError,'identical'):
            retrieve([[30,100],[45,50]], [self.ref])

    def test_weak_weighted_match(self):
        # The extra weak high-mass ion changes the weighted score but not the first rank.
        outcome = retrieve([[30,10],[45,5],[170,.2]], [self.ref])
        self.assertEqual(outcome['previous'], 'A')
        self.assertIsNone(outcome['accepted'])
        self.assertEqual(outcome['flags'], ['weak_ei_weighted_match'])
        self.assertEqual(retrieve([[30,10],[45,4.9]], [self.ref])['accepted'], 'A')

    def test_repeat_review_is_not_relaxed(self):
        events = [dict(scan=i, candidates=[{'id':'A'}], flags=flags, status=state)
                  for i, flags, state in [(1, ['weak_ei_weighted_match'], 'unresolved'),
                                          (5, [], 'candidate')]]
        review_gc_repeats(events)
        self.assertTrue(all(e['status']=='unresolved' for e in events))
        self.assertTrue(all('repeated_gc_reference' in e['flags'] for e in events))

    def test_other_modalities_do_not_require_weighted_ei(self):
        y = np.array([1., .6])
        result = screen(y, np.array([32., 44.]), [self.ref], np.array([y/np.linalg.norm(y)]),
                        'TG-MS', {}, [])
        self.assertEqual(result['status'], 'candidate')

    def test_paired_spectrum_excludes_truth_and_keeps_independent_negatives(self):
        first = dict(self.ref, record_id='first', sha256='one', inchikey='X',
                     inchi='X', formula='X')
        second = dict(first, record_id='second', sha256='two', inchikey='Y',
                      inchi='Y', formula='Y', id='B', profile=[[25.,10.],[28.,1.]])
        query = dict(first, record_id='test', sha256='three', profile=[[30.,10.],[45.,4.9]])
        row = paired(query, [first,second])
        self.assertEqual(row['present']['accepted'], 'A')
        self.assertIsNone(row['absent']['accepted'])
        self.assertNotIn('A', [h['id'] for h in row['absent']['weighted']])
        stats = summarize([row], [dict(inchikey='Z', absent=row['absent'])])
        self.assertEqual(stats['policies']['accepted'],
                         {'present':{'correct':1}, 'removed_false':0, 'outside_false':0})
