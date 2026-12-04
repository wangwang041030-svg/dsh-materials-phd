/**
 * dsh-materials-phd — 保研定位与院校推荐工具包。
 *
 * 三个工具：
 *   phd_school_query    按档位/学校名/学科方向查院校库（14 校 61 学院，取自官网）
 *   phd_corpus_search   检索 9 册 3168 页方法论文档（套磁/文书/面试/时间线）
 *   phd_background_score 按学员背景给结构化评分与建议档位
 *
 * 一个 skill：materials-phd-consult（七步分析框架）
 *
 * 数据来源：data/schools.json（官网采集，见该文件 verifiedAt）；
 *          corpus/index.jsonl（PDF 全文切块，含分册号与页码）。
 */

import { readFileSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))
const DATA_DIR = join(PACKAGE_DIR, 'data')
const CORPUS_DIR = join(PACKAGE_DIR, 'corpus')

/** 懒加载院校库，避免每次激活都读盘。 */
let schoolsCache = null
function loadSchools() {
  if (schoolsCache !== null) return schoolsCache
  const path = join(DATA_DIR, 'schools.json')
  if (!existsSync(path)) {
    schoolsCache = { schools: [], note: 'schools.json 缺失' }
    return schoolsCache
  }
  try {
    schoolsCache = JSON.parse(readFileSync(path, 'utf8'))
  } catch (error) {
    schoolsCache = { schools: [], note: `schools.json 解析失败：${error?.message ?? error}` }
  }
  return schoolsCache
}

/** 教师名录：2.7MB，首次检索才载入。 */
let facultyCache = null
function loadFaculty() {
  if (facultyCache !== null) return facultyCache
  const path = join(DATA_DIR, 'faculty.json')
  const metaPath = join(DATA_DIR, 'faculty-meta.json')
  if (!existsSync(path)) {
    facultyCache = { rows: [], meta: null, note: 'faculty.json 缺失' }
    return facultyCache
  }
  try {
    const rows = JSON.parse(readFileSync(path, 'utf8'))
    let meta = null
    if (existsSync(metaPath)) {
      try { meta = JSON.parse(readFileSync(metaPath, 'utf8')) } catch { /* 忽略 */ }
    }
    facultyCache = { rows: Array.isArray(rows) ? rows : [], meta, note: '' }
  } catch (error) {
    facultyCache = { rows: [], meta: null, note: `faculty.json 解析失败：${error?.message ?? error}` }
  }
  return facultyCache
}

/** 语料按行存放在 jsonl 里，首次检索时整体载入，之后复用。 */
let corpusCache = null
function loadCorpus() {
  if (corpusCache !== null) return corpusCache
  const path = join(CORPUS_DIR, 'index.jsonl')
  if (!existsSync(path)) {
    corpusCache = { rows: [], note: 'corpus/index.jsonl 缺失' }
    return corpusCache
  }
  const rows = []
  try {
    const text = readFileSync(path, 'utf8')
    for (const line of text.split('\n')) {
      if (line.trim().length === 0) continue
      try {
        rows.push(JSON.parse(line))
      } catch { /* 跳过坏行 */ }
    }
    corpusCache = { rows, note: '' }
  } catch (error) {
    corpusCache = { rows: [], note: `语料读取失败：${error?.message ?? error}` }
  }
  return corpusCache
}

const VOLUME_NAME = {
  '00': '总册·全量增补',
  '01': '大一阶段',
  '02': '大二阶段',
  '03': '大三上',
  '04': '大三下前期',
  '05': '大三下中期',
  '06': '大三后期与暑假',
  '07': '大四上衔接',
  '08': '考研备选与复试',
}

// ---------------------------------------------------------------- 院校查询

