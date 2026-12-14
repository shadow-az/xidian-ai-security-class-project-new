"""Build reproducible, version-bound material for the existing chapter editor."""
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict

import workflow_publication as publication
import workflow_cross as cross
from research_workflow import read_json


def recommend(book, section):
    def terms(text):
        return set(re.findall(r"[a-z]{4,}|[\u4e00-\u9fff]{2}", text.lower())) - set(
            "this that these those with from have were when which their into also each than only such they been both".split())

    chapter = book["versions"][-1]["chapters"][section]
    used = set(map(int, re.findall(r"\[(\d+)\]", chapter)))
    for note in book["items"].values():
        if section in note["sections"]:
            used.update(note["refs"])
    query = terms(chapter + " " + book["title"])
    docs = {n: terms(s["title"] + " " + s["excerpt"]) for n,s in book["sources"].items()}
    freq = Counter(t for words in docs.values() for t in words)
    scores = {n: sum(1/freq[t] for t in sorted(query & words)) / max(1,len(words))**.5
              for n,words in docs.items() if n not in used and query & words}
    return sorted(scores, key=scores.get, reverse=True)[:3]


def cross_material(folder):
    report = read_json(folder/"results.json")
    groups = defaultdict(dict)
    pairs = defaultdict(dict)
    rules = defaultdict(Counter)
    for file in ("decisions.csv","protocol.json"):
        if not (folder/file).resolve().is_relative_to(folder.resolve()):
            raise ValueError("交叉实验文件路径无效。")
    protocol = read_json(folder/"protocol.json")
    models = protocol["models"]
    if models != cross.MODELS or report["calls"] != cross.TOTAL:
        raise ValueError("交叉实验协议不匹配。")
    if protocol["items"] != {f"{i+1}-{r}":cross.make(i,r) for i in range(len(cross.SETTINGS)) for r in cross.ROUTES}:
        raise ValueError("交叉实验条件不完整。")
    expected = set()
    for identifier,item in protocol["items"].items():
        case, route = identifier.split("-")
        steps = cross.ROUTES[route]
        for step in (steps if route=="L5G" else [0,*steps]):
            level = "L4" if route=="L3" and step>1 else route
            for sender in ("FQ" if step else "D"):
                for slot in item["gold"]:
                    expected.add((f"{level}-{step}",sender,case,slot))
    with (folder/"decisions.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            condition, arm = row["condition"], row["pair"]
            key = (condition, arm[0], row["case"], row["slot"])
            item = protocol["items"][row["case"]+"-"+condition.split("-")[0].replace("L4","L3")]
            if (item["gold"][row["slot"]] != row["gold"] or item["queries"][row["slot"]] != row["state"]
                    or row["rule"] != item["tags"][row["slot"]] or row["answer"] not in item["options"]):
                raise ValueError("交叉实验判定与方案不一致。")
            hit = int(row["answer"] == row["gold"])
            if (not re.fullmatch("L[1-5]G?-[0-9]+",condition) or not re.fullmatch("[DFQ][FQ]",arm)
                    or str(hit) != row["correct"] or arm[1] in pairs[key]):
                raise ValueError("交叉实验逐条判定无效或重复。")
            pairs[key][arm[1]] = (row["state"], row["gold"], hit)
            rules[row["rule"]][arm[1]] += hit
            rules[row["rule"]]["n"] += int(arm[1]=="F")
            groups[condition,arm].setdefault(row["case"], []).append(hit)
    stats = {}
    for (condition,arm), cases in groups.items():
        stats.setdefault(condition,{})[arm] = [sum(map(sum,cases.values())),sum(map(len,cases.values())),
                                               sum(all(v) for v in cases.values())]
    if not pairs or pairs.keys() != expected or stats != report["stats"] or len(pairs)*2 != report["decisions"]:
        raise ValueError("交叉实验明细与汇总不一致。")
    wins = Counter()
    for pair in pairs.values():
        if set(pair) != {"F","Q"} or pair["F"][:2] != pair["Q"][:2]:
            raise ValueError("交叉实验缺少匹配对照。")
        wins[pair["Q"][2]-pair["F"][2]] += 1
    n = len(pairs)
    names = f"F = {models['F']}, Q = {models['Q']}"
    analysis = (f"In the cross-model pilot ({names}), {n} paired receiver comparisons matched on case, "
                f"condition, sender and query slot. Only Q was correct in {wins[1]} pairs and only F in "
                f"{wins[-1]}. The remaining {wins[0]} tied on correctness. The pooled accuracy difference "
                f"(Q minus F) was {100*(wins[1]-wins[-1])/n:+.3f} percentage points. Conditions with more "
                "queries carry more weight. Repeated observations share cases and handoffs, so this descriptive "
                "contrast cannot establish an independent causal effect or generalization to new tasks.")
    appendix = [f"Cross-model pilot. {names}. The first letter identifies the sender (D denotes direct input), "
                "the second the receiver. Each entry reports correct decisions over all decisions and the "
                "number of cases with every decision correct."]
    tag = max(sorted(rules),key=lambda t:abs(rules[t]["Q"]-rules[t]["F"])/rules[t]["n"])
    counts = rules[tag]
    analysis += (f" The largest absolute difference by rule tag occurred for {tag} "
                 f"(Q: {counts['Q']}/{counts['n']}, F: {counts['F']}/{counts['n']}). "
                 "Tags describe the reference condition, not the cause of an error.")
    labels = list(sorted(stats))
    series = {"Receiver F":[], "Receiver Q":[]}
    for label in labels:
        arms = stats[label]
        appendix.append(label + ". " + "; ".join(
            f"{a}: {x}/{y}, {z}/{len(groups[label,a])} intact" for a,(x,y,z) in sorted(arms.items())) + ".")
        for rx in "FQ":
            rows = [v for a,v in arms.items() if a.endswith(rx)]
            series["Receiver "+rx].append(sum(v[0] for v in rows)/sum(v[1] for v in rows))
    chart = dict(kind="bars", title="Receiver accuracy by condition", labels=labels, series=series,
                 caption=f"Decision accuracy pooled across senders within each pilot condition. {names}. "
                         "The suffix indicates the handoff step. Step zero denotes direct input.")
    appendix.append("Correct decisions by rule tag, pooled over conditions and senders. " + "; ".join(
        f"{t}: F {v['F']}/{v['n']}, Q {v['Q']}/{v['n']}" for t,v in sorted(rules.items()))+".")
    return analysis, chart, appendix


def preview(directory, book, section):
    if not book["versions"] or section not in book["versions"][-1]["chapters"]:
        raise ValueError("请先选择已保存的章节。")
    version = book["versions"][-1]
    jobs = publication.linked_jobs(directory,version)
    figures = publication.charts(book,dict(version,enhancement={}),jobs)[1:]
    analysis, charts, appendix = [], [], []
    warning = ""
    cross_pilot = False
    folder = directory/"cross"/"pilot"
    if (folder/"results.json").is_file():
        try:
            if not (folder/"results.json").resolve().is_relative_to(directory.resolve()) or not folder.resolve().is_relative_to(directory.resolve()):
                raise ValueError()
            text, chart, details = cross_material(folder)
            cross_pilot = True
            analysis.append(text)
            charts.append(chart)
            appendix.extend(details)
        except (OSError, KeyError, IndexError, ValueError, TypeError, csv.Error):
            warning = "交叉实验明细缺失或校验失败，已跳过该实验。"
    for fig in figures:
        if fig["kind"] == "matrix":
            matrix = fig["series"]["counts"]
            recalls = [r[i]/sum(r) if sum(r) else None for i,r in enumerate(matrix)]
            labels = [label for label,v in zip(fig["labels"],recalls) if v is not None]
            values = [v for v in recalls if v is not None]
            charts.append(dict(kind="bars",title=fig["title"]+" recall",labels=labels,
                               series={"Recall":values},caption=fig["title"]+". Recall by observed reference class."))
            appendix.append(fig["title"]+". Correct predictions by class: " + ", ".join(
                f"{label} {row[i]}/{sum(row)}" for i,(label,row) in enumerate(zip(fig["labels"],matrix)))+".")
        else:
            labels = fig["labels"]
            values = next(iter(fig["series"].values()))
            charts.append(dict(kind="bars",title=fig["title"]+" shortfall",labels=labels,
                               series={"1 - score":[1-v for v in values]},
                               caption=fig["title"]+". Distance from unity for "+next(iter(fig["series"]))+"."))
            appendix.append(fig["caption"]+" " + " ".join(k+": "+", ".join(
                f"{label} {v:.3f}" for label,v in zip(labels,vals))+"." for k,vals in fig["series"].items()))
        metric = "recall" if fig["kind"]=="matrix" else next(iter(fig["series"]))
        analysis.append(f"{fig['title']}. The observed {metric} scores ranged from {min(values):.3f} "
                        f"({labels[values.index(min(values))]}) to {max(values):.3f} "
                        f"({labels[values.index(max(values))]}), a spread of {max(values)-min(values):.3f} "
                        "on a unit scale. This range describes the evaluated sample only.")
    if not appendix:
        appendix = ["Evidence locations by section at the time of enhancement. "
                    "Numbers below refer to cited sources in this manuscript."]
        for key,body in version["chapters"].items():
            refs = list(dict.fromkeys(re.findall(r"\[\d+\]",body)))
            if refs:
                appendix.append(key.replace("_"," ").title()+". "+" ".join(refs))
        if len(appendix)==1:
            appendix = []
    result = dict(evidence=[n for n in recommend(book,section) if f"kb/{section}/{n}" not in book["notes"]],
                  analysis="\n\n".join(analysis),charts=charts,
                  appendix="\n\n".join(appendix),warning=warning,cross_pilot=cross_pilot)
    result["digest"] = hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()
    return result


def apply(directory, book, payload, date):
    section = payload["section"]
    result = preview(directory,book,section)
    selected = payload["selected"]
    if payload.get("digest") != result["digest"] or not isinstance(selected,list) or not selected or any(
            k not in ("evidence","analysis","charts","appendix") or not result[k] for k in selected):
        raise ValueError("增强内容已变化或不可用，请刷新后重新预览。")
    if "evidence" in selected:
        for n in result["evidence"]:
            key = f"kb/{section}/{n}"
            if key in book["notes"]:
                continue
            book["notes"][key] = dict(origin="知识库证据",refs=[n],sections=[section],
                                      text=book["sources"][n]["excerpt"][:1000])
    version = book["versions"][-1]
    extra = dict(version.get("enhancement",{}))
    extra.update({k:result[k] for k in selected if k!="evidence"})
    if result["cross_pilot"] and any(k!="evidence" for k in selected):
        extra["cross_pilot"] = True
    if extra != version.get("enhancement",{}):
        book["versions"].append(dict(version, enhancement=extra, date=date, label="研究内容增强"))
    elif "evidence" not in selected:
        raise ValueError("当前版本已包含所选增强内容。")
