import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from plugins.mission_validator.mission_reader import extract_plan,load_miz,MissionReadError
from plugins.mission_validator.cli import demo
from plugins.mission_validator.validator import evaluate,validate_rules,RuleError

RULES={'mission':'unit-test','rules':[
  {'id':'ALT','type':'altitude_range','min':0,'max':4500},
  {'id':'SPD','type':'ias_range','min':50,'max':300},
  {'id':'G','type':'g_range','min':-1,'max':3}]}

class Tests(unittest.TestCase):
    def test_synthetic_flight_pass(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);demo(path,30)
            result=evaluate(path,RULES)
            self.assertEqual(result['overall'],'PASS')
            self.assertEqual(result['samples_valid'],30)
    def test_violation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);demo(path,2)
            rules={'rules':[{'id':'LOW','type':'altitude_range','min':0,'max':2}]}
            result=evaluate(path,rules)
            self.assertEqual(result['overall'],'FAIL')
            self.assertEqual(result['rules'][0]['violations'],2)
    def test_missing_is_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);demo(path,1)
            v=json.loads((path/'telemetry.jsonl').read_text());v['data']['acceleration_g']['y']=None
            (path/'telemetry.jsonl').write_text(json.dumps(v)+'\n')
            result=evaluate(path,{'rules':[{'id':'G','type':'g_range','min':-1,'max':3}]})
            self.assertEqual(result['overall'],'UNKNOWN')
    def test_duplicate_rules_rejected(self):
        with self.assertRaises(RuleError):validate_rules({'rules':[{'id':'x','type':'g_range','min':-2,'max':3}]*2})
    def test_miz_plan_extract(self):
        src='''mission = { ["theatre"] = "Caucasus", ["coalition"] = { ["blue"] = { ["country"] = { [1] = { ["plane"] = { ["group"] = { [1] = { ["name"] = "Flight 1", ["units"] = { [1] = { ["name"]="Pilot", ["type"]="M-2000C", ["skill"]="Client" } }, ["route"] = { ["points"] = { [1] = { ["name"]="WP1", ["x"] = 100, ["y"] = 500, ["alt"] = 2000, ["speed"] = 200 } } } } } } } } } } }'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.miz'
            with zipfile.ZipFile(p,'w') as f:f.writestr('mission',src)
            plan=extract_plan(p)
            self.assertEqual(plan['theatre'],'Caucasus')
            self.assertEqual(plan['flyable_groups'][0]['units'][0]['type'],'M-2000C')
            self.assertEqual(plan['flyable_groups'][0]['waypoints'][0]['x_m'],100)
    def test_never_execute_code(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.miz'
            with zipfile.ZipFile(p,'w') as f:f.writestr('mission','mission = { ["foo"] = os.execute("bad") }')
            with self.assertRaises(MissionReadError):load_miz(p)

if __name__=='__main__':unittest.main()