const SCHOOL_TOOL = {
  name: 'phd_school_query',
  description:
    '查保研院校库。可按学校名、层次档位（顶尖/华五/C9/985/985强校/211）、'
    + '或学科方向关键词过滤，返回学院名、官网链接、招生链接与该学院的真实研究方向。'
    + '所有条目采集自各校官网，每条都带可点击链接。导师姓名不在库中，需按返回的师资页面自行核实。',
  parameters: {
    type: 'object',
    properties: {
      school: {
        type: 'string',
        description: '学校名或其中的关键词，如「清华」「北京航空航天」。留空则不按学校过滤。',
      },
      tier: {
        type: 'string',
        description: '层次档位：顶尖 / 华五 / C9 / 985强校 / 985 / 211。留空则不限。',
      },
      direction: {
        type: 'string',
        description: '学科方向关键词，如「材料」「数学」「机器人」「人工智能」。匹配学院的研究方向字段。',
      },
    },
    additionalProperties: false,
  },
}

function querySchools(args) {
  const data = loadSchools()
  const school = String(args.school ?? '').trim()
  const tier = String(args.tier ?? '').trim()
  const direction = String(args.direction ?? '').trim()

  const results = []
  for (const s of data.schools ?? []) {
    if (school !== '' && !s.name.includes(school) && !s.id.includes(school.toLowerCase())) continue
    if (tier !== '' && s.tier !== tier) continue

    let colleges = s.colleges ?? []
    if (direction !== '') {
      colleges = colleges.filter(c =>
        (c.directions ?? []).some(d => d.includes(direction)) || c.name.includes(direction))
    }
    if (colleges.length === 0) continue

    results.push({
      school: s.name,
      tier: s.tier,
      city: s.city,
      admissionUrl: s.admissionUrl,
      colleges: colleges.map(c => ({
        college: c.name,
        url: c.url,
        admissionUrl: c.admissionUrl,
        directions: c.directions ?? [],
      })),
    })
  }

  const collegeCount = results.reduce((n, r) => n + r.colleges.length, 0)
  return {
    count: results.length,
    collegeCount,
    results,
    note: data.note ?? '',
    summary: results.length === 0
      ? '没有匹配的院校。试试放宽 tier 或 direction，或者留空看全部。'
      : `命中 ${results.length} 所学校 / ${collegeCount} 个学院。院系与方向取自官网，导师需按 url 进师资页面核实。`,
  }
}

// ---------------------------------------------------------------- 教师检索

const FACULTY_TOOL = {
  name: 'phd_faculty_search',
  description:
    '查教师名录（5724 人，46 所高校，含姓名、学院、职称、研究方向、来源链接）。'
    + '可按学校、院系、学科、方向关键词、职称筛。'
    + '每条带 source（官网页面，可点开核对）与 supervisor 判断（high/medium/low/unknown，'
    + '表示是不是招生导师的**可能性**，不是招生资格）。'
    + '不含招生名额与是否今年招生——这两项必须查当年简章。',
  parameters: {
    type: 'object',
    properties: {
      school: {
        type: 'string',
        description: '学校名关键词，如「清华」「北京航空航天」。留空不限。',
      },
      college: {
        type: 'string',
        description: '院系名关键词，如「材料」「数学」「机械」。留空不限。',
      },
      subject: {
        type: 'string',
        description: '学科归一类别：材料 / 机械 / 计算机 / 人工智能 / 电子 / 数学 / 物理 / 化学 / 能源 / 地球科学。',
      },
      direction: {
        type: 'string',
        description: '研究方向关键词，如「锂电」「高温合金」「机器人」「计算机视觉」。匹配 direction 字段。',
      },
      rank: {
        type: 'string',
        description: '职称档位：教授 / 副教授 / 研究员 / 副研究员 / 助理教授 / 讲师 / 助理研究员。',
      },
      onlySupervisor: {
        type: 'boolean',
        description: '只要 supervisor 为 high 或 medium 的记录（更可能是招生导师）。默认 false。',
      },
      limit: {
        type: 'integer',
        description: '返回条数，默认 10，最大 30。',
      },
    },
    additionalProperties: false,
  },
}

