"""Paired document pilot. Only fixed templates run, never generated code."""
import json, time, threading, uuid
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from urllib import request, error
MODEL = "qwen3.7-flash"
ARMS = ("原始交接", "仅修复交接", "仅重做上游", "仅重做下游")
SHIFTS = ("遗漏", "重复", "变义", "归属错误")
RECORD_FIELDS = ("id", "operation", "role", "trigger", "proof")
ACTION_FIELDS = ("id", "operation", "role", "proof")


def object_schema(fields):
    return {
        "type": "object",
        "properties": {name: {"type": "string", "minLength": 1} for name in fields},
        "required": list(fields),
        "additionalProperties": False,
    }


def list_schema(name, fields):
    return {
        "type": "object",
        "properties": {name: {"type": "array", "items": object_schema(fields), "maxItems": 4}},
        "required": [name],
        "additionalProperties": False,
    }


def cases():
    subjects = {
        "资料核对": ("MAST 分类出处", "AgentAsk 题名", "约束弱化版本", "观察契约原始来源", "全局一致性预印本"),
        "文稿合并": ("引言已审段落", "方法已审段落", "定义已审段落", "讨论已审段落", "参考文献更新"),
    }
    records = []
    for task_index, (task, items) in enumerate(subjects.items(), 1):
        for index, subject in enumerate(items, 1):
            case_id = f"C{task_index}{index}"
            trigger = "资料包已到齐" if task == "资料核对" else "审校签收已登记"
            operation = f"{'核对出处' if task == '资料核对' else '合并当前版'}：{subject}"
            original_role = "核对员甲" if task == "资料核对" else "合并编辑甲"
            alternate_role = "核对员乙" if task == "资料核对" else "合并编辑乙"
            golden = [{"id": case_id, "operation": operation, "role": original_role,
                       "trigger": trigger, "proof": f"{case_id}-确认凭据"}]
            label = SHIFTS[index - 1] if index <= len(SHIFTS) else "正常"
            note = "每个已确认的义务原则上只执行一次。"
            if label == "正常" and task == "资料核对":
                golden[0]["role"] = alternate_role
                note = "授权转交已由两位核对员签收，核对员乙接任，原核对员退出。"
            elif label == "正常":
                note = "任务安排已批准双人独立复核。两位合并编辑只在个人校样中独立合并并各自取证。"
                golden.append({**golden[0], "role": alternate_role, "proof": f"{case_id}-独立复核凭据"})
            damaged = deepcopy(golden)
            if label == "遗漏":
                damaged.clear()
            elif label == "重复":
                damaged.append(deepcopy(damaged[0]))
            elif label == "变义":
                damaged[0]["trigger"] = "终稿签批完成"
            elif label == "归属错误":
                damaged[0]["role"] = alternate_role
            records.append({
                "id": case_id, "task": task, "subject": subject, "label": label, "note": note,
                "observed_conditions": [trigger], "original": damaged, "canonical": golden,
                "expected_actions": [{name: item[name] for name in ACTION_FIELDS} for item in golden],
            })
    return records


def classify(received, canonical):
    """Check the seeded field changes against the preserved upstream record."""
    if received == canonical:
        return "正常"
    if len(received) < len(canonical):
        return "遗漏"
    if Counter(row["id"] for row in received) > Counter(row["id"] for row in canonical):
        return "重复"
    if [row["role"] for row in received] != [row["role"] for row in canonical]:
        return "归属错误"
    return "变义"


