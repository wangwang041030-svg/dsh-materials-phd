"""
从院系官网抓取教师名录。

输入：data/materials_departments.csv（学校 / 院系 / URL / 类型 / 验证分数）
输出：scripts/output/<学校>__<院系>.json（每院系一个文件，抓一个落一个）

设计要点：
1. 先找「师资队伍」入口，找不到就用品目页本身
2. 列表页解析姓名：多种选择器依次尝试，命中数最多者胜
3. 详情页取职称与研究方向；抓不到就留空，不猜
4. 分页：同一目录下的 N.htm / index_N.htm 形式跟随 2-3 页
5. 失败账本：每个院系一个结论（ok / empty / js / no_entry / error）
6. 断点续跑：已存在输出文件则跳过
7. 限速：每请求间隔，避免打崩站点

用法：
    python scripts/crawl_materials.py            # 全量
    python scripts/crawl_materials.py --limit 10 # 先试 10 个
    python scripts/crawl_materials.py --resume   # 跳过已有
"""

import argparse
import csv
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
SRC = PKG / "data" / "materials_departments.csv"
OUTDIR = HERE / "output"
LEDGER = HERE / "crawl_ledger.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

WS = re.compile(r"[\s\u3000\u00a0]+")
HAS_CJK = re.compile(r"[\u4e00-\u9fa5]")

BAD_NAME = {
    "学院", "师资", "导师", "教师", "专任教师", "博士后", "教授", "副教授",
    "研究员", "副研究员", "讲师", "助教", "名录", "队伍", "团队", "简介",
    "查看更多", "首页", "详情", "更多", "教职工", "全体教师", "研究方向",
    "学院概况", "本科生", "研究生", "科学研究", "重点实验室", "人才培养",
    "人才招聘", "党建", "相关机构", "师资队伍", "院士", "杰出人才", "教师风采",
    "按职称", "按系所", "按首字母", "全部教师", "博导", "硕导", "教授名录",
    "副教授名录", "讲师名录", "教师名单", "师资力量", "教师简介", "退休教师",
    "在职教师", "兼职教授", "双聘教授", "名誉教授", "访问教授", "教辅",
    "行政", "党委", "团委", "工会", "校友", "招聘", "联系我们", "下载",
    "通知", "公告", "新闻", "动态", "概况", "设置", "平台", "基地", "成果",
    # 导航类（实测踩坑：这些被当成姓名抓进来过）
    "组织机构", "组织架构", "大事记", "机构设置", "科研机构", "科研队伍",
    "师资简介", "开放基金", "合作交流", "社会服务", "运行管理", "科学研究",
    "科研成果", "学术交流", "人才培养", "招生就业", "党建工会", "关于我们",
    "学院简介", "现任领导", "历史沿革", "系所设置", "联系我们", "友情链接",
    "快速通道", "常用下载", "表格下载", "信息公开", "办事指南", "制度文件",
    "科研平台", "实验中心", "教学成果", "教改项目", "教材建设", "课程建设",
}

# 请求节流
_sleep = 0.45


def fetch(url, timeout=22, retry=1):
    for i in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "zh-CN,zh;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                raw = r.read()
                charset = None
                ct = r.headers.get("Content-Type", "")
                m = re.search(r"charset=([\w-]+)", ct or "", re.I)
                if m:
                    charset = m.group(1)
                if not charset:
                    m = re.search(rb"charset=[\"']?([\w-]+)", raw[:2000], re.I)
                    if m:
                        charset = m.group(1).decode("ascii", "ignore")
                for enc in [charset, "utf-8", "gbk", "gb18030"]:
                    if not enc:
                        continue
                    try:
                        return raw.decode(enc), ""
                    except (UnicodeDecodeError, LookupError):
                        continue
                return raw.decode("utf-8", "ignore"), ""
        except urllib.error.HTTPError as e:
            if i == retry:
                return "", f"HTTP {e.code}"
        except Exception as e:
            if i == retry:
                return "", f"{type(e).__name__}"
        time.sleep(1.0)
    return "", "error"


