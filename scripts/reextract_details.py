"""
只重新提取详情页的职称与研究方向，不重抓列表页。

用途：优化了 pick_title / pick_direction 之后，无需重跑整个爬虫，
      只需对已有 output/*.json 里记录的 detail 链接重新取一次。

用法：
    python scripts/reextract_details.py
"""

import glob
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crawl_materials import fetch, pick_title, pick_direction, text_lines  # noqa: E402

OUTDIR = Path(__file__).resolve().parent / "output"
SLEEP = 0.4


def main():
    files = sorted(glob.glob(str(OUTDIR / "*.json")))
    print(f"待处理 {len(files)} 个院系文件")

    total_u = total_d = 0
    for idx, p in enumerate(files, 1):
        rec = json.loads(Path(p).read_text(encoding="utf-8"))
        if rec.get("status") != "ok":
            continue
        ts = rec.get("teachers") or []
        if not ts:
            continue
        print(f"[{idx}/{len(files)}] {rec['university']}/{rec['department']} ({len(ts)}人)", flush=True)

        u = d = 0
        for t in ts:
            url = t.get("detail") or ""
            if not url.startswith("http"):
                continue
            html, _ = fetch(url)
            if not html:
                continue
            lines = text_lines(html)
            title = pick_title(lines, t["name"])
            direction = pick_direction(html)
            if title and not t.get("title"):
                t["title"] = title
                u += 1
            if direction and not t.get("direction"):
                t["direction"] = direction
                d += 1
            time.sleep(SLEEP)

        total_u += u
        total_d += d
        Path(p).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"    +职称 {u}  +方向 {d}", flush=True)

    print(f"\n补充职称 {total_u} 条，补充方向 {total_d} 条")


if __name__ == "__main__":
    main()
