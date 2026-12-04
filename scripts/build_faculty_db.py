"""
把上游教师名录与本次补抓的缺口院系合并，清洗后写入插件数据目录。

清洗原则：
- 研究方向字段常混入教学、兼职、履历、成果 —— 只保留方向性表述，其余剔除；
  清洗后为空就留空，不用别的内容凑。
- 职称原文 title 保留（各校体系不同），rank 只做粗归一。
- **不把所有记录当成招生导师**：按职称与是否标明博导/硕导给出 supervisor 判断，
  分 high / medium / low / unknown 四档，并写清依据。

不写：招生名额、是否今年招人。这两项只能查当年简章。
"""

import json
import re
import unicodedata
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
UPSTREAM = Path(r"F:\桌面\Education\工作\_work\phd\faculty.json")
GAP = Path(__file__).with_name("gap_faculty.json")
OUT = PLUGIN / "data" / "faculty.json"
META = PLUGIN / "data" / "faculty-meta.json"

WS = re.compile(r"[\s\u3000\u00a0]+")

# 方向字段里出现就算污染的片段（教学、行政、兼职、履历、成果、联系方式）
DIRT = [
    "学术兼职", "社会兼职", "学术任职", "兼任", "委员", "理事", "会员", "学会",
    "讲授", "授课", "实验课", "教学", "教改", "教材", "培养方案", "课程",
    "招生", "办公", "电话", "邮箱", "地址", "邮编", "传真",
    "教育经历", "工作经历", "学习经历", "研究概况", "个人简介", "简介",
    "奖励", "荣誉", "获奖", "成果", "论文", "专利", "项目", "基金",
    "指导学生", "博士后招聘", "招聘", "基本情况", "教学科研", "教学研究",
    "发明专利", "代表性论文", "返回顶部",
]

# 方向里常见的动词性尾巴，截断用
TAIL_STOP = ["研究情况", "研究内容", "研究兴趣包括", "已在", "发表", "获", "主持",
             "承担", "参与", "入选", "担任", "兼任", "毕业", "获得"]

SUPERVISOR_HIGH = ("博士生导师", "硕士生导师", "博导", "硕导")
NON_SUPERVISOR = ("工程师", "实验师", "助教", "行政", "秘书", "辅导员", "研究员助理")

RANK_BY_TITLE = [
    ("助理教授", ("助理教授", "准聘助理教授")),
    ("副研究员", ("副研究员", "特聘副研究员")),
    ("副教授", ("副教授", "准聘副教授", "长聘副教授", "特聘副教授")),
    ("研究员", ("研究员", "特聘研究员")),
    ("教授", ("教授", "特聘教授", "长聘教授", "讲席教授")),
    ("讲师", ("讲师",)),
    ("助理研究员", ("助理研究员",)),
    ("助教", ("助教",)),
]


def clean_direction(raw):
    """只保留方向性表述。清洗后为空则返回空串。"""
    if not raw:
        return ""
    s = unicodedata.normalize("NFKC", str(raw))
    s = WS.sub(" ", s).strip()

    # 逐段切，按标点或分号断句，过滤掉含污染词的段
    pieces = re.split(r"[；;。\n]|(?<=\S)\s{2,}", s)
    keep = []
    for p in pieces:
        p = p.strip(" ，,、；;。:：")
        if len(p) < 3:
            continue
        if any(d in p for d in DIRT):
            # 段内有污染词，尝试只截前半
            cut = min((p.find(d) for d in DIRT if d in p), default=-1)
            if cut > 6:
                p = p[:cut].strip(" ，,、；;。:：")
            else:
                continue
        for t in TAIL_STOP:
            j = p.find(t)
            if 6 < j < len(p):
                p = p[:j].strip(" ，,、；;。:：")
        if len(p) >= 3:
            keep.append(p)
        if sum(len(k) for k in keep) > 150:
            break

    out = "；".join(keep)[:180]
    return out


def norm_rank(title, given):
    """优先用页面给的 rank，没有就从 title 原文推。"""
    if given:
        return given
    t = title or ""
    for rank, keys in RANK_BY_TITLE:
        if any(k in t for k in keys):
            return rank
    if "工程师" in t or "实验师" in t:
        return "其他"
    return ""


def supervisor_of(title, rank, direction):
    """
    判断这条记录有多大概率是招生导师。
    依据只有职称原文与方向字段，不臆断。
    """
    t = title or ""
    if any(k in t for k in SUPERVISOR_HIGH):
        return "high", "职称原文标明博导/硕导"
    if any(k in t for k in NON_SUPERVISOR):
        return "low", "职称属工程/实验/辅助岗，通常不招研究生"
    if rank in ("教授", "研究员"):
        return "high", "正高职称，多数可招博士/硕士，需查当年简章确认"
    if rank in ("副教授", "副研究员", "助理教授"):
        return "medium", "副高/助理教授，多数可招硕士，是否招博士看学院规定"
    if rank == "讲师":
        return "low", "讲师，独立招生资格因校而异，需核实"
    if rank == "助理研究员":
        return "low", "助理研究员，多为课题组成员，一般不独立招生"
    if not t and direction:
        return "unknown", "职称缺失，仅有研究方向，无法判断"
    return "unknown", "职称信息不足，需到官网核实"