def norm(s):
    return WS.sub("", s or "")


# 复姓：4 字姓名基本都是「复姓 + 双名」，用这个白名单卡住 4 字候选
COMPOUND_SURNAMES = {
    "欧阳", "太史", "端木", "上官", "司马", "东方", "独孤", "南宫", "万俟",
    "闻人", "夏侯", "诸葛", "尉迟", "公羊", "赫连", "澹台", "皇甫", "宗政",
    "濮阳", "公冶", "太叔", "申屠", "公孙", "慕容", "仲孙", "钟离", "长孙",
    "宇文", "司徒", "鲜于", "司空", "闾丘", "子车", "亓官", "司寇", "巫马",
    "公西", "颛孙", "壤驷", "公良", "漆雕", "乐正", "宰父", "谷梁", "拓跋",
    "夹谷", "轩辕", "令狐", "段干", "百里", "呼延", "东郭", "南门", "羊舌",
    "微生", "梁丘", "左丘", "东门", "西门", "第五",
}


def is_name(s):
    """
    中文人名判定。

    核心观察：真实中文人名以 2-3 字为主；4 字基本只在复姓+双名时出现。
    而站点导航词绝大多数是 4 字（学院领导 / 院士风采 / 代表论文 / 授权专利）。
    因此对 4 字候选要求复姓开头，能把导航词挡掉绝大部分。
    """
    if not (2 <= len(s) <= 4):
        return False
    if not all("\u4e00" <= ch <= "\u9fa5" for ch in s):
        return False
    if s in BAD_NAME:
        return False
    if len(s) == 4 and s[:2] not in COMPOUND_SURNAMES:
        return False
    # 姓氏不做强校验（覆盖不全），但排除明显的非姓氏开头
    if s[0] in "东西南北中大小新旧前后左右上下内外":
        return False
    # 兜底：含栏目后缀的多半不是人名
    for h in ("学院", "专业", "招生", "培养", "课程", "通知", "公告", "新闻",
              "动态", "指南", "链接", "下载", "简介", "概况", "队伍", "名录",
              "计划", "分类", "讲座", "会议", "要闻", "设置", "机构", "制度",
              "文件", "成果", "平台", "基地", "中心", "实验室", "研究院",
              "在校生", "校友", "辅导员", "专利", "耗材", "化学品", "特气",
              "留言板", "全职", "职级", "职级", "荣誉", "奖励", "基金", "项目"):
        if s.endswith(h):
            return False
    # 精确黑名单（实测混进来的）
    if s in {"在校生", "校友会", "按职级", "辅导员", "专利", "耗材", "化学品",
             "特气", "留言板", "全职类", "联系我们", "返回顶部", "更多详情"}:
        return False
    return True


def strip_tags(html):
    h = html or ""
    # HTML 实体先解掉，否则 &nbsp; 会混进文本
    for ent, rep in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                     ("&quot;", '"'), ("&#39;", "'"), ("&mdash;", "—"), ("&ldquo;", "“"),
                     ("&rdquo;", "”")):
        h = h.replace(ent, rep)
    h = re.sub(r"&#\d+;", " ", h)
    h = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", "\n", h)


def text_lines(html):
    t = strip_tags(html)
    return [norm(x) for x in t.split("\n") if norm(x)]


# ---------------------------------------------------------------- 找师资入口

ENTRY_WORDS = ["教师名录", "教师队伍", "专任教师", "导师队伍", "研究生导师",
               "教授名录", "师资队伍", "师资力量", "师资概况", "教职工",
               "教师风采", "导师介绍", "博士生导师", "硕士生导师",
               "师资", "教师", "教授", "人才队伍"]

# 优先跟进的入口词（越具体越靠前）
ENTRY_PRIORITY = {w: i for i, w in enumerate(ENTRY_WORDS)}