function searchFaculty(args) {
  const data = loadFaculty()
  const school = String(args.school ?? '').trim()
  const college = String(args.college ?? '').trim()
  const subject = String(args.subject ?? '').trim()
  const direction = String(args.direction ?? '').trim()
  const rank = String(args.rank ?? '').trim()
  const onlySup = args.onlySupervisor === true
  const limit = Math.min(Math.max(Number(args.limit) || 10, 1), 30)

  if (data.rows.length === 0) {
    return { count: 0, total: 0, results: [], summary: `教师名录不可用：${data.note}` }
  }

  const hits = []
  for (const r of data.rows) {
    if (school !== '' && !r.university.includes(school)) continue
    if (college !== '' && !(r.school ?? '').includes(college)) continue
    if (subject !== '' && r.subject !== subject) continue
    if (rank !== '' && r.rank !== rank) continue
    if (onlySup && r.supervisor !== 'high' && r.supervisor !== 'medium') continue
    if (direction !== '' && !(r.direction ?? '').includes(direction)) continue
    hits.push(r)
  }

  // 有方向的排前，其次 high > medium > unknown > low
  const order = { high: 0, medium: 1, unknown: 2, low: 3 }
  hits.sort((a, b) => {
    const da = a.direction ? 0 : 1
    const db = b.direction ? 0 : 1
    if (da !== db) return da - db
    const sa = order[a.supervisor] ?? 9
    const sb = order[b.supervisor] ?? 9
    if (sa !== sb) return sa - sb
    return (a.university + a.name).localeCompare(b.university + b.name, 'zh')
  })

  const results = hits.slice(0, limit).map(r => ({
    name: r.name,
    university: r.university,
    school: r.school,
    subject: r.subject,
    title: r.title,
    rank: r.rank,
    direction: r.direction || '（官网未写研究方向）',
    supervisor: r.supervisor,
    supervisorBasis: r.supervisorBasis,
    source: r.source,
    note: r.note,
  }))

  const withDir = hits.filter(r => r.direction).length
  const suppable = hits.filter(r => r.supervisor === 'high' || r.supervisor === 'medium').length

  return {
    count: results.length,
    total: hits.length,
    totalWithDirection: withDir,
    totalSupposable: suppable,
    results,
    meta: data.meta
      ? { universities: data.meta.universities, count: data.meta.count, upstream: data.meta.upstream }
      : null,
    summary: hits.length === 0
      ? '没有匹配的教师。试试放宽 school / college / direction，或去掉 onlySupervisor。'
      : `命中 ${hits.length} 人（有研究方向 ${withDir} 人，可能可招 ${suppable} 人），返回前 ${results.length} 人。`
        + ' supervisor 是按职称推断的可能性，不是招生资格；名额与是否招生必须查当年简章。',
  }
}

// ---------------------------------------------------------------- 语料检索

const CORPUS_TOOL = {
  name: 'phd_corpus_search',
  description:
    '检索保研方法论文档（9 册共 3168 页，覆盖申请材料、套磁邮件、面试表达、文书写作、时间规划、'
    + '英文问答、研究表达、考研复试）。返回片段正文、所在分册与页码，用于给学员可落地的操作细节。',
  parameters: {
    type: 'object',
    properties: {
      query: {
        type: 'string',
        description: '检索词，可多个词用空格分隔。如「套磁 邮件 模板」「面试 自我介绍」「夏令营 时间」。',
      },
      limit: {
        type: 'integer',
        description: '返回片段数，默认 5，最大 10。',
      },
      volume: {
        type: 'string',
        description: '限定分册：00 总册 / 01 大一 / 02 大二 / 03 大三上 / 04 大三下前期 / 05 大三下中期 / 06 大三后期 / 07 大四上 / 08 考研复试。留空则全库检索。',
      },
    },
    required: ['query'],
    additionalProperties: false,
  },
}

