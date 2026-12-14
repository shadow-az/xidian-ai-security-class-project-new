"""Offline checks for the English research workflow. No credentials or model calls."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import workflow_academic as academic
import workflow_editor as editor
import workflow_publication as pub
from research_workflow import RESEARCHER

sys.path.insert(0,str(RESEARCHER))
from research_agent import workflow_draft as draft
from paper_agent import workflow_paper as paper


class AcademicTests(unittest.TestCase):
    def test_writing_model_selection(self):
        with TemporaryDirectory() as folder, patch.object(draft,"MODEL_PATH",Path(folder)/"choice.txt"), \
                patch.dict("os.environ",{"WORKFLOW_RUN_WRITER":""}):
            self.assertEqual(draft.writing_model(),"qwen3.7-flash")
            draft.MODEL_PATH.write_text("qwen4-35b-a3b\n",encoding="utf8")
            self.assertEqual(draft.writing_model(),"qwen4-35b-a3b")
            with patch.dict("os.environ",{"WORKFLOW_RUN_WRITER":"qwen3.7-flash"}):
                self.assertEqual(draft.writing_model(),"qwen3.7-flash")
            draft.MODEL_PATH.write_text("invalid",encoding="utf8")
            with self.assertRaises(ValueError):
                draft.writing_model()

    def setUp(self):
        self.source=dict(id="ev-0123456789abcdef",title="Constraints in handoffs",url="",
                         local_source="source.pdf",locator="第 3 页",material_label="PDF",
                         matches=[{"text":"The study examined handoffs."}])
        self.book=dict(title="A handoff study",initial_abstract="We examine tasks.",keywords=["handoff"],
                       initial_results=academic.PENDING,versions=[dict(chapters={"method":"We use 12 cases [2] [1].",
                       "evaluation":"We examine the cases."})],sources={1:self.source,2:{**self.source,
                       "id":"ev-1111111111111111","locator":"第 4 页"}},suggestions={})

    def test_proposal_and_paper(self):
        retrieval=dict(topic="语义职责偏移",sources=[self.source])
        ids=[self.source["id"]]
        opportunity={k:"A falsifiable proposal." for k in draft.GAP_FIELDS}
        plan={k:"A study of handoffs" for k in draft.PROPOSAL_FIELDS}
        plan.update(related_work=[dict(text="Prior work.",source_ids=ids)],opportunities=[dict(opportunity,source_ids=ids)])
        with patch.object(draft,"bailian_json",return_value=plan) as model:
            result=draft.generate_proposal(retrieval)
            self.assertIn("opportunities",model.call_args.args[2]["required"])
        normalized=draft.normalize_proposal(result,{ids[0]:self.source})
        self.assertEqual(academic.opportunities(normalized,self.book["sources"])[0]["refs"],[1])
        with self.assertRaises(ValueError):
            draft.validate_gaps([dict(opportunity,source_ids=["missing"])],ids)
        with TemporaryDirectory() as folder:
            d=Path(folder)
            for name,value in [("retrieval",retrieval),("proposal",plan)]:
                (d/(name+".json")).write_text(json.dumps(value),encoding="utf8")
            article={k:[dict(text="We propose an evaluation.",source_ids=ids)]*2 for k in paper.SECTIONS}
            article.update(title="Semantic responsibility drift",abstract="We propose a study.",
                           keywords=["tasks","evaluation","agents"])
            with patch.object(paper,"bailian_json",return_value=article):
                paper.write_paper(d,"语义职责偏移")
            md=(d/"paper.md").read_text(encoding="utf8")
            for part in ("## Abstract","## References","pending validation","p. 3"):
                self.assertIn(part,md)

    def test_polish_and_version(self):
        def echo(messages,name,schema):
            return json.loads(messages[-1]["content"])
        candidate=academic.polish(self.book,echo)
        for key,value in [("method_0","We use 13 cases [2] [1]."),("method_0","We use 12 cases [2]."),
                          ("results_0","We found a difference."),("abstract_0","未完成")]:
            with self.assertRaises(ValueError):
                academic.polish(self.book,lambda *args:{**echo(*args),key:value})
        self.book["english_candidate"]=dict(base=1,fields=candidate)
        academic.accept(self.book,"today")
        self.assertEqual(len(self.book["versions"]),2)
        with self.assertRaises(ValueError):
            academic.accept(self.book,"today")

    def test_followup(self):
        result=academic.followup()
        self.assertEqual([x["correct"] for x in result["scores"]],[8,12])
        job={"cases":["A"],"repeat":1}
        suggestions=academic.recommendations(self.book,job,[dict(id=k,label="正常") for k in "AB"],
                    "handoff",[dict(rows=[dict(expected="正常",predicted="变义")])])
        self.assertEqual(suggestions["cases"],["B"])
        self.assertTrue(any("误判" in t for t in suggestions["notes"]))
        self.book["supplement"]=result
        editor.revise(self.book,{"action":"apply_supplement"})
        self.assertNotIn("supplement",self.book["versions"][0])
        self.assertEqual(pub.charts(self.book,self.book["versions"][-1],{})[-1]["series"]["Accuracy"],[.5,.75])
        with self.assertRaises(ValueError):
            editor.revise(self.book,{"action":"apply_supplement"})

    def test_references_and_exports(self):
        v=self.book["versions"][0]
        r=dict(correct=1,macro=.2,rows=[dict(expected="正常",predicted="正常")])
        figs=pub.charts(self.book,v,{"cpu":dict(mode="detect",result=r)})
        blocks=pub.blocks(self.book,v,figs,"A. Researcher","University")
        self.assertIn(("byline","A. Researcher"),blocks)
        with self.assertRaises(ValueError):
            pub.blocks(self.book,v,figs,"","University")
        with self.assertRaises(ValueError):
            pub.charts(self.book,v,{"cpu":dict(mode="detect",result={**r,"macro":.9})})
        self.assertEqual(sum(k=="ref" for k,_ in blocks),1)
        self.assertIn("[1, p. 4] [1, p. 3]",str(blocks))
        self.assertEqual(pub.classification_table(figs)["rows"][0][-2:],["100.0%","0.200"])
        imgs=[pub.draw(f) for f in figs]
        self.assertTrue(pub.render_pdf(blocks,figs,imgs).startswith(b"%PDF"))
        with ZipFile(BytesIO(pub.render_word(blocks,figs,imgs))) as doc:
            self.assertIn(b"<w:tbl>",doc.read("word/document.xml"))
            self.assertIn(b"w:tblHeader",doc.read("word/document.xml"))
            self.assertIn(b"w:cantSplit",doc.read("word/document.xml"))
            self.assertEqual(sum(name.startswith("word/media/") for name in doc.namelist()),2)
        with ZipFile(BytesIO(pub.render_tex(blocks,figs,imgs,v))) as tex:
            self.assertIn(b"keepaspectratio",tex.read("main.tex"))
            self.assertIn(b"floatpagefraction",tex.read("main.tex"))
            self.assertIn("layout-check.py",tex.namelist())
            self.assertIn(b"100.0\\%",tex.read("main.tex"))
            self.assertIn("figures/fig2.png",tex.namelist())
        v["chapters"]["method"]="Unsupported [9]."
        with self.assertRaises(ValueError):
            pub.blocks(self.book,v,figs)

if __name__=="__main__":
    unittest.main()
