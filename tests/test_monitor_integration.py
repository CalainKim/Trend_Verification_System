import sys
import json
import subprocess
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from build_monitor_app import scoped_css
from monitor_product_issues import resolve


class IntegrationTests(unittest.TestCase):
    def test_analysis_results_cannot_cross_issue_or_period(self):
        model = Path(__file__).resolve().parents[1]/'design/runtime/monitor-integration-model.js'
        code = "require(process.argv[1]);const p={center:'detail.sheer_shell',dataset:'all',start:'2026-12-02',end:'2026-12-08'};const m=MonitorIntegrationModel;console.log(JSON.stringify([m.matchesRun(p,p),m.matchesRun(p,{...p,center:'brand:salomon'}),m.matchesRun(p,{...p,end:'2026-12-07'})]));"
        result = json.loads(subprocess.check_output(['node','-e',code,str(model)],encoding='utf-8'))
        self.assertEqual(result,[True,False,False])

    def test_component_css_does_not_change_original_layout(self):
        result = scoped_css(':root{--x:1}body{margin:0}table,th{color:red}@media(max-width:700px){.rail{display:none}}@keyframes spin{to{transform:rotate(1turn)}}')
        self.assertIn('.monitor-addon table,.monitor-addon th', result)
        self.assertIn('@media(max-width:700px){.monitor-addon .rail', result)
        self.assertIn('@keyframes monitorSpin{to{', result)
        self.assertNotIn('body{', result)

    def test_product_matches_registered_fields_not_other_products_or_names(self):
        snapshot = {'와플': [[1, 3, '살로몬', '주우재 코듀로이 셔츠']],
                    '코듀로이': [[2, 4, '다른 브랜드', '다른 셔츠']]}
        nodes = [dict(id='textile.waffle', label='와플 짜임', kind='textile', analysisEligible=True),
                 dict(id='textile.corduroy', label='코듀로이', kind='textile', analysisEligible=True),
                 dict(id='brand:salomon', label='살로몬', kind='brand', analysisEligible=True),
                 dict(id='person:test', label='주우재', kind='person', analysisEligible=False)]
        vocab = {'textile.waffle': {'aliases': ['와플']}}
        result = resolve({'name':'주우재 코듀로이 셔츠','brand':'살로몬'}, snapshot,nodes,vocab,[])
        self.assertEqual([n['id'] for n in result['issues']], ['brand:salomon','textile.waffle'])
        with self.assertRaises(ValueError):
            resolve({'name':'없는 상품','brand':'살로몬'},snapshot,nodes,vocab,[])

    def test_unknown_attribute_stays_empty_and_does_not_guess(self):
        snapshot = {'미등록 표현': [[1, 2, 'B', 'N']]}
        nodes = [dict(id='textile.waffle',label='와플',kind='textile',analysisEligible=True)]
        self.assertEqual(resolve({'attribute':'미등록 표현'},snapshot,nodes,{},[])['issues'],[])


if __name__ == '__main__':
    unittest.main()