function tokenize(q) {
  return String(q ?? '')
    .split(/[\s,，、;；]+/)
    .map(t => t.trim())
    .filter(t => t.length >= 1)
}

/**
 * 目录页/索引页识别。这些页面把各类别名称全列一遍，命中率高但没有内容，
 * 会把真正的正文挤掉，必须降权。
 *
 * 识别三类特征：
 *   1. 标题里带「索引 / 覆盖 / 处理记录」
 *   2. 大量 `S0001 |` 形式的资料编号平铺
 *   3. 带「对应增补页 572-572」这类页码指引
 */
function isIndexPage(text) {
  if (/来源覆盖与处理索引|覆盖索引|逐项处理记录|对应增补页/.test(text)) return true
  const refs = text.match(/S\d{4}/g)
  if (refs !== null && refs.length >= 3) return true
  // 目录页特征：连续点线 + 页码，如「一、中文自我介绍........ 2」
  if (/[.．·]{6,}\s*\d+/.test(text)) return true
  return false
}

/** 简单打分：命中词越多越高，正文页加权、目录页降权。 */
function scoreChunk(text, terms) {
  let score = 0
  const lower = text.toLowerCase()
  for (const t of terms) {
    const lt = t.toLowerCase()
    let idx = lower.indexOf(lt)
    if (idx === -1) continue
    let hits = 0
    while (idx !== -1 && hits < 12) {
      hits += 1
      idx = lower.indexOf(lt, idx + lt.length)
    }
    score += hits * lt.length
  }
  if (score <= 0) return 0
  // 目录页直接归零，不是降权——它的命中数是假的
  if (isIndexPage(text)) return 0
  // 正文里同时出现多个检索词的，说明是真正讲这件事的段落
  const covered = terms.filter(t => lower.includes(t.toLowerCase())).length
  if (covered >= 2) score *= 1 + (covered - 1) * 0.35
  return score
}

function searchCorpus(args) {
  const data = loadCorpus()
  const terms = tokenize(args.query)
  if (terms.length === 0) {
    return { query: '', count: 0, passages: [], summary: '检索词为空。' }
  }
  const limit = Math.min(Math.max(Number(args.limit) || 5, 1), 10)
  const volume = String(args.volume ?? '').trim()

  const scored = []
  for (const row of data.rows) {
    if (volume !== '' && row.v !== volume) continue
    const s = scoreChunk(row.t, terms)
    if (s <= 0) continue
    scored.push({ score: s, row })
  }
  scored.sort((a, b) => b.score - a.score)

  // 总册收录了各分册全部内容，同一段会重复出现。按正文前 80 字去重，保留分册版（页码更小更好定位）。
  const seen = new Set()
  const deduped = []
  for (const item of scored) {
    const key = item.row.t.slice(0, 80).replace(/\s+/g, '')
    if (seen.has(key)) continue
    seen.add(key)
    deduped.push(item)
  }

  const top = deduped.slice(0, limit)
  const passages = top.map(({ score, row }) => ({
    volume: row.v,
    volumeName: VOLUME_NAME[row.v] ?? row.v,
    page: row.p,
    score,
    text: row.t.length > 700 ? `${row.t.slice(0, 700)}…` : row.t,
  }))

  const vols = [...new Set(passages.map(p => p.volumeName))]
  return {
    query: String(args.query ?? ''),
    count: passages.length,
    totalMatched: deduped.length,
    passages,
    summary: passages.length === 0
      ? `「${args.query}」在文档里没有命中。换个说法试试，比如把「保研」换成「推免」，或者减少限定词。`
      : `命中 ${deduped.length} 个片段（已去重），返回前 ${passages.length} 个，来自 ${vols.join('、')}。`,
  }
}

// ---------------------------------------------------------------- 背景评分

