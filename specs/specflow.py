"""仓库规格的离线辅助工具。仅组装数据和建立记录，不执行任务。"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SECTIONS = {
    "概述": "overview", "UI 设计": "ui-design", "背景": "background", "目标": "goals",
    "非目标": "non-goals", "设计": "design", "交付物": "deliverables", "参考资料": "references",
}
TABLES = {
    "规则": "ID 级别 内容",
    "需求": "ID 优先级 描述",
    "验收标准": "ID 关联需求 方式 通过条件",
    "Flow": "ID 类型 名称 验收 执行指令 产物",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value)


def ids(values, label):
    require(values and all(valid_id(v) for v in values), f"{label} 缺少条目或 ID 非法")
    require(len(values) == len(set(values)), f"{label} ID 重复")
    return set(values)


def refs(raw, targets, label):
    values = [v.strip() for v in raw.split(",")]
    missing = ids(values, label) - targets
    require(not missing, f"{label} 引用不存在 {sorted(missing)}")
    return values


def table(body, name):
    rows = []
    for line in body.splitlines():
        require(line.startswith("|") and line.endswith("|"), f"{name} 表格行格式错误")
        cells = [v.strip() for v in line[1:-1].split("|")]
        require(len(cells) == len(TABLES[name].split()) and all(cells), f"{name} 列数错误或空值")
        rows.append(cells)
    require(len(rows) >= 3 and rows[0] == TABLES[name].split(), f"{name} 缺行或表头错误")
    require(all(re.fullmatch(r":?-{3,}:?", v) for v in rows[1]), f"{name} 表头分隔错误")
    ids([r[0] for r in rows[2:]], name)
    return rows[2:]


def fields(obj, expected, path):
    require(isinstance(obj, dict), f"{path} 必须是对象")
    for key in sorted(set(obj) - set(expected)):
        raise ValueError(f"{path}/{key} 未知字段")
    for key in sorted(set(expected) - set(obj)):
        raise ValueError(f"{path}/{key} 缺少字段")


def validate_index(index):
    fields(index, ("project", "specs"), "project.json")
    project = index["project"]
    fields(project, ("id", "name", "rules"), "/project")
    require(isinstance(project["rules"], list), "/project/rules 必须是数组")
    for i, rule in enumerate(project["rules"]):
        fields(rule, ("id", "level", "text"), f"/project/rules/{i}")
    require(isinstance(index["specs"], list), "/specs 必须是数组")
    for i, meta in enumerate(index["specs"]):
        fields(meta, ("id", "version", "prerequisites"), f"/specs/{i}")


def check_rules(rules):
    if rules:
        ids([r["id"] for r in rules], "规则")
    for rule in rules:
        require(rule["level"] in ("MUST", "ASK", "PREFER")
                and isinstance(rule["text"], str) and rule["text"].strip(), "规则无效")


def markdown_blocks(raw):
    """Split only on real level-two headings, preserving fenced source text."""
    header, blocks, current = [], {}, None
    closing = None
    text_start = None
    wireframe = False
    for line in raw.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if closing:
            if closing.fullmatch(body):
                if text_start is not None:
                    wireframe |= any(v.strip() for v in blocks[current][text_start:])
                closing, text_start = None, None
        elif body.startswith("## "):
            current = body[3:].strip()
            require(current not in blocks, f"二级标题重复 {current}")
            blocks[current] = []
            continue
        else:
            opening = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", body)
            if opening:
                fence, language = opening.groups()
                closing = re.compile(r" {0,3}" + re.escape(fence) + re.escape(fence[0]) + r"*[ \t]*")
                if current == "UI 设计" and language.strip() == "text":
                    text_start = len(blocks[current]) + 1
        (header if current is None else blocks[current]).append(line)

    require(closing is None, "代码围栏没有关闭")
    required = (set(SECTIONS) - {"UI 设计"}) | set(TABLES)
    require(set(blocks) - {"UI 设计"} == required, "二级标题缺失或未知")
    require("UI 设计" not in blocks or wireframe, "UI 设计缺少非空 text 线框")
    content = {k: "".join(lines).strip("\r\n") for k, lines in blocks.items()}
    require(all(v.strip() for v in content.values()), "二级标题正文不能为空")
    return "".join(header), content


def parse_spec(meta):
    raw = read(meta["id"] + ".md")
    header, blocks = markdown_blocks(raw)
    prefix = "# " + meta["id"] + " "
    title = header.strip()[len(prefix):].strip()
    require(header.startswith(prefix) and title and "\n" not in title, "标题无效")
    sections = [dict(id=SECTIONS[k], title=k, markdown=v) for k, v in blocks.items() if k in SECTIONS]
    rules = [dict(id=i, level=l, text=t) for i, l, t in table(blocks["规则"], "规则")]
    check_rules(rules)
    requirements = []
    for i, priority, text in table(blocks["需求"], "需求"):
        require(priority in ("MUST", "SHOULD", "COULD"), f"{i} 优先级无效")
        requirements.append(dict(id=i, priority=priority, text=text))
    req_ids = {r["id"] for r in requirements}
    criteria = {}
    for i, links, method, text in table(blocks["验收标准"], "验收标准"):
        require(method in ("TEST", "INSPECT", "MANUAL"), f"{i} 验收方式无效")
        criteria[i] = dict(id=i, requirementIds=refs(links, req_ids, i), method=method, text=text)
    uncovered = req_ids - {r for c in criteria.values() for r in c["requirementIds"]}
    require(not uncovered, f"缺少验收的需求 {sorted(uncovered)}")

    steps, assigned = [], set()
    for i, kind, label, links, instructions, output in table(blocks["Flow"], "Flow"):
        require(kind in ("EXECUTION", "VALIDATION", "APPROVAL"), f"{i} 类型无效")
        checks = refs(links, set(criteria), i)
        for key in checks:
            require(key not in assigned, f"{key} 被多步重复验收")
            require((kind == "APPROVAL") == (criteria[key]["method"] == "MANUAL"),
                    f"{i} 与 {key} 人工验收类型不匹配")
            assigned.add(key)
        linked = dict.fromkeys(r for key in checks for r in criteria[key]["requirementIds"])
        steps.append(dict(id=i, type=kind, title=label, dependsOn=[steps[-1]["id"]] if steps else [],
                          instructions=instructions, deliverables=output, requirementIds=list(linked),
                          acceptanceIds=checks, rules=[]))
    require(assigned == set(criteria), f"尚未分配到步骤 {sorted(set(criteria) - assigned)}")
    return dict(id=meta["id"], version=meta["version"], prerequisites=meta["prerequisites"],
                title=title, sections=sections, rules=rules, requirements=requirements,
                acceptanceCriteria=list(criteria.values()), flow=dict(steps=steps))


def architecture_records():
    index = read("adr/README.md")
    template = read("adr/TEMPLATE.md")
    require(index.strip() and template.strip(), "缺少 ADR 索引或模板")
    records = {}
    for path in sorted((ROOT / "adr").glob("*.md")):
        if path.name in ("README.md", "TEMPLATE.md"):
            continue
        match = re.fullmatch(r"(\d{4,})-[a-z0-9-]+\.md", path.name)
        require(match, f"ADR 文件名无效 {path.name}")
        number = int(match[1])
        require(number > 0 and number not in records, f"ADR 编号重复或无效 {number}")
        body = read(path)
        require(body.startswith(f"# ADR-{match[1]} "), f"{path.name} 标题编号不符")
        status = re.search(r"^- 状态：(proposed|accepted|superseded)$", body, re.M)
        require(status and f"]({path.name}) | {status[1]} |" in index,
                f"{path.name} 状态无效或没有同步索引")
        for heading in ("决定", "背景", "备选方案与取舍", "后果", "信心与复审条件"):
            section = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", body, re.M | re.S)
            require(section and section[1].strip(), f"{path.name} 缺少 {heading}")
        if status[1] != "proposed":
            require(re.search(r"^- 采纳依据：(?!待定|无)\S", body, re.M),
                    f"{path.name} 缺少采纳依据")
        records[number] = (path.name, body, status[1])
    by_name = {name: (number, body, status) for number, (name, body, status) in records.items()}
    listed = re.findall(r"\]\((\d[\w-]*\.md)\)", index)
    require(records and sorted(listed) == sorted(by_name), "ADR 索引与文件清单不一致")
    for name, (number, body, status) in by_name.items():
        if status == "superseded":
            link = re.search(r"^- 被取代：\[.+?\]\(([^)]+)\)", body, re.M)
            require(link and link[1] in by_name, f"{name} 缺少有效替代链接")
            newer, replacement, state = by_name[link[1]]
            require(newer > number and state != "proposed"
                    and any(line.startswith("- 取代：") and f"]({name})" in line
                            for line in replacement.splitlines()), f"{name} 替代关系未生效或缺少回链")
    return [dict(name="adr/README.md", content=index), dict(name="adr/TEMPLATE.md", content=template),
            *[dict(name="adr/" + name, content=body) for name, body, _ in records.values()]]


def bundle():
    index = json.loads(read("project.json"))
    validate_index(index)
    project = index["project"]
    require(valid_id(project["id"]) and isinstance(project["name"], str) and project["name"].strip(), "项目无效")
    check_rules(project["rules"])
    project["context"] = read("PROJECT.md")
    design = read("DATABASE.md")
    require(design.strip(), "数据库设计文档不能为空")
    project["databaseDesign"] = dict(title="SpecFlow 数据库表设计", engine="H2 2.x", markdown=design)
    project["references"] = [dict(name=n, content=read(n)) for n in ("FORMAT.md", "CONTRACT.md", "AGENT.md", "UI.md")]
    for ref in project["references"]:
        require(ref["content"].strip(), f"{ref['name']} 不能为空")
    project["references"].extend(architecture_records())
    all_ids = ids([m["id"] for m in index["specs"]], "任务")
    require(all_ids == {p.stem for p in ROOT.glob("SF-*.md")}, "任务索引与源文件不一致")
    specs, seen = [], set()
    for meta in index["specs"]:
        key, deps = meta["id"], meta["prerequisites"]
        require(type(meta["version"]) is int and meta["version"] > 0, f"{key} 版本号无效")
        require(isinstance(deps, list) and all(map(valid_id, deps))
                and len(set(deps)) == len(deps) and set(deps) <= seen,
                f"{key} 前置任务缺失、重复、成环或顺序错误")
        try:
            specs.append(parse_spec(meta))
        except ValueError as exc:
            raise ValueError(f"{key} {exc}") from exc
        seen.add(key)
    # Source order already places prerequisites first. Canonicalize sibling order for export.
    levels = {}
    for spec in specs:
        levels[spec["id"]] = 1 + max((levels[d] for d in spec["prerequisites"]), default=-1)
    specs.sort(key=lambda spec: (levels[spec["id"]], spec["id"]))
    return dict(format="specflow.bundle/v1", project=project, specs=specs)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)


def start(context, run_id):
    spec = context["spec"]
    require(valid_id(run_id), "执行 ID 只允许英文、数字、短横线、下划线，以字母或数字开头，最多 64 字符")
    steps = spec["flow"]["steps"]
    items = [f"- [ ] {s['id']} / {a}" for s in steps for a in s["acceptanceIds"]]
    label = f"{spec['id']} v{spec['version']} {spec['title']}"
    record = (read("RUN.md").replace("{{run}}", run_id).replace("{{spec}}", label)
              .replace("{{first}}", steps[0]["id"]).replace("{{checklist}}", "\n".join(items)))
    target = ROOT / "runs" / spec["id"] / run_id
    try:
        target.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ValueError(f"执行目录已经存在，请读取 {target} 中的记录继续，或为另一次执行选择新 ID") from None
    (target / "context.json").write_text(dump(context) + "\n", encoding="utf-8")
    (target / "run.md").write_text(record, encoding="utf-8")
    print(f"已建立记录 {target}。尚未执行。请先核对前置任务和工作区。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="检查来源和引用")
    commands.add_parser("bundle", help="输出整个项目的 JSON 包")
    for name in ("context", "start"):
        cmd = commands.add_parser(name)
        cmd.add_argument("spec_id")
        if name == "start":
            cmd.add_argument("run_id")
    args = parser.parse_args()
    data = bundle()
    if args.command == "check":
        project = data["project"]
        count = sum(bool(re.match(r"adr/\d", ref["name"])) for ref in project["references"])
        print(f"数据库设计：{project['databaseDesign']['title']}  ADR：{count} 份")
        for spec in data["specs"]:
            print(f"{spec['id']} v{spec['version']}  {len(spec['requirements'])} 需求  "
                  f"{len(spec['acceptanceCriteria'])} 验收  {len(spec['flow']['steps'])} 步  {spec['title']}")
    elif args.command == "bundle":
        print(dump(data))
    else:
        spec = next((s for s in data["specs"] if s["id"] == args.spec_id), None)
        require(spec is not None, f"未找到 {args.spec_id}")
        context = dict(format="specflow.context/v1", project=data["project"], spec=spec)
        if args.command == "context":
            print(dump(context))
        else:
            start(context, args.run_id)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"规格处理失败：{exc}") from None
