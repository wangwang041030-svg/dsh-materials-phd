# dsh-materials-phd

> 中国高校**材料方向教师名录**采集工具，外加一个 DSH 插件，把名录接进保研咨询流程。

采集范围：211 / 985 / 双一流高校的材料、冶金、材料物理化学等相关院系。
数据来源是各校院系官网的「师资队伍 / 教师名录」栏目，**逐条保留来源链接**。

## 这个仓库只放工具，不放数据

**仓库不包含任何采集到的教师数据。** 原因有两个：

1. 教师姓名、职称、研究方向属于个人信息，公开分发责任重，且各校官网随时变动，静态数据很快过时。
2. 官网改版频繁，数据必须能重新生成才有意义。

仓库提供的是**能重跑出数据的脚本**。你 clone 下来自己跑，数据落在本地。

## 目录

```
dsh-materials-phd/
├── index.js                       # DSH 插件入口（四个工具 + 一个 skill）
├── cordis.patch.yml
├── package.json
├── data/
│   ├── schools.json               # 17 校 70 个学院，官网链接（手核）
│   └── materials_departments.csv  # 220 个材料院系清单（来自 forager-faculty）
├── corpus/                        # 方法论文档索引（本地生成，不入库）
├── scripts/
│   ├── crawl_materials.py         # 主爬虫：院系 → 教师名录
│   ├── build_faculty_db.py        # 清洗 + 合并 + 判招生可能性
│   ├── download_upstream.py       # 下载 cn-university-ai-labs 底库
│   └── fetch_gap_faculty.py       # 补抓指定院系（早期脚本）
├── skills/materials-phd-consult/  # 保研咨询七步框架
└── docs/DETAIL.md
```

## 快速开始

### 1. 环境

只要 Python 3.10+ 标准库，**没有第三方依赖**。

```bash
python --version
```

可选：装了 `pymupdf` 才能从 PDF 版名录里抽取（多数院系用不到）。

### 2. 抓取

```bash
# 先试 10 个院系，确认能跑通
python scripts/crawl_materials.py --limit 10

# 全量（220 个院系，约 1-2 小时，看网络）
python scripts/crawl_materials.py

# 断点续跑（跳过已有输出的院系）
python scripts/crawl_materials.py --resume

# 只抓某一所
python scripts/crawl_materials.py --only 北京化工
```

输出：

```
scripts/output/<学校>__<院系>.json    # 每院系一个文件，抓一个落一个
scripts/crawl_ledger.json             # 总账本：每个院系的状态与人数
```

每份输出长这样：

```json
{
  "university": "上海大学",
  "department": "材料科学与工程学院",
  "url": "https://mat.shu.edu.cn",
  "status": "ok",
  "entry": "专任教师",
  "parseKind": "a",
  "count": 41,
  "teachers": [
    {
      "name": "侯雨阳",
      "title": "副教授",
      "direction": "先进特殊钢焊接冶金，包括磁热多物理场下焊接组织性能调控",
      "detail": "https://mat.shu.edu.cn/info/1015/xxxx.htm"
    }
  ]
}
```

`status` 的含义：

| 状态 | 含义 | 处理建议 |
|---|---|---|
| `ok` | 抓到名录 | 可直接用 |
| `empty` | 页面里没有名录结构 | 多半是栏目页，需人工找入口 |
| `js` | 页面是 JS 渲染，静态抓不到 | 需 Playwright，本项目未内置 |
| `suspect` | 抓到的疑似导航词，未通过质量门槛 | 人工看一眼 |
| `error` | 请求失败 | 重跑或手工查 |

### 3. 清洗与合并（可选）

```bash
python scripts/download_upstream.py     # 拉 cn-university-ai-labs 的 5334 条底库
python scripts/build_faculty_db.py      # 合并 + 清洗 + 判招生可能性
```

输出 `data/faculty.json`，供插件读取。

## 爬虫是怎么做的

三层策略，逐层降级：

**第一层：听页面的。** 先找「师资队伍 / 教师名录 / 专任教师 / 导师队伍」这类入口链接，最多向下钻两层。多数院系点一两次就能到名录页。

**第二层：多结构解析。** 名录页的 DOM 结构五花八门，脚本依次尝试五种：