const SCORE_TOOL = {
  name: 'phd_background_score',
  description:
    '按学员背景做结构化评估：拆成院校层次、专业排名、英语、竞赛、论文、科研、保研名额七项，'
    + '逐项给档位判断，汇总出建议的冲/稳/保区间与培养类型倾向。只做定位，不预测录取。',
  parameters: {
    type: 'object',
    properties: {
      universityTier: {
        type: 'string',
        description: '本科院校层次：985 / 211 / 双一流学科 / 双非',
      },
      rankPercent: {
        type: 'number',
        description: '专业排名百分比，如 10 表示前 10%。',
      },
      quotaCount: {
        type: 'integer',
        description: '本专业保研名额数。',
      },
      majorCount: {
        type: 'integer',
        description: '本专业总人数。',
      },
      cet4: { type: 'integer', description: '四级分数，没有就留空。' },
      cet6: { type: 'integer', description: '六级分数，没考过留空。' },
      ielts: { type: 'number', description: '雅思分数，没有留空。' },
      hasFirstAuthorPaper: {
        type: 'boolean',
        description: '是否有一作（含共一）论文，已发表或投稿中均可。',
      },
      paperLevel: {
        type: 'string',
        description: '论文最高层次：顶刊顶会 / SCI一区 / SCI二三四区 / 中文核心 / 会议 / 无',
      },
      topCompetition: {
        type: 'string',
        description: '最高竞赛奖项：国家级一等 / 国家级二三等 / 省级特等 / 省级一二等 / 无',
      },
      researchDepth: {
        type: 'string',
        description: '科研经历深度：有产出且能讲清 / 有参与无产出 / 几乎没有',
      },
      previousPlacements: {
        type: 'string',
        description: '往届师兄师姐的去向，直接照抄学员给的原话，如「山大，南大，北师，中科大等读数学深造」。'
          + '这是最可靠的定位锚点——同校同专业的保研天花板和常规水平都在里面。',
      },
    },
    additionalProperties: false,
  },
}

const TIER_WEIGHT = { '985': 4, '211': 3, '双一流学科': 3, '双非': 2 }

