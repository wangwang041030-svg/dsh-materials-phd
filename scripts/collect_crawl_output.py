"""
把 scripts/output/*.json（爬虫产物）转换成 gap_faculty.json 格式，
供 build_faculty_db.py 合并清洗。

规则：
- 只取 status == ok 的院系
- 姓名、职称、方向、详情链接原样搬运
- city / tags 从 data/schools.json 补（有就补，没有留空）
- 不采集邮箱电话；若 direction 里残留，交给 build_faculty_db 的清洗层剔除

用法：
    python scripts/collect_crawl_output.py
"""

import glob
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
OUTDIR = HERE / "output"
OUT = HERE / "gap_faculty.json"
SCHOOLS = PKG / "data" / "schools.json"

PII = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}|1[3-9]\d{9}")


def load_school_meta():
    """从 schools.json 建 学校名 -> (city, tags) 映射。"""
    meta = {}
    if not SCHOOLS.exists():
        return meta
    try:
        d = json.loads(SCHOOLS.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return meta
    for s in d.get("schools", []):
        tier = s.get("tier", "")
        tags = []
        if tier in ("顶尖", "华五", "C9", "985强校", "985"):
            tags.append("985")
        if tier in ("顶尖", "华五", "C9", "985强校", "985", "211"):
            tags.append("211")
        tags.append("双一流")
        meta[s["name"]] = (s.get("city", ""), tags)
    return meta


def main():
    files = sorted(glob.glob(str(OUTDIR / "*.json")))
    meta = load_school_meta()

    out = []
    skipped = {}
    for p in files:
        rec = json.loads(Path(p).read_text(encoding="utf-8"))
        st = rec.get("status")
        if st != "ok":
            skipped[st] = skipped.get(st, 0) + 1
            continue
        uni = rec["university"]
        dept = rec["department"]
        city, tags = meta.get(uni, ("", []))
        for t in rec.get("teachers", []):
            name = t.get("name", "")
            if not name:
                continue
            direction = t.get("direction") or ""
            title = t.get("title") or ""
            # 联系方式一行都不留
            if PII.search(direction):
                direction = PII.sub("", direction).strip(" ，,、;；")
            if PII.search(title):
                title = PII.sub("", title).strip()
            out.append({
                "university": uni,
                "city": city,
                "tags": tags,
                "school": dept,
                "name": name,
                "title": title,
                "rank": "",
                "direction": direction,
                "orcid": "",
                "source": t.get("detail") or rec.get("url") or "",
                "note": f"爬虫采集，入口={rec.get('entry') or '-'}",
                "id": "",
            })

    for i, r in enumerate(out, 1):
        r["id"] = f"C{i:05d}"

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    unis = sorted({r["university"] for r in out})
    print(f"转换 {len(out)} 条，覆盖 {len(unis)} 所学校")
    print(f"跳过院系状态: {skipped}")
    print(f"写入 {OUT}")


if __name__ == "__main__":
    main()
