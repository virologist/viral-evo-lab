#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
_text_guard.py —— 统一严格文本读取守卫（R4.2 · 2026-11-19）
=======================================================================
背景（盲检实证 fail-open）：
    R4.1 把全包 errors="ignore" 改为「严格 utf-8-sig + 捕获 UnicodeError」，
    但**无 BOM 的 UTF-16**（如 'p = 0.999\n'.encode('utf-16-be')）解出的
    NUL 交错文本（p\x00 \x00=\x00 ...）在 UTF-8 下全部是**合法字节**——
    utf-8-sig 解码不抛异常，NUL 又不是 \s，导致数字正则全部失配 →
    checked=0 → 误判 PASS。这是比 traceback 更危险的 fail-open。

本模块提供单一事实源：read_text_checked()
    1) utf-8-sig 严格解码（剥 BOM，畸形多字节序列抛 UnicodeError）
    2) 解码后按 Unicode 类别扫描：Cc(除 \t\n\r\v\f) / Cf(零宽/格式字符) / U+FFFD → 判不可解码
    3) 统一返回 (text | None, reason)；调用方按各自契约码 fail-closed

R4.3 复核（2026-11-20 · 两路独立盲检交叉验证的 fail-open）：
    「数字被任意非数字字符隔断」会让数字正则静默失配 → checked=0 → PASS。
    变体：emoji(So，如 U+2B50 ⭐)、ZWJ emoji 序列、组合音标(Mn，如 U+0301)、
    符号(Sm/Po)。字符类别补区间永远补不完，故本模块再加一层**数字劈开检测**：
    has_split_number() 识别「数字 + 符号/修饰/格式类字符 + 数字」的结构，
    由调用方 fail-closed。

使用（同目录 import，脚本运行时 scripts/ 在 sys.path[0]）：
    from _text_guard import read_text_checked
    text, err = read_text_checked(path)
    if text is None:
        return <契约码>   # 绝不把 err 当空文本继续跑核验

设计纪律：
    - fail-closed：宁可拒绝/降级，也不把不可解码内容当空/当干净放行
    - 不放宽：errors 参数固定 strict，禁止 ignore/replace 静默吞字节