function evaluate(args) {
  const items = []
  let score = 0

  // 院校
  const ut = String(args.universityTier ?? '').trim()
  const uw = TIER_WEIGHT[ut]
  if (uw !== undefined) {
    score += uw
    items.push({ item: '本科院校', value: ut, weight: uw, judgement: uw >= 3 ? '符合主流 985/211 门槛' : '在部分院校预筛会吃亏，靠排名和产出补' })
  } else {
    items.push({ item: '本科院校', value: ut || '未提供', weight: 0, judgement: '未提供，无法判断' })
  }

  // 排名
  const rp = Number(args.rankPercent)
  if (Number.isFinite(rp) && rp > 0) {
    let w = 1
    let j = ''
    if (rp <= 3) { w = 5; j = '顶尖区间，可冲清北华五' }
    else if (rp <= 8) { w = 4; j = '强区间，华五可冲、985 稳' }
    else if (rp <= 15) { w = 3; j = '中上区间，985 有机会但需产出支撑' }
    else if (rp <= 25) { w = 2; j = '一般区间，主攻 211/双一流' }
    else { w = 1; j = '偏后，先确认能否拿到推免资格' }
    score += w
    items.push({ item: '专业排名', value: `前 ${rp}%`, weight: w, judgement: j })
  }

  // 名额
  const q = Number(args.quotaCount)
  const m = Number(args.majorCount)
  if (Number.isFinite(q) && Number.isFinite(m) && m > 0) {
    const pct = (q / m) * 100
    const ok = pct >= 15
    if (!ok) score -= 2
    items.push({
      item: '保研名额',
      value: `${q}/${m}（${pct.toFixed(1)}%）`,
      weight: ok ? 0 : -2,
      judgement: ok
        ? '名额比例正常，资格问题不大'
        : `名额比例低于 15%，拿资格本身有风险——这是前置条件，不解决后面全白搭`,
    })
  }

  // 英语：先看有没有替代证明，没六级不等于没英语
  const c4 = Number(args.cet4)
  const c6 = Number(args.cet6)
  const ie = Number(args.ielts)
  const engNotes = []
  let engW = 0
  const hasIelts = Number.isFinite(ie) && ie > 0
  const hasCet6 = Number.isFinite(c6) && c6 > 0

  if (hasCet6) {
    if (c6 >= 500) { engW = 3; engNotes.push(`六级 ${c6}，多数院校夏令营无碍`) }
    else if (c6 >= 425) { engW = 2; engNotes.push(`六级 ${c6}，过线但部分院校要求 460/500+，需挑简章`) }
    else { engW = 0; engNotes.push(`六级 ${c6} 未达 425，多数 985 夏令营会卡`) }
  }
  if (hasIelts) {
    if (ie >= 7) { engW = Math.max(engW, 3); engNotes.push(`雅思 ${ie}，覆盖面充分`) }
    else if (ie >= 6.5) { engW = Math.max(engW, 3); engNotes.push(`雅思 ${ie}，可替代多数 6.5 门槛`) }
    else { engW = Math.max(engW, 1); engNotes.push(`雅思 ${ie} 偏低，覆盖面受限`) }
  }
  if (!hasCet6 && !hasIelts) {
    // 只有四级：不是硬伤，是"待补"，夏令营赶不上但预推免赶得上
    engW = 1
    engNotes.push('无六级也无雅思——多数 985 夏令营写六级 425+，但预推免通常在 9 月，六月考出成绩来得及。这是时间问题不是能力问题')
  }
  if (Number.isFinite(c4) && c4 > 0) engNotes.push(`四级 ${c4}`)
  score += engW
  items.push({ item: '英语', value: engNotes.join('；'), weight: engW, judgement: engW >= 3 ? '可用' : (engW >= 2 ? '可用但需挑简章' : '需补，注意预推免时间窗') })

  // 论文
  const hasPaper = args.hasFirstAuthorPaper === true
  const level = String(args.paperLevel ?? '无').trim()
  let paperW = 0
  if (hasPaper) {
    if (/顶刊|顶会|C9|CCF-?A|Nature|Science/i.test(level)) paperW = 5
    else if (/一区/.test(level)) paperW = 4
    else if (/二|三|四区|SCI/.test(level)) paperW = 3
    else if (/核心/.test(level)) paperW = 2
    else if (/会议/.test(level)) paperW = 2
    else paperW = 2
  } else if (level !== '无' && level !== '') {
    paperW = 1
  }
  score += paperW
  let paperJ
  if (!hasPaper) {
    paperJ = level === '无' || level === ''
      ? '无产出。这个维度是空的，靠排名和科研讲述补，别硬编'
      : '有产出但不是一作，权重打折'
  } else if (paperW >= 4) {
    paperJ = '这是最硬的通货，优先放大，可以直接冲 top 项目'
  } else if (paperW >= 3) {
    paperJ = '一作 SCI 在手，属于能打的水平，重点讲清研究问题和方法'
  } else {
    paperJ = '有共一/会议一作，够用但不够强。要讲清你的具体贡献，别只说"参与"'
  }
  items.push({
    item: '论文',
    value: hasPaper ? `${level}（一作/共一）` : level,
    weight: paperW,
    judgement: paperJ,
  })

  // 竞赛
  const comp = String(args.topCompetition ?? '无').trim()
  let compW = 0
  if (/国家级一等|国一/.test(comp)) compW = 3
  else if (/国家级二三|国二|国三/.test(comp)) compW = 2
  else if (/省级特/.test(comp)) compW = 2
  else if (/省级/.test(comp)) compW = 1
  score += compW
  items.push({ item: '竞赛', value: comp, weight: compW, judgement: compW >= 2 ? '有分量，可作差异化' : '辅助项，不构成决定因素' })

  // 科研经历
  const rd = String(args.researchDepth ?? '').trim()
  let rdW = 0
  let rdJ = ''
  if (/有产出且能讲清/.test(rd)) { rdW = 3; rdJ = '能讲清比有多少更重要，面试直接决定成败' }
  else if (/有参与无产出/.test(rd)) { rdW = 1; rdJ = '要练到能讲清边界：你做了什么、没做什么' }
  else if (/几乎没有/.test(rd)) { rdW = 0; rdJ = '短板明显，先补一段连续性经历' }
  if (rd !== '') {
    score += rdW
    items.push({ item: '科研经历', value: rd, weight: rdW, judgement: rdJ })
  }

  // 汇总档位
  const maxScore = 4 + 5 + 3 + 5 + 3 + 3
  const ratio = score / maxScore

  // 往届去向：同校同专业的真实天花板，比任何加权都准
  const prev = String(args.previousPlacements ?? '').trim()
  if (prev !== '') {
    items.push({
      item: '往届去向',
      value: prev,
      weight: 0,
      judgement: '这是最硬的定位锚点。往届能去的学校，说明本校生源在这些院校有接收先例；'
        + '往届没去过 top 项目，不代表不能去，但需要额外理由（顶刊、强推荐、导师直接认可）',
    })
  }

  let reach
  let match
  let safe
  let degree

  // 阈值口径：满分 23。论文是加分项不是必需品，所以不设高分门槛，
  // 多数拿到推免资格的 211 前列学生落在 0.33~0.55，正好对应"985 中段可冲"。
  if (ratio >= 0.68) {
    reach = '清北华五（材料/机械/计算机等优势学院）'
    match = 'C9 与强 985（北航、哈工大、华科、北理）'
    safe = '211 头部与 985 中段'
    degree = '直博或学硕均可，若已有明确课题组优先直博'
  } else if (ratio >= 0.52) {
    reach = '华五边缘学院 / C9'
    match = '985 中上（北航、北理、华科、哈工大）'
    safe = '211 强校与 985 中下'
    degree = '学硕为主，产出突出可试直博'
  } else if (ratio >= 0.34) {
    reach = '985 中段（含华五冷门学院）/ C9 冷门方向'
    match = '211 强校与行业特色 985'
    safe = '211 常规与双一流学科高校'
    degree = '学硕为主；若目标是好学校，专硕名额更多、更容易进'
  } else {
    reach = '985 冷门学院 / 211 强校'
    match = '211 常规'
    safe = '本校或双一流学科高校'
    degree = '专硕为主，先确保有学上'
  }

  return {
    items,
    totalScore: score,
    maxScore,
    ratio: Number(ratio.toFixed(2)),
    suggestion: { reach, match, safe, degree },
    summary: `综合 ${score}/${maxScore}（${(ratio * 100).toFixed(0)}%）。`
      + `建议 冲：${reach}；稳：${match}；保：${safe}。培养类型倾向：${degree}。`
      + (prev !== ''
        ? ` 往届去向「${prev}」是更可靠的校准依据——若往届已有人进某档，该档对你这届就是可及的。`
        : '')
      + ' 分档是投递策略，不是录取概率。',
  }
}

