"""Integration checks on synthetic inputs only. No online services or weights."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from orchestrator.agent import check, demo, execute, route, save, summary
from integrations.catalog import read_catalog
from orchestrator.workbench import run_request


class Agent(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.files = demo(self.root)

    def test_screen_and_review(self):
        r = execute('筛查所有组分和未知信号', *self.files, budget=3)
        self.assertEqual(set(r['assessment']['claims']), {'A','B'})
        self.assertEqual(len(r['assessment']['unresolved']), 3)
        self.assertEqual(r['decision']['action'], 'answer_partial')
        self.assertEqual(r['trace']['tool_calls'], 1)
        self.assertEqual(r['review']['scientific_review'], 'not_performed')
        self.assertIn('505 ℃', summary(r))
        self.assertIsNone(r['accuracy'])
        self.assertEqual(next(n for n in r['execution'] if n['node']=='case:literature')['status'],'skipped')

    def test_modalities(self):
        for question, ids in [('分析红外未归属峰',{'ftir'}), ('筛查 Py-GC/MS',{'gc'}),
                              ('分析 TG-MS 和 TG-FTIR',{'tgms','ftir'})]:
            r = execute(question,*self.files)
            self.assertEqual(set(r['final']['runs']),ids)
            self.assertEqual(r['final']['question'],question)

    def test_unsupported(self):
        for q in ['给我气体浓度','分析热解机理','排除 TG-MS，分析其余','  ','你好']:
            with self.assertRaises(ValueError):
                route(q)

    def test_missing(self):
        case = self.files[0]
        cfg = json.loads(case.read_text(encoding='utf8'))
        cfg['runs'] = cfg['runs'][:1]
        case.write_text(json.dumps(cfg),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'缺少数据'):
            execute('分析红外',*self.files)

    def test_lookup(self):
        r = execute('查编号 A',None,self.files[2],self.files[2])
        self.assertEqual(len(r['records']),2)
        self.assertFalse(r['identification_performed'])
        self.assertFalse(execute('查编号 NOT_FOUND',None,self.files[2])['records'])

    def test_report_tampering(self):
        r=execute('分析 TG-MS',*self.files)
        rows=read_catalog(self.files[2],'synthetic')
        r['final']['candidate_index']['A'][0]['scan']+=1
        with self.assertRaisesRegex(ValueError,'index mismatch'):
            check(r['final'],r['assessment'],rows)

    def test_unresolved_no_promotion(self):
        r=execute('列出未归属峰',self.files[0],self.files[1])
        self.assertNotIn('A',r['assessment']['claims'])
        self.assertTrue(r['assessment']['unresolved'])

    def test_optional_gc_missing(self):
        with patch('orchestrator.agent.find_spec', return_value=None):
            r=execute('分析 GC-MS', self.files[0], self.files[1])
        self.assertEqual(r['trace']['unavailable_gc_reviews'], ['gc'])
        self.assertEqual(r['trace']['tool_calls'], 0)
        self.assertIn('未安装 PyMassSpec', summary(r))

    def test_publish_once(self):
        r=execute('分析红外',*self.files)
        out=self.root/'output'
        save(r,out)
        self.assertEqual(json.loads((out/'task.json').read_text(encoding='utf8'))['review'],r['review'])
        self.assertTrue((out/'final'/'profiles.csv').exists())
        with self.assertRaises(FileExistsError):
            save(r,out)

    def test_browser_inputs(self):
        files=[dict(name=p.name,content=base64.b64encode(p.read_bytes()).decode())
               for p in self.root.iterdir() if p.name!='short.json']
        response=run_request(dict(question='分析 TG-MS',files=files),self.root)
        self.assertEqual(list(response['result']['final']['runs']),['tgms'])
        self.assertTrue((self.root/response['id']/'answer.md').is_file())

    def test_unsafe_filename(self):
        with self.assertRaises(ValueError):
            run_request(dict(question='分析组分',files=[dict(name='../case.json',content='')]),self.root)