| 结构 | 典型站点 | 识别方式 |
|---|---|---|
| 内嵌 JSON | 北航材料、华科材料 | `var ret = [{...}]`，直接 `json.loads` |
| `title` 属性 | 清华材料 | `<a title="张三">` |
| `a` 标签文字 | 上海大学 | `<a>张三</a>` |
| 表格单元格 | 大量 CMS | `<td>张三</td>` |
| 纯文本块 | 东北大学 | `<div>张三</div>`，无链接无表格 |

**第三层：质量门槛。** 导航链接是最大的假阳性来源——「学院领导」「院士风采」「授权专利」全都是 2-4 个汉字，会被当成姓名。本项目用三条规则挡住：

1. **中文人名以 2-3 字为主**，4 字基本只在复姓+双名时出现，所以 4 字候选必须复姓开头。
2. **真名录的详情链接各不相同**，导航链接会反复指向同几个页面。链接重复率超过 80% 判为导航。
3. **真名录一定有职称词**（教授/研究员/讲师）。一条职称都没有、也没有详情链接，判为 `suspect`。

第 3 条是血泪教训：不做这层校验时，上海大学的「材料基因组工程研究院」抓回来 17 条全是导航。

## 数据核实到什么程度

| 项 | 状态 |
|---|---|
| 姓名 | 官网原文摘录，去空白 |
| 职称 | 详情页姓名后 1-3 行内找职称词，找不到留空 |
| 研究方向 | 详情页「研究方向 / 研究领域」段落原文，清洗掉教学、兼职、履历、成果后保留；清洗后为空则留空 |
| 来源链接 | 每个院系有 `url`，每位教师有 `detail`，可点开核对 |
| 招生资格 | **不采集**。各校当年才定，任何静态数据都会过时 |

**不采集的内容**：邮箱、电话、身份证、照片、任何联系方式。若清洗后仍有残留，`build_faculty_db.py` 会剔除。

## 已知限制

- **JS 渲染站点抓不到**。华中科技大学材料学院、部分新改版院系属于这类，状态会记为 `js`。要补需要接 Playwright。
- **覆盖率约 3-4 成**。220 个院系里，静态可抓的大约 70-80 个；其余是栏目页、JS 壳、纯 PDF 名单、登录墙。
- **PDF 名单未支持**。部分院系（如重庆大学辛辛那提学院）教师名单只在 PDF 里。
- **分页未完全支持**。只跟第一页，多页名录会漏人。
- **院系清单位于 `data/materials_departments.csv`**，220 条，来自 [forager-faculty](https://github.com/jimmy-Smile-ltl/forager-faculty) 的 8049 院系清单，按「材料/金属/无机/高分子/陶瓷/冶金/复合」筛出。这份清单本身是 MIT 许可的公开数据。

## 数据来源与许可

- **院系清单**：[forager-faculty](https://github.com/jimmy-Smile-ltl/forager-faculty)（MIT），8049 院系，本项目筛出材料相关的 220 个。
- **底库教师名录**（可选）：[cn-university-ai-labs](https://github.com/lmliheng/cn-university-ai-labs)（MIT），5334 条 45 校，用 `download_upstream.py` 拉取。
- **本仓库代码**：MIT，见 [LICENSE](LICENSE)。

## 合规说明

- 只采集**高校官网公开发布**的师资信息，即任何人打开浏览器都能看到的内容。
- 请求间隔 0.45 秒，单院系最多 120 人，不做并发轰炸。
- 不绕过任何登录、验证码或访问控制。
- 采集结果由使用者自行保管。**请勿将含个人信息的版本公开分发**；对外分享时建议只给姓名、院系、职称、研究方向与官网链接。

如果你是某条记录涉及的教师，希望更正或删除，请开 issue。

## 安装为 DSH 插件（可选）

本仓库同时是一个 DeepSeek Harness 插件，把名录接进保研咨询流程。四个工具：

| 工具 | 作用 |
|---|---|
| `phd_school_query` | 17 校 70 个学院的官网链接与真实研究方向 |
| `phd_faculty_search` | 教师名录检索（学校/院系/学科/方向/职称） |
| `phd_corpus_search` | 方法论文档检索（套磁、文书、面试、时间线） |
| `phd_background_score` | 学员背景七项拆解 + 冲稳保建议 |

装法：DSH 插件管理器 → 添加插件 → 选本目录。

`phd_faculty_search` 依赖 `data/faculty.json`，需先跑完上面第 2、3 步；没有该文件时该工具会返回明确提示，不影响其他三个工具。

## 许可

MIT