// ---------------------------------------------------------------- 注册

export const name = 'dsh-materials-phd'
export const inject = ['tools', 'skills']

export function apply(ctx, config) {
  const registered = []

  try {
    registered.push(ctx.tools.register({
      name: SCHOOL_TOOL.name,
      description: SCHOOL_TOOL.description,
      parameters: SCHOOL_TOOL.parameters,
      async execute(args) {
        return querySchools(args ?? {})
      },
      presentCall: a => ({
        card: 'generic',
        title: `院校库: ${a.school || a.direction || a.tier || '全部'}`,
        kind: 'other',
        rawInput: a,
      }),
    }))
  } catch (error) {
    ctx.logger?.warn?.(`dsh-materials-phd: 注册 ${SCHOOL_TOOL.name} 失败：${error?.message ?? error}`)
  }

  try {
    registered.push(ctx.tools.register({
      name: FACULTY_TOOL.name,
      description: FACULTY_TOOL.description,
      parameters: FACULTY_TOOL.parameters,
      async execute(args) {
        return searchFaculty(args ?? {})
      },
      presentCall: a => ({
        card: 'generic',
        title: `教师检索: ${[a.school, a.college, a.direction].filter(Boolean).join(' ') || '全部'}`,
        kind: 'other',
        rawInput: a,
      }),
    }))
  } catch (error) {
    ctx.logger?.warn?.(`dsh-materials-phd: 注册 ${FACULTY_TOOL.name} 失败：${error?.message ?? error}`)
  }

  try {
    registered.push(ctx.tools.register({
      name: CORPUS_TOOL.name,
      description: CORPUS_TOOL.description,
      parameters: CORPUS_TOOL.parameters,
      async execute(args) {
        return searchCorpus(args ?? {})
      },
      presentCall: a => ({
        card: 'generic',
        title: `方法论检索: ${a.query ?? ''}`,
        kind: 'other',
        rawInput: a,
      }),
    }))
  } catch (error) {
    ctx.logger?.warn?.(`dsh-materials-phd: 注册 ${CORPUS_TOOL.name} 失败：${error?.message ?? error}`)
  }

  try {
    registered.push(ctx.tools.register({
      name: SCORE_TOOL.name,
      description: SCORE_TOOL.description,
      parameters: SCORE_TOOL.parameters,
      async execute(args) {
        return evaluate(args ?? {})
      },
      presentCall: a => ({
        card: 'generic',
        title: '背景评估',
        kind: 'other',
        rawInput: a,
      }),
    }))
  } catch (error) {
    ctx.logger?.warn?.(`dsh-materials-phd: 注册 ${SCORE_TOOL.name} 失败：${error?.message ?? error}`)
  }

  // 注册 skill
  let skillRegistered = false
  try {
    const skillPath = join(PACKAGE_DIR, 'skills', 'materials-phd-consult', 'SKILL.md')
    if (existsSync(skillPath)) {
      const raw = readFileSync(skillPath, 'utf8')
      const fm = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(raw)
      const fields = {}
      let body = raw
      if (fm) {
        for (const line of fm[1].split(/\r?\n/)) {
          const m = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line)
          if (m) fields[m[1]] = m[2].trim().replace(/^['"]|['"]$/g, '')
        }
        body = raw.slice(fm[0].length)
      }
      const dispose = ctx.skills.register({
        name: 'materials-phd-consult',
        description: fields.description
          ?? '保研定位与院校推荐：冲稳保分档、直博学硕专硕判定、英语适配、交叉方向、导师查找方法。',
        ...(fields.whenToUse === undefined ? {} : { whenToUse: fields.whenToUse }),
        source: 'runtime',
        invocation: { modelInvocable: true, userInvocable: true },
        resourceBase: { kind: 'directory', path: join(PACKAGE_DIR, 'skills', 'materials-phd-consult') },
        metadata: { package: 'dsh-materials-phd', upstreamName: fields.name },
        content: `${body.trimEnd()}\n\n## Bundled resources\n\n资源根目录：\`${PACKAGE_DIR}\`\n`
          + '`data/schools.json` 是院校库，`corpus/` 是方法论文档索引。两个目录的内容都要通过工具读取，不要直接整目录加载。\n',
      })
      registered.push(dispose)
      skillRegistered = true
    }
  } catch (error) {
    ctx.logger?.warn?.(`dsh-materials-phd: 注册 skill 失败：${error?.message ?? error}`)
  }

  const data = loadSchools()
  ctx.logger?.info?.(
    `dsh-materials-phd: 已注册 ${registered.length} 项（4 工具${skillRegistered ? ' + 1 skill' : ''}），`
    + `院校库 ${(data.schools ?? []).length} 所学校，教师名录 ${loadFaculty().rows.length} 人`,
  )

  return () => {
    for (const dispose of registered) {
      try { dispose() } catch { /* 忽略清理异常 */ }
    }
  }
}
