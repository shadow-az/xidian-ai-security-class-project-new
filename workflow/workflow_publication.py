"""Render the same version-bound evidence in the browser, PDF, DOCX and LaTeX."""
from io import BytesIO
from pathlib import Path
from html import escape
from zipfile import ZipFile, ZIP_DEFLATED
from threading import Lock
import json
import re
import textwrap

import workflow_academic as academic
import workflow_lab as lab
import workflow_layout as layout_module
from workflow_layout import TEX_LAYOUT, GRAPHICS
from research_workflow import read_json

ARMS = ["Original", "Repair", "Redo upstream", "Redo downstream"]
PLOT_LOCK = Lock()


def linked_jobs(directory, version):
    jobs = {}
    for name in ("lab","baseline","cpu","tree"):
        key = version.get(name+"_id")
        if not key:
            continue
        if not re.fullmatch("[a-f0-9]{32}", key):
            raise ValueError("实验编号无效。")
        path = directory/("lab" if name=="lab" else "cpu")/(key+".json")
        if not path.is_file() or not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError("当前版本关联的实验记录缺失。")
        job = read_json(path)
        if job["id"]!=key or job["status"]!=("done" if name=="lab" else "完成"):
            raise ValueError("实验尚未完成或编号不一致。")
        if name=="lab":
            lab.report(job)
            jobs[name]=lab.summarize(job)
        else:
            if job["mode"] not in {"baseline":{"baseline"},"cpu":{"baseline","detect"},"tree":{"tree"}}[name]:
                raise ValueError("实验类型不一致。")
            if name=="cpu" and key==version.get("baseline_id"):
                continue
            jobs[name]=dict(mode=job["mode"],result=job["result"])
            if name=="tree":
                jobs[name].update(ablations=job["tree"]["ablations"],base=job["tree"]["baseline"]["macro"])
    return jobs


def report_en(job, kind):
    if kind=="lab":
        stats=lab.summarize(job)
        counts=", ".join(f"{name.lower()} {row['passed']}/{stats['n']}" for name,row in zip(ARMS,stats["arms"]))
        return (f"In {stats['n']} paired blocks from {len(job['cases'])} synthetic cases, the model returned "
                f"the reference actions at the following frequencies ({counts}). These are simulated actions, "
                "not verified document edits. The effect on real tasks is pending validation.")
    r=job["result"]
    method={"baseline":"field baseline","detect":"model-generated classifier","tree":"selected rule set"}[job["mode"]]
    extra=""
    if kind=="tree":
        extra=(f" The search evaluated {len(job['tree']['nodes'])} candidates on {len(job['validation'])} validation records. "
               f"The baseline scored {job['tree']['baseline']['macro']:.3f} on the same held-out test set.")
    return (f"The {method} correctly classified {r['correct']} of {len(r['rows'])} synthetic test records "
            f"(macro F1 = {r['macro']:.3f}).{extra} Generalization to real tasks is pending validation.")


