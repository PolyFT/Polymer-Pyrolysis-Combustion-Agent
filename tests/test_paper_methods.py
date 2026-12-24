"""Formula, refusal and transport regressions. No scientific benchmark claims."""
import asyncio
import importlib.util
import sys
import unittest

if not all(importlib.util.find_spec(n) for n in ('numpy', 'scipy')):
    raise unittest.SkipTest('requires numerical dependencies')
import numpy as np

from integrations.paper_methods import rank, resolve
from integrations.qualitative import screen


class PaperMethods(unittest.TestCase):
    def test_weighted_squared(self):
        # W(query) proportional to [1,8], W(reference) to [0,8].
        out = rank('ei_weighted', [20,40], [1,1], [[0,1]], ['X'])
        self.assertAlmostEqual(out['hits'][0]['score'], 64/65)
        out = rank('ei_weighted', [20,40], [32,1], [[1,0]], ['X'])
        self.assertAlmostEqual(out['hits'][0]['score'], .5)

    def test_pearson_and_constant(self):
        grid = [1000,1001,1002]
        out = rank('ftir_correlation', grid, [1,2,3], [[3,2,1],[9,9,9]], ['X','Y'])
        self.assertEqual(len(out['hits']),1)
        self.assertAlmostEqual(out['hits'][0]['score'], -1)
        self.assertFalse(rank('ftir_correlation',grid,[2,2,2],[[1,2,3]],['X'])['hits'])

    def test_conflicting_first_choice(self):
        grid = np.array([20,25,100])
        x = np.array([1.,.7,.1])
        s = np.array([[1.,.7,0],[0.,0.,1.]])
        s /= np.linalg.norm(s,axis=1)[:,None]
        e = screen(x,grid,[dict(id=i,name=i) for i in ('A','B')],s,'Py-GC/MS',{},[])
        self.assertEqual(e['status'],'unresolved')
        self.assertEqual(e['matches'][0]['id'],'A')
        self.assertEqual(e['paper_search']['hits'][0]['id'],'B')
        self.assertIn('rank_conflict',e['flags'])

    def test_mixture_and_collinearity(self):
        x = np.array([[.5,.3,0],[0,1,1.]])
        result = resolve(x,np.eye(3)[:2],['A','B'])
        np.testing.assert_allclose(result['profiles']['A'],[.5,0])
        np.testing.assert_allclose(result['residual_by_scan'],[0,1], atol=1e-10)
        with self.assertRaises(ValueError):
            resolve(x,np.ones((2,3)),['A','B'])

    @unittest.skipUnless(importlib.util.find_spec('mcp'),'MCP SDK required')
    def test_stdio(self):
        asyncio.run(asyncio.wait_for(self.exercise_client(), timeout=60))

    async def exercise_client(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=sys.executable,
                    args=['-m','orchestrator.paper_mcp','--demo'])
        async with stdio_client(params) as pipes:
            async with ClientSession(*pipes) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                self.assertEqual(names,{'ei_weighted','ftir_correlation','tg_nnls','screen_case',
                                       'gc_ion_apices','lookup_compounds','get_retention_index','search_references'})

                async def run(method, **payload):
                    response = await client.call_tool(method,payload)
                    self.assertFalse(response.isError, str(response.content)[:250])
                    return response.structuredContent

                report = await run('screen_case')
                self.assertEqual(set(report['candidate_index']),{'A','B'})
                self.assertIn('未归属',report['report'])
                if importlib.util.find_spec('pyms'):
                    review = await run('gc_ion_apices',run_id='gc')
                    self.assertEqual(report['snapshot'],review['snapshot'])
                    self.assertEqual({c['id'] for e in review['events'] if e['status']=='candidate'
                                      for c in e['candidates']}, {'A','B'})
                    self.assertEqual(review['events'][-1]['status'], 'unresolved')
                    self.assertTrue((await client.call_tool('gc_ion_apices',{'run_id':'ftir'})).isError)
                # Follow returned scan -> candidate -> structure -> RI or mixture, without fixture IDs.
                for rid, scans in report['scans'].items():
                    selected = set()
                    for scan in scans:
                        result = await run('search_references',run_id=rid,scan=scan)
                        self.assertEqual(result['snapshot'],report['snapshot'])
                        self.assertEqual(result['compatible_count'],3)
                        event = result['evidence']
                        if event['status']=='unresolved':
                            self.assertFalse(result['candidate_evidence'])
                            continue
                        if 'paper_search' in event:
                            scored = await run(event['paper_search']['method'],run_id=rid,scan=scan)
                            self.assertEqual(scored['hits'],event['paper_search']['hits'])
                        for candidate in event['candidates']:
                            cid = candidate['id']
                            selected.add(cid)
                            evidence = result['candidate_evidence'][cid]
                            self.assertEqual(evidence,report['evidence'][rid][cid])
                            info = await run('lookup_compounds',field='id',value=cid)
                            self.assertIn(evidence['reference'],info['records'])
                            self.assertEqual(info['snapshot'],report['snapshot'])
                            if result['method']=='Py-GC/MS':
                                ri = await run('get_retention_index',candidate_id=cid,
                                               column='simulation',temp_c=120,index_type='demo')
                                if ri['records']:
                                    self.assertTrue(ri['records'][0]['conditions_match'])
                                    self.assertEqual(ri['records'][0]['ri'],evidence['retention']['reference_index'])
                                else:
                                    self.assertEqual(evidence['retention']['status'],'no_record')
                    self.assertEqual(selected,set(report['evidence'][rid]))
                    self.assertEqual(event['status'],'unresolved')
                    if rid in report['fits']:
                        fit = await run('tg_nnls',run_id=rid,candidate_ids=sorted(selected))
                        self.assertEqual(set(report['fits'][rid]['candidate_ids']),selected)
                        self.assertEqual(fit['snapshot'],report['snapshot'])
                        self.assertAlmostEqual(fit['relative_residual'],report['fits'][rid]['relative_residual'])
                        self.assertEqual(fit['peak_c'],{'A':235,'B':310})
                        self.assertGreater(fit['relative_residual'],.25)
                self.assertEqual(set(report['fits']),{'tgms','ftir'})
                for rid, scan in [('tgms',27),('gc',-1),('unknown',0)]:
                    response = await client.call_tool('ei_weighted',dict(run_id=rid, scan=scan))
                    self.assertTrue(response.isError)