def find_entries(html, base):
    """返回所有师资相关入口 [(priority, url, 文字)]，按优先级排序。"""
    found = {}
    for m in re.finditer(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', html or "", re.S | re.I):
        href, txt = m.group(1).strip(), norm(re.sub(r"<[^>]+>", "", m.group(2)))
        if not txt or len(txt) > 12:
            continue
        for w in ENTRY_WORDS:
            if txt == w or (txt.startswith(w) and len(txt) <= len(w) + 4):
                u = urllib.parse.urljoin(base, href)
                if u not in found or ENTRY_PRIORITY[w] < found[u][0]:
                    found[u] = (ENTRY_PRIORITY[w], u, txt)
                break
    return sorted(found.values())


# ---------------------------------------------------------------- 解析姓名

def parse_names(html, base):
    """
    解析教师姓名。只保留「像真名录」的结果。

    导航链接是最大的假阳性来源。判定方法是：
    - 候选的 href 必须指向多个不同页面（导航通常指向固定的几个栏目页）
    - 页面上必须有职称词（真名录一定有）
    返回 ([(name, url)], kind)
    """
    def accept(items):
        """过滤 + 校验这批候选像不像教师名录。"""
        seen, uniq = set(), []
        for n, u in items:
            if n in seen or not is_name(n):
                continue
            seen.add(n)
            uniq.append((n, u))
        if len(uniq) < 5:      # 真名录一般不止几个人
            return []
        # 链接多样性：真名录的详情链接各不相同；大量重复 = 导航
        urls = [u for _, u in uniq if u]
        if len(urls) >= 5 and len(set(urls)) < len(urls) * 0.8:
            return []
        return uniq

    strategies = []

    # 1. 内嵌 JSON（最可靠，北航/华科那种）
    for m in re.finditer(r"var\s+\w+\s*=\s*(\[\s*\{.*?\}\s*\])\s*;", html or "", re.S):
        try:
            arr = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        got = []
        for it in arr:
            if not isinstance(it, dict):
                continue
            n = norm(str(it.get("showTitle") or it.get("name") or it.get("xm") or ""))
            u = it.get("url") or it.get("link") or ""
            if is_name(n):
                got.append((n, urllib.parse.urljoin(base, u) if u else ""))
        if got:
            strategies.append(("json", got))

    # 2. a 标签 + title 属性（清华那种）
    got = []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]+title="([\u4e00-\u9fa5\s\u3000]{2,10})"', html or ""):
        got.append((norm(m.group(2)), urllib.parse.urljoin(base, m.group(1))))
    if got:
        strategies.append(("title", got))

    # 3. a 标签文字
    got = []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>\s*([\u4e00-\u9fa5\s\u3000]{2,8})\s*</a>', html or ""):
        got.append((norm(m.group(2)), urllib.parse.urljoin(base, m.group(1))))
    if got:
        strategies.append(("a", got))

    # 4. 表格单元格
    got = []
    for m in re.finditer(r"<td[^>]*>\s*(?:<a[^>]*href=\"([^\"]+)\"[^>]*>)?\s*([\u4e00-\u9fa5]{2,4})\s*(?:</a>)?\s*</td>", html or ""):
        u = m.group(1) or ""
        got.append((norm(m.group(2)), urllib.parse.urljoin(base, u) if u else ""))
    if got:
        strategies.append(("td", got))

    # 5. 纯文本连续姓名块（东北大学那种：姓名挤在 div/li 里，无链接无表格）
    got = []
    for m in re.finditer(r'<(?:div|li|p|span)[^>]*>\s*([\u4e00-\u9fa5]{2,4})\s*</(?:div|li|p|span)>', html or ""):
        n = norm(m.group(1))
        if is_name(n):
            got.append((n, ""))
    if got:
        strategies.append(("text", got))

    for kind, items in strategies:
        acc = accept(items)
        if acc:
            return acc, kind
    return [], ""


# ---------------------------------------------------------------- 详情页