def charts(book, version, jobs):
    result=[]
    def add(kind,title,caption,labels,series):
        result.append(dict(kind=kind,title=title,caption=caption,labels=labels,series=series))
    used={int(i) for text in [*version["chapters"].values(),version.get("abstract",book.get("abstract","")),
                               version.get("results",book.get("results",""))] for i in re.findall(r"\[(\d+)\]",text)}
    files={s.get("local_source") or s.get("url") or s["id"] for n,s in book["sources"].items() if n in used}
    add("flow","Evidence selection and evaluation",
        "Provenance of this manuscript. Source counts refer to cited documents and distinct evidence records.",
        [f"{len(files)} cited\nsources", f"{len(used)} evidence\nrecords",f"{len(version['chapters'])} manuscript\nsections",
         f"{len(jobs)+int(bool(version.get('supplement')))+int(bool(version.get('enhancement',{}).get('cross_pilot')))} linked\nexperiments"],{})
    if "lab" in jobs:
        stats=jobs["lab"]
        add("bars","Paired handoff outcomes",f"Matched actions and intact handoff fields across {stats['n']} paired blocks. "
            "Repeated outputs for the same task are not independent cases.",ARMS,
            {label:[a[key]/stats["n"] for a in stats["arms"]] for label,key in [("Actions","passed"),("Fields","retained")]})
    for key in ("baseline","cpu","tree"):
        if key not in jobs:
            continue
        item=jobs[key]
        test=item["result"]
        rows=test["rows"]
        labels=list(academic.LABELS)
        matrix=[[sum(r["expected"]==a and r["predicted"]==b for r in rows) for b in labels] for a in labels]
        if not rows or sum(map(sum,matrix))!=len(rows) or sum(matrix[i][i] for i in range(len(labels)))!=test["correct"]:
            raise ValueError("分类记录与统计结果不一致。")
        macro=sum(2*row[i]/max(1,sum(row)+sum(col)) for i,(row,col) in
                  enumerate(zip(matrix,zip(*matrix))))/len(labels)
        if not abs(macro-test["macro"])<1e-6:
            raise ValueError("宏平均 F1 与逐例分类记录不一致。")
        title={"baseline":"Field baseline","detect":"Generated classifier","tree":"Selected rules"}[item["mode"]]
        add("matrix",title,
            f"{title} on {len(rows)} synthetic records. Rows denote reference classes and columns denote predictions. "
            f"Macro F1 = {test['macro']:.3f}.",list(academic.LABELS.values()),{"counts":matrix})
        result[-1]["macro"]=test["macro"]
    if "tree" in jobs:
        tr=jobs["tree"]
        if tr["ablations"]:
            add("bars","Rule ablation","Macro F1 on the same held-out set. Each removal starts from the selected rules.",
                ["Baseline","Selected"]+["Without "+academic.FEATURES[a["removed"]] for a in tr["ablations"]],
                {"Macro F1":[tr["base"],tr["result"]["macro"]]+[a["macro"] for a in tr["ablations"]]})
    if version.get("supplement"):
        s=version["supplement"]
        add("bars","Trigger paraphrases",f"Accuracy on {len(s['rows'])} constructed English pairs. The glossary was fixed for this diagnostic.",
            ["Exact match","Glossary"],{"Accuracy":[a["correct"]/len(s["rows"]) for a in s["scores"]]})
    result.extend(version.get("enhancement",{}).get("charts",[]))
    return result


def classification_table(figures):
    rows=[]
    for chart in figures:
        if chart["kind"]!="matrix":
            continue
        matrix=chart["series"]["counts"]
        n=sum(map(sum,matrix))
        correct=sum(row[i] for i,row in enumerate(matrix))
        rows.append([chart["title"],str(n),str(correct),f"{correct/n:.1%}",f"{chart['macro']:.3f}"])
    if rows:
        return dict(caption="Synthetic classification results. Scores from different test sets are not directly comparable.",
                    columns=["Method","Records","Correct","Accuracy","Macro F1"],rows=rows)


def draw(chart):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.patches import FancyBboxPatch
    buf=BytesIO()
    with PLOT_LOCK:
        kind=chart["kind"]
        height={"flow":1.2,"matrix":3.7,"bars":max(2.1,len(chart["labels"])*.38+.83)}[kind]
        fig=Figure(figsize=(7.1,height),dpi=200,facecolor="white")
        canvas=FigureCanvasAgg(fig)
        ax=fig.subplots()
        labels=chart["labels"]
        series=chart["series"]
        if kind=="flow":
            fig.subplots_adjust(left=.01,right=.99,top=.98,bottom=.02)
            ax.set(xlim=(0,4),ylim=(0,1))
            ax.axis("off")
            for i,label in enumerate(labels):
                if i:
                    ax.annotate("",xy=(i+.025,.5),xytext=(i-.18,.5),arrowprops=dict(arrowstyle="->",color="#395781"))
                ax.add_patch(FancyBboxPatch((i+.04,.19),.77,.62,boxstyle="round,pad=0.02,rounding_size=0.05",
                                           facecolor="#eff5fa",edgecolor="#416188"))
                ax.text(i+.425,.5,label,ha="center",va="center",fontsize=10,color="#172f4a")
        elif kind=="matrix":
            m=series["counts"]
            ax.imshow(m,cmap="Blues",vmin=0,aspect="auto")
            ax.set_xticks(range(len(labels)),[textwrap.fill(s,11,break_long_words=False) for s in labels],fontsize=8.5)
            ax.set_yticks(range(len(labels)),labels,fontsize=10)
            ax.set(xlabel="Predicted class",ylabel="Reference class")
            peak=max(map(max,m))
            for i,row in enumerate(m):
                for j,x in enumerate(row):
                    ax.text(j,i,str(x),color="white" if x>.55*peak else "#203953",ha="center",va="center",fontsize=11)
            fig.subplots_adjust(left=.24,right=.98,top=.97,bottom=.22)
        else:
            fig.subplots_adjust(left=.26,right=.92,bottom=.17,top=.83 if len(series)>1 else .96)
            h=.68/len(series)
            for j,(name,values) in enumerate(series.items()):
                bars=ax.barh([i+(j-(len(series)-1)/2)*h for i in range(len(labels))],values,height=h*.88,
                             label=name,color=["#235583","#238571"][j],hatch="" if j==0 else "//",edgecolor="white",linewidth=.4)
                ax.bar_label(bars,fmt="%.3f",padding=4,fontsize=9)
            ax.set_yticks(range(len(labels)),labels,fontsize=9)
            ax.set_xlim(0,1.14)
            ax.set_xticks([0,.25,.5,.75,1])
            ax.set_axisbelow(True)
            ax.grid(axis="x",alpha=.23)
            ax.invert_yaxis()
            ax.spines[["left","top","right"]].set_visible(False)
            if len(series)>1:
                ax.legend(ncol=2,frameon=False,loc="lower center",bbox_to_anchor=(.5,1))
        canvas.print_png(buf)
    return buf.getvalue()


