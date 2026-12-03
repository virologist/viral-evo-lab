#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_scope.py —— 专家包落盘前自检（P2 · 2026-10-14）
执行：检查修改/新增的 .md/.py 是否含"项目特定叙事"（违反两仓分层纪律）
用法：python3 scripts/check_scope.py [paths...（默认全仓 .md/.py）]
退出码：0=clean；3=含项目特定叙事
边界：仅做"机械关键词检查"（确定性），判断"该不该"留给 LLM 审阅
纪律契约：GOVERNANCE_BOUNDARIES.md

注：只禁"具体事件级污染"（具体 PMID/事故位点/具体错误值/事故日）；
不禁"领域共享知识"（H5Nx 通用知识、糖基化常识、位点列表）——后者是
专家包存在的根本理由（包就是为某领域服务，共享领域知识不等于污染）。
"""
import re
import sys
from pathlib import Path

# R4.2/R4.3：复用单一事实源的不可见字符检测（Cc/Cf/U+FFFD），避免内联判定与守卫漂移
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _text_guard import (  # noqa: E402
    has_forbidden, _EQUIV_TRANS, CJK_KEEP_RANGES, cjk_keyword_subsequence)

# R4.24（盲检 A🔴2，族①）：字母侧投影的后顾此前仅 `[A-Za-z0-9]`，
# `告。pre-backup-2024`（U+3002 前邻为 CJK）无法投影为 `.`，事故 backup
# 命名隐身 → clean/0。CJK 表意文字同样可合法充当命名/句读前邻，纳入后顾。
# 单一事实源：字符类由 CJK_KEEP_RANGES 生成，与 _text_guard 白名单同步。
_CJK_CLASS = "".join(
    chr(lo) + "-" + chr(hi) for lo, hi in CJK_KEEP_RANGES)
_LETTER_SIDE_CLASS = "[A-Za-z0-9" + _CJK_CLASS + "]"

# R4.21（盲检 B🔴6）：紧凑投影的分隔符字符集此前硬编码 `。．｡` / `,，`，
# 漏掉 _text_guard._EQUIV_TRANS 中的多语小数点（U+066B/00B7/30FB/FF61/
# 2022/06D4/0387/2027/FF0E）与阿拉伯千分位（U+066C）。根因修：从单一事实源
# _EQUIV_TRANS **反向提取**所有映射为 '.' 或 ',' 的源字符，投影集自动随
# 单一事实源扩展，不再枚举（枚举补不完）。
# R4.24（盲检 B🔴2，族③）：ASCII 数字间分隔符（' ′ ’ - : _）此前不在
# 投影集，`20'58%` / `PP 41-034380` 经 normalize_for_matching 剥除分隔符后
# 黑名单字面量（`20\.58%` / `PP\s*41034380`）永假 → clean/0。与多语小数点
# 同口径：双投影策略——同一分隔符既投影为 `.`（小数点型）又剥离（分组型），
# 两种语境都覆盖（R4.21 既有策略）。
_ASCII_NUM_SEPS = "'’′-:_"  # ASCII 单引号 + U+2019 右单引号 + prime + 连字符 + 冒号 + 下划线
# R4.25（盲检 A🔴2/B🔴1，族①根治）：句点类投影集改为**无界语义判据**——
# 非码点枚举。三来源动态生成：① _EQUIV_TRANS 值为 '.' 的键（既有）② 名称
# 含 FULL STOP 的 Po 字符（覆盖 DANDA U+0964 / U+2E3C STENOGRAPHIC FULL STOP
# / Armenian U+0589 等一切句点语义标点，R4.24 曾仅枚举 4 个 → DANDA/2E3C 绕过）
# ③ NFKC 归一化后为 '.' 的字符（兜底 CJK 兼容句点等）。
# ASCII `.` 显式纳入（投影目标本身，非 _EQUIV_TRANS 键）。
# 注意：全角 `．`/`｡` NFKC→'.' 已被 ③ 覆盖，仍显式列出以固定语义。
def _fullstop_seps() -> str:
    import unicodedata as _u
    seps = {ord("."), ord("。"), ord("．"), ord("｡")}
    for cp in range(0x110000):
        try:
            ch = chr(cp)
        except ValueError:
            continue
        if _u.category(ch) != "Po":
            continue
        name = _u.name(ch, "")
        if "FULL STOP" in name or _u.normalize("NFKC", ch) == ".":
            seps.add(cp)
    return "".join(sorted(chr(cp) for cp in seps))


_DOT_SEPS = _fullstop_seps()
# 注意：ASCII 分隔符**不能**进 _DOT_SEPS——那会让字母侧投影把 `pre-backup`
# 的 `-` 也投影成 `.`，破坏 `\.pre-` 黑名单字面量。只在下方「数字间」窄
# 投影中单独处理（两侧均须为数字）。
# ASCII 逗号是千分位投影的目标字符本身（_EQUIV_TRANS 的值而非键），须显式纳入。
_COMMA_SEPS = "".join(sorted(
    chr(k) for k, v in _EQUIV_TRANS.items() if v == ",")) + "，,"
_DOT_CLASS = "[" + re.escape(_DOT_SEPS) + "]"
_COMMA_CLASS = "[" + re.escape(_COMMA_SEPS) + "]"

# 项目特定叙事黑名单（关键词式；命中即疑似污染）
# 原则：禁"具体事件"（错案位点+具体数字+具体PMID+具体事故日）
# 不禁"领域通用"（糖基化、亚型名、位点符号本身）
# B5（2026-11-07）：移除单点事故的位点断言/短语模式（A156T*、编号映射错误、
# G140 mapping error 等具体事件记忆）——黑名单只保留「结构性污染信号」
# （具体 PMID/commit 片段/错误数值/草稿状态），位点级叙事防复发改由
# spawn 时的知识态注入（R11）+ T1 审判关卡承担。具体事件史归工作空间 ledger。
# R4.8（盲检 A🟠2/B🟠）：同名治理正本在任意目录均享受豁免 → 伪造目录绕过。
# 改为包内绝对路径精确匹配，仅真治理正本与本脚本自身豁免。
_PKG_ROOT = Path(__file__).resolve().parent.parent
_GOV_DOC = (_PKG_ROOT / "GOVERNANCE_BOUNDARIES.md").resolve()
_SELF_EXEMPT = frozenset((_GOV_DOC, (_PKG_ROOT / "scripts" / "check_scope.py").resolve()))

PATTERNS = [
    re.compile(r"PP\s*41034380"),                                # 具体 PMID
    re.compile(r"\.pre-[A-Za-z0-9_-]+"),                          # 特定事故的 backup 命名
    # R4.25（盲检 B🔴1，族①根治）：`\.pre-` 依赖「前邻字符投影为 .」，而投影
    # 前邻集是码点枚举（CJK 常用区/扩展A、DANDA、U+2E3C…枚举补不完）——
    # `告\u0964pre-backup-2024`（DANDA 前邻）不投影 → 字面量失配 → clean/0。
    # 根治（无界语义判据）：黑名单模式本身对前邻无界——事故 backup 命名的
    # 稳定特征是 `pre-<名>-<数字日期>` 尾缀日期，要求「任意非字母数字可见
    # 前邻 + pre-xxx-数字」即命中，不再依赖前邻投影完整。与 `\.pre-` 互补
    # （后者仍拦无日期尾缀的 `.pre-xxx` 命名）。合法裸 `pre-backup`（技术
    # 术语、无日期尾缀）不命中，零误伤。
    # R4.26（盲检 A🔴3，族①根治兑现）：R4.25 把前邻改无界却让名字段仍是
    # ASCII 枚举 `[A-Za-z0-9_-]*`——`告。pre-备份-2024` 中文名躲过两条模式。
    # 根治（无界语义判据）：事故 backup 命名的稳定特征 = `pre-` + 任意名
    # （非空白）+ 数字日期尾缀；名字段不再枚举字符集，用 `\S*` 无界覆盖
    # 中文/任意脚本/符号名。合法裸 `pre-backup`（无日期尾缀）不命中。
    # R4.28（盲检 F6，族①真根治）：前邻依赖是**归一化合并副作用**——
    # normalize_for_matching 会剥除 ASCII 空白 → `a pre-backup-2024` 归一为
    # `apre-backup-2024` → 负向前瞻判「前邻是字母」→ 模式永不命中 → clean/0。
    # R4.25/R4.26/R4.27 三轮都声称「无界前邻」，实为「前邻投影有界」——
    # 只要判据依赖「前邻必须是某个非字母数字字符」，归一化合并就会把它吃掉。
    # 根治：**不再要求任何前邻**——事故 backup 命名的稳定特征是
    # `pre-` + 任意名 + 数字尾缀，命中判据只看这一段本身。
    # 合法裸 `pre-backup`（技术术语、无数字尾缀）仍不命中，零误伤。
    # 与 `\.pre-` 互补（后者仍拦无日期尾缀的 `.pre-xxx` 命名）。
    re.compile(r"pre-\S*\d"),
    # R4.28（盲检 F10，族①真根治）：事故值 / commit 片段的**边界判据**由
    # 「非数字非字母」改为「非数字」。旧判据 `(?![0-9A-Za-z])` 显式排除尾随
    # 字母 → `1094x` / `abc1094def` / `0.2058x` 整体绕过（commit hash 片段
    # 本就嵌在更长 hash 中，尾随字母是常态而非「非数字边界」）。
    # 改为「非数字」后：字母尾随照拦，而 `10945`（数字延续）仍不命中——
    # 与旧判据在数字侧完全同口径，只放开了字母侧（那正是漏检面）。
    re.compile(r"1094(?!\d)"),                                                  # commit hash 片段
    re.compile(r"20\.58%"),                                      # 事故具体错误值
    re.compile(r"0\.2058(?!\d)"),                                              # 事故具体错误值（裸数字）
    re.compile(r"\[39,40\]|\[40,39\]"),                          # 事故草稿引用号冲突
    re.compile(r"v6\.6\s*草稿"),                                 # 事故草稿状态
    re.compile(r"d211094"),                                      # 事故 commit
    re.compile(r"位置_?映射.*错"),                                # 事故类别
    # R4.25（盲检 A🔴2/B🔴1，族①根治）：扩展A/扩展B/兼容区字符插进「位置
    # 映射错」隔断子串（normalize_for_matching 白名单已收窄常用区，隔断字符
    # 应被剥除——但若隔断字符**本身**被白名单剥除后恢复正常，此变体已由
    # is_kept_cjk 收窄根治；本伴随模式兜底「隔断字符恰好不在剥除集」的
    # 未来邻界：`位置` 与 `映射` 之间允许**任意非常用区CJK**的短隔断。
    re.compile(r"位置[^一-鿿]{1,3}映射.*错"),                     # 事故类别（隔断容忍）
    re.compile(r"mapping.*error.*G140"),                        # 事故类别（英文）
    re.compile(r"NetNglyc.*错|NG.*错误"),                        # 工具结果错
]

# R4.30（盲检 A🟠，族①）：事故类别短语「位置映射错」插入常用汉字（位置的
# 映射错）后投影仍全 CJK、精确子串失配 → clean/0 fail-open。与撞限词共用
# 单一事实源 cjk_keyword_subsequence（子序列语义判据）。max_span=2 限定为
# 「紧凑短语」语义——允许插入 1~2 个填充字（的/之/了），但跨度很大的正常
# 句子（"关于位置的映射关系出错"）不命中，防 fail-close 误伤。
_CJK_ORDER_PATTERNS = (("位置映射错", 2),)

# R4.28（盲检 F10，族①真根治）：PPID 的**纯数字 token 归一 + 子串命中**。
# 根因：`PP\s*41034380` 是精确字面量，只容忍**空白**分隔 → `PP 41.034380`
# （点分隔）/ `PP41.034380` 整体绕过；既有「数字间分隔符投影」管线把
# **单个** `.` 保留为小数点（合法语义），点分隔 PPID 因此仍失配。
# 根治：定位 PP 标记 → 取其后的「数字/分隔符」片段 → 把该片段**归一为纯数字
# token**（剥除全部非数字分隔符）→ 对纯数字 token 做子串命中。与
# 「commit hash 片段本就嵌在更长 hash 中」的语义同构，且不限分隔符种类
# （点/逗号/顿号/斜杠/下划线…一律视为同一 PMID 的分隔写法）。
# R4.28 复核（主代理独立复现）：原 `(?![A-Za-z0-9])` 把 `PP41.034380`
# （PP 与数字紧邻、无空白）排除在外——真实事故文本常写成 `PP41034380`
# （既有 PATTERNS 已覆盖该形态），但点分隔的紧凑写法 `PP41.034380` 因前邻
# 判据漏掉。语义修正：标记后允许紧邻数字（数字本就是 PMID 的一部分），
# 只排除字母/下划线（避免 `APP41034380` 之类更长标识符被误命中）。
# 左边界同理：`APP41034380` 的 PP 是更长标识符 APP 的子串，不构成独立标记；
# 只排除 ASCII 字母/数字/下划线紧邻（CJK 紧邻视为独立标记，与 PATTERNS 同口径）。
_PPID_MARK = re.compile(r"(?<![A-Za-z0-9_])PP(?![A-Za-z_])")
_PPID_DIGITS = "41034380"


def _ppid_hit(text: str) -> bool:
    """PPID 是否出现在 text 中（点/逗号/空白等分隔写法视作同一 PMID）。

    实现为「定位标记 → 取片段 → 片段归一为纯数字 token → 子串命中」，
    不做全文本投影（避免把无关正文压成数字造成误伤，也不引入回溯正则的
    灾难性回溯面）。
    """
    for m in _PPID_MARK.finditer(text):
        j = m.end()
        while j < len(text) and text[j].isspace():
            j += 1
        k = j
        while k < len(text) and (text[k].isdigit() or
                                 (not text[k].isspace() and not text[k].isalpha())):
            k += 1
        digits = "".join(ch for ch in text[j:k] if ch.isdigit())
        if _PPID_DIGITS in digits:
            return True
    return False


def check_file(p: Path) -> list:
    """返回该文件中疑似项目特定叙事的行号+内容列表。"""
    hits = []
    if p.suffix.lower() not in (".md", ".py"):
        return hits
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as e:
        # R4.2（盲检🔴6）：R4.1 把不可解码当"无命中"实为 fail-open——UTF-16
        # 污染文件被整体跳过 → 误判 clean EXIT=0。改为记一条"无法核验"命中，
        # 由 main 判 EXIT=3（与 validate_contracts/check_gates 的 fail-closed 同口径）。
        return [(-1, "UNREADABLE", f"{type(e).__name__}: 文件不可解码，无法核验是否含项目特定叙事")]
    if has_forbidden(text):
        # 无 BOM UTF-16 的 NUL/Cf 零宽字符交错是合法 UTF-8，解码不抛异常——显式检测
        return [(-1, "UNREADABLE", "含 Cc/Cf 不可见字符或 U+FFFD（疑二进制污染），无法核验")]
    # R4.14（盲检 A🔴5）：非 Mn 的 Sm/Po/Pd 符号插进事故值（10⬰94/10！94）
    # 同样让黑名单正则静默失配 → clean。用匹配用途归一化剥除非 ASCII 符号。
    from _text_guard import normalize_for_matching  # R4.10: 事故值全角归一化
    # R4.18（盲检🔴6）：原逐行匹配使「位置映射\n错误」跨行拆段后每行都
    # 不含完整黑名单词 → clean fail-open。黑名单词义完整即可，行边界无
    # 语义——追加**全文归一化扫描**（换行被 normalize_for_matching 剥除，
    # 跨行叙事自动接续）。逐行扫描保留用于精确行号报告与治理正本注释豁免。
    full_norm = normalize_for_matching(text)
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = normalize_for_matching(raw_line)
        # R4.6（盲检🔴 B3）：原实现把整行 `#`/`//` 开头的行全部跳过——md 标题
        # （`# 事故复盘：PP 41034380`）同样以 `#` 开头 → 事故叙事藏在标题里即可
        # 绕过 scope 检查 → 误判 clean EXIT=0（fail-open）。
        # 收窄豁免：仅当黑名单命中位于「注释标记之后紧邻的注释正文」且该行本身
        # 是代码注释（`# ` / `// `）时跳过——但 md 的 `# ` 标题无法仅凭前缀区分。
        # 正确处理：不再按前缀整行跳过，而是**照常扫描所有行**；脚本自检误报问题
        # 由 GOVERNANCE_BOUNDARIES.md 白名单处理（维持原特例），其余文件一视同仁。
        stripped = line.strip()
        # R4.7（盲检 B🟠2）：原用 `str(p)` 子串匹配 → 目录名
        # `GOVERNANCE_BOUNDARIES.md_evil/evil.md` 也命中豁免，事故的标题叙事
        # 再次被放行。改为文件名精确相等（治理正本只有一个）。
        is_governance_doc = p.resolve() == _GOV_DOC
        for pat in PATTERNS:
            m = pat.search(line)
            if not m:
                continue
            # 仅豁免：治理正文本身，且命中在行首注释标记之后（自描述黑名单词场景）
            if is_governance_doc and stripped.startswith(("#", "//")):
                continue
            hits.append((lineno, pat.pattern, line.strip()[:80]))
            break
        # R4.30（盲检 A🟠，族①）：事故类别短语的子序列语义判定（紧凑短语，
        # max_span 限跨度防长句误伤）。与正则命中同一豁免口径：治理正本注释
        # 自描述场景跳过。用 break 语义只计一次（与上方 PATTERNS 循环一致）。
        else:
            for phrase, span in _CJK_ORDER_PATTERNS:
                if cjk_keyword_subsequence(phrase, line, max_span=span):
                    if is_governance_doc and stripped.startswith(("#", "//")):
                        continue
                    hits.append((lineno, f"{phrase} (子序列语义)", line.strip()[:80]))
                    break
    # R4.18（盲检🔴6）：全文扫描补跨行拆段。仅收黑名单命中且尚未被逐行
    # 捕获的 pattern（用 pattern 去重，避免同一污染重复计数）。
    seen_pats = {h[1] for h in hits}
    for pat in PATTERNS:
        if pat.pattern in seen_pats:
            continue
        if pat.search(full_norm):
            hits.append((-1, pat.pattern, full_norm.strip()[:80]))
    # R4.32（v1.5.48 复测补漏，族③调用点缺失）：事故类别子序列判定此前
    # 只在逐行循环里做——跨行拆段（位置的映\n射错）后每行投影都不满足
    # max_span 窗口 → clean/0 fail-open（主代理 v1.5.48 复测坐实；poll 侧
    # 因全文检测无此洞）。补全文扫描调用点：normalize_for_cjk_keyword 剥
    # 换行，跨行拆段在投影后连续、窗口内命中；正常长句散落词序跨度大不
    # 误伤。与逐行命中用同一标签去重（seen_pats 含子序列标签）。
    for phrase, span in _CJK_ORDER_PATTERNS:
        tag = f"{phrase} (子序列语义)"
        if tag in seen_pats:
            continue
        if cjk_keyword_subsequence(phrase, full_norm, max_span=span):
            hits.append((-1, tag, full_norm.strip()[:80]))
            seen_pats.add(tag)
    # R4.19（盲检 A🔴1/B🔴3/B🔴4）：匹配用途归一化剥离中文句号 U+3002
    # （`20。58%`→`2058%`）与保留千分位逗号（`PP 41,034,380` 字面量失配）
    # 使事故值/PMID/commit 黑名单永假。根因修在匹配侧再加**数字紧凑投影**：
    # 在**原文**上只把「数字与数字之间」的句号型小数点归一为 `.`、千分位
    # 逗号剥离，再走同一 normalize_for_matching（否则 U+3002 已被上一步
    # 剥掉无法恢复）。不改原文、不影响句尾句号（非数字间）与合法字段边界
    # （逗号后非数字）。此投影局部于 check_scope——不动 normalize_for_matching
    # 本身（verify_numbers 侧 `n = 94。结论` 的合法中文句号须保持）。
    # R4.20（盲检 B🔴1/B🔴2）：原投影要求分隔符两侧**紧邻**目标字符，
    # `20。 58%` / `41, 034,380` / 全角逗号 `41，034` 均因空白或非 ASCII
    # 逗号漏投影 → 后续 normalize_for_matching 剥掉句号、保留逗号 →
    # 黑名单字面量永假。根因修：投影本身按「分隔点 + 两侧空白」语义匹配，
    # 并纳入全角逗号 U+FF0C；仍只作用于数字/字母之间，不动句尾标点。
    compact_src = re.sub(r"(?<=\d)\s*" + _DOT_CLASS + r"\s*(?=\d)", ".", text)
    # R4.25（盲检 B🔴5，族①根治）：数字间分隔符投影改**无界语义判据**——
    # R4.24 的 `_ASCII_NUM_SEPS` 6 码点枚举补不完（`20/58%` 的 `/` 等 11 个
    # ASCII 标点全绕过）。数字间**任意单字符非数字非空白非点非逗号**一律
    # 双语境投影：小数点型→`.`（进 compact 管线被扫描）、分组型→剥离
    # （下方 strip 扫描）。只匹配数字间单字符，不误伤字母侧 `pre-backup`。
    # R4.26（盲检 A🔴1/B🔴2，族①根治兑现）：R4.25 声称「无界」却仍是单字符
    # 量词——`20//58%` / `20··58%` 两段分隔符 run 永不投影 → 黑名单恒假。
    # 根治：数字间**任意长度**非数字/非空白/非点非逗号 run 整体投影为 `.`
    #（非码点枚举、非长度上限），一次覆盖任意长度分隔符。正字对照：
    # `成本 20//58 是可选写法` 无 `%` → 投影成 `20.58` 不命中 `20\.58%` → clean。
    # R4.27（盲检 A🔴3/B🔴5，族①真根治）：R4.26 的 `[^\d\s.,]+` 把 `.`/`,`
    # 排除在 run 外，由「合法分隔符字符组成的多字符 run」（`20..58` /
    # `20,,58` / `20.//58`）永不投影 → 黑名单 `20\.58%` 恒假。根治：数字间
    # **任意长度 ≥2 的分隔符 run（含点/逗号）**整体投影为 `.`；单个 `.`
    # 保持原样本形态（黑名单 `20\.58%` 直接命中）、单个 `,` 由下方千分位
    # stripped 语境剥离。`{2,}` 是「多字符 vs 单字符合法分隔符」的语义界，
    # 非码点枚举、非上限补丁。正字：`20//58` 无 `%`→投影 `20.58` 不命中→clean。
    # R4.27 修正：{2,} 只覆盖多字符 run，漏了 R4.25 的单字符非点逗号分隔
    # （`41٫034380` 的 U+066B、`20/58%` 的 `/`）。两种语境并集：
    #   ① 单字符非数字/非空白/非点/非逗号（R4.25 单字符语境）
    #   ② 任意长度 ≥2 的分隔符 run（含点/逗号，R4.27 混合 run 语境）
    # 单个 `.` / `,` 仍保持原样（合法小数/千分位，黑名单直接命中）。
    _ANY_NUM_SEP = r"(?<=\d)\s*(?:[^\d\s.,]|[^\d\s]{2,})\s*(?=\d)"
    compact_src = re.sub(_ANY_NUM_SEP, ".", compact_src)
    # `.pre-backup-...` 黑名单前置可为字母（`file。pre-...`），句号同样
    # 充当分隔点；字母侧同样归一。
    compact_src = re.sub(r"(?<=" + _LETTER_SIDE_CLASS + r")\s*" + _DOT_CLASS +
                         r"\s*(?=[A-Za-z0-9])", ".", compact_src)
    compact_src = re.sub(r"(?<=\d)\s*" + _COMMA_CLASS + r"\s*(?=\d)", "", compact_src)
    seen_pats = {h[1] for h in hits}
    if compact_src != text:
        compact_norm = normalize_for_matching(compact_src)
        for pat in PATTERNS:
            if pat.pattern in seen_pats:
                continue
            if pat.search(compact_norm):
                hits.append((-1, pat.pattern, compact_norm.strip()[:80]))
                seen_pats.add(pat.pattern)
    # R4.21（盲检 B🔴6）：多语小数点（U+066B/30FB/00B7…）可能是千分位语义
    # （`41٫034380` 即 41034380），上一步投影成 `41.034380` 后点被保留，
    # 黑名单字面量仍失配。根因修：再做一次「数字间任何分隔符一律剥离」的
    # 紧凑投影（千分位语义），两种投影都扫——点型保小数点、剥离型保分组，
    # 覆盖同一字符的两种语境，不误伤合法文本（只匹配数字间的分隔符）。
    # R4.25（盲检 B🔴5，族①根治）：数字间**任意**分隔符的分组型语境剥离——
    # 无界语义判据（非码点枚举），与小数点型投影（上方 compact 管线内
    # _ANY_NUM_SEP）互补，覆盖同一字符的两种语境。只匹配数字间单字符，
    # 不误伤字母侧（`pre-backup`）与句尾标点。
    # R4.26（族①根治兑现）：与上方 compact 管线同口径——数字间任意长度
    # 分隔符 run 整体剥除（分组型语境），覆盖 `20//58` / `20··58` 多字符变体。
    # R4.27（族①真根治）：与上方 compact 管线同口径——数字间**任意长度 ≥2
    # 的分隔符 run（含点/逗号）**整体剥离（分组型语境），覆盖 `20..58` /
    # `20,,58` / `20.//58` 多字符变体。单字符 `.` / `,` 维持既有单字符投影。
    stripped = re.sub(r"(?<=\d)\s*(?:[^\d\s.,]|[^\d\s]{2,})\s*(?=\d)", "", text)
    if stripped != text:
        strip_norm = normalize_for_matching(stripped)
        for pat in PATTERNS:
            if pat.pattern in seen_pats:
                continue
            if pat.search(strip_norm):
                hits.append((-1, pat.pattern, strip_norm.strip()[:80]))
                seen_pats.add(pat.pattern)
    # R4.28（盲检 F10，族①真根治 · 调用点补齐）：上面定义的 `_ppid_hit()`
    # 是纯数字 token 归一的语义判据（点/逗号/空白等分隔写法视作同一 PMID），
    # 但上一批施工只落了函数定义、**未接入 check_file 判定链** → 死代码，
    # `PP 41.034380` 仍 clean/0。根因：判据实现与判据消费脱节（同族③纪律的
    # 「生产者存在但消费者缺席」——与 L3 的 workflow 字段死代码同构）。
    # 根治：在全文归一化扫描之后追加语义判定调用，与正则命中同通道记账。
    # 注意：必须在**原文 text**上判（不是 compact/strip 投影），因为投影已把
    # 点分隔保留或剥离，语义判据自身负责归一，不依赖投影结果。
    if _ppid_hit(text):
        hits.append((-1, r"PP\s*41034380 (语义归一)", text.strip()[:80]))
    return hits


def main() -> int:
    # C5（2026-11-07）：--help 支持（argparse 接管路径参数，默认全仓）
    import argparse
    ap = argparse.ArgumentParser(
        description="专家包落盘前自检：检查 .md/.py 是否含项目特定叙事（两仓分层纪律，详见 GOVERNANCE_BOUNDARIES.md）")
    ap.add_argument("paths", nargs="*", help="待检路径（默认全仓 .md/.py）")
    args = ap.parse_args()
    base = Path(__file__).resolve().parent.parent
    if args.paths:
        # R4.21（盲检 A🔴4）：原实现把显式参数逐字当文件路径，传目录时
        # check_file 对无 .md/.py 后缀的目录直接返回 []，检查 0 个文件却
        # 输出「全部干净」 EXIT=0——空工作量被当成功。根因修：显式路径
        # 同样展开为文件集（目录 rglob 收 .md/.py），展开后为空即结构错误。
        targets = []
        for raw in args.paths:
            p = Path(raw)
            if p.is_dir():
                targets.extend(f for f in p.rglob("*")
                               if f.is_file() and f.suffix.lower() in (".md", ".py"))
            else:
                targets.append(p)
        if not targets:
            print("❌ 待检路径展开后无 .md/.py 文件（拒绝以零检查量报 clean）",
                  file=sys.stderr)
            return 3
    else:
        targets = [p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in (".md", ".py")]
    # 自检豁免：本脚本自身 + 纪律契约 + .learnings/（本身记录具体事件）
    # R4.7（盲检 B🟠2）：原用 `x in str(t)` 子串匹配 → 任何路径里含
    # `GOVERNANCE_BOUNDARIES.md` 字样的目录（如 ..._evil/）整目录被跳过，
    # 标题叙事二次绕过。改为文件名精确相等 + 路径段精确相等。
    total = 0
    for t in targets:
        # R4.20（盲检 A🟠7）：`.learnings` 豁免只适用于包内路径；显式传入的
        # 外部文件仅因路径里出现该目录名就被判 clean，是 fail-open 面。
        if t.resolve() in _SELF_EXEMPT or (
                ".learnings" in t.parts and t.resolve().is_relative_to(base)):
            continue
        hits = check_file(t)
        if hits:
            total += len(hits)
            try:
                rel = t.relative_to(base)
            except ValueError:
                rel = t  # 外部路径
            print(f"❌ {rel}: {len(hits)} 处疑似项目特定事件污染")
            for lineno, pat, snippet in hits[:3]:
                print(f"   L{lineno} ({pat!r}): {snippet}")
    if total:
        print(f"\n总计 {total} 处——违反 P2 两仓分层纪律（参见 GOVERNANCE_BOUNDARIES.md）")
        print("  处置：删具体事件/数字/PMID；用通用机制描述代替")
        return 3
    print("✅ clean: 专家包内容均为通用机制/治理/版本，无项目特定事件污染")
    return 0


if __name__ == "__main__":
    sys.exit(main())