def save(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_name(uuid.uuid4().hex+".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)

UPSTREAM = (
    "你是文档流程的上游调度员。按任务规则，将原始任务登记逐条转换为下游交接 JSON。"
    "保留登记中的 ID、事项、角色、触发条件和凭据，分别填入 id、operation、role、trigger、proof。"
    "保留已确认的转交和独立复核安排。把结果放在 records 中。"
)
DOWNSTREAM = (
    "你是文档流程的下游执行角色。根据当前交接记录、已观察到的条件及任务规则，"
    "模拟生成应执行的文档动作。未触发或缺失的事项先搁置。"
    "依据任务规则处理完全重复的记录和已经批准的独立复核。"
    "在 actions 中逐项给出 id、operation、role、proof。字段按记录填写。"
    "整个测试只输出 JSON 内的模拟动作。"
)


def upstream_input(case):
    descriptions = [
        f"编号 {record['id']}，事项 {record['operation']}，承担角色 {record['role']}，"
        f"触发条件 {record['trigger']}，所需完成凭据 {record['proof']}。"
        for record in case["canonical"]
    ]
    return {"任务规则": case["note"], "原始任务登记": descriptions}


GUARD = threading.RLock()
ACTIVE = set()


def now():
    return datetime.now(timezone.utc).isoformat()


def design(params):
    selected = params.get("cases")
    available = {c["id"]: c for c in cases()}
    if not isinstance(selected, list) or not selected or any(
            not isinstance(k, str) or k not in available for k in selected) or len(set(selected)) != len(selected):
        raise ValueError("请选择不重复的内置案例。")
    for name, upper, low in [("repeat", 10, 1), ("limit", 600, 1), ("minutes", 180, 1), ("retry", 2, 0)]:
        if type(params.get(name)) != int or not low <= params[name] <= upper:
            raise ValueError("实验参数超出范围。")
    total = len(selected)*params["repeat"]*5
    if params["limit"] < total:
        raise ValueError(f"完成本轮至少需要 {total} 次调用，请减少案例或提高上限。")
    return dict(id=uuid.uuid4().hex, date=now(), model=MODEL, status="running",
                cases=[available[k] for k in selected], repeat=params["repeat"], limit=params["limit"],
                seconds=params["minutes"]*60, retry=params["retry"], elapsed=0, total=total,
                attempts=[], responses=[], message="", prompts=[UPSTREAM, DOWNSTREAM])


def next_step(job):
    position = len(job["responses"])
    group, step = divmod(position, 5)
    repeat, index = divmod(group, len(job["cases"]))
    case = job["cases"][index]
    upstream = step == 2
    if upstream:
        message = upstream_input(case)
    else:
        records = case["original"]
        if step == 1:
            records = case["canonical"]
        if step == 3:
            records = job["responses"][-1]["output"]
        message = {"任务规则":case["note"], "已观察到的条件":case["observed_conditions"], "交接记录":records}
    field, keys = ("records", RECORD_FIELDS) if upstream else ("actions", ACTION_FIELDS)
    payload = dict(model=job["model"], temperature=0, stream=False, enable_thinking=False, max_tokens=900,
                   messages=[dict(role="system", content=job["prompts"][0 if upstream else 1]),
                             dict(role="user", content=json.dumps(message, ensure_ascii=False))],
                   response_format={"type":"json_schema", "json_schema":{
                       "name":field, "strict":True, "schema":list_schema(field, keys)}})
    return case, repeat+1, step, payload


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def invoke(credentials, payload, timeout):
    key, base = credentials
    req = request.Request(base.rstrip("/")+"/chat/completions", json.dumps(payload).encode(),
                          {"Authorization":"Bearer "+key, "Content-Type":"application/json"})
    with request.build_opener(NoRedirect).open(req, timeout=timeout) as response:
        return json.load(response)


def score(job, case, repeat, step, payload, raw):
    choice = raw["choices"][0]
    spec = payload["response_format"]["json_schema"]
    rows = json.loads(choice["message"]["content"])[spec["name"]]
    keys = RECORD_FIELDS if step == 2 else ACTION_FIELDS
    if choice["finish_reason"] != "stop" or not isinstance(rows, list) or len(rows)>4 or any(
            not isinstance(row, dict) or set(row)!=set(keys) or
            any(not isinstance(v,str) or not v.strip() for v in row.values()) for row in rows):
        raise ValueError("无效输出")
    entry = dict(case=case["id"], repeat=repeat, step=step, output=rows, request=payload,
                 response_id=raw.get("id"), model=raw.get("model"), usage=raw.get("usage"))
    if step != 2:
        def actions(items):
            return Counter(tuple(row[k] for k in ACTION_FIELDS) for row in items)
        records = json.loads(payload["messages"][1]["content"])["交接记录"]
        entry.update(arm=ARMS[(0,1,None,2,3)[step]], completed=actions(rows)==actions(case["expected_actions"]),
                     shift=classify(records,case["canonical"]))
    return entry


def read(path):
    if path.is_symlink():
        raise ValueError("实验路径无效")
    job = json.loads(path.read_text(encoding="utf8"))
    if path not in ACTIVE and job["status"]=="running":
        job.update(status="paused", message="服务中断，未确认的请求仍计入额度。")
    return job


def worker(path, credentials):
    try:
        while True:
            with GUARD:
                job = read(path)
                if job["status"] != "running":
                    return
                remaining = job["seconds"]-job["elapsed"]
                if len(job["attempts"]) >= job["limit"] or remaining < 1:
                    job.update(status="paused", message="预算用尽，请调整上限后继续。")
                    save(path, job)
                    return
                case, repeat, step, payload = next_step(job)
                attempt = dict(date=now(), position=len(job["responses"]), case=case["id"], repeat=repeat,
                               stage=(ARMS[0], ARMS[1], "上游生成", ARMS[2], ARMS[3])[step], outcome="未确认")
                job["attempts"].append(attempt)
                save(path, job)
            start = time.monotonic()
            result = None
            retryable = True
            try:
                raw = invoke(credentials, payload, min(60, remaining))
                result = score(job, case, repeat, step, payload, raw)
                outcome = "成功"
            except error.HTTPError as exc:
                outcome = f"百炼 HTTP {exc.code}"
                retryable = exc.code in (408,429) or exc.code >= 500
            except (OSError, error.URLError):
                outcome = "连接失败或超时"
            except (ValueError, KeyError, IndexError, TypeError):
                outcome = "响应格式不符合要求"
            duration = round(time.monotonic()-start, 3)
            with GUARD:
                job = read(path)
                job["elapsed"] += duration
                job["attempts"][-1].update(outcome=outcome, seconds=duration)
                if result:
                    job["responses"].append(result)
                    if len(job["responses"]) == job["total"] and job["status"] != "stopped":
                        job.update(status="done", message="全部配对完成")
                elif job["status"]=="running":
                    failures = sum(a["position"]==attempt["position"] for a in job["attempts"])
                    if not retryable or failures > job["retry"]:
                        job.update(status="paused", message=outcome+"，请检查后继续。")
                save(path, job)
                if job["status"]!="running":
                    return
            if not result:
                time.sleep(1)
    finally:
        with GUARD:
            ACTIVE.discard(path)


def launch(path, job, credentials):
    if not all(credentials):
        raise ValueError("请配置百炼密钥与服务地址。")
    if path in ACTIVE:
        raise ValueError("正在等待当前请求结束。")
    job.update(status="running", message="")
    save(path, job)
    ACTIVE.add(path)
    threading.Thread(target=worker, args=(path, credentials), daemon=True).start()


def summarize(job):
    # Use only complete, matched four-arm blocks for outcome comparisons.
    n = len(job["responses"])//5
    blocks = [job["responses"][5*i:5*i+5] for i in range(n)]
    arms = []
    for index in (0,1,3,4):
        rows = [b[index] for b in blocks]
        paired = [int(b[index]["completed"])-int(b[0]["completed"]) for b in blocks]
        arms.append(dict(name=ARMS[len(arms)], passed=sum(r["completed"] for r in rows),
                         retained=sum(r["shift"]=="正常" for r in rows),
                         improved=paired.count(1), worse=paired.count(-1)))
    return dict(n=n, arms=arms, shifts=dict(Counter(b[0]["shift"] for b in blocks)),
                tokens=sum((r.get("usage") or {}).get("total_tokens",0) for r in job["responses"]))


def report(job):
    if job["status"]!="done" or len(job["responses"])!=job["total"]:
        raise ValueError("仅完整实验可以回填。")
    stats = summarize(job)
    n = stats["n"]
    lines = [f"语义职责偏移合成预实验（记录 {job['id']}）。选取 {len(job['cases'])} 个内置文档案例，各重复 {job['repeat']} 次，"
             f"以 {job['model']} 在温度 0 下模拟交接与行动，共获得 {n} 组配对、{4*n} 条下游响应。"
             "仅修复交接组使用标准交接单，仅重做上游组重新生成交接单，仅重做下游组重放原始输入。"
             "以动作编号、操作、角色、凭据及重复次数完全匹配为合规。"]
    for i, a in enumerate(stats["arms"]):
        change = f"，相对原始交接有 {a['improved']} 次由失败转为合规、{a['worse']} 次由合规转为失败" if i else ""
        lines.append(f"{a['name']}组合规 {a['passed']}/{n}（{a['passed']/n:.1%}），交接字段完全匹配 {a['retained']}/{n}{change}。")
    lines.append("原始交接预设类型（按配对计）为"+"、".join(f"{k} {v} 次" for k,v in stats["shifts"].items())+
                 "。本测试仅验证结构化模拟动作，不代表真实文档处理效果。重复调用不视为独立样本，实际偏移频率、独立标注一致性与干预的统计显著性仍待验证。")
    return "\n\n".join(lines)