def blocks(book, version, figures, author="", affiliation=""):
    """Renumber at first mention. Multiple pages share a bibliography entry."""
    fields=academic.article_fields(book,version)
    if not academic.is_english(fields):
        raise ValueError("请先生成并采纳英文润色稿，再导出正式论文。")
    refs={}
    def cite(match):
        source=book["sources"].get(int(match[1]))
        if source is None:
            raise ValueError("正文含无法追溯的引用。")
        origin=source.get("local_source") or source.get("url") or source["id"]
        if origin not in refs:
            title=source["title"].replace(" 等."," et al.")
            if academic.HAN.search(title):
                raise ValueError("请先补全英文文献题名。")
            location=source.get("url") or source.get("local_source") or ""
            if re.fullmatch(r"\d{4}\.\d{4,5}(?:v\d+)?\.pdf",location,re.I):
                location="arXiv:"+location[:-4]+"."
            elif re.fullmatch(r"\d{4}\.acl-[a-z]+\.\d+\.pdf",location,re.I):
                location="https://aclanthology.org/"+location[:-4]+"/"
            elif academic.HAN.search(location):
                location=""
            label=version.get("bibliography",{}).get(origin) or (title.rstrip(".")+". "+location).strip()
            refs[origin]=(len(refs)+1, label)
        page=re.search(r"第\s*(\d+)\s*页",source.get("locator") or "")
        return "["+str(refs[origin][0])+(f", p. {page[1]}" if page else "")+"]"
    body=[]
    def prose(text):
        for p in text.split("\n\n"):
            if p.strip():
                body.append(("p",re.sub(r"\[(\d+)\]",cite,p.strip())))
    body.append(("title",fields["title"]))
    if affiliation and not author:
        raise ValueError("请同时填写作者姓名，匿名稿可将两项都留空。")
    for value in (author,affiliation):
        if value:
            if len(value)>240 or not value.isprintable() or academic.HAN.search(value):
                raise ValueError("作者和单位请各用一行英文填写，最多 240 字符。")
            body.append(("byline",value))
    body.append(("h","Abstract"))
    prose(fields["abstract"])
    body.append(("keywords","Keywords — "+", ".join(fields["keywords"])))
    seen=False
    def results():
        body.append(("h","Results"))
        start=len(body)
        # Internal job keys belong in the provenance manifest, not in prose.
        prose(re.sub(r"\b[a-f0-9]{32}\b","[archived run]",fields["results"]))
        if version.get("supplement"):
            prose(version["supplement"]["text"])
        prose(version.get("enhancement",{}).get("analysis",""))
        table=classification_table(figures)
        exhibits=([("table",table)] if table else [])+[("fig",i) for i in range(1,len(figures))]
        paragraphs=body[start:]
        # Preserve source order and anchor explicitly cited exhibits to the first mention.
        slots=[[] for _ in range(len(paragraphs)+1)]
        last=0
        for pos,(kind,value) in enumerate(exhibits,1):
            label=r"Table\s+1\b" if kind=="table" else rf"Fig(?:ure|\.)?\s+{value+1}\b"
            fallback=(pos*len(paragraphs)+len(exhibits)-1)//len(exhibits)
            anchor=next((i for i,(_,p) in enumerate(paragraphs,1) if re.search(label,p,re.I)),fallback)
            last=max(last,anchor)
            slots[last].append((kind,value))
        body[start:]=slots[0]
        for para,after in zip(paragraphs,slots[1:]):
            body.append(para)
            body.extend(after)
    for key,text in version["chapters"].items():
        body.append(("h",academic.HEADINGS.get(key,key.replace("_"," ").title())))
        prose(text)
        if key=="method":
            body.append(("fig",0))
        if key=="evaluation":
            results()
            seen=True
    if "method" not in version["chapters"]:
        index=next(i for i,item in enumerate(body) if item[0]=="keywords")
        body.insert(index+1,("fig",0))
    if not seen:
        results()
    appendix = version.get("enhancement",{}).get("appendix")
    if appendix:
        body.append(("h","Appendix A. Supporting Details"))
        prose(appendix)
    if not refs:
        raise ValueError("正文没有可追溯的参考文献。")
    body.append(("h","References"))
    body.extend(("ref",f"[{n}] {label}") for n,label in refs.values())
    return body


