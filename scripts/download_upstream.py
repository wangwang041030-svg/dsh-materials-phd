"""
下载上游教师名录（cn-university-ai-labs，MIT 许可）。

上游仓库：https://github.com/lmliheng/cn-university-ai-labs
数据快照：见 data/meta.json 的 generated_at

用法：
    python scripts/download_upstream.py [输出目录]

默认写到临时目录，由 build_faculty_db.py 读取后合并清洗。
"""

import json
import ssl
import sys
import urllib.request
from pathlib import Path

RAW = "https://raw.githubusercontent.com/lmliheng/cn-university-ai-labs/main/data/{name}"
FILES = ["faculty.json", "meta.json"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"F:\桌面\Education\工作\_work\phd")
    out.mkdir(parents=True, exist_ok=True)

    for name in FILES:
        url = RAW.format(name=name)
        print(f"下载 {url}")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120, context=CTX) as r:
            data = r.read()
        p = out / name
        p.write_bytes(data)
        print(f"  -> {p} ({len(data)/1024:.0f} KB)")

    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    fac = json.loads((out / "faculty.json").read_text(encoding="utf-8"))
    print(f"\n快照时间：{meta.get('generated_at')}")
    print(f"记录数：{len(fac)}（meta 自称 {meta.get('faculty_count')}）")
    print(f"高校数：{len({x.get('university') for x in fac})}")


if __name__ == "__main__":
    main()
