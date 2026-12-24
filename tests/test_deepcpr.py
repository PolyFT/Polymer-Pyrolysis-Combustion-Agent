"""Offline contract checks and an explicit model-enabled Actions integration check."""
import asyncio
import json
from pathlib import Path
import sys
import unittest
import numpy as np
from integrations.deepcpr import encode, SHA256


class ProfileContract(unittest.TestCase):
    def test_center_and_mass_index(self):
        x = np.ones((7,2))
        x[2,0] = 2
        data, start = encode(x,np.array([1,800]))
        self.assertEqual(start,61)
        self.assertEqual(data.shape,(1,128,1,800))
        self.assertEqual(data[0,63,0,0],1)
        self.assertEqual(data[0,63,0,799],.5)
        self.assertEqual(np.count_nonzero(data),14)

    def test_invalid_windows(self):
        for n, grid in [(129,[1,2]), (4,[1,2]), (5,[1,801]), (5,[0,23]), (5,[12.2,15])]:
            with self.assertRaises(ValueError):
                encode(np.ones((n,2)),np.array(grid))


async def check_model(model):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable,
             args=['-m','orchestrator.paper_mcp','--demo','--deepcpr',str(model)])
    async with stdio_client(params) as pipes:
        async with ClientSession(*pipes) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            assert len(names)==9 and 'gc_resolve_segment' in names
            report = (await client.call_tool('screen_case',{})).structuredContent
            for rid in ('ftir','tgms'):
                assert (await client.call_tool('gc_resolve_segment',
                        dict(run_id=rid,start=5,stop=70))).isError
            result = await client.call_tool('gc_resolve_segment',dict(run_id='gc',start=5,stop=71))
            assert not result.isError, str(result.content)[:500]
            data = result.structuredContent
            assert data['snapshot']==report['snapshot'] and data['sha256']==SHA256
            assert data['status']=='diagnostic', data.get('reason')
            assert data['backend'].startswith('pymcr.')
            hits = [c['library_screen']['paper_search']['hits'] for c in data['components']]
            assert any(hits)
            ids = sorted({h[0]['id'] for h in hits if h})
            for cid in ids:
                response = await client.call_tool('lookup_compounds',dict(field='id',value=cid))
                assert response.structuredContent['records']
            print('DeepCPR output',json.dumps(dict(runtime=data['runtime'],backend=data['backend'],
                  residual=data['relative_residual'],profiles=len(hits),first_rank_ids=ids)))


if __name__=='__main__':
    asyncio.run(check_model(Path(sys.argv[1])))