def render_pdf(body,figures,images):
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Image, KeepTogether, Table
    class ChartWithCaption(KeepTogether):
        """Fit the remaining frame if the reduction stays within 15%."""
        def __init__(self, image, caption):
            self.image, self.caption = image, caption
            super().__init__([image, caption])

        def wrap(self, width, height):
            image = self.image
            ratio = image.imageWidth / image.imageHeight
            normal = min(450, width, 255 * ratio)
            available = (height - self.caption.wrap(width, height)[1] - 14) * ratio
            image.drawWidth = available if .85 * normal <= available < normal else normal
            image.drawHeight = image.drawWidth / ratio
            return super().wrap(width, height)
    buf=BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=letter,title=body[0][1],leftMargin=68,rightMargin=68,topMargin=60,bottomMargin=62)
    def para(kind,text):
        size={"title":18,"h":14,"caption":10,"ref":10,"keywords":10}.get(kind,11.5)
        style=ParagraphStyle(kind,fontName="Times-Bold" if kind in ("h","title") else "Times-Roman",
            fontSize=size,leading=size*1.3,spaceBefore=8 if kind=="h" else 0,spaceAfter=7,alignment=int(kind in ("title","byline")),
            allowWidows=0,allowOrphans=0,keepWithNext=kind in ("title","byline","h"),
            leftIndent=18 if kind=="ref" else 0,firstLineIndent=-18 if kind=="ref" else 0)
        return Paragraph(escape(text),style)
    story=[]
    for kind,value in body:
        if kind=="table":
            table=Table([value["columns"],*value["rows"]],colWidths=[160,68,68,78,76],repeatRows=1,
                style=[("FONT",(0,0),(-1,0),"Times-Bold",10),("FONT",(0,1),(-1,-1),"Times-Roman",10),
                       ("ALIGN",(1,0),(-1,-1),"RIGHT"),("LINEABOVE",(0,0),(-1,0),.8,"black"),
                       ("LINEBELOW",(0,0),(-1,0),.4,"black"),("LINEBELOW",(0,-1),(-1,-1),.8,"black")])
            story.append(KeepTogether([para("caption","Table 1. "+value["caption"]),table]))
        elif kind=="fig":
            image=Image(BytesIO(images[value]))
            image.hAlign="CENTER"
            image.spaceBefore=6
            story.append(ChartWithCaption(image,para("caption",f"Figure {value+1}. "+figures[value]["caption"])))
        else:
            story.append(para(kind,value))
    def footer(canvas,doc):
        canvas.setFont("Times-Roman",10)
        canvas.drawCentredString(306,32,str(doc.page))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return buf.getvalue()


