"""
抓取 cn-university-ai-labs 未覆盖的材料/机械院系师资名录。

输出 gap_faculty.json，字段与上游 faculty.json 对齐。
只做原文摘录，不猜测：姓名取自列表页原文，职称取自页面原文，
方向取自详情页「研究方向」段落，没有就留空。

不采集：招生资格、名额、是否招生 —— 这些必须查当年简章。
"""

import json
import re
import ssl
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).with_name("gap_faculty.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

WS = re.compile(r"[\s\u3000\u00a0]+")
BAD_NAME = {"学院", "师资", "导师", "教师", "专任教师", "博士后", "教授", "副教授",
            "研究员", "副研究员", "讲师", "助教", "名录", "队伍", "团队", "简介",
            "查看更多", "首页", "详情", "更多", "教职工", "全体教师", "研究方向",
            "学院概况", "本科生", "研究生", "科学研究", "重点实验室", "教材基地",
            "建模中心", "人才招聘", "党建", "相关机构", "管理员登录", "师资队伍",
            "校友会", "工会", "返回", "关闭", "登录", "部门分类", "人才计划",
            "访问学者", "课程建设", "硕士招生", "博士招生", "本科招生", "专业介绍",
            "培养方案", "就业信息", "通知公告", "新闻动态", "学术讲座", "学院要闻",
            "图片新闻", "友情链接", "常用链接", "下载专区", "办事指南", "奖勤助贷",
            "退休教师", "在职教师", "兼职教授", "双聘教授", "名誉教授", "访问教授",
            "教辅人员", "行政教辅", "博士后", "杰出人才", "教师风采", "课题组",
            "全部教师", "按职称", "按系所", "按首字母", "更多", "搜索结果"}

# 导航词常见后缀/前缀，用于兜底
NAV_HINT = ("学院", "专业", "招生", "培养", "课程", "通知", "公告", "新闻", "动态",
            "指南", "链接", "下载", "简介", "概况", "队伍", "名录", "计划", "分类",
            "讲座", "会议", "要闻", "设置", "机构", "制度", "文件", "成果", "平台")


def fetch(url, retry=2):
    for i in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25, context=CTX) as r:
                raw = r.read()
            for enc in ("utf-8", "gbk"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", "ignore")
        except Exception as e:
            if i == retry:
                print(f"  ! FAIL {url} :: {type(e).__name__} {e}")
                return ""
            time.sleep(1.2)


def nm(raw):
    return WS.sub("", raw or "")


def valid_name(n):
    if not (2 <= len(n) <= 4):
        return False
    if not all("\u4e00" <= ch <= "\u9fa5" for ch in n):
        return False
    if n in BAD_NAME:
        return False
    # 兜底：含导航后缀的多半是栏目词，不是人名
    for h in NAV_HINT:
        if n.endswith(h) and n not in ("王学院",):
            return False
    return True


def abs_url(base, href):
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return base.rstrip("/") + href
    return base + href.replace("../", "")


def pick_direction(html):
    """从详情页里截「研究方向」原文，遇到下一个栏目标题就停。"""
    if not html:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", text)
    lines = [WS.sub(" ", l).strip() for l in text.split("\n")]
    lines = [l for l in lines if l]

    STOP_HEAD = ("奖励与荣誉", "学术兼职", "学术成果", "教育经历", "工作经历", "研究概况",
                 "承担项目", "代表性论文", "科研成果", "讲授课程", "招生", "个人简介",
                 "办公地点", "办公电话", "联系电话", "电子邮箱", "邮箱", "邮编",
                 "主要论文", "专利", "获奖", "社会兼职", "学术任职", "指导学生",
                 "主要研究项目", "发表论文", "国际交流", "主要奖励", "研究项目")

    # 出现这些内容说明截错了段落，宁可留空也不写错
    BAD_CONTENT = ("博士，导师", "博士学位", "硕士学位", "本科学习", "获工学",
                   "发表论文", "授权专利", "科研项目", "基金项目", "获奖情况",
                   "年毕业于", "年获得", "导师：")

    for i, line in enumerate(lines):
        hit = None
        for kw in ("研究方向", "研究领域", "研究兴趣", "主要研究方向"):
            if line.startswith(kw) or line == kw:
                hit = kw
                break
        if hit is None:
            continue
        seg = line[len(hit):].lstrip(" ：:　\t")
        parts = [seg] if seg else []
        for nxt in lines[i + 1:i + 8]:
            if any(nxt.startswith(h) or nxt == h for h in STOP_HEAD):
                break
            parts.append(nxt)
            if sum(len(p) for p in parts) > 160:
                break
        body = " ".join(parts).strip(" ，,、;；。")
        body = WS.sub(" ", body)
        # 命中了履历/成果类文字 → 宁可留空，也不把错的内容当研究方向
        if any(b in body for b in BAD_CONTENT):
            return ""
        if 6 <= len(body):
            return body[:180]
    return ""


def rec(uni, city, tags, school, name, title="", url="", direction="", note=""):
    return {"university": uni, "city": city, "tags": tags, "school": school,
            "name": name, "title": title, "rank": "", "direction": direction,
            "orcid": "", "source": url, "note": note}


def title_rank(title):
    t = title or ""
    if "助理教授" in t: return "助理教授"
    if "副教授" in t or "副研究员" in t: return "副教授" if "副教授" in t else "副研究员"
    if "教授" in t: return "教授"
    if "研究员" in t: return "研究员"
    if "讲师" in t: return "讲师"
    if "助教" in t: return "助教"
    if "工程师" in t or "实验师" in t: return "其他"
    return ""


# ---------------------------------------------------------------- 各校

def thu_materials():
    """清华材料 教师队伍：列表只给姓名，职称/方向逐人进详情页取。"""
    base = "https://www.mse.tsinghua.edu.cn/"
    h = fetch(base + "szqk/jsdw1.htm")
    out = []
    seen = set()
    for href, title_attr in re.findall(r'<li><a href="([^"]+)" title="([^"]+)">', h):
        n = nm(title_attr)
        if not valid_name(n) or n in seen:
            continue
        seen.add(n)
        url = abs_url(base, href)
        detail = fetch(url)
        title = ""
        direction = ""
        if detail:
            txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", detail, flags=re.S)
            txt = re.sub(r"<[^>]+>", "\n", txt)
            lines = [l.strip() for l in txt.split("\n") if l.strip()]
            # 姓名后紧跟职称那行
            for i, l in enumerate(lines):
                if nm(l) == n and i + 1 < len(lines):
                    cand = lines[i + 1]
                    if any(k in cand for k in ("教授", "研究员", "讲师", "工程师", "助教")):
                        title = nm(cand)
                        break
            direction = pick_direction(detail)
        out.append(rec("清华大学", "北京", ["985", "211", "双一流"], "材料学院",
                       n, title=title, direction=direction, url=url,
                       note="" if title else "职称未在详情页解析到，需人工核实"))
        time.sleep(0.25)
    return out


def buaa_materials():
    """北航材料 全体教师（列表页内嵌 JSON）→ 逐人进详情页取研究方向。"""
    base = "https://mse.buaa.edu.cn/"
    h = fetch(base + "szdw/qtjs.htm")
    m = re.search(r"var ret\s*=\s*(\[.*?\]);", h, re.S)
    if not m:
        return []
    try:
        rows = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    out = []
    for r in rows:
        n = nm(r.get("showTitle"))
        if not valid_name(n):
            continue
        f = r.get("fields") or {}
        t = (f.get("zc") or f.get("zw") or "").strip()
        url = abs_url(base, (r.get("url") or ""))
        direction = ""
        if url:
            direction = pick_direction(fetch(url))
            time.sleep(0.2)
        out.append(rec("北京航空航天大学", "北京", ["985", "211", "双一流"],
                       "材料科学与工程学院", n, title=t, direction=direction,
                       url=url, note="" if direction else "详情页无研究方向字段"))
    return out


def sdu_math():
    """山大数学 师资介绍：按分页 szjs1/N.htm 遍历，每位教师一个 <a> 块。"""
    base = "https://www.math.sdu.edu.cn/"
    out = []
    seen = set()
    pages = ["szdw/szjs1.htm"] + [f"szdw/szjs1/{i}.htm" for i in range(1, 8)]
    for page in pages:
        h = fetch(base + page)
        if not h:
            continue
        for m in re.finditer(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', h, re.S):
            url, block = m.group(1), m.group(2)
            mname = re.search(r'<p class="dstitle">\s*([^<]{2,20})\s*</p>', block)
            if not mname:
                continue
            n = nm(mname.group(1))
            if not valid_name(n) or n in seen:
                continue
            seen.add(n)
            mt = re.search(r'职称[:：]\s*([^<]{1,20})', block)
            title = nm(mt.group(1)) if mt else ""
            md = re.search(r'研究方向[:：]\s*(?:</span>)?\s*<em>\s*([^<]{2,200})\s*</em>', block)
            direction = nm(md.group(1)) if md else ""
            out.append(rec("山东大学", "济南", ["985", "211", "双一流"], "数学学院",
                           n, title=title, direction=direction,
                           url=url if url.startswith("http") else abs_url(base, url)))
        time.sleep(0.4)
    return out


def bnu_math():
    """北师数学 师资：中文名与拼音交替排列，取纯中文名"""
    base = "https://math.bnu.edu.cn/"
    h = fetch(base + "jzg/szdw/index.htm")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", text)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    out = []
    seen = set()
    for i, line in enumerate(lines):
        n = nm(line)
        if not valid_name(n) or n in seen:
            continue
        # 后面紧跟拼音行，说明是名录条目
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if not re.fullmatch(r"[A-Za-z][A-Za-z\s\-]{2,30}", nxt.strip()):
            continue
        seen.add(n)
        out.append(rec("北京师范大学", "北京", ["985", "211", "双一流"],
                       "数学科学学院", n,
                       url=base + "jzg/szdw/index.htm",
                       note="职称与方向需在个人页核实"))
    return out


def xtu_math():
    """湘大数学 专任教师：只取 /info/1010/ 这类教师详情页（排除课程/招生栏目）。"""
    base = "https://math.xtu.edu.cn/"
    h = fetch(base + "szdw/zrjs.htm")
    out = []
    seen = set()
    for href, txt in re.findall(r'<a[^>]+href="([^"]*info/[^"]+)"[^>]*>([^<]{2,20})</a>', h):
        # 教师详情页形如 info/1010/xxxx.htm；栏目页是 info/1082、info/1094 等
        if "/info/1010/" not in href:
            continue
        n = nm(txt)
        if not valid_name(n) or n in seen:
            continue
        seen.add(n)
        out.append(rec("湘潭大学", "湘潭", ["双一流"], "数学与计算科学学院",
                       n, url=abs_url(base, href), note="职称与方向需在个人页核实"))
    return out


def csu_math():
    """中南数学与统计 各系师资"""
    base = "https://math.csu.edu.cn/"
    out = []
    seen = set()
    for page in ("szdw/yysxx.htm", "szdw/jcsxx.htm",
                 "szdw/xxyjskxx.htm", "szdw/glytjxx.htm"):
        h = fetch(base + page)
        for href, txt in re.findall(r'<a[^>]+href="([^"]*info/[^"]+)"[^>]*>([^<]{2,20})</a>', h):
            n = nm(txt)
            if not valid_name(n) or n in seen:
                continue
            seen.add(n)
            out.append(rec("中南大学", "长沙", ["985", "211", "双一流"],
                           "数学与统计学院", n, url=abs_url(base, href),
                           note="职称与方向需在个人页核实"))
        time.sleep(0.5)
    return out


SOURCES = [
    ("清华大学", "材料学院", thu_materials),
    ("北京航空航天大学", "材料科学与工程学院", buaa_materials),
    ("山东大学", "数学学院", sdu_math),
    ("北京师范大学", "数学科学学院", bnu_math),
    ("中南大学", "数学与统计学院", csu_math),
    ("湘潭大学", "数学与计算科学学院", xtu_math),
]


def main():
    allr = []
    for uni, sch, fn in SOURCES:
        print(f"\n=== {uni} {sch} ===")
        try:
            rs = fn()
        except Exception as e:
            print(f"  ! {type(e).__name__} {e}")
            rs = []
        for r in rs:
            r["rank"] = title_rank(r["title"])
        allr.extend(rs)
        print(f"  => {len(rs)} 条")
        time.sleep(0.7)

    for i, r in enumerate(allr, 1):
        r["id"] = f"G{i:05d}"

    OUT.write_text(json.dumps(allr, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n合计 {len(allr)} 条")
    for u in sorted({r["university"] for r in allr}):
        print(f"  {u}: {len([r for r in allr if r['university'] == u])}")
    print(f"写入 {OUT}")


if __name__ == "__main__":
    main()
