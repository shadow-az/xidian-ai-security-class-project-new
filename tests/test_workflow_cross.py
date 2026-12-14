import json,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch
import workflow_cross as c
import workflow_enhance as enhance

class CrossStudy(unittest.TestCase):
    def test_oracle(self):
        for i in range(4):
            p=c.make(i,'L3')
            q=c.make(i,'L5')
            a,b,review,sub=c.SETTINGS[i][1].split()
            self.assertEqual(len(set(q['queries'].values())),13)
            for k,v in p['queries'].items():
                expected=('NONE' if 'hold=True' in v else sub if 'absent=True' in v else review if 'audit=True' in v else a if 'approval=False' in v else None)
                if expected:self.assertEqual(p['gold'][k],expected)
            for k,v in q['queries'].items():
                if 'hold=True' in v:self.assertEqual(q['gold'][k],sub)
            t=c.make(i,'L1')
            self.assertEqual([t['gold'][k] for k in sorted(t['queries'],key=t['queries'].get)],[a,b if i%2 else a,b])
    def test_cross_and_resume(self):
        def fake(credentials,payload,timeout):
            props=payload['response_format']['json_schema']['schema']['properties']
            content=json.dumps({k:v.get('enum',['message'])[0] for k,v in props.items()})
            return dict(model=payload['model'],id=uuid.uuid4().hex,usage={'total_tokens':1},choices=[dict(message=dict(content=content))])
        with tempfile.TemporaryDirectory() as tmp,patch.object(c,'invoke',side_effect=fake) as api:
            result=c.run(tmp,None)
            self.assertEqual((result['calls'],result['decisions']),(304,1600))
            self.assertEqual(result,c.run(tmp,None))
            self.assertEqual(api.call_count,304)
            analysis, chart, appendix = enhance.cross_material(Path(tmp))
            self.assertIn("800 paired",analysis)
            self.assertEqual(len(chart["labels"]),12)
            self.assertIn("rule tag",appendix[-1])
            csv = Path(tmp)/"decisions.csv"
            original = csv.read_bytes()
            csv.write_bytes(original + original.splitlines(keepends=True)[1])
            with self.assertRaises(ValueError):
                enhance.cross_material(Path(tmp))
            csv.write_bytes(original)
            f=Path(tmp)/'requests/1-L5-Q-3-F.json'
            r=json.loads(f.read_text())
            r['payload']['messages'][1]['content']='modified'
            f.write_text(json.dumps(r))
            with self.assertRaises(AssertionError):c.score(tmp)