def render_word(body,figures,images):
    from docx import Document
    from docx.shared import Pt, Inches, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc=Document()
    doc.core_properties.title=body[0][1][:250]
    section=doc.sections[0]
    section.page_width, section.page_height = Inches(8.5),Inches(11)
    section.left_margin=section.right_margin=section.top_margin=section.bottom_margin=Inches(1)
    for key,size in [("Normal",12),("Title",18),("Heading 1",14),("Caption",10)]:
        style=doc.styles[key]
        style.font.name="Times New Roman"
        style.font.size=Pt(size)
        style.font.color.rgb=RGBColor.from_string("000000")
        style.paragraph_format.space_after=Pt(6)
        style.paragraph_format.line_spacing=1.12
        style.paragraph_format.widow_control=True
        if key=="Caption":
            style.paragraph_format.keep_together=True
            style.paragraph_format.keep_with_next=False
        if key in ("Title","Heading 1"):
            style.font.bold=True
            style.paragraph_format.keep_with_next=True
    footer=section.footer.paragraphs[0]
    footer.alignment=1
    field=OxmlElement("w:fldSimple")
    field.set(qn("w:instr"),"PAGE")
    footer._p.append(field)
    for kind,value in body:
        if kind=="table":
            caption=doc.add_paragraph("Table 1. "+value["caption"],"Caption")
            caption.paragraph_format.keep_with_next=True
            table=doc.add_table(rows=0,cols=len(value["columns"]))
            table.style="Light Shading"
            table.autofit=False
            for column,width in zip(table.columns,[2.3,1,1,1.1,1.1]):
                column.width=Inches(width)
            for i,row in enumerate([value["columns"],*value["rows"]]):
                tr=table.add_row()
                props=tr._tr.get_or_add_trPr()
                props.append(OxmlElement("w:cantSplit"))
                if not i:
                    props.append(OxmlElement("w:tblHeader"))
                for j,(cell,text) in enumerate(zip(tr.cells,row)):
                    p=cell.paragraphs[0]
                    p.alignment=2 if j else 0
                    p.paragraph_format.keep_with_next=i==0 or (len(value["rows"])<=10 and i<len(value["rows"]))
                    run=p.add_run(text)
                    run.font.size=Pt(10)
                    run.bold=not i
        elif kind=="fig":
            p=doc.add_paragraph()
            p.alignment=1
            p.paragraph_format.keep_with_next=True
            picture=p.add_run().add_picture(BytesIO(images[value]),width=Inches(6.3))
            if picture.height>Inches(3.6):
                picture.width=int(picture.width*Inches(3.6)/picture.height)
                picture.height=Inches(3.6)
            doc.add_paragraph(f"Figure {value+1}. "+figures[value]["caption"],"Caption")
        else:
            p=doc.add_paragraph(value,{"title":"Title","h":"Heading 1"}.get(kind,"Normal"))
            if kind in ("title","byline"):
                p.alignment=1
            if kind=="ref":
                p.paragraph_format.left_indent=Pt(18)
                p.paragraph_format.first_line_indent=Pt(-18)
                p.runs[0].font.size=Pt(10.5)
    buf=BytesIO()
    doc.save(buf)
    return buf.getvalue()


def render_tex(body,figures,images,version):
    def tex(s):
        substitutions={"\\":r"\textbackslash{}","~":r"\textasciitilde{}","^":r"\textasciicircum{}"}
        return "".join(substitutions.get(c, "\\"+c if c in "$#%_&{}" else c) for c in s)
    byline=r" \\ ".join(tex(v) for kind,v in body if kind=="byline")
    lines=[r"% Compile with XeLaTeX",r"\documentclass[11pt,letterpaper]{article}",
           r"\usepackage[margin=1in]{geometry}",r"\usepackage{graphicx,fontspec,placeins}",
           r"\setmainfont{TeX Gyre Termes}",r"\setlength{\parskip}{5pt}",r"\sloppy",TEX_LAYOUT,
           r"\title{"+tex(body[0][1])+"}",r"\author{"+byline+r"}\date{}",r"\begin{document}",r"\maketitle"]
    buf=BytesIO()
    with ZipFile(buf,"w",ZIP_DEFLATED) as archive:
        for kind,value in body[1:]:
            if kind=="byline":
                continue
            if kind=="table":
                lines.extend([r"\begin{table}[!htbp]\centering\small",r"\caption{"+tex(value["caption"])+"}",
                              r"\begin{tabular}{lrrrr}\hline"])
                for i,row in enumerate([value["columns"],*value["rows"]]):
                    lines.append(" & ".join(map(tex,row))+r" \\"+(r"\hline" if not i else ""))
                lines.extend([r"\hline\end{tabular}",r"\end{table}"])
            elif kind=="fig":
                path=f"figures/fig{value+1}.png"
                archive.writestr(path,images[value])
                lines.extend([r"\begin{figure}[!htbp]\centering",r"\includegraphics["+GRAPHICS+"]{"+path+"}",
                              r"\caption{"+tex(figures[value]["caption"])+"}",r"\end{figure}"])
            elif kind=="h":
                lines.append(r"\FloatBarrier\section*{"+tex(value)+"}")
            else:
                lines.append(r"\noindent "+tex(value)+r"\par")
        lines.append(r"\end{document}")
        archive.writestr("main.tex","\n".join(lines))
        archive.writestr("layout-check.py",Path(layout_module.__file__).read_bytes())
        archive.writestr("README.txt","Compile main.tex with XeLaTeX twice. For optional local page checks, install PyMuPDF and Tectonic with a populated cache, then run python layout-check.py main.tex in this folder. Back up edits first. A better compact layout replaces main.tex and main.pdf. Run python layout-check.py main.pdf for inspection only.\n")
        archive.writestr("figure-data.json",json.dumps({"figures":figures,"runs":{k:v for k,v in version.items() if k.endswith("_id")},
                        "supplement":version.get("supplement")},ensure_ascii=False,indent=2))
    return buf.getvalue()