"""
import re
import unicodedata
from pathlib import Path

# R4.26（盲检 B🔴5，族②根治兑现）：workflow sidecar 不可伪造绑定的单一事实源。
# 覆盖 task_id|member|workflow 的 HMAC-SHA256 密钥——两处消费方（assemble 落盘 /
# check_gates 验签）共用此常量，避免双实现口径漂移（族③纪律）。
#
# R4.28（盲检 F3，族②真根治）：密钥**外部化**——包内明文密钥等于「成员可读即可
# 自算」。R4.26/R4.27 声称 sidecar「不可自算」，实为「密钥在包里」——成员读到
# 密钥后即可把 workflow 改 WF1 并自算 WF1 签名，绑定整体失效，
# 「不可伪造」只是错觉。根治：密钥改由环境注入，包内**不再保留任何明文密钥**：
#   VIRAL_EVO_WF_BIND_KEY       —— 直接给密钥字面量（部署时由主理人注入）
#   VIRAL_EVO_WF_BIND_KEY_FILE  —— 给密钥文件路径（成员不可写的包外路径，
#                                  与包外基线锚 / 包外账台同构；推荐形态）
# 两者都未注入 → **fail-closed**：不产出任何签名（返回空串），门禁侧据此判
# 「签名不可信」并拒绝放行，绝不静默退回包内明文密钥。
#
# 残余风险（如实披露，不粉饰）：环境变量与密钥文件同进程/同 uid 可读，
# 成员若能在同一权限域内读到该文件，仍可自算签名——本轮只是把「包内明文 →
# 成员必读」收紧为「包外文件 → 成员不可读」，是本纪律边界内可达的最大改善；
# 真正的跨信任域不可伪造需外部签名服务（HSM/KMS/独立签名进程），
# 超出本包「零新增包外锚」的既有纪律，须由主理人另行裁决。
import hashlib as _hashlib
import hmac as _hmac
import os as _os

_WF_BIND_KEY_ENV = "VIRAL_EVO_WF_BIND_KEY"
_WF_BIND_KEY_FILE_ENV = "VIRAL_EVO_WF_BIND_KEY_FILE"


def wf_bind_key_source() -> str:
    """诊断用：返回绑定密钥的**来源**标签（单一事实源，与 wf_bind_key 同口径）。

    R4.28（F3）：`wf_bind_key()` 在「未配置」与「配置了但读不到」两种情形下
    都返回空串——门禁据此 fail-closed 是对的，但报错文案若一律写「未注入」，
    就会把「密钥文件路径写错 / 权限不足 / 内容为空」误报成「忘了注入」，
    白跑一趟排查。故把来源单独暴露为机器可读标签：
        "unset"           —— 两个环境变量都没配
        "env"             —— 字面量环境变量命中
        "file"            —— 密钥文件读到且非空
        "file-empty"      —— 密钥文件读到但内容为空（等价于无密钥）
        "file-unreadable" —— 配了文件路径但读不到（不存在 / 无权限 / 解码失败）
    """
    if (_os.environ.get(_WF_BIND_KEY_ENV) or "").strip():
        return "env"
    path = (_os.environ.get(_WF_BIND_KEY_FILE_ENV) or "").strip()
    if not path:
        return "unset"
    try:
        txt = Path(path).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError):
        return "file-unreadable"
    return "file" if txt.strip() else "file-empty"


def wf_bind_key_diag() -> str:
    """绑定密钥来源的**可读诊断文案**（单一事实源，落盘方与门禁方共用）。

    与 `wf_bind_key_source()` 同口径，但输出给人看的一句话——避免
    「忘了注入」与「路径写错 / 文件无权限 / 内容为空」被混为一谈，
    白跑一趟排查。本函数**只做诊断**，不参与任何放行判定。
    """
    src = wf_bind_key_source()
    return {
        "unset": "未配置（VIRAL_EVO_WF_BIND_KEY / VIRAL_EVO_WF_BIND_KEY_FILE 均未设置）",
        "env": "已由 VIRAL_EVO_WF_BIND_KEY 注入",
        "file": "已由 VIRAL_EVO_WF_BIND_KEY_FILE 注入",
        "file-empty": "VIRAL_EVO_WF_BIND_KEY_FILE 已配置但文件内容为空",
        "file-unreadable": "VIRAL_EVO_WF_BIND_KEY_FILE 已配置但文件不可读（不存在/无权限/解码失败）",
    }.get(src, f"来源判定={src}")


def wf_bind_key() -> str:
    """取 workflow sidecar 绑定密钥（外部注入；未注入/不可读返回空串）。

    R4.28（F3）：包内明文密钥已删除——成员可读即可自算签名，绑定形同虚设。
    密钥改由环境变量注入（字面量或包外密钥文件路径）；取不到即返回空串，
    由调用方按 fail-closed 处理（拒绝放行），不做任何静默降级。
    """
    key = (_os.environ.get(_WF_BIND_KEY_ENV) or "").strip()
    if key:
        return key
    path = (_os.environ.get(_WF_BIND_KEY_FILE_ENV) or "").strip()
    if not path:
        return ""
    try:
        txt = Path(path).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError):
        return ""
    return txt.strip()


def wf_sidecar_signature(task_id: str, member: str, workflow: str) -> str:
    """生成 workflow sidecar 绑定签名（单一事实源，落盘/验签共用）。

    R4.28（F3）：密钥外部化后，**未注入密钥即不产出签名**（返回空串）——
    空串不得被当作「合法签名」比对（验签侧须显式区分「无签名」与「签名不符」）。
    """
    key = wf_bind_key()
    if not key:
        return ""
    bind = f"{task_id}|{member}|{workflow}".encode("utf-8")
    return _hmac.new(key.encode("utf-8"), bind, _hashlib.sha256).hexdigest()

# R4.3（2026-11-19 · 盲检①🔴6 + 主代理对抗实证）：从「枚举 C0 字符」升级为
# **Unicode 类别检测**——零宽/格式字符（Cf，如 U+200B/ZWSP、U+FEFF、U+2060、
# U+00AD 软连字符）交错在数字旁同样让正则静默失配 → checked=0 → PASS fail-open，
# 而它们不在 C0 范围，枚举法挡不住。改用类别：
#   - Cc（控制字符）：NUL/SOH/DEL 等；白名单 \t\n\r\v\f（Python re 的 \s，合法文本空白）
#   - Cf（格式字符）：零宽空格/连接符/BOM/软连字符等，一律拒绝
#   - U+FFFD（So 替换符）：非法字节被替换的痕迹，单独拒绝
# 放行：NBSP(U+00A0, Zs)——Python re 的 \s 可解析、合法文档会用；及一切可见字符。
_ALLOWED_WS = frozenset("\t\n\r\v\f")  # re \s 成员，放行不造成数字正则失配


def _is_emoji_cp(ch: str) -> bool:
    """ZWJ 序列两侧的 emoji 码点判定（常见 emoji 区 + dingbats）。"""
    cp = ord(ch)
    return (0x1F000 <= cp <= 0x1FAFF) or (0x2600 <= cp <= 0x27BF)


# R4.3 复核（2026-11-20 · 两路盲检交叉验证）：数字劈开检测。
# 「数字 + 符号/修饰/格式类字符 + 数字」→ 数字被劈开，数字正则必然失配 →
# checked=0 → PASS fail-open。已实测变体：emoji(So ⭐/U+2B50)、ZWJ emoji 序列、
# 组合音标(Mn U+0301)、符号。字符类别补区间补不完（U+203C‼ 是 Po），
# 故按「类别属于符号/修饰/格式/货币，且不含常规数字分隔符(. ,)」判劈开。
# 说明：常规排版（1,234.5 / 10:30 / 20°C / 10~20）不含此类字符，不误判。
# R4.14：右侧数字改正向前瞻（不消耗），否则 `0.9⬰4` 中 `0.9` 先匹配消耗掉
# 数字 9，`9⬰4` 无法再匹配 → 前缀劈开洗白漏检。前瞻使每次匹配从下一位数字
# 重新开始，覆盖连续小数点后的符号劈开形态。
# R4.15（盲检 A🔴3）：{1,8} 上限导致 9+ 分隔符时正则零匹配 → 前缀被池洗白。
# R4.21（盲检 A🔴2）：{1,64} 仍有界——65 个 Sm 隔断即零匹配、前缀洗白 PASS。
# 根因修：去掉数量上限；`\d` 起点 + `[^\d\s]+` 贪婪 + `(?=\d)` 前瞻的组合
# 无灾难性回溯（每起点至多一次线性扫描到下一数字/空白），故无界安全。
_SPLIT_NUM = re.compile(r"\d(?P<x>[^\d\s]+)(?=\d)")
# R4.15（盲检 A🔴5）：原声称「全 S*/P*/M*/C*」实际漏 Co(私有区)/Cs(代理)/
# Mc(间距组合符)/Me(封闭组合符)——U+E000/U+20DD 隔断数字仍 PASS。补全。
# R4.21（盲检 A🔴1）：补 Cn（Unassigned）——U+0378 等未分配码点属 C 类但
# 不在原枚举，NFKC/同形映射都不收敛，插进数字后 p_val 右边界也放行 →
# 前缀 0.9 被权威池洗白 PASS。Cn 与 Cf/Co/Cs 同属「不可见格式类」，补齐。
_SPLIT_BAD_CATS = ("So", "Sk", "Mn", "Mc", "Me", "Cf", "Sc", "Cs", "Co", "Cn",
                   "Sm", "Pd", "Po", "Ps", "Pe", "Pi", "Pf")
# 合法的数字内部分隔符：ASCII 标点/符号放行（1-2-3 / 10:30 / 1,234 / 10~20 /
# 0.94-1.0 / D′）。非 ASCII 的同类字符（⬰ U+2B30 Sm / ～ U+FF5E Sm /
# ！ U+FF01 Po / — U+2014 Pd）才判劈开污染。
_SPLIT_ASCII_OK = frozenset(".,:-~′'()")


def has_split_number(text: str) -> bool:
    """文本中是否存在被符号/修饰/格式类字符劈开的数字串。

    命中即意味着数字正则可能静默失配（checked=0 → PASS），调用方须 fail-closed。
    R4.14（盲检 A🔴1）：原白名单只有 So/Sk/Mn/Cf/Sc，Sm(⬰ ～ ±)/Pd(—)/Po(！)
    劈开数字（88⬰88 / 94～500 / 0.9⬰4）时 core 不命中 → 前缀被池中洗白 PASS。
    扩展类别到全 S*/P*/M*/C*，但显式放行 ASCII 合法分隔符与常见排版符号，
    防误伤 1-2-3 / 10:30 / 1,234.5 / 10~20 / 20°C。
    """
    def is_legal_sep(ch: str) -> bool:
        if ch in _SPLIT_ASCII_OK:
            return True
        # 全角/多语分隔符（，U+FF0C／．U+FF0E／·U+00B7）NFKC/映射后是
        # ASCII 合法分隔符，放行——CI ［0.1，0.2］ / p = 0·94 不误判。
        mapped = unicodedata.normalize("NFKC", ch).translate(_EQUIV_TRANS)
        return mapped in _SPLIT_ASCII_OK and unicodedata.category(ch) == "Po"

    for m in _SPLIT_NUM.finditer(text):
        # R4.15（盲检 A🔴4）：原 rstrip(".,") 只剥尾部；前置合法分隔符
        # （94,⬰7 的逗号）留在 core 使 all() 判据整体失效 → 洗白 PASS。
        # 剔除 core 中所有合法分隔符后再判定剩余是否全为劈开类字符。
        core = "".join(ch for ch in m.group("x") if not is_legal_sep(ch))
        if not core:
            continue
        # 剩余字符中若含非劈开类（如字母 e/'°'），整体不判（防 1e-3/20°C 误伤）
        if all(unicodedata.category(ch) in _SPLIT_BAD_CATS for ch in core):
            return True
    return False


# R4.7（2026-11-24 · 盲检 B🔴4）：NFKC 不覆盖的**排版/同形字等价**——
# 弯引号 U+2019、中文方括号【】、希腊 rho 冒充 p 等，均可让 ASCII-only
# 声明正则静默失配 → checked=0 → PASS。按「语义等价类映射」（非码点区间枚举）
# 统一到 ASCII 正字，与 NFKC 同类思路；仅用于提取，不改动原文其他用途。
_EQUIV_TRANS = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u2032": "'", "\u02bc": "'", "\uff07": "'",
    # R4.14（盲检 A🔴3）：prime/acute 变体冒充 D′ 声明标记（d´ / dʹ / d‵）
    "\u00b4": "'", "\u02b9": "'", "\u2035": "'", "\u02ba": "'",
    "\u02cb": "'", "\u02c8": "'", "\u02b8": "'", "\u055a": "'",
    "\u201c": '"', "\u201d": '"', "\uff02": '"',
    "\u3010": "[", "\u3011": "]", "\u27e6": "[", "\u27e7": "]",
    "\u03c1": "p", "\u03f1": "p", "\u0440": "p",   # ρ/ϱ/р → p（同形声明）
    "\u03bd": "n", "\u03bf": "o",                   # ν/ο → n/o（希腊同形）
    "\u03a1": "P", "\u0420": "P",                   # Ρ/Р → P
    # R4.8（盲检 A🔴1）：西里尔同形字冒充声明标记（СІ [..] / р: 0.94）
    "\u0421": "C", "\u0441": "c", "\u0406": "I", "\u0456": "i",
    "\u0410": "A", "\u0430": "a", "\u0415": "E", "\u0435": "e",
    "\u041e": "O", "\u043e": "o", "\u0423": "Y", "\u0443": "y",
    "\u0425": "X", "\u0445": "x",
    # R4.9（盲检 B🔴2）：更多同形字与多语百分号（NFKC 不收敛）
    # 注：下方 е/і/о/с 与 R4.8 段（:230-232）为同值重复键（U+0435→e 等），
    # Python dict 后者覆盖前者但值相同，行为一致；保留两处以维持盲检证据链逐行对应。
    "\u043f": "n", "\u03a0": "N", "\u043d": "n", "\u0397": "H",
    "\u03b7": "n", "\u0435": "e", "\u0456": "i", "\u066a": "%",
    "\u00b5": "u", "\u039c": "M", "\u043c": "m", "\u043a": "k",
    "\u043e": "o", "\u0441": "c", "\u0442": "t", "\u0455": "s",
    "\u04bb": "h", "\u0454": "e", "\u0437": "3",
    # R4.12（盲检 A🔴2）：多语小数点/千分位——NFKC 不收敛，原被当普通隔断
    # → n = 30٫5 提取为 30 → 权威源含 30 即洗白（fail-open）。
    # U+066C 是阿拉伯千分位分隔符，必须映射为 ','（非 '.'）。
    "\u066b": ".", "\u066c": ",", "\u00b7": ".", "\u30fb": ".",
    "\uff61": ".", "\u2022": ".", "\u06d4": ".", "\u0387": ".",
    "\u2027": ".", "\uff0e": ".",
    # R4.13（盲检 A🔴4）：CI 括号用全角花括号 ｛｝ / 尖括号 〈〉 / 角括号 《》
    # 时，NFKC 不收敛且 CI 正则只认 []（）→ 声明隐身 checked=0/PASS。
    "\uff5b": "[", "\uff5d": "]", "\u3008": "[", "\u3009": "]",
    "\u00ab": "[", "\u00bb": "]", "\u300a": "[", "\u300b": "]"
})


def normalize_for_extraction(text: str) -> str:
    """NFKC + 排版/同形字等价映射——仅用于数字/声明提取，不改原文其他用途。

    R4.5（2026-11-24 · 两路盲检 + 主代理对抗实证）：NFKC 消解全角数字/等号/
    百分号、圈号数字、上标数字、０．９４ 等（①→1、８→8、²→2、％→%、＝→=、
    ［］→[]），不再靠枚举码点。

    R4.7（2026-11-24 · 盲检 B🔴4）：NFKC 不覆盖的排版等价（D’= U+2019、
    CI【】 U+3010/3011、ρ= 同形字）追加 str.translate 语义等价映射。
    对照组（ASCII 正字、纯文本、n=5）归一化后逐字不变。
    """
    # R4.13（盲检 A🔴1/A🔴3/A🔴5）：NFKC 不收敛的 Mn（组合符，如 U+1AB0/
    # U+0301 插进 p=/事故值/撞限词）会让声明正则与关键子串静默失配 →
    # checked=0 → PASS（fail-open）。合法组合重音已被 NFKC 预组合（e+U+0301
    # → é），残留 Mn 均为修饰性字符，删除不改变语义，统一剥离恢复 token。
    # 关键顺序：NFD 分解 → 剥 Mn → 语义映射 → NFKC——
    # ① 预组合同形字 ń(U+0144)/ṕ(U+1E55) 的 NFKC 不分解，须先 NFD 拆成
    #    n+Mn 再剥 Mn 才能复原 ASCII 标记（R4.14 盲检 A🔴2）；
    # ② 组合 Mn（如 U+1AB0）经 NFKC 会转成可见符号（U+2B30 ⬰），事后过滤
    #    挡不住，须在 NFKC 前剥除。
    # ③ prime 变体 U+00B4(´) 经 NFD 会拆成空格+Mn 再被剥掉，须在 NFD 前
    #    先做一次等价映射（´→'），NFKC 后再映射一次处理新生成形态。
    pre = text.translate(_EQUIV_TRANS)
    decomposed = unicodedata.normalize("NFD", pre)
    no_mn = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    nfkc = unicodedata.normalize("NFKC", no_mn).translate(_EQUIV_TRANS)
    # R4.18（盲检🔴4/6）：NFKC 不把**非 ASCII 的 Nd 十进制数字**（泰文 ๔
    # U+0E54 / 阿拉伯-印度 ١ U+0661 / 天城文 १ U+0967 等）转 ASCII，
    # 产出用这些同形数字写 `PP ๔๑...` / `轮١次耗尽` → 正则静默失配 →
    # clean/READY fail-open。类别判据（Nd + decimal）一次性覆盖所有语种
    # 十进制数字，不再逐码点枚举。圈号/上标（No）已由 NFKC 消解。
    return "".join(
        str(unicodedata.decimal(ch)) if unicodedata.category(ch) == "Nd" and ord(ch) > 127
        else ch for ch in nfkc)


# R4.25（盲检 A🔴2/B🔴1，族①根治）：R4.24 的「常用区+扩展A」仍留邻界——
# U+3400（扩展A）插进「轮次耗尽」/「位置映射错」同样隔断子串 → READY/clean。
# 根治（无界语义判据的贯彻）：匹配用途的黑名单/撞限词用字**全部在常用区**
# （4E00–9FFF），扩展区（A/B/C/…）与兼容区一样在匹配域内**无合法用途**、
# 纯属隔断攻击面——白名单一步收窄到常用区，不再逐区枚举排除（枚举补不完）。
# 仓内全文扫描确认零扩展区合法使用（2026-11-29 R4.25 施工时点）。
CJK_KEEP_RANGES = ((0x4E00, 0x9FFF),)


def is_kept_cjk(ch: str) -> bool:
    """匹配用途下可保留的 CJK 汉字——仅常用区（4E00–9FFF）。

    R4.24（盲检 B🔴1，族①）：扩展区 B/C/...（0x20000+）与兼容区一样
    属隔断攻击面——撞限词/事故黑名单用字全在常用区（4E00–9FFF），
    扩展区生僻字插进子串即失配 → READY/clean fail-open。统一单一事实源，
    normalize_for_matching / normalize_for_cjk_keyword 共用。
    R4.25（盲检 A🔴2/B🔴1，族①根治）：扩展A（3400–4DBF）同属隔断攻击面
    （U+3400 插进「轮次耗尽」同样失配），白名单收窄到常用区——黑名单/
    撞限词用字全在常用区，扩展区在匹配域内无合法用途，不再逐区枚举。
    """
    o = ord(ch)
    return any(lo <= o <= hi for lo, hi in CJK_KEEP_RANGES)


def strip_cjk_compatibility(text: str) -> str:
    """R4.23（盲检 B🔴2）：在 NFKC **之前**剥除 CJK 兼容表意文字区。

    兼容字（U+F900–FAFF / U+2F800–2FA1F）经 NFKC 折叠成**另一个**统一
    汉字（U+F900→豈、U+2F800→丽），事后投影无法区分合法汉字与折叠后的
    兼容字，故兼容字插进黑名单（PP 41豈034380 / 位置映豈射错）或撞限词
    均隔断子串匹配。所有「匹配用途」归一化必须共用本前置剥离（单一事实源）。
    """
    return "".join(ch for ch in text
                   if not (0xF900 <= ord(ch) <= 0xFAFF
                           or 0x2F800 <= ord(ch) <= 0x2FA1F))


def normalize_for_matching(text: str) -> str:
    """匹配用途归一化：在 normalize_for_extraction 基础上再剥非 ASCII 的
    符号/标点类字符（S*/P*），供关键子串匹配（撞限标注/事故叙事）使用。

    R4.14（盲检 A🔴5/🔴6）：Mn 之外的 Sm(⬰)/So(★)/Po(！)/Pd(—) 插进
    「轮次耗尽」/事故值同样让子串失配 → READY/clean fail-open。此类字符
    在匹配用途下无语义，剥离后恢复原 token；ASCII 标点（.,:-~）保留以
    维持合法数字格式。仅用于匹配，不改原文其它用途。
    """
    # R4.23（盲检 B🔴2）：NFKC 前先剥 CJK 兼容区（否则折成统一汉字后隔断
    # 黑名单子串，R4.22 在 is_cjk 里的后置排除是死代码）。与撞限通道共用
    # strip_cjk_compatibility 单一事实源。
    base = normalize_for_extraction(strip_cjk_compatibility(text))
    # R4.18（盲检🔴4/6，根因级重构）：原按类别枚举剥离（S*/P*/Cf/M*/非ASCII
    # L{l,u,t,m}），但类别永远补不完——Nd(阿拉伯数字插进撞限词)/No(½)/Zs(空格
    # NBSP)/Co(私用区)/Lm(ʰ) 逐个绕过；更糟的是 `%`(Po) 被误剥导致 check_scope
    # 黑名单 `20\.58%` **字面量自身**永假（纯 ASCII 输入即 clean fail-open）。
    # 弃用「剥坏类别」的黑名单，改**白名单**：只保留
    #   ① ASCII 可见字符（0x21~0x7E，含 % 数字 . , : - ( ) [ ] 等合法 token/分隔符）
    #   ② CJK 表意文字（汉字本身，撞限词「轮次耗尽」/事故叙事「位置映射错」）
    # 其余（非 ASCII 字母/各语种符号/组合符/私用区/各类空白）一律剥离——
    # 匹配用途下这些字符均无语义，剥除后关键子串恢复，白名单不再有遗漏类别。
    # 注意：ASCII 空白(0x20)/换行也剥（撞限词/事故叙事不含空白；黑名单里的
    # \s* 本就容忍空白），全角空格经 NFKC 已是 0x20 同样剥除。
    def is_cjk(ch: str) -> bool:
        # R4.22：兼容区（F900–FAFF / 2F800–2FA1F）折叠成另一汉字隔断 → 排除。
        # R4.24（盲检 B🔴1）：扩展区 B+（0x20000+）同样隔断撞限词/黑名单，
        # 且用字全在常用区 → 一并排除；单一事实源 is_kept_cjk（常用区+扩展A）。
        return is_kept_cjk(ch)

    def keep(ch: str) -> bool:
        o = ord(ch)
        if 0x21 <= o <= 0x7E:  # ASCII 可见（含 %，修复黑名单字面量永假）
            return True
        return is_cjk(ch)
    # R4.18 设计纪律（分离关注点）：此处**不再剥「CJK 之间的 ASCII」**——
    # check_scope 的合法黑名单 token（PP41034380 PMID / d211094 commit）
    # 本就嵌在中文正文里（「说明：PP 41034380 是事故编号」），一刀切剥离
    # 会误放真污染（fail-open）。撞限词「轮次耗尽」的隔断问题改用专用
    # normalize_for_cjk_keyword（纯 CJK 投影）在 poll 侧解决，互不干扰。
    kept = [ch for ch in base if keep(ch)]
    # 数字间 ASCII 标点（10!94 / 10—94 / 10⬰94 中的隔断符）须剥以还原事故值
    # token（1094 commit），但**不得剥字母/数字本身**（PMID PP41034380），
    # 也须保留合法数字字面量分隔符 `.` `,` `:` `-` `%`（黑名单 20\.58% /
    # 0\.2058 / 千分位 1,234 依赖）。仅当 ASCII 可见字符左右均为数字、
    # 且不是这些合法分隔符时剥离。
    numeric_seps = frozenset(".,:-%")
    out = []
    for i, ch in enumerate(kept):
        if (0x21 <= ord(ch) <= 0x7E and not ch.isalnum() and ch not in numeric_seps
                and i > 0 and i + 1 < len(kept)
                and kept[i - 1].isdigit() and kept[i + 1].isdigit()):
            continue
        out.append(ch)
    return "".join(out)


def normalize_for_cjk_keyword(text: str) -> str:
    """撞限关键词专用归一化：只保留 CJK 表意文字，其余一律剥离。

    R4.18（盲检🔴4，根因级）：撞限词「轮次耗尽」是**纯 CJK**，插入任何
    非 CJK 字符（Nd 阿拉伯数字 ١ / No ½ / Lm ʰ / Co 私用区 / Zs 空格 /
    ASCII ! 等）都是隔断攻击。通用的 normalize_for_matching 必须保留
    ASCII 数字字母（供 PMID/commit 黑名单匹配），无法一刀切剥离；故撞限
    检测单独走此「纯 CJK 投影」：任意非 CJK 隔断自动消失，类别永不遗漏。
    """
    # R4.22（盲检 A🔴4，根因级）：CJK 兼容表意文字（F900–FAFF、2F800–2FA1F）
    # 必须在 NFKC **之前**剥除——NFKC 把 U+F900 折成「豈」(U+8C48，统一区)，
    # 事后投影无法区分，兼容字便作为隔断字符混进「轮次耗尽」使子串失配 →
    # READY/0 fail-open。撞限词用字均为常用统一汉字，兼容区无合法用途。
    base = normalize_for_extraction(strip_cjk_compatibility(text))
    # R4.24：扩展区 B+（0x20000+）隔断攻击面一并排除（同 is_kept_cjk
    # 单一事实源），仅保留常用区+扩展 A。
    return "".join(ch for ch in base if is_kept_cjk(ch))


def cjk_keyword_subsequence(keyword: str, text: str, max_span: int | None = None) -> bool:
    """族①无界语义判据：关键词字符按序出现即命中（子序列匹配）。

    R4.30（盲检 A🔴/🟠）：R4.18 用「纯 CJK 投影 + 精确子串」识别撞限词
    「轮次耗尽」/事故类别「位置映射错」，插入**常用区汉字**（轮的次耗尽 /
    位置的映射错）后投影仍全 CJK（常用汉字在 is_kept_cjk 白名单内，投影
    无法剥离），精确子串失配 → READY/clean fail-open。R4.25 把白名单收窄
    到常用区反而留下这个邻界：插入字符本身与关键词同类，靠投影剥离无解。

    根治（族①无界语义判据的贯彻）：升级为**子序列语义判据**——关键词各
    字符按序出现在投影串中即命中，允许任意字符插入（含常用汉字）。非码点
    枚举、非逐条补丁。单一事实源：投影统一走 normalize_for_cjk_keyword，
    poll_run_dir（撞限词）与 check_scope（事故类别）共用本函数。

    max_span 为可选的语义窗口（关键词是紧凑短语，首尾字符跨度有界），
    仅用于全文长文档防散落字符误伤；None = 无界（头部短文本用）。窗口
    是「紧凑短语」的语义参数，不是码点枚举/长度补丁。

    R4.31（盲检 A🔴，族④资源无界根治）：原实现对每个 kw[0] 起点都从
    last+1 全量向后线性扫描找 kw[ki]，最坏 O(n²)（连续「轮」10 万字符
    实测 35s 超时、可被成员产出文件 DoS 守卫）。根治为 O(n)：
      - 无窗口：子序列匹配的**单趟贪心**——从左到右扫一次 proj，遇 kw[ki]
        即推进 ki；贪心对「是否存在子序列」是最优的（取最左匹配永不劣于
        更晚匹配），语义与旧实现完全一致。
      - 有窗口：kw[0] 起点仍逐个枚举（命中稀疏），但每个起点用 str.find
        C 层跳到下一 kw[ki] 且**只在 [start, start+limit) 定长窗口内**查找
        （limit=m+max_span 为小常数），整体 O(n·limit)=O(n)。
    对拍穷举 12000 组（含 None/2/4 三种窗口）语义零差异；100 万字符
    无窗口 0.04s / 有窗口 0.19s（原实现同规模 >2min）。
    """
    proj = normalize_for_cjk_keyword(text)
    kw = normalize_for_cjk_keyword(keyword)
    if not kw:
        return False
    n, m = len(proj), len(kw)
    if m > n:
        return False
    if max_span is None:
        # 无窗口：单趟贪心子序列（O(n)，语义=kw 字符按序出现）
        ki = 0
        for ch in proj:
            if ch == kw[ki]:
                ki += 1
                if ki == m:
                    return True
        return False
    # 有窗口：定长滑窗 + str.find 跳转（O(n·limit)，limit 小常数）
    limit = m + max_span
    for start in range(n - m + 1):
        if proj[start] != kw[0]:
            continue
        ki, last = 1, start
        while ki < m and last - start < limit:
            nxt = proj.find(kw[ki], last + 1, start + limit)
            if nxt < 0:
                break
            last, ki = nxt, ki + 1
        if ki == m and last - start < limit:
            return True
    return False


def has_forbidden(text: str) -> bool:
    """文本是否含 Cc(除空白)/Cf/U+FFFD——命中即视为二进制或不可见字符污染。

    R4.3（2026-11-20 · 盲检🟠）：合法 emoji ZWJ 序列（👨‍👩‍👧，U+200D 连接两侧
    emoji）不得被一刀切误拒（fail-close 误伤合法产出）。精确白名单：仅当
    U+200D 两侧均为 emoji 码点时放行；其余 Cf（U+200B/ZWSP、U+FEFF、U+00AD
    软连字符、U+2060）仍拒绝。
    安全论证：放行条件要求两侧都是 emoji——数字/字母侧一律拒绝，故攻击者
    无法用 ZWJ 分隔数字串（如 0\\u200d7）造成正则失配 → checked=0 → PASS 的
    fail-open；emoji 序列也不会被数字正则当作数字的一部分。
    """
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in _ALLOWED_WS:
            i += 1
            continue
        if ch == "\ufffd":
            return True
        cat = unicodedata.category(ch)
        if cat == "Cc":
            return True
        # R4.3 复核（主代理对抗实证）：emoji(So)/Cf 本身不是 fail-open，但把
        # 连续 emoji/Cf 当成一个 span 塞进数字串中间（n=8👨‍👩88）会让数字正则
        # 静默失配 → checked=0 → PASS。合法 emoji 序列不会紧贴 ASCII 数字，
        # 故：span 左右任一紧邻 ASCII 数字即判污染；否则（如「家族 👨‍👩‍👧
        # 样本量 n=888」）放行。同时保留 ZWSP/BOM/软连字符等非 ZWJ Cf 一律拒绝。
        if _is_emoji_cp(ch) or cat == "Cf":
            j = i
            has_non_zwj_cf = False
            while j < n and (_is_emoji_cp(text[j]) or text[j] == "\u200d"
                             or unicodedata.category(text[j]) == "Cf"):
                if (unicodedata.category(text[j]) == "Cf"
                        and text[j] != "\u200d"):
                    has_non_zwj_cf = True
                j += 1
            left = text[i - 1] if i > 0 else ""
            right = text[j] if j < n else ""
            # 非 ZWJ 的 Cf（ZWSP/BOM/软连字符/U+2060）夹在任意位置都拒绝
            if has_non_zwj_cf:
                return True
            # R4.15（盲检 A🔴1/2/6）：emoji/ZWJ span 紧贴数字**或字母/汉字**
            # 均可能是隔断 fail-open——`轮‍次耗尽` / `位置‍映射错` /
            # `fatal‍` 的 ZWJ 两侧是 CJK/字母，原只拒数字侧故放行 →
            # 撞限/事故叙事/severity 静默失配。合法 emoji ZWJ 序列两侧均为
            # emoji（非 alnum），继续放行。
            if left.isalnum() or right.isalnum():
                return True
            i = j
            continue
        i += 1
    return False


def has_visible_content(text: str) -> bool:
    """文本是否含至少一个「可见语义字符」（字母 L 或数字 N）。

    R4.20（盲检 A🔴4/B🔴4/A🔴5）：按 Unicode 名称枚举 FILLER 是死路——
    U+2800 BRAILLE PATTERN BLANK(So)、私用区(Co)、未分配(Cn) 均不含 FILLER，
    `strip()` 也不剥；靠 `reason.strip()` 判非空同样放过了 ZWSP。
    根因改白名单语义判据：G6 的 reason/excerpt 与 waiver 的 reason/署名
    都是「人类可读文字」，必须含字母或数字；纯符号、视觉空白、格式/控制
    字符一律视为空壳。中文/英文/数字正文均含 L/N，不受误伤。
    """
    if not isinstance(text, str):
        return False
    for ch in normalize_for_extraction(text):
        if unicodedata.category(ch)[0] not in ("L", "N"):
            continue
        # R4.22（盲检 B🔴5，根因级）：R4.20 按名称子串 FILLER 具名排除仍是枚举——
        # U+13441 EGYPTIAN HIEROGLYPH FULL BLANK / U+13442 HALF BLANK 是 Lo
        # （字母类别）但视觉完全空白，名称含 BLANK 不含 FILLER → 被误判为可见
        # 正文，击穿 G2/G4 waiver 署名与 G6 抽查留痕。语义判据：可见内容必须是
        # 人类可读文字；Unicode 名称含 FILLER 或 BLANK 的 Lo 字符是占位空白，
        # 一律排除（埃及象形文字 BLANK、Hangul filler 等同类一并覆盖）。
        name = unicodedata.name(ch, "").upper()
        if "FILLER" in name or "BLANK" in name:
            continue
        return True
    return False


def read_text_checked(path, *, encoding: str = "utf-8-sig", max_chars: int | None = None):
    """严格读文本并检测控制字符污染。

    返回 (text, "") 成功；或 (None, reason) 失败（OSError / 解码异常 / 控制字符）。
    max_chars 用于只需文件头的场景（如撞限检测），截断在检测**之后**执行，
    确保 NUL 污染不会因为只看了干净的前几行而漏检。
    """
    try:
        text = Path(path).read_text(encoding=encoding)
    except (OSError, UnicodeError) as e:
        return None, f"{type(e).__name__}: {e}"
    if has_forbidden(text):
        return None, "含 Cc(控制)/Cf(零宽格式)字符或 U+FFFD（疑不可见字符/二进制污染）"
    if max_chars is not None:
        text = text[:max_chars]
    return text, ""