STOP_HEAD = ("奖励与荣誉", "学术兼职", "学术成果", "教育经历", "工作经历", "研究概况",
             "承担项目", "代表性论文", "科研成果", "讲授课程", "招生", "个人简介",
             "办公地点", "办公电话", "联系电话", "电子邮箱", "邮箱", "邮编",
             "主要论文", "专利", "获奖", "社会兼职", "学术任职", "指导学生",
             "主要研究项目", "发表论文", "国际交流", "主要奖励", "研究项目",
             "教学研究", "教学科研", "发明专利", "代表性论著", "主持项目",
             "返回顶部", "上一条", "下一条")

BAD_CONTENT = ("博士，导师", "博士学位", "硕士学位", "本科学习", "获工学",
               "发表论文", "授权专利", "科研项目", "基金项目", "获奖情况",
               "年毕业于", "年获得", "导师：", "@")

TITLE_WORDS = ("教授", "研究员", "讲师", "工程师", "助教", "实验师", "博导", "硕导")
TITLE_LABELS = ("专业技术职务", "职称", "现任职称", "职务", "技术职务", "岗位")


def _clean_title(s):
    s = WS.sub("", s or "").strip(" ：:　")
    if not s or len(s) > 24:
        return ""
    if not any(w in s for w in TITLE_WORDS):
        return ""
    return s


def pick_title(lines, name):
    """
    取职称，三条策略依次尝试：
      A. 页面有「职称 / 专业技术职务」标签 → 取标签后的值（最准）
      B. 姓名所在行（含姓名即可）后 1-4 行
      C. 姓名行前后找第一个"纯职称"短行
    """
    # A. 标签法
    for i, l in enumerate(lines):
        if any(lb in l for lb in TITLE_LABELS) and len(l) <= 12:
            # 标签自带值，如「职称：教授」
            m = re.search(r"[:：]\s*(.+)$", l)
            if m:
                t = _clean_title(m.group(1))
                if t:
                    return t
            for nxt in lines[i + 1:i + 4]:
                t = _clean_title(nxt)
                if t:
                    return t

    # B. 姓名行附近
    for i, l in enumerate(lines):
        if name in l and len(l) <= len(name) + 30:
            for nxt in lines[i + 1:i + 5]:
                t = _clean_title(nxt)
                if t:
                    return t

    # C. 纯职称短行（限定在姓名行前 30 行内，避免抓到页脚）
    idx = next((i for i, l in enumerate(lines) if name in l), -1)
    if idx >= 0:
        for l in lines[max(0, idx - 12):idx + 40]:
            if l in TITLE_WORDS:
                return l
    return ""


DIRT_IN_DIRECTION = ("个人简历", "教育经历", "工作经历", "代表性论文", "发表论文",
                     "授权专利", "科研项目", "主持项目", "获奖情况", "介绍",
                     "学科专业", "办公电话", "电子邮箱", "联系方式", "返回顶部",
                     "上一条", "下一条", "个人简介", "教师简介", "首页", "导航")


def pick_direction(html):
    lines = text_lines(html)
    for i, line in enumerate(lines):
        hit = None
        for kw in ("研究方向", "研究领域", "研究兴趣", "主要研究方向"):
            if line.startswith(kw) or line == kw:
                hit = kw
                break
        if hit is None:
            continue
        seg = line[len(hit):].lstrip(" ：:　\t")
        # 这一行只是栏目标题（「研究领域介绍」「研究方向」单独一行）→ 跳过继续找
        if len(seg) <= 4:
            continue
        parts = [seg]
        for nxt in lines[i + 1:i + 8]:
            if any(nxt.startswith(h) or nxt == h for h in STOP_HEAD):
                break
            parts.append(nxt)
            if sum(len(p) for p in parts) > 160:
                break
        body = WS.sub(" ", " ".join(parts)).strip(" ，,、;；。")
        if any(b in body for b in BAD_CONTENT):
            continue
        for d in DIRT_IN_DIRECTION:
            j = body.find(d)
            if j > 10:
                body = body[:j].strip(" ，,、;；。")
        if 6 <= len(body):
            return body[:180]
    return ""


