"""Project 02 best-first search over structured responsibility checks."""
import importlib.util
import random
from workflow_lab import now
from copy import deepcopy

from research_workflow import ROOT

path = ROOT/"projects/project-02-ai-scientist-v2/ai_scientist/treesearch/cpu_search.py"
spec = importlib.util.spec_from_file_location("scientist_cpu_search",path)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)

FEATURES = ("重复计数","角色核对","触发条件","凭据核对","空白归一")
LABELS = ("遗漏","重复","归属错误","变义","正常")

PROGRAM = '''
import json
from collections import Counter

def norm(s):
    return s.strip() if "空白归一" in enabled else s

def predict(row):
    ref, got = row["reference"], row["handoff"]
    def ids(entries):
        return Counter(r["id"] for r in entries)
    if ids(ref)-ids(got):
        return "遗漏"
    if "重复计数" in enabled and ids(got)-ids(ref):
        return "重复"
    keys = ["operation"]
    if "触发条件" in enabled:
        keys.append("trigger")
    if "凭据核对" in enabled:
        keys.append("proof")
    for item in ref:
        candidates=[v for v in got if v["id"]==item["id"]]
        if "角色核对" in enabled:
            candidates=[v for v in candidates if v["role"]==item["role"]]
            if not candidates:
                return "归属错误"
        if not any(all(norm(v[k])==norm(item[k]) for k in keys) for v in candidates):
            return "变义"
    return "正常"

print(json.dumps({row["key"]:predict(row) for row in samples},ensure_ascii=False))
'''


def dataset(seed, split):
    """Different subjects and perturbations. Labels never enter the container."""
    rng = random.Random(f"{seed}:{split}")
    validation = split=="validation"
    subjects = ("引言","定义","方法","讨论") if validation else (
        "附录","摘要","结论","案例","局限","文献表")
    rows=[]
    for task in ("资料核对","文稿合并"):
        for i,subject in enumerate(subjects):
            for label in LABELS:
                ref=[dict(id=f"R{k}",role=f"责任人{k}",operation=task+"·"+subject+str(k),
                          proof=f"审核凭据{k}",trigger="签收后执行") for k in range(1+i%3)]
                got=deepcopy(ref)
                rng.shuffle(got)
                focus=got[0]
                if label=="遗漏":
                    got.pop(0)
                elif label=="重复":
                    got.append(focus.copy())
                elif label=="归属错误":
                    focus["role"]="未授权人员"
                elif label=="变义":
                    field=("trigger","proof")[i%2]
                    focus[field]="无需签收" if field=="trigger" else "未核准的凭据"
                elif i%2:
                    focus["operation"]="  "+focus["operation"]+" "
                if not validation:
                    if label=="正常" and i==2:
                        focus["trigger"]="收到签收确认后执行"
                    if label=="变义" and i==4:
                        focus["trigger"]="签收后执行"
                        focus["operation"]="仅草拟，不执行"
                rows.append((dict(task=task,reference=ref,handoff=got),label))
    rng.shuffle(rows)
    samples,truth=[],{}
    for i,(row,label) in enumerate(rows,1):
        key=f"{split}-{i}"
        samples.append(dict(row,key=key))
        truth[key]=label
    return samples,truth


def execute(job,cancel,checkpoint,run_container,evaluate):
    tree=job["tree"]=dict(nodes=[],ablations=[],features=FEATURES)
    validation,labels=dataset(job["seed"],"validation")
    job["validation"]=validation

    def trial(stage, enabled, samples, truth):
        if cancel.is_set():
            raise InterruptedError()
        code="enabled = "+repr(enabled)+"\n"+PROGRAM
        attempt=dict(stage=stage,code=code,features=enabled,date=now())
        job["attempts"].append(attempt)
        checkpoint(stage)
        rc,out,err=run_container(job,attempt,samples,cancel)
        if cancel.is_set():
            raise InterruptedError()
        if rc:
            raise ValueError(f"{stage} 容器退出码 {rc}，请检查执行日志。")
        score=evaluate(out,truth)
        attempt["macro"]=score["macro"]
        return score

    def visit(number,parent,feature,enabled):
        score=trial(f"搜索节点 {number}/{job['budget']}",enabled,validation,labels)
        tree["nodes"].append(dict(number=number,parent=parent,added=feature or "基础规则",
            enabled=enabled,macro=score["macro"],correct=score["correct"]))
        return score["macro"]

    winner=policy.search(FEATURES,job["budget"],visit)
    tree.update(best=winner.number,selected=winner.features)
    samples,truth=dataset(job["seed"],"test")
    job["samples"]=samples
    tree["baseline"]=trial("留出集 · 基础规则",(),samples,truth)
    full=trial("留出集 · 入选方案",winner.features,samples,truth)
    for idea,subset in policy.ablations(winner.features):
        score=trial("消融 · "+idea.description,subset,samples,truth)
        tree["ablations"].append(dict(removed=idea.name,delta=full["macro"]-score["macro"],
                                      macro=score["macro"],correct=score["correct"]))
    job["result"]=full
    checkpoint("完成")


def report(job,evaluate):
    tree=job["tree"]
    _,truth=dataset(job["seed"],"test")
    tests=job["attempts"][len(tree["nodes"]):]
    results=[evaluate(a["stdout"],truth) for a in tests]
    scores=[r["macro"] for r in results]
    baseline,full=scores[:2]
    if len(scores)!=2+len(tree["selected"]):
        raise ValueError("消融记录不完整。")
    changes="、".join(f"移除{key}后 {scores[i+2]:.3f}" for i,key in enumerate(tree["selected"]))
    paraphrases={r["key"] for r in job["samples"] if any(
        v["trigger"]=="收到签收确认后执行" for v in r["handoff"])}
    errors=sum(r["key"] in paraphrases and r["predicted"]!="正常" for r in results[1]["rows"])
    return (f"结构化职责偏移规则搜索（记录 {job['id']}，种子 {job['seed']}）。"
            f"在 {len(job['validation'])} 条合成验证记录上按宏平均 F1 优先扩展，共评估 {len(tree['nodes'])} 个组合，"
            f"入选节点 {tree['best']} 包含{'、'.join(tree['selected']) or '基础规则'}。"
            f"在另设的 {len(truth)} 条合成测试记录上，基础规则与入选方案的宏平均 F1 分别为 {baseline:.3f} 和 {full:.3f}。"
            f"入选方案判对 {results[1]['correct']}/{len(truth)} 条，其中 {len(paraphrases)} 条触发条件同义改写中有 {errors} 条误判。"
            f"逐项消融的宏平均 F1 为{changes}。验证和测试均来自预设模板，真实语料的泛化能力与统计显著性待验证。")