def subject_of(school):
    """按院系名归一学科，便于按方向筛。"""
    s = school or ""
    table = [
        ("材料", ("材料", "金属", "无机", "高分子", "陶瓷", "冶金", "粉末", "复合材料")),
        ("机械", ("机械", "机电", "车辆", "动力工程", "精密仪器")),
        ("计算机", ("计算机", "软件", "网络空间安全", "信息安全")),
        ("人工智能", ("人工智能", "智能", "自动化", "控制")),
        ("电子", ("电子", "通信", "信息与通信", "微电子", "集成电路", "光电")),
        ("数学", ("数学", "统计", "计算科学")),
        ("物理", ("物理", "天文")),
        ("化学", ("化学", "化工")),
        ("能源", ("能源", "电气", "核")),
        ("地球科学", ("地球", "地质", "测绘", "环境")),
    ]
    for name, keys in table:
        if any(k in s for k in keys):
            return name
    return "其他"


def normalize(rec, origin):
    title = WS.sub("", rec.get("title") or "")
    rank = norm_rank(title, rec.get("rank") or "")
    direction = clean_direction(rec.get("direction"))
    sup, why = supervisor_of(title, rank, direction)
    return {
        "id": rec.get("id", ""),
        "university": rec.get("university", ""),
        "city": rec.get("city", ""),
        "tags": rec.get("tags") or [],
        "school": rec.get("school", ""),
        "subject": subject_of(rec.get("school", "")),
        "name": rec.get("name", ""),
        "title": title,
        "rank": rank,
        "direction": direction,
        "supervisor": sup,
        "supervisorBasis": why,
        "orcid": rec.get("orcid") or "",
        "source": rec.get("source", ""),
        "origin": origin,
        "note": rec.get("note", ""),
    }


def main():
    if not UPSTREAM.exists():
        raise SystemExit(f"缺少上游数据：{UPSTREAM}\n先运行 download_upstream.py")

    up = json.load(open(UPSTREAM, encoding="utf-8"))
    gap = json.load(open(GAP, encoding="utf-8")) if GAP.exists() else []

    merged = []
    seen = set()
    for r in up:
        n = normalize(r, "cn-university-ai-labs")
        k = (n["university"], n["name"], n["school"])
        if k in seen:
            continue
        seen.add(k)
        merged.append(n)
    added = 0
    for r in gap:
        n = normalize(r, "local-crawl")
        k = (n["university"], n["name"], n["school"])
        if k in seen:
            continue
        seen.add(k)
        merged.append(n)
        added += 1

    OUT.write_text(json.dumps(merged, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 统计
    by_uni = {}
    by_subj = {}
    sup_count = {}
    with_dir = 0
    for r in merged:
        by_uni[r["university"]] = by_uni.get(r["university"], 0) + 1
        by_subj[r["subject"]] = by_subj.get(r["subject"], 0) + 1
        sup_count[r["supervisor"]] = sup_count.get(r["supervisor"], 0) + 1
        if r["direction"]:
            with_dir += 1

    meta = {
        "count": len(merged),
        "fromUpstream": len(merged) - added,
        "fromLocalCrawl": added,
        "universities": len(by_uni),
        "withDirection": with_dir,
        "withDirectionPct": round(with_dir / max(len(merged), 1) * 100, 1),
        "supervisor": sup_count,
        "bySubject": dict(sorted(by_subj.items(), key=lambda kv: -kv[1])),
        "byUniversity": dict(sorted(by_uni.items(), key=lambda kv: -kv[1])),
        "upstream": {
            "repo": "https://github.com/lmliheng/cn-university-ai-labs",
            "snapshot": "2026-10-06",
            "license": "MIT",
        },
        "caveats": [
            "这是教师名录，不是招生目录。supervisor 只是按职称推断的可能性，不能替代当年简章。",
            "研究方向为官网原文摘录后清洗，清洗后为空表示原文没有或含过多非方向内容，未填补。",
            "上游数据未覆盖的院系由本地爬取补充（origin=local-crawl），字段质量参差，已在 note 标注。",
            "不包含：招生名额、是否今年招生、录取分数、报录比。这些必须查当年官方文件。",
        ],
    }
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"合并 {len(merged)} 条（上游 {len(merged)-added} + 补充 {added}）")
    print(f"覆盖 {len(by_uni)} 所高校，有方向 {with_dir} 条（{meta['withDirectionPct']}%）")
    print("导师判断分布:", sup_count)
    print("\n按学科:")
    for k, v in meta["bySubject"].items():
        print(f"  {k}: {v}")
    print(f"\n写入 {OUT} ({OUT.stat().st_size/1024/1024:.2f} MB)")


if __name__ == "__main__":
    main()