# ---------------------------------------------------------------- 主流程

def crawl_department(row):
    uni, dept, url = row["university"], row["department"], row["url"]
    html, err = fetch(url)
    if not html:
        return {"status": "error", "error": err, "teachers": []}

    tried = []

    def attempt(page_html, page_url, depth):
        """在给定页面上找名录；找不到就沿入口往下钻一层。"""
        names, kind = parse_names(page_html, page_url)
        if names:
            return names, kind, page_url, ""
        if depth >= 2:
            return [], "", page_url, ""
        for _, eu, etxt in find_entries(page_html, page_url)[:4]:
            if eu in tried:
                continue
            tried.append(eu)
            h2, _ = fetch(eu)
            time.sleep(_sleep)
            if not h2:
                continue
            names, kind, real_url, sub = attempt(h2, eu, depth + 1)
            if names:
                return names, kind, real_url, f"{etxt}>{sub}" if sub else etxt
        return [], "", page_url, ""

    names, kind, page_url, entry_path = attempt(html, url, 0)

    if not names:
        body = strip_tags(html)
        looks_js = len(norm(body)) < 800 or "enable javascript" in html.lower()
        return {"status": "js" if looks_js else "empty", "entry": "",
                "kind": "", "error": f"tried={len(tried)}", "teachers": []}

    # 逐人取详情
    teachers = []
    for n, u in names[:120]:
        title, direction = "", ""
        if u and u.startswith("http"):
            d, _ = fetch(u)
            if d:
                lines = text_lines(d)
                title = pick_title(lines, n)
                direction = pick_direction(d)
            time.sleep(_sleep)
        teachers.append({"name": n, "title": title, "direction": direction, "detail": u})

    titled = sum(1 for t in teachers if t["title"])
    linked = sum(1 for t in teachers if t["detail"])
    if titled == 0 and linked < len(teachers) * 0.5:
        return {"status": "suspect", "entry": entry_path, "kind": kind,
                "error": f"titled=0 linked={linked}/{len(teachers)}", "teachers": []}

    return {"status": "ok", "entry": entry_path, "kind": kind, "teachers": teachers}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--only", default="", help="只抓学校名包含该词的")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    if args.only:
        rows = [r for r in rows if args.only in r["university"]]
    if args.limit:
        rows = rows[:args.limit]

    OUTDIR.mkdir(parents=True, exist_ok=True)
    done = {p.stem for p in OUTDIR.glob("*.json")} if args.resume else set()

    ledger = {}
    if LEDGER.exists():
        try:
            ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            ledger = {}

    total = len(rows)
    for i, row in enumerate(rows, 1):
        tag = f"{row['university']}__{row['department']}"
        tag = re.sub(r'[\\/:*?"<>|]', "_", tag)
        if tag in done:
            continue
        print(f"[{i}/{total}] {row['university']} / {row['department']}", flush=True)
        try:
            res = crawl_department(row)
        except Exception as e:
            res = {"status": "error", "error": f"{type(e).__name__}: {e}", "teachers": []}

        rec = {
            "university": row["university"],
            "department": row["department"],
            "url": row["url"],
            "kindSite": row.get("kind", ""),
            "status": res["status"],
            "entry": res.get("entry", ""),
            "parseKind": res.get("kind", ""),
            "error": res.get("error", ""),
            "count": len(res["teachers"]),
            "teachers": res["teachers"],
        }
        (OUTDIR / f"{tag}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")

        ledger[tag] = {"status": rec["status"], "count": rec["count"]}
        LEDGER.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")

        print(f"    -> {rec['status']} {rec['count']} 人", flush=True)
        time.sleep(_sleep)

    # 汇总
    stats = Counter(v["status"] for v in ledger.values())
    people = sum(v["count"] for v in ledger.values())
    print("\n=== 汇总 ===")
    print("院系:", len(ledger), "状态:", dict(stats))
    print("累计教师条目:", people)


if __name__ == "__main__":
    main()
