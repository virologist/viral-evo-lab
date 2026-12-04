#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
verify_numbers.py —— 成员产出关键数字核验关卡（V 层 · R12 2026-10-14）
=======================================================================
设计动机：LLM 成员可能编造或错引关键数字（n=/p=/D′/百分比/CI）。
思路：**结构化校验属确定性工程**——对成员产出中的关键数字，自动在
权威源 CSV/JSON（计算产物）中 grep 同值；找不到 = 降级信号。

边界（严格守）：
    本脚本只做「数字存在性核对」这种确定性匹配；
    「这个数字在科学上对不对 / 该不该用」仍是 LLM 与人的判断。

用法：
    # 核验一份成员产出（默认权威源目录 = 04_H5 M 统计链输出）
    python3 verify_numbers.py <产出文件.md> \
        --sources <权威源目录或文件...> [--min-digits 3] [--json]

    # 与装配脚本联动：task_payload 已注入本脚本的成员，可在自检段调用

规则：
    1. 从产出中提取"关键数字模式"：
       - 百分比  (\d+\.?\d*\s*%)
       - n= / n = / (n = xxx)
       - p = 0.xxx / p=xxx
       - D′ / D' = 0.xxx
       - CI [...] 区间两端
    2. 过滤：纯年份(1990-2030)、版本号(v1.2)、表内序号(1. 2. 3.)、行号
    3. 每个数字在权威源集合（*.csv/*.json/*.md 的文本拼接）中做精确 grep
    4. 输出：found / not_found 两清单 + 退出码（0=全found或无数字；5=有not_found）

退出码：0 = 通过；3 = 产出文件缺失/不可解码（证据源不可用）；5 = 存在未溯源数字（envelope 应降级 partial）

R4.1（2026-11-18 · backlog D）：全包禁用 errors="ignore" 静默吞字节——UTF-16/BOM
等畸形编码若被吞成空文本会让「未溯源数字」误放行（fail-open）。一律严格 utf-8-sig
解码 + 捕获 UnicodeError：产出解码失败→契约码 3；权威源解码失败→跳过该源（不进池）。
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

# R4.2（2026-11-19 · 盲检🔴1）：统一严格读守卫——无 BOM UTF-16 的 NUL 交错在
# UTF-8 下是合法字节，单独捕获 UnicodeError 防不住，必须显式检测控制字符。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _text_guard import (read_text_checked, has_split_number,  # noqa: E402
                         normalize_for_extraction)

# 权威数字模式（保守：只抓最易造假/最关键的四类 + CI）
# R4.5：\b → (?<![A-Za-z])——CJK 紧邻（"实验p=0.8" / "样本n=888"）时 \b 不成立
# （CJK 属 \w），导致声明被静默漏掉 → checked=0 → PASS。改用「左侧非 ASCII 字母」
# 判据：CJK/数字紧邻放行提取，ASCII 单词（如 exp=0.8）仍不误抓成 p 值。
# 配合 NFKC 归一化（消费侧 main 中），全角/圈号/上标等价形态一并收敛。
# R4.8（盲检 A🔴1）：守卫层与提取层原各写一套正则（大小写 / 分隔符 / 冒号），
# 11 个声明变体（d'= / ci / CI: / p: / 西里尔 СІ 等）在守卫层判「声明合法」、
# 提取层却零命中 → checked=0 → PASS。根治：提取 PATTERNS 统一大小写不敏感、
# 分隔符 [=:]、CI 可选分隔符，且下方 _DECL_SPEC 的 full_re **直接复用同一对象**。
PATTERNS = [
    ("pct",   re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")),
    # R4.34（盲检 A🔴4，族③口径对齐）：中文统计惯用语「n值/p值」纳入提取
    # 白名单——R4.33 只在守卫层豁免「值」、提取侧不认 → `p值=0.9`（正字，
    # 池外）与 `n值=999`（伪造，池外）都 checked=0 静默 PASS（豁免即隐身）。
    # R4.35（盲检 A🟠8/B🟠1，族③根治）：R4.34 只给 n/p 加「值」后缀而
    # dprime/CI 没加 → `D′值=0.94`/`CI值=[…]` 守卫认、提取不认 → 隐身。
    # 根治（单一事实源）：声明种类集合收敛——n/p/D′/CI 全部支持 `[值]?`
    # 可选惯用后缀，与守卫豁免同一集合；提取值统一支持 `[+-]?` 前缀
    # （科学记法合法，与 dprime/CI 提取既有口径一致，B🟠2 负值/正号误杀
    # 面）与 `[值]?`。右界 `(?![A-Za-z\d.])` 保持（值后紧跟字母不提取）。
    ("n_eq",  re.compile(r"(?<![A-Za-z])n\s*[值]?\s*[=:]\s*([+-]?\d{1,3}(?:,\d{3})+|[+-]?\d{2,6})(?![A-Za-z\d.])", re.I)),
    ("p_val", re.compile(r"(?<![A-Za-z])p\s*[值]?\s*[=:]\s*([+-]?0\.\d+|[+-]?\d\.\d+e-?\d+|[+-]?\d\.\d+)(?![A-Za-z\d.])", re.I)),
    ("dprime",re.compile(r"(?<![A-Za-z])[dD]\s*[′']?\s*[值]?\s*[=:]\s*([+-]?\d{1,3}(?:\.\d+)?)(?![A-Za-z\d.])")),
    ("ci",    re.compile(r"(?<![A-Za-z])CI\s*[值]?\s*(?:[=:]\s*)?[\[（({]\s*([+-]?\d{1,3}(?:\.\d+)?)\s*,\s*([+-]?\d{1,3}(?:\.\d+)?)\s*[\]）)}]", re.I)),
]
# 排除：年份 / 版本号（须带 v 前缀或多级 x.y.z，纯小数如 0.9441 不是版本）/ 纯小数序号
# C6（2026-11-07）：年份 ^20[0-2]\d$ → ^20\d{2}$（原实现 2030+ 失效）
YEAR = re.compile(r"^20\d{2}$")
VERSION = re.compile(r"^[vV]\d+(\.\d+){1,2}$|^\d+\.\d+\.\d+$")

# R4.3（两路盲检交叉验证的 fail-open）：关键标记与数字之间被插入字符时，
# PATTERNS 全部失配 → checked=0 → 「无数字即 PASS」。实测变体：
#   p = 👨‍👩 0.9      （emoji 插在 = 与数字之间）
#   n = ⭐888         （符号插在 = 与数字之间）
# 判据：关键标记（n=/p=/D'/CI）之后的首个非空白字符不是数字 → 标记未接上数字。
# CI 括号形态（"CI [0.1, 0.2]"）不适用此判据（标记后是括号），单独排除。
# R4.7（盲检 A🔴）：\b 在「样本n=」这类 CJK 紧邻处不成立（CJK 属 \w），
# 与 PATTERNS 的 (?<![A-Za-z]) 口径漂移 → CJK 紧邻的空白拆段绕过隔断检测。
# 统一为「仅禁 ASCII 字母紧邻」，与 PATTERNS / DECL_HINT 同口径。
# R4.36（审计 A🔴，族③口径根治）：R4.34/35 只给提取侧 PATTERNS 四类声明
# 补了 `[值]?` 惯用后缀，守卫侧 KEY_MARKERS/DECL_HINT/_DECL_SPEC hint 未同步
# → `D值=0. 94`/`n值=94 5` 守卫认不出声明、提取侧又因值格式失配 → checked=0
# PASS（LRN-033「同模式实现点一次性收口」未执行的产物）。统一补 `[值]?`，
# 与提取侧 PATTERNS 同一集合，杜绝「守卫放行的形态提取不认」(LRN-032)。
KEY_MARKERS = re.compile(
    r"(?:(?<![A-Za-z])n\s*[值]?\s*[=:]|(?<![A-Za-z])p\s*[值]?\s*[=:]|"
    r"[dD]\s*[′']?\s*[值]?\s*[=:]|CI\s*[值]?\s*(?:[=:]\s*)?[\[（({])", re.I)


# R4.9（盲检 B🔴1）：ZWJ(U+200D)/VS16(U+FE0F) 等 Cf/Mn 插在 p/n 与 = 之间，
# has_forbidden 放行（span 左右非数字）、KEY_MARKERS 漏检 → 声明隐身 → PASS。
# 判据：关键标记后紧跟 Cf/Mn 不可见字符再接 =/: → 视为声明被隔断，fail-closed。
_MARKER_GAP = re.compile(
    r"(?<![A-Za-z])[npDdCI]\s*[\u200b-\u200f\u2060-\u206f\ufeff\u200c\u200d\uFE0F\u0300-\u036F\u20d0-\u20ff]{1,}\s*[=:]",
    re.I)


# B🔴1：CI 后直接接括号（CI\u200d[0.1,0.2]）不经过 =/:，单列判据
_MARKER_GAP_CI = re.compile(
    r"(?<![A-Za-z])CI[\u200b-\u200f\u2060-\u206f\ufeff\u200c\u200d\uFE0F\u0300-\u036F\u20d0-\u20ff]{1,}\s*[\[（(]",
    re.I)

# R4.35（族④根治伴生，单一事实源）：声明结构判据的确定性组件——
# _TERM = 声明终止符（= : [ （ ( ）；_TERM_VAL = 终止符后「可解析声明值」
# 的首字符形态（可选正负号后接数字或 CI 括号）；_TERM_RBRACKET = CI 值
# 区间的闭括号。供 has_invisible_marker_gap 的 O(n) C 层锚定用。
_TERM = re.compile(r"[=:[(]")
_TERM_VAL = re.compile(r"\s*[+\-]?(?:\d|[（(\[）)\]])")
_TERM_RBRACKET = re.compile(r"[\]）)}]")


def has_invisible_marker_gap(text: str) -> bool:
    """声明标记与 =/: 之间夹符号/格式/修饰符 → 正则会静默失配，须 fail-closed。

    R4.13（主代理对抗实证）：原只覆盖 Cf/Mn 码点区间，U+2B30（Sm 方块符）
    插在 `p` 与 `=` 之间（p⬰ = 0.94）仍 checked=0 → PASS。码点区间枚举补不
    完，改用 Unicode 类别动态判定：标记（n/p/D'/CI）之后、首个 `=:`/括号之前
    若出现 S*/C*/M* 类字符（符号/格式/修饰，排除空白），即判隔断。合法
    `p = 0.94` / `CI [0.1,0.2]` / `家族 👨‍👩‍👧 n=888`（emoji 在标记前）不受影响。
    """
    if _MARKER_GAP.search(text) is not None or _MARKER_GAP_CI.search(text) is not None:
        return True
    import unicodedata as _ud
    # R4.19（盲检 B🔴2）：Lo（含 CJK 表意文字）隔断同样让 p/n 声明正则失配
    # ——`p量=0.94` / `n量=94`（量 U+91CF 属 Lo）checked=0 → PASS fail-open。
    # 对照：`p§=0.94`（Po）已被同形守卫拦；而 CJK 因「样本量=94」语义合法
    # 在 _is_np_homoglyph 豁免，隔断侧却无对应防线。补 Lo 到 gap_cats：
    # 标记 n/p 后、= 前出现表意文字即视为声明隔断（fail-closed），而
    # 「样本 n = 94」/「p值=0.94」的 CJK 均在标记**之前**或 = 之后，不受影响。
    # R4.20（盲检 B🔴6）：ASCII 侧隔断是同一失效模式的盲区——`pA=0.94` /
    # `n_=94` 的 mid 是 ASCII 字母/下划线，类别 L/Pc 此前不在 gap_cats，
    # 五道守卫全灭 → checked=0 → PASS。合法声明 `p=0.94` / `p = 0.94`
    # 的 mid 为空（空白已跳过），补 L/N/Pc 不误伤；prime 记法由 D[′'] 的
    # 专用 markers + 同形豁免处理，不受影响。
    # 注意：L/N/Pc **不放入本集合**——长 JSON 字段名（"phylo-analyst" /
    # "task_id"）也含这些类别，一并纳入会误伤合法 envelope。ASCII 侧隔断
    # 由下方「短 mid + 分隔符 + 数字」专用判据处理。
    gap_cats = {"Sm", "Sk", "So", "Sc", "Cf", "Cs", "Co", "Mn", "Mc", "Me", "Lo"}
    # 在归一化文本上跑类别判据：全角等号 ＝(Sm) 经 NFKC 变 '=' 属合法终止符，
    # 若用原始 text 会把 p＝0.94 误判为隔断（fail-close，既有测试断言 EXIT=5）。
    scan = normalize_for_extraction(text)
    markers = re.compile(r"(?<![A-Za-z])(?:[np]|D[′']|CI)", re.I)
    # R4.35（盲检 A🔴1-3，族④根治）：原实现 mid 扫描（`while k<len(scan)`）
    # 与值检查（`while v<len(scan)`）都是 Python 逐字符循环，且对**每个**
    # marker 从头到尾全量扫描——文本无终止符时 mid 扫到文本尾，marker 数
    # O(n) × 每次扫描 O(n) = O(n²)：32KB `n x ` 重复实测 16s（平方增长）、
    # 80KB >110s 超时（成员可用超大产出 DoS 守卫）。根治（R4.31 单趟贪心
    # 范式的延续）：① mid 扫描改 `re.search` C 层跳转到首个终止符（限当前
    # marker 起 4096 字符窗口——声明结构是紧凑的，超窗即无声明语义，兼防
    # DoS 上界）；② 值检查改 `_TERM_VAL.match` C 层锚定；③ `finditer` 单趟。
    # 全部路径 O(n·窗口常数)=O(n)。
    for m in markers.finditer(scan):
        j = m.end()
        while j < len(scan) and scan[j].isspace():
            j += 1
        tm = _TERM.search(scan, j, j + 4096)
        if tm is None:
            continue
        k = tm.start()
        mid = scan[j:k]
        cats = [_ud.category(ch) for ch in mid]
        # R4.33（内部测试 E2E 误伤修复，族①fail-close 侧）：gap_cats 分支
        # 原对「mid 一直扫到文本尾/下一个声明标记（无 =:[( 终止符）」也判
        # 隔断——`H5Nx 糖基化`（N+x）、`NP 蛋白`、`NA 抑制剂`、`p 值小于
        # 0.05`（病毒品系名/蛋白缩写/统计描述的日常写法）全部误报，成员
        # 产出被判「不可解码」G2 FAIL，业务主链路不可用。根因：声明判据
        # 的语义是「标记与赋值符之间被隔断」，**无终止符 = 无声明结构**，
        # 不构成隔断。收紧：仅当 mid 非空**且紧邻** =/: 终止符才判
        # gap 隔断；`p量=0.94`（伪造声明）仍拦，`p量 0.94`（无赋值符、
        # 主提取正则本就不识别）交由提取侧既有容差处理。ASCII 侧
        # `pA=0.94` 判据（下方专用分支）不受影响——其自带头尾判据。
        # R4.34（盲检 A🔴1，族②收口）：R4.33 把终止符集收窄成 `=:`,
        # CI 括号形态（`CI ⬰[0.1,0.94]`）失去唯一防线 → 伪造区间 checked=0
        # 静默 PASS。恢复 `[(`——括号同样是 CI 声明的合法终止符。
        if (mid and k < len(scan) and scan[k] in "=:(["
                and any(cat in gap_cats for cat in cats)):
            # R4.33 补充 + R4.34 口径对齐：「p 值 = 0.9」是中文统计惯用语，
            # 提取白名单（n\s*[值]?\s*=/p\s*[值]?\s*=）已把该形态正常
            # checked（池内 PASS/池外 5）。R4.34（盲检 A🟠1）：豁免收口为
            # 「终止符后是**该声明种类可提取的合法值形态**」——豁免判断须
            # 知道 marker 种类：p 值域 [0,1]（`0.\d+`），n 值为整数/千分位
            # （`\d{2,6}` / `\d{1,3}(,\d{3})+`）。`p值=0,111`（p 声明 + n
            # 式千分位值）两种提取正则都不认 → 放行即隐身 fail-open → 拦 3。
            # R4.35（盲检 A🔴4/5，族②误伤收口）：`[注3]`/`[5]` 脚注括号——
            # 终止符 `[` 后是**非数字文本**（注3/注5），不是可解析声明值，
            # 与 JSON value 同为「文本内容」场景；豁免须覆盖「终止符后以
            # 字母/CJK/引号开头」的形态（此前只看 marker 前邻，脚注场景
            # marker 前邻是空白 → 误拦）。
            # R4.35（盲检 A🟠6/7，族③口径对齐）：`CI值 = [0.1,0.94]` /
            # `p值 = 1.00` 是正字声明——提取白名单已支持 `CI[值]?`，值豁免
            # 同步认 CI/负号（值形态判据与提取正则同一口径）。
            if mid.strip() == "值":
                # R4.35（族③口径统一）：值格式判据从**终止符后整体**匹配
                #（跳空白），与提取正则同一口径——`_TERM_VAL.match` 只锚定
                # 首字符，`p值 = 1.00` 的 `1` 被锚吃掉后 tail=`.00` 会错判。
                v = k + 1
                while v < len(scan) and scan[v].isspace():
                    v += 1
                tail = scan[v:]
                vm = _TERM_VAL.match(scan, v)
                # R4.35（盲检 A🔴4，族②误伤收口）：终止符后**无数字开头**
                # （`[注3]` 脚注 / `小于 0.05` 文本）= 无声明值语境 → 放行；
                # 有声明值形态（数字/符号/CI 括号接数字）才进入按声明种类
                # 的格式校验。
                if vm is None:
                    continue
                _mk = m.group().lower()
                if _mk == "p" and re.match(r"[+-]?[01]\.\d+", tail):
                    continue
                if _mk == "n" and (re.match(r"[+-]?\d{2,6}(?![\d.])", tail)
                                   or re.match(r"[+-]?\d{1,3}(?:,\d{3})+", tail)):
                    continue
                if _mk in ("d′", "d'") and re.match(r"[+-]?\d{1,3}(?:\.\d+)?", tail):
                    continue
                if _mk == "ci" and re.match(r"[（(\[]?[+-]?[\d.]+\s*,\s*[+-]?[\d.]+\s*[\]）)}]", tail):
                    continue
                return True
            # R4.34（盲检 A🔴2/🔴3，族②收口）：R4.33 的引号豁免与 Lo 词
            # 边界豁免是无条件放行——`"p量=0,111"`（引号内伪装）、
            # `环比5p量=0,111`（数字前缀伪装）被整体跳过隔断检测 → 伪造
            # 声明隐身 checked=0 PASS。R4.34 补（盲检 A🔴 复测回归）：豁免
            # 总闸统一为「终止符后**无可解析声明值**」——`H5Nx…":"workflow":`
            # 的冒号后是 `WF1`（非数字，JSON 文本），豁免；`=0,111`/`[0.1,…`
            # 后是数字（可解析声明值），无论引号/词前缀一律拦。
            vm = _TERM_VAL.match(scan, k + 1)
            _has_decl_value = vm is not None
            # R4.35（盲检 A🔴5，族②误伤收口）：`[5]`/`[注3]` 脚注括号——
            # `_TERM_VAL` 只锚定首字符，`NA 抑制剂[5]` 的 `[5` 命中「数字开头」
            # 被误判为 CI 声明值。区分：CI 声明值形态是「数,数]」（逗号分隔
            # 两个数）；脚注是「单token]」（无逗号）。括号语境下追加完整
            # 结构判定，非 `数,数]` 即脚注/文本 → 豁免。
            if _has_decl_value and scan[k] in "[(（":
                close = _TERM_RBRACKET.search(scan, k + 1, k + 4096)
                seg = scan[k + 1:close.start()] if close else ""
                if not re.match(r"^[+\-]?[\d.]+\s*,\s*[+\-]?[\d.]+$", seg.strip()):
                    # R4.35（盲检 A🔴5b，族②误伤收口）：非 `数,数]` 的括号
                    # （`[5]` 单数脚注 / `[注3]` 文本脚注）= 无声明值 → 豁免。
                    _has_decl_value = False
                    continue
            if _has_decl_value:
                return True
            # 无声明值（终止符后非数字）：品系名（H5Nx）/JSON value（":" 后
            # 是文本）/**脚注括号**（"[注3]" 后是文本）场景的文本内容豁免——
            # marker 前邻引号/字母数字（H5Nx、JSON 内 N、NP/NA 缩写）或
            # 终止符后首字符非数字（脚注 `[注3]`、`[5]` 有效）→ 豁免；
            # 行首/空白开头且终止符后无数字的游离 gap 保守拦。
            if m.start() > 0 and (scan[m.start() - 1] in "\"'"
                                  or scan[m.start() - 1].isalnum()):
                continue
            if k + 1 < len(scan) and not scan[k + 1].isdigit():
                continue
            return True
        # R4.20（盲检 B🔴6）：ASCII 侧隔断 `pA=0.94` / `n_=94` 此前全灭。
        # R4.21（盲检 B🔴1）：len(mid)<=2 是「上限补丁」——pABC/pXYZ 三字符
        # 即绕过。根因判据：**任何长度**的 ASCII 字母/数字/下划线 mid 拼接，
        # 只要 marker 前不邻引号（JSON key 场景），且 mid 后是 =/: + 数字，
        # 即声明隔断。`"phase": 1` / `"confidence": 90` 的 marker 前邻 `"`，
        # 属合法 JSON 字段名，豁免；伪造声明无需引号，故不被豁免。
        # R4.22（盲检 B🔴1，根因级）：原引号豁免只看 marker 前邻 `"'`，攻击者
        # 在伪造声明前加任意引号（"pABC=0.94"）即可让整段隔断检测失效 →
        # checked=0 → PASS。合法 JSON key (`"phase": 1`) 的形态是「前邻引号
        # **且** marker 后是冒号」；伪造声明 (`pABC=0.94`) 后是等号，不满足。
        # 收窄豁免为完整 JSON-key 形态，而非单看前邻字符。
        after_marker = scan[k] if k < len(scan) else ""
        is_json_key = (m.start() > 0 and scan[m.start() - 1] in "\"'"
                       and after_marker == ":")
        if (mid and all(ord(c) < 128 for c in mid)
                and all(cat[0] in ("L", "N") or cat == "Pc" for cat in cats)
                and not is_json_key):
            v = k + 1
            while v < len(scan) and scan[v].isspace():
                v += 1
            if v < len(scan) and scan[v].isdigit():
                return True
    return False


def has_broken_key_pattern(text: str) -> bool:
    r"""文本中是否存在「关键标记与数字被隔开/数字被空白拆段」的结构（正则必然失配）。

    两类：① 标记后首个非空白字符不是数字（emoji/符号隔断）；
          ② 标记后数字被空白拆成多段（n = 1 2 3 → \d{2,6} 失配）。
    """
    for m in KEY_MARKERS.finditer(text):
        tail = text[m.end():m.end() + 12].lstrip()
        if not tail:
            continue
        if tail[0].isdigit() or (tail[0] in "+-" and len(tail) > 1
                                 and (tail[1].isdigit() or tail[1] == ".")):
            # R4.4（主代理对抗实证）：数字被**空白**拆成多段（n = 1 2 3）时，
            # \d{2,6} / 0\.\d+ 要求连续数字 → 全部失配 → checked=0 → PASS fail-open。
            # has_split_number 只管非空白隔断（[^\d\s]），放行空白，故此通道此前漏网。
            # 判据：标记后首个数字 token 紧跟「空白 + 数字」即判隔断。
            # 不误伤：n = 5（min_digits=2 有意跳过）、n = 30 例、p = 0.05 vs 0.01、
            # CI [0.1, 0.2]（逗号非空白，不匹配）。
            # R4.35（盲检 B🟠2，族③口径对齐）：`+-` 前缀是科学记法合法组成
            # （`p = +0.94` / `D′ = -1.5`），提取正则认（PATTERNS dprime/ci
            # 带 `[+-]?`）——标记后接「符号+数字」视同数字开头走同一拆段
            # 判据，不再误报隔断。
            if re.match(r"^[+-]?\d{1,6}(?:\.\d+)?\s+[+\-]?\d", tail):
                return True
            continue  # 标记后紧跟完整数字 → 正常
        if m.group(0).rstrip().endswith(("(", "[", "（", "[", "{")):  # R4.13: CI 花括号
            continue  # CI 括号形态：标记后是括号，不是数字
        return True
    return False

# R4.5（2026-11-24 · 两路盲检 + 主代理对抗实证）：声明意图总闸。
# 根因：13 个 fail-open 变体（逗号/中点/阿拉伯小数点 0,94 / 0·94 / ٠٫٩٤、
# 连字符拆段 1-2-3、9 符号劈开、CJK 紧邻等）共性是「文本含关键数字声明，但
# ASCII-only 正则一个都没提取 → checked=0 → PASS」。逐变体补区间补不完，
# 改为根因判定：**声明标记存在，却零数字被提取 → fail-closed**。
# 判据复用 PATTERNS 的 key marker 语义，仅追加「文本确含数字声明」检测；
# 合法对照不误伤：纯文字（无声明）、n = 5（min_digits 有意跳过的小 n，
# 但声明存在——需在调用侧按 checked==0 且无其它声明时才放行，见 main）。
DECL_HINT = re.compile(
    r"(?:[np]\s*[值]?\s*[=:＝]|[dD]\s*[′']?\s*[值]?\s*[=:]|CI\s*[值]?\s*(?:[=:]\s*)?[\[（({［]|"
    r"(?:\d{1,3}(?:\.\d+)?)\s*[%％])",
    re.I)
# 合法的小 n 声明（n = 5）——min_digits=2 有意跳过的 1 位样本量。此类声明后
# 紧跟**单个 ASCII 数字**，数字是可解析的，只是低于阈值，不是正则失配。
# 豁免须整段声明干净：单数字后只允许行尾/空白/句读终止符，禁止紧接另一数字
# 或隔断符（- © · 等）——否则 n = 1-2-3 / n = 1©…©2 会被误当作小 n 放行。
# 顿号/逗号后仍接数字（`n = 5、94`）属列表隔断，不得豁免；但中文/英文
# 逗号后接字母声明（`n = 5，p = 0.111`）是合法多声明句，须豁免。
_SMALL_N_DECL = re.compile(
    r"(?<![A-Za-z])n\s*[=:]\s*\d(?=\s|$|[。；;）\]]|[,，、](?=\s*[^0-9\s，,、；;]))", re.I)

# R4.7（盲检 B🔴1/B🔴5）：原总闸只看「nums 是否全空」→ 诱饵声明（n = 30
# 在权威源中）可洗白同段另一条静默失配的声明（p = 0,94 / D’=0.94）；
# 原小 n 豁免把「、」「，」当句读 → `n = 5、94` 被当干净小 n 放行。
# 根治：改为**逐声明判定**——每个声明标记都须有可解析的对应数字形态，
# 否则 fail-closed。小 n 豁免收紧为「单数字后只接空白/句末/句号/右括号」，
# 顿号/逗号后仍接数字即视为列表隔断，不得豁免。
_PAT_BY_KIND = {kind: pat for kind, pat in PATTERNS}
# R4.28（F7）：第 4 元 = 「数值跨度取法」——声明 → 值跨度的定位语义。
#   "after" —— 前缀型（n= / p= / D′=）：取声明符**之后**的连续数值跨度
#   "ci"    —— 区间型（CI[）：取括号内内容，按逗号切分后逐段判定
#   "before"—— 百分号型（pct）：从 % **往前**取尾部数值串（pct 的声明信号
#               就是百分号本身，无键名）
# R4.36（审计 A🔴，族③口径根治）：hint 层补 `[值]?` 与提取侧 PATTERNS 对齐。
# 原 hint 只认 `n=`/`D′=`，提取侧 PATTERNS 认 `n值=`/`D值=`——`D值=0. 94`
# 守卫 `has_declaration_without_number` 认不出声明（return False），提取侧又
# 因值格式 `0. 94` 失配 → checked=0 → PASS。补齐后守卫识别该声明、full_re
# 失配 → return True → fail-closed EXIT=3（误伤对照：合法 `D值=0.94` 走
# full_re 命中 → checked，不误伤）。
_DECL_SPEC = (
    ("n", re.compile(r"(?<![A-Za-z])n\s*[值]?\s*[=:]", re.I), _PAT_BY_KIND["n_eq"], "after"),
    ("p", re.compile(r"(?<![A-Za-z])p\s*[值]?\s*[=:]", re.I), _PAT_BY_KIND["p_val"], "after"),
    ("dprime", re.compile(r"[dD]\s*[′']?\s*[值]?\s*[=:]"), _PAT_BY_KIND["dprime"], "after"),
    ("ci", re.compile(r"CI\s*[值]?\s*(?:[=:]\s*)?[\[（({]", re.I), _PAT_BY_KIND["ci"], "ci"),
    ("pct", re.compile(r"\d{1,3}(?:\.\d+)?\s*%"), _PAT_BY_KIND["pct"], "before"),
)


def _is_legal_number_token(tok: str) -> bool:
    """合法单一数字 token：整数 / 小数 / 标准千分位（含千分位后的小数）。

    R4.28（F7）：提为**模块级**单一事实源——此前是 prepare_numbers 内的局部闭包，
    既无法被外部复用，又与新增的「声明锚定跨度」判定需共用同一判据
    （两处各写一份 = R4.27 族③「实现口径漂移」的同类根因）。
    R4.35（盲检 B🟠2，族③口径对齐）：`[+-]?` 前缀是科学记法合法组成
    （提取正则 dprime/ci 本就带 `[+-]?`），此处不认即口径漂移 → 负值 CI
    区间（`CI [-0.9, 0.94]`）被误判复合 token。收敛为同一口径。
    """
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", tok):
        return True
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", tok):
        return True
    return False


def _is_span_char(ch: str) -> bool:
    """数值跨度内的字符语义（**无界语义判据**，非码点枚举）。

    纳入：数字、小数点 `.`、千分位 `,`、连接符 Pc（下划线等——值内劈开信号）。
    排除（终止跨度）：空白、字母（与既有提取正则「值后不得紧邻 ASCII 字母」
    及 _text_guard._SPLIT_ASCII_OK 的合法分隔符口径一致）、其它标点/符号。
    """
    if ch.isdigit() or ch in ".,":
        return True
    return (not ch.isspace()) and unicodedata.category(ch) == "Pc"


def _value_span(text: str, start: int) -> str:
    """从 start 起取连续数值跨度（终止于空白/字母/其它标点符号）。"""
    i = start
    n = len(text)
    while i < n and _is_span_char(text[i]):
        i += 1
    return text[start:i]


def _strip_trailing_punct(span: str) -> str:
    """剥掉跨度末尾的句读 `.` / `,`（`n = 888,` / `D′ = 0.94.` 的句尾标点）。

    千分位/小数的**内部** `.` `,` 不受影响（只在末尾剥）。
    """
    return span.rstrip(".,")


def _compound_decl_value(text: str) -> str:
    """R4.28（F7，族①真根治）：按**声明信号**定位数值跨度，判定复合 token。

    根因：R4.26/R4.27 的复合 token 判据 `_COMPOUND_VAL` 要求 token **首尾皆数字**
    （形态枚举）——枚举补不完，且直接漏检两族：
      ① `p = 0.9__4`：正则只截到 `0.9`（合法 token）→ 被洗白放行；
      ② `p = 0.94__` / `20.58__%`：结尾无数字 → 整串不匹配 → 完全漏检。
    根治：不再枚举「token 形态」，改为**以声明信号为锚**取数值跨度——
      - 前缀型（n= / p= / D′=）：取声明符后的连续数值跨度；
      - 区间型（CI[）：取括号内内容，按逗号切分后逐段判定；
      - 百分号型（pct）：从 % 往前取尾部数值串。
    跨度整体必须是「合法单一数值 token」（整数 / 小数 / 标准千分位分组），
    否则即复合 token → 调用方 fail-closed（沿用既有 `return False, [], "…"` 路径）。

    返回空串 = 未检出复合 token；非空 = 原因说明。
    """
    # --- 前缀型声明（n= / p= / D′=）---
    for kind, hint_re, _full_re, mode in _DECL_SPEC:
        if mode != "after":
            continue
        for m in hint_re.finditer(text):
            j = m.end()
            while j < len(text) and text[j].isspace():
                j += 1
            # 符号前缀（+ / -）是数值的合法组成部分，不是复合信号——跳过后再判
            if j < len(text) and text[j] in "+-":
                j += 1
            span = _value_span(text, j)
            core = _strip_trailing_punct(span)
            if not core:
                continue
            if not _is_legal_number_token(core):
                return f"数字声明值被分隔符劈开为复合 token（{kind} 声明：{span!r}）"
    # --- 区间型声明（CI[ ）---
    for kind, hint_re, _full_re, mode in _DECL_SPEC:
        if mode != "ci":
            continue
        for m in hint_re.finditer(text):
            j = m.end()
            k = j
            while k < len(text) and text[k] not in ")]}）】》」』":
                k += 1
            for part in text[j:k].split(","):
                part = part.strip()
                if not part:
                    continue
                core = _strip_trailing_punct(part)
                if not core:
                    continue
                if not _is_legal_number_token(core):
                    return f"数字声明值被分隔符劈开为复合 token（{kind} 区间：{part!r}）"
    # --- 百分号型声明（pct）：从 % 往前取尾部数值串 ---
    for idx, ch in enumerate(text):
        if ch != "%":
            continue
        j = idx - 1
        while j >= 0 and _is_span_char(text[j]):
            j -= 1
        span = text[j + 1: idx]
        core = _strip_trailing_punct(span)
        if not core:
            continue
        if not _is_legal_number_token(core):
            return f"数字声明值被分隔符劈开为复合 token（pct 声明：{span!r}）"
    return ""


def has_declaration_without_number(text: str, nums: list, min_digits: int = 2) -> bool:
    """逐声明判定：任一数字声明标记无对应可解析数字形态 → fail-closed。

    替代原「nums 全空才检查」的全有/全无口径（诱饵短路）。`nums` 保留签名
    兼容，不参与判定——判定只依据文本自身的声明结构与可解析形态。
    """
    # R4.10（盲检 A🔴2）：守卫是「声明存在但无法解析」的结构判定，
    # 与提取阈值 min_digits 无关；原 min_digits<2 直接 return False 会
    # 让 --min-digits 1 关闭守卫 → p = 0,94 静默 PASS。
    for kind, hint_re, full_re, _mode in _DECL_SPEC:
        for m in hint_re.finditer(text):
            if full_re.match(text, m.start()):
                continue
            if kind == "n" and _SMALL_N_DECL.match(text, m.start()):
                continue
            return True
    return False


# R4.16（盲检 A🔴1）：NFKC 不分解、_EQUIV_TRANS 未枚举的同形声明标记
# （ɲ U+0272 / ŋ U+014B / ϕ U+03D5 / ն U+0576 等）让声明正则零命中 →
# checked=0 → PASS。码点枚举补不完，改为 Unicode 名称语义判定：名称含
# 'LATIN ... LETTER N/P' / 'ARMENIAN ... NOW' / 'GREEK ... PHI' 的非 ASCII
# 字母若紧跟 =/: + 数字，视为 n/p 声明被同形字冒充 → fail-closed。
_HOMOGLYPH_DECL = re.compile(
    r"(?P<mark>[^\x00-\x7f\s])\s*[=:]\s*(?:\d{2,}|0\.\d+)", re.I)


def _is_np_homoglyph(ch: str) -> bool:
    """声明 mark 是否为冒充 n/p 的非 ASCII 字母（根因级类别判定）。

    R4.18（盲检🔴3，根因级）：R4.17 的「任意非 ASCII 字母 L*」仍有两漏——
    ① 假名/韩文（ん U+3093 / ニ U+30CB / ㄴ U+3134，category Lo，是 n 的
    直接同形字）被名称排除名单放行；② 非字母 mark（★ So / ⬰ Sm / 私用区
    Co）根本不进 L* 判据。排除名单与类别枚举同构、永远补不完。改**语义判据**：
    `_HOMOGLYPH_DECL` 已限定「单个非 ASCII 非空白字符 + `=数字`」结构，
    合法 n/p 声明的 mark 都是 ASCII（由正常提取处理），故此结构下除 CJK
    表意文字（合法中文正文「样本量=94」的「量」）外，任何非 ASCII mark
    一律视为同形声明 → fail-closed。归一化后能还原 ASCII n/p 的（预组合
    ń/ṕ）由调用方豁免。
    """
    import unicodedata as _ud
    if ord(ch) < 128:
        return False  # ASCII 由正常 n/p 提取处理
    name = _ud.name(ch, "").upper()
    # 仅 CJK 表意文字（汉字）是合法正文载体，放行。假名(HIRAGANA/KATAKANA)/
    # 韩文(HANGUL)是表音文字、n/ni/nieun 的直接同形字，不豁免（本轮🔴）。
    if "CJK UNIFIED IDEOGRAPH" in name or "CJK COMPATIBILITY IDEOGRAPH" in name:
        return False
    return True


def has_homoglyph_declaration(text: str) -> bool:
    for m in _HOMOGLYPH_DECL.finditer(text):
        mark = m.group("mark")
        if not _is_np_homoglyph(mark):
            continue
        # R4.18：D′/d´ prime 记法中 mark 是撇号变体（´ U+00B4 / ʹ 等），
        # 前一个字符是 d/D——这是合法 dprime 声明，不是 n/p 同形冒充，
        # 放行（避免 fail-close 误伤，d´=0.94 应 EXIT=5 而非 3）。
        # R4.19（盲检 B🔴1）：原仅判「前字符∈dD」→ `dɲ=0.94`/`dα=0.94`
        # 把任意非 ASCII 字母当 prime 变体放行 → checked=0 → PASS fail-open
        # （合法 d′=0.94 反而是 EXIT=5）。语义判据：mark 归一化后**确为撇号**
        # 才是 prime 记法。ɲ/α/г 等归一化后非 ' → 不豁免 → 同形守卫拦截。
        if m.start() > 0 and text[m.start() - 1] in "dD" \
                and normalize_for_extraction(mark) == "'":
            continue
        # 预组合 ń(U+0144)/ṕ(U+1E55) 等 NFD 剥 Mn 后已转成 ASCII n/p，
        # 声明正则可正常提取（EXIT=5），无需 fail-closed。仅当归一化后
        # 仍是非 ASCII 同形字（ɲ/ŋ/ϕ 等）才拦。
        if normalize_for_extraction(mark) in ("n", "p", "N", "P"):
            continue
        return True
    return False


def prepare_numbers(text: str, min_digits: int = 2):
    """消费方共用的「归一化 → 提取 → 隔断/声明守卫」单一入口。

    返回 (ok: bool, nums: list, reason: str)。ok=False 表示检出一个或多个
    fail-open 结构（符号劈开 / 标记隔断 / 声明无数字），消费方须按自身契约
    fail-closed（verify_numbers → EXIT=3；vmo → unverified 哨兵 → DEGRADE；
    check_gates → G2 FAIL）。R4.5 新增 NFKC 归一化与声明总闸。
    """
    # 污染检测必须在归一化前（原始 text）——归一化不该掩盖 NUL/Cf 污染
    if has_split_number(text):
        return False, [], "数字被符号劈开"
    if has_broken_key_pattern(text):
        return False, [], "关键数字模式被隔开"
    if has_invisible_marker_gap(text):
        return False, [], "声明标记被不可见字符隔断"
    if has_homoglyph_declaration(text):
        return False, [], "数字声明标记被同形字冒充"
    norm = normalize_for_extraction(text)
    # R4.17（盲检🔴1）：Mn 组合符插在同形 mark 上（ɲ\u0301 = 888）会让原始
    # text 的 _HOMOGLYPH_DECL 正则失配，但归一化后 mark 单独成位 → 须在 norm
    # 上再判一次同形声明，双向覆盖（同 has_split_number 的两次检查）。
    if has_homoglyph_declaration(norm):
        return False, [], "归一化后数字声明标记被同形字冒充"
    # R4.12（盲检 A🔴2）：数字+中文句号+数字（含 NFKC(｡)→。）是小数点变体，
    # 定点检测（不动句尾句号），否则 30。5 被提取为 30 被池中 30 洗白。
    # 必须在 norm 生成后同时查原始 text 与归一化 norm（｡ NFKC→。）。
    if re.search(r"\d[。]\d", text) or re.search(r"\d[。]\d", norm):
        return False, [], "数字被句号型小数点隔断"
    # R4.22（盲检 A🔴9，根因级）：`n = 30′5` / `n = 30'5`（prime/撇号/波浪/
    # 冒号/连字符）是复合 token，权威源无该值，但 n_eq 尾界允许「数字+分隔符
    # +数字」后缀 → 提取前缀 30 → 被池中 30 洗白 → PASS（verify_numbers /
    # vmo / G2 三处同源）。这与 \d。\d 句号小数点同类：声明值内部的数字被
    # 合法分隔符劈开。仅在**声明 marker 后**检测，避免误伤 1,234 千分位、
    # 10:30 时间、1-2 范围等无声明前缀的合法写法。
    # R4.23（盲检 A🔴2，根因级）：`\b` 要求词边界，而提取侧 n_eq/p_val 用
    # `(?<![A-Za-z])` 特意允许 CJK/数字紧邻（R4.5）——`样本n = 30′5` 的
    # 「本」与 n 同为 \w，\b 不成立使本守卫失配，但提取侧照样取 30 洗白。
    # 统一为与提取侧同一口径：仅禁 ASCII 字母紧邻，CJK 紧邻一律拦。
    # R4.25（盲检 A🔴1，族③根治）：分隔符集 `[′'~:\-]` 是码点枚举——`30_5`
    # 的 `_` 不在集内 → 提取侧取 30 洗白 PASS。根治（无界语义判据）：声明值
    # 内「数字 + 任意单字符非数字非空白非小数点 + 数字」即复合 token。排除
    # `.`/`,`（合法小数点/千分位，由既有 YEAR/VERSION 判据处理）。与
    # _text_guard._SPLIT_NUM（`\d[^\d\s]+(?=\d)`）同口径，但保留 marker 前缀
    # 窄窗口（避免误伤无声明的 10:30/1-2 合法写法）。
    # **只在归一化后的 norm 上检测**（R4.25 回归实证）：上标 ²/圈号① 等 No
    # 类字符 NFKC 折叠为数字（`8²8`→`828` 合法变体，走提取+池校验的精确
    # 「未溯源」EXIT=5），幸存到 norm 的非数字才是真分隔符（`30_5` 的 `_`）
    # → 复合 token fail-closed EXIT=3。原文不查——原文里数字变体尚未折叠，
    # `8²8` 会被误判复合（R4.12 既有用例回归实证）。
    # R4.26（盲检 A🔴2/B🔴1，族①根治兑现）：R4.25 声称「无界」却仍是
    # `[^\d\s.,]` 单字符且排除逗号——`30__5`（双下划线）、`30,,5`（双逗号）
    # 均漏网，提取前缀 30 被池中 30 洗白 → PASS（并传导 G2 全门 PASS）。
    # 根治（无界语义判据 + 合法 token 白名单，非码点枚举/非长度上限）：
    #   ① 声明值内出现「数字 + 任意长度分隔符 run + 数字」即候选复合 token；
    #   ② 对每个候选，若整个 token 是合法单一数字（纯整数 / 小数 / 标准
    #      千分位分组 `\d{1,3}(,\d{3})+` / 千分位带小数）→ 放行；
    #   ③ 否则 fail-closed。分隔符 run 无界、字符集无界（含 `,` `_` `/` 等）。
    # 正字对照：`n = 888` / `n = 1,234` / `n = 30.5` 均为合法单一 token → 放行。
    # R4.27（盲检 A🔴4/B🔴4，族③真根治）：R4.26 的 `_COMPOUND_ANY` 前缀
    # 硬编码 `[nNpP]`，只覆盖 n/p 两种声明——dprime（`D′=30__5`）、pct
    # （`20__58%`）的复合 token 仍被拆出合法片段洗白（提取侧 PATTERNS 有
    # 5 类，守卫侧只认 2 类 = 实现口径漂移）。根治：复合 token 谓词提为
    # **所有声明类型共用的单一事实源 `_DECL_SPEC`**——遍历每种声明的
    # hint_re 定位声明起点，扫其后的数值跨度；出现「数字+无界分隔符 run+
    # 数字」且整体非合法单一数值 token 即 fail-closed。不再按声明键名枚举。
    # R4.28（F7）：`_is_legal_number_token` 已提为模块级单一事实源（与下方新增的
    # 「声明锚定数值跨度」判定共用同一判据，杜绝两处各写一份的口径漂移）。
    # R4.33（内部测试 E2E 误伤修复，族①fail-close 侧）：分隔符 run
    # `[^\d\s]+` 无界含字母——JSON 相邻字段（`"confidence":90,"deliverable_
    # summary":"H5Nx…"`）剥引号后 90 与 H5 之间的 `,"…":"` 结构被当成分隔
    # 符 run，拼出假复合 token 且 before 以 JSON key 冒号结尾命中声明信号
    # → 信封/含 JSON 的产出全量误报 G2。字母是**数值跨度的终止符**（与
    # _is_span_char「值内只有数字/点/逗号/连接符、遇字母终止」口径一致；
    # 提取侧 n_eq/p_val 也要求值后不得紧邻 ASCII 字母）。收紧 run 排除
    # ASCII 字母：`30_5`/`30,,5`/`30'5`（无字母）仍拦，JSON 结构含字母
    # 不再成 token。纯数字-符号混拼（`90--5`）仍拦——字母豁免不放掉
    # 无字母的伪装面。
    _COMPOUND_VAL = re.compile(r"(?<![\d.])(\d+[^\d\sA-Za-z]+\d+)(?![\d.])")
    # 声明信号：复合 token 前紧邻赋值/声明符（=[dD]′/CI[/n=/p=），或后紧邻 `%`
    #（pct 类无键名，声明信号就是百分号本身）。两种语境覆盖 PATTERNS 全部
    # 5 类声明，且由「声明信号 + 复合 token」语义判定，非按键名枚举。
    # R4.36（族③口径根治）：与上方 hint 层同步补 `[值]?`——`D值=30__5`
    # 的复合 token 声明信号原本只认 `D′=`，补齐后守卫能识别惯用「值」后缀。
    _DECL_BEFORE = re.compile(
        r"(?:[=:]\s*|[dD]\s*[′']?\s*[值]?\s*[=:]\s*|CI\s*[值]?\s*(?:[=:]\s*)?[\[（({]\s*)$", re.I)
    for _m in _COMPOUND_VAL.finditer(norm):
        _tok = _m.group(1)
        if _is_legal_number_token(_tok):
            continue
        _before = norm[:_m.start(1)].rstrip()
        _after = norm[_m.end(1):]
        if _DECL_BEFORE.search(_before) or _after.lstrip().startswith("%"):
            return False, [], "数字声明值被合法分隔符劈开为复合 token"
    # R4.28（F7，族①真根治）：上面的 `_COMPOUND_VAL` 是**形态枚举**（要求 token
    # 首尾皆数字），补不完且直接漏检 `0.9__4`（截短成合法 `0.9` 洗白）/
    # `0.94__` / `20.58__%`（结尾无数字→整串不匹配）。根治：改由**声明信号
    # 锚定数值跨度**判定——跨度整体必须是合法单一数值 token，否则复合 token
    # → fail-closed。旧判据保留（它覆盖 `30'5` 这类引号/波浪劈开，与新判据互补）。
    _why_composite = _compound_decl_value(norm)
    if _why_composite:
        return False, [], _why_composite
    # 归一化后再查一次劈开（全角→ASCII 后可能出现新的相邻数字-符号结构）
    if has_split_number(norm) or has_broken_key_pattern(norm):
        return False, [], "归一化后数字被隔断"
    nums = extract_numbers(norm, min_digits)
    if has_declaration_without_number(norm, nums, min_digits):
        return False, [], "含数字声明但零提取（正则失配）"
    return True, nums, ""


def extract_numbers(text: str, min_digits: int):
    """返回 [(kind, value_str, norm_str)]，norm 用于 grep。"""
    out = []
    for kind, pat in PATTERNS:
        for m in pat.finditer(text):
            if kind == "ci":
                for g in (1, 2):
                    v = m.group(g)
                    if YEAR.match(v):
                        continue
                    out.append((kind, v, v))
            else:
                v = m.group(1)
                if YEAR.match(v) or VERSION.match(v):
                    continue
                # n= 太小（如 n=5）多为示意，跳过；min_digits 默认 2 位以上
                if kind == "n_eq":
                    v_norm = v.replace(",", "")  # R4.11: 千分位 1,234 → 1234
                    if len(v_norm.lstrip("0")) < min_digits:
                        continue
                    out.append((kind, v_norm, v_norm))
                    continue
                out.append((kind, v, v))
    # 去重
    seen, uniq = set(), []
    for k, v, n_ in out:
        key = (k, v)
        if key not in seen:
            seen.add(key); uniq.append((k, v, n_))
    return uniq

def float_candidates(val: str) -> set:
    """R2-8（2026-10-15）：浮点候选集公共实现（仅补零扩展，禁截断——截断会造假阳性）。
    三处消费方（verify_numbers/verify_member_output/check_gates）统一走这里，防精度规则漂移。
    """
    cands = {val}
    try:
        f = float(val)
        # R4.13（盲检 B🔴1）：原实现无条件 f"{f:.3f}" 等会产生**截断候选**——
        # 产出 0.94412 → 候选 0.944 → 被池中 0.944 洗白 → 假阳性 PASS，正违反
        # 本函数 docstring「禁截断」承诺。改为仅补零：目标精度须 ≥ 原值实际
        # 小数位，且格式化后与原值数值相等（去尾零后逐字相同），绝不降精度。
        if "." in val and "e" not in val.lower():
            frac_digits = len(val.split(".", 1)[1].rstrip("0"))
            base = val.rstrip("0").rstrip(".")
            for nd in (2, 3, 4, 5, 6):
                if nd < frac_digits:
                    continue
                formatted = f"{f:.{nd}f}"
                if formatted.rstrip("0").rstrip(".") == base:
                    cands.add(formatted)
    except ValueError:
        pass
    return cands


def pool_has_number(pool: str, cand: str) -> bool:
    """候选数值是否作为**完整数字 token** 出现在权威池中（R4.3 单一事实源）。

    R4.3（盲检🟠4）：原实现用 `cand in pool` 子串匹配，导致编造数字可被
    权威源里的更长数字洗白——
      p = 0.94  命中池中 "0.9441"   → 假阳性 PASS
      p=0.98   命中池中 "10.980"   → 假阳性 PASS
    改为 token 边界匹配：候选值前后不得紧邻数字或小数点（. 与 , 视为数字延续），
    即池中必须是与候选值等值的独立数字 token。
    """
    if not cand:
        return False
    # R4.7（盲检 B🔴3）：逗号亦为数字延续符（欧洲小数 0,94 / 千分位 1,234），
    # 原边界只禁 \d 与 . → 产出 `n = 94` 被权威池 `0,94` 洗白 → PASS。
    # 边界统一为「前后不得紧邻数字 / . / ,」。
    # R4.13（盲检 A🔴2）：v1.5.28 右边界曾为 `(?![\d.])(?!,[0-9])`，R4.11 修 CSV
    # 三列字段时误删 `(?!,[0-9])` → 产出 `n = 94` 被权威池 `94,500` 洗白 PASS。
    # 恢复：整数候选（无 `.`）右边界禁 `,\d`（千分位延续），浮点候选（含 `.`）
    # 不禁逗号（合法 CSV 字段 `1,0.94,2` / `30,0.9441` 正常溯源）。
    # R4.19（盲检 B🔴5）：原左边界只禁数字/点/逗号，池中 `id94` / `x0.94`
    # 的字母前缀使产出 `n=94` / `p=0.94` 被洗白 → found=1 PASS fail-open。
    # 与右边界 `\w` 对称：左边界追加禁字母/下划线（\w 除数字外的部分）。
    # 合法 CSV 字段 `30,0.9441` / `1,0.94,2` 的候选左邻是 `,` 或空白，不含
    # 字母，不放行受影响；中文正文 `样本 n = 94` 左邻是空格，照常命中。
    left = (r"(?<![\d.\w])(?<![0-9],)" if "." not in cand
            else r"(?<![\d.\w])")
    # 整数候选右边界只禁「逗号 + 1~3 位数字 + 非数字/点/逗号结尾」——命中
    # 千分位/字段延续（94,500 / 1,94,2）；CSV 浮点字段 30,0.9441 的 `,0.`
    # 因后随小数点不满足末项，合法放行（v1.5.28 CSV 双字段回归保住）。
    # R4.14（盲检 A🔴4）：\d{1,3} 在 4+ 位逗号组（94,5000）回溯耗尽 →
    # lookahead 误通过。改 \d+ 并只排除「后随小数点」的 CSV 浮点字段
    # （30,0.9441 的 ,0.9441 合法放行），千分位/字段延续任意位数均拦。
    # R4.16（盲检 A🔴2）：原右边界只禁数字/点/逗号，产出 `n = 94` 被池中
    # `94e5`（数值 9400000）/ `94%` / `94kg` / `94_5` 洗白 PASS。整数候选
    # 追加禁字母/数字/下划线/百分号后缀（\w 含字母数字下划线，% 单列）。
    right = (r"(?![\d.\w%])(?!,\d+(?!\.))" if "." not in cand
             else r"(?![\d.])")
    # R4.17（盲检🔴2）：权威池是 load_sources 原文，可能含多语小数点/中点
    # （94·5 / 94٫5 / 94。5），而 cand 来自产出侧已归一化的 ASCII。池中
    # `94·5` 若按原文匹配，整数候选 `94` 右边界是 U+00B7（非 \d.\w%）→
    # 误判命中 → 洗白。统一对池走与产出侧同一 normalize_for_extraction，
    # `94·5`→`94.5` 后右边界遇 `.` 即拒，四处调用方（verify_numbers /
    # check_gates / verify_member_output / assemble）同口径，单一事实源。
    pool_norm = normalize_for_extraction(pool)
    pat = re.compile(left + re.escape(cand) + right)
    # R4.18（盲检🔴1/2，根因级）：原右边界靠正则字符类 [\d.\w%] 枚举，补不完——
    # ① 浮点分支只 `(?![\d.])`，`0.94e5`/`0.94foo`/`0.94%` 全部洗白 p=0.94；
    # ② 整数分支 `\w%` 不含 Sc($€)/So(°★)/Sk 等符号，`94$`/`94€`/`94°` 洗白 n=94。
    # 与「码点/类别枚举补不完」同构。改**语义判据**：命中后检查紧邻右字符，
    # 凡属「数值延续/量纲」类别（字母 L*/数字 N*/标点连接 Pc/符号 S*/格式 Cf/
    # 百分号%，以及 CSV 合法字段后随的 `.`、`,`+数字）即视为数值未完结，拒命中。
    # 合法终止：行尾/空白/CSV 逗号字段边界/句读（。；，）等放行。
    def is_value_continuation(ch: str) -> bool:
        cat = unicodedata.category(ch)
        # Cc 中的 \t\n\r\f\v 是合法 token 终止符（行尾/字段边界），不拒；
        # 仅 Cf/Cs/Co 等格式/代理/私用字符才是不可见延续，须拒。
        if ch.isspace():
            return False
        # R4.19（盲检 B🔴6）：Pc（Connector Punctuation，下划线 _ U+005F /
        # undertie ‿ U+203F）是「标点连接」类，语义上是数值延续（0.94_5），
        # 但 cat[0] == 'P' 不在 L/N/S/M → 原漏检 → 池中 0.94_5 洗白 p=0.94。
        # 补 Pc（不是整个 P*——Po 句读 。；， 是合法终止符，不能拒）。
        return (cat[0] in ("L", "N", "S", "M") or cat in ("Cf", "Cs", "Co", "Pc")
                or ch in "%,.")

    for m in pat.finditer(pool_norm):
        # R4.20（盲检 A🟠8）：左边界正则只禁 \d./\w，符号前缀 `€0.94` / `★94`
        # 仍可洗白 p/n 值；右侧已有语义判据，左侧补对称语义判据：字母/数字/
        # 符号/连接标点/格式字符紧跟候选即视为数值未完结。放行声明等号 `=`、
        # CSV 字段逗号 `,` 与空白/行首（合法池形态）。
        if m.start() > 0:
            head = pool_norm[m.start() - 1]
            hcat = unicodedata.category(head)
            if ((hcat[0] in ("L", "N", "S", "M")
                 or hcat in ("Pc", "Cf", "Cs", "Co")) and head not in "=:,"):
                continue
        tail = pool_norm[m.end():]
        if tail and is_value_continuation(tail[0]):
            # CSV 双数字字段 `30,0.9441` / `1,0.94,2`：cand 后随 `,` 是合法
            # 字段边界。right 正则已对整数 cand 用 (?!,\d+(?!\.)) 区分
            # 「千分位延续(94,500→拒)」与「下一字段是浮点(30,0.9441→放行)」，
            # 浮点 cand 用 (?![\d.]) 本就允许。凡正则已放行此处不二次拒。
            if tail[0] == ",":
                return True
            continue
        return True
    return False


def load_sources(paths: list[str], exclude: list[str] | None = None, allow_md: bool = False,
                 require_tag: bool = False) -> str:
    """把权威源（csv/json/md/txt）读成一个大文本（grep 池）；exclude=**文件名**关键字黑名单。

    2026-10-14 修：exclude 曾匹配完整路径（str(f)），导致父目录名含关键字时
    整个目录被误杀（如 /tmp/vmo_test/ 被 --exclude "_" 清空）。现仅匹配 f.name。

    T-C4（2026-10-15，LRN-005 防线）：require_tag=True 时仅加载文件头部 3 行
    含 `source_tag: authoritative` 的源——杜绝 smoke 演练的假数据混入权威池
    （LRN-005 复发防线）。默认 False 向后兼容；生产环境建议开 True。
    """
    exclude = exclude or []
    chunks = []

    def tagged(f: Path) -> bool:
        txt, _ = read_text_checked(f, max_chars=400)
        # R4.1/R4.2：解码失败或控制字符污染视为无标记（fail-closed，该源不进权威池）
        return txt is not None and "source_tag: authoritative" in "".join(txt.splitlines()[:3])

    for sp in paths:
        p = Path(sp)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if any(x in f.name for x in exclude):
                    continue
                ok_suffix = (".csv", ".json", ".md", ".txt") if allow_md else (".csv", ".json")
                if f.suffix.lower() in ok_suffix and f.is_file():
                    if require_tag and not tagged(f):
                        continue
                    src_txt, _ = read_text_checked(f)
                    if src_txt is not None:
                        chunks.append(src_txt)
                    # R4.1/R4.2：畸形/控制字符污染源跳过，不静默吞字节进池
        else:
            ok_suffix2 = (".csv", ".json", ".md", ".txt") if allow_md else (".csv", ".json")
            if not (p.is_file() and p.suffix.lower() in ok_suffix2):
                continue
            if any(x in p.name for x in exclude):
                continue
            if require_tag and not tagged(p):
                continue
            src_txt, _ = read_text_checked(p)
            if src_txt is not None:
                chunks.append(src_txt)
            # R4.1/R4.2：畸形源跳过（单文件路径分支）
    return "\n".join(chunks)

def main() -> int:
    ap = argparse.ArgumentParser(description="成员产出关键数字核验关卡")
    ap.add_argument("artifact", help="成员产出文件（md/txt）")
    ap.add_argument("--sources", nargs="+", required=True,
                    help="权威源目录/文件（可多个）")
    ap.add_argument("--exclude", nargs="*", default=[],
                    help="排除的路径关键字（已被证伪/幻觉载体文件）")
    ap.add_argument("--allow-md", action="store_true",
                    help="允许 md/txt 作权威源（默认排除：叙述层不可为数字权威，防循环自证）")
    ap.add_argument("--min-digits", type=int, default=2,
                    help="n= 值最小位数（默认2，即 n>=10 才核）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--require-tag", action="store_true",
                    help="严审模式：权威源头部 3 行须含 source_tag: authoritative；未标记源一律拒收（默认关闭，向后兼容）")
    args = ap.parse_args()

    art = Path(args.artifact)
    if not art.is_file():
        print(f"[verify_numbers] 产出文件不存在: {art}", file=sys.stderr)
        return 3
    text, dec_err = read_text_checked(art)
    if text is None:
        # R4.1/R4.2：产出不可解码或含 NUL/U+FFFD = 证据源不可用（契约码 3），
        # 禁止吞字节后误判 PASS（无 BOM UTF-16 的 NUL 交错是合法 UTF-8，须显式检测）
        print(f"[verify_numbers] 产出文件不可解码: {dec_err}", file=sys.stderr)
        return 3
    # R4.3/R4.5（两路盲检 + 主代理对抗）：符号/空白劈开、标记隔断、Unicode 等价
    # 形态、声明存在却零提取 → 数字正则静默失配 → checked=0 → PASS fail-open。
    # 统一走 prepare_numbers 单一入口（NFKC + 隔断 + 声明总闸），与另两个消费方
    # （verify_member_output / check_gates）同口径，杜绝三处判定漂移。
    ok_nums, nums, why_nums = prepare_numbers(text, args.min_digits)
    if not ok_nums:
        print(f"[verify_numbers] 产出含{why_nums}（疑数字正则失配）——拒绝判 PASS",
              file=sys.stderr)
        return 3
    pool = load_sources(args.sources, args.exclude, args.allow_md, require_tag=args.require_tag)

    found, not_found = [], []
    for kind, val, _ in nums:
        # 归一化 grep：原值 与 保留形式都试
        # R4.3（盲检🟠4）：原 `c in pool` 为子串匹配——p=0.94 会被权威源里的
        # 0.9441 洗白（假阳性），p=0.98 会被 10.980 洗白。改用数字 token
        # 边界匹配：候选值须作为完整数字 token 出现（前后不得紧邻数字/小数点）。
        cands = float_candidates(val)
        hit = any(pool_has_number(pool, c) for c in cands)
        (found if hit else not_found).append({"kind": kind, "value": val})

    result = {
        "artifact": str(art),
        "checked": len(nums),
        "found": len(found),
        "not_found": len(not_found),
        "not_found_list": not_found,
        "verdict": "PASS" if not not_found else "DEGRADE_TO_PARTIAL",
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[verify_numbers] {result['verdict']}  "
              f"checked={result['checked']} found={result['found']} "
              f"not_found={result['not_found']}")
        for x in not_found:
            print(f"  🔴 {x['kind']}: {x['value']}  ← 权威源中未溯源")
        if not_found:
            print("  → envelope.status 应降级 partial，或补 [待人工核验] 标注")
    return 5 if not_found else 0

if __name__ == "__main__":
    sys.exit(main())
