#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_decision_records.py —— 架构裁决的机器消费端（v1.5.9 · ADR-001）
==========================================================================
背景：v1.5.8 把 `--require-tag` 的默认值裁决写成「一句结论 + 不改代码」，
      文档里没有任何机制能发现「后来有人悄悄翻转了默认值」——与本包反复
      踩到的「治理断言无消费端」同构（见 LEARNINGS LRN-021）。

本脚本把 docs/decision_records.json 变成**可校验契约**：
  - 只读；不改裁决、不改代码、不生成任何文件
  - 逐条 record 检查 verification.cli_sites 的形态锚与 tests 的存活锚
  - 对 ADR-001 额外断言三处 CLI 仍为 action="store_true" 且无 default=True
  - 任一违反 → EXIT=5 / VIOLATION（防「裁决还在、实现已翻」）

边界（诚实声明）：
  - 只验**形态**，不验运行语义；运行语义由 test_gate_fuzz.py 行为级用例负责
  - 不硬编码工作区路径：`--pkg-root` / `--records` 均可覆盖（供 fixture 测试）
  - 裁决变更是人工动作：先改 JSON + 完成 enable_when/migration，再改代码

用法：
    python3 scripts/check_decision_records.py [--pkg-root <包根>]
        [--records <裁决.json>] [--json]

退出码契约：
    0 = 全部裁决与实现一致
    3 = 结构失败（裁决文件缺失/畸形 / 必填字段缺失 / cli_sites 文件不存在）
    5 = 裁决被违反（形态锚被改 / 测试锚消失 / 默认值被翻转）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# R4.18（盲检🔴7）：形态锚正则须在归一化源码上匹配，防全角等号（＝ U+FF1D）
# 等 Unicode 等价形态把 default=True 翻转玩法绕过。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _text_guard import normalize_for_extraction  # noqa: E402

EXIT_OK = 0
EXIT_STRUCT = 3
EXIT_VIOLATION = 5

# 形态锚：`add_argument("--require-tag", action="store_true"`（容忍空白与换行）
RE_STORE_TRUE = re.compile(
    r"""add_argument\(\s*["']--require-tag["']\s*,\s*action=["']store_true["']""")
# 任何把默认值翻成 True 的写法都算违反（容忍空白）。
# R4.20（盲检 A🔴3）：`argparse.set_defaults(require_tag=True)` 与 default=True
# 语义等价，却绕过了只认字面 `default=True` 的形态锚。补 set_defaults 的
# 关键字与字典两种写法；固定真源仍是 ADR-001「三处 CLI 默认关闭」，不枚举
# 具体调用形态之外的业务字段。
# R4.21（盲检 B🔴2）：`default=(True)` 用括号包裹 True 即失配——原正则
# 要求 `=`/`:` 后紧跟 True。根因修：`True` 前允许任意层左括号与空白
# （`\(*\s*`），且 `set_defaults` 分支的 `require_tag=` 后同样容忍。
_TRUE = r"\(*\s*True\b"
RE_DEFAULT_TRUE = re.compile(
    r"default\s*=\s*" + _TRUE + r"|"
    r"set_defaults\s*\(\s*[^)]*require_tag\s*=\s*" + _TRUE + r"|"
    r"set_defaults\s*\(\s*[^)]*[\"']require_tag[\"']\s*:\s*" + _TRUE)

# R4.22（盲检 A🔴6/B🔴2）+ R4.23（盲检 A🔴3/B🔴1，根因级）：字面枚举 True、
# 标识符/整数字面都是补丁——`default=0.5` / `-1` / `"1"` / `[1]` / 超长 help
# 把 default 挤出 240 字符窗口，均绕过形态锚 → OK/0 fail-open。
# 根因判据：`--require-tag` 用 `action="store_true"` 时正确形态**根本不需要**
# default 参数（默认即 False）。任何 require-tag 参数块内的 default=（或
# set_defaults(require_tag=...)）只要语义为真值即违规。两层根治：
#   ① 参数块定位用**括号配平**（无长度上限，防超长 help 挤出）；
#   ② 值判定用 `ast.literal_eval` 求 Python 字面量语义后 `bool()`——覆盖
#      浮点/负数/字符串/容器；求值失败（变量/表达式）保守判真（fail-closed）。
import ast as _ast


def _balanced_call_args(src: str, call_start: int) -> str:
    """从 `(` 位置起括号配平取到匹配的 `)`，返回内部文本；不配平返回到末尾。"""
    depth, in_str, quote, esc = 0, False, "", False
    for i in range(call_start, len(src)):
        ch = src[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str, quote = True, ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return src[call_start + 1:i]
    return src[call_start + 1:]


def _expr_is_truthy(expr: str) -> bool:
    """对 default 的表达式求语义真值：字面量用 literal_eval，其余保守判真。"""
    expr = expr.strip().rstrip(",").strip()
    try:
        val = _ast.literal_eval(expr)
        return bool(val)  # False/0/0.0/None/""/[]/{}/() 假，其余真
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        # 变量/函数调用/表达式无法静态求值——保守判真（fail-closed）
        return True


_REQUIRE_TAG_HEAD = re.compile(
    r"add_argument\(\s*[\"']--require-tag[\"']", re.S)
_DEFAULT_ASSIGN = re.compile(r"\bdefault\s*=\s*", re.I)
_SET_DEFAULT_RT = re.compile(r"\bset_defaults\s*\(", re.I)
# R4.25（盲检 A🔴3/B🔴3，族③根治）：`**` 解包 fail-closed 提为单一事实源——
# R4.24 只在 add_argument 路径（_default_in_args）落判据，`set_defaults(**RT)`
# 变量字典走 set_defaults 分支无字面键 → 漏检 OK/0。正确形态（--require-tag
# 用 store_true）根本不需要 kwargs 解包；两条消费路径共用同一谓词，
# 出现 `**` 即静态无法证明解包内无真值 default → 保守判违规。
_KWARGS_UNPACK = re.compile(r"\*\*")


def _has_kwargs_unpack(text: str) -> bool:
    """参数文本内是否出现 `**` 解包（静态无法证明其内容 → fail-closed）。"""
    return bool(_KWARGS_UNPACK.search(text))


def _default_in_args(args_text: str) -> bool:
    """参数列表文本内是否有 default=（或 require_tag=）语义真值。"""
    # R4.24（盲检 B🔴3，族③）：形态锚入口此前只认 `default=` 字面等号，
    # `**{"default": True}`（冒号键）/ `**kw`（变量解包）均不命中 → OK/0。
    # 根因：`--require-tag` 的正确形态根本不需要 kwargs 解包——一旦出现
    # `**`，静态无法证明解包内不含真值 default，保守判违规（fail-closed）。
    # 与值解析的 `ast.literal_eval` 是同一「无法静态求值即判真」纪律。
    # R4.25（族③根治）：判据收敛到 _has_kwargs_unpack 单一事实源，
    # 与 set_defaults 分支共用（防双路径口径漂移）。
    if _has_kwargs_unpack(args_text):
        return True
    for m in _DEFAULT_ASSIGN.finditer(args_text):
        # 从 '=' 后取到顶层逗号/右括号（括号内嵌套由扫描处理）
        start = m.end()
        depth, in_str, quote, esc = 0, False, "", False
        end = len(args_text)
        for j in range(start, len(args_text)):
            ch = args_text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == quote:
                    in_str = False
                continue
            if ch in "\"'":
                in_str, quote = True, ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    end = j
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                end = j
                break
        if _expr_is_truthy(args_text[start:end]):
            return True
    return False


def has_require_tag_default_true(src: str) -> bool:
    """require-tag 参数块/ set_defaults 内是否存在语义真值 default=。"""
    for head in _REQUIRE_TAG_HEAD.finditer(src):
        open_paren = src.find("(", head.start())
        if open_paren < 0:
            continue
        if _default_in_args(_balanced_call_args(src, open_paren)):
            return True
    # set_defaults(require_tag=...) / set_defaults({"require_tag": ...})
    for call in _SET_DEFAULT_RT.finditer(src):
        open_paren = src.find("(", call.start())
        if open_paren < 0:
            continue
        args = _balanced_call_args(src, open_paren)
        # R4.25（盲检 A🔴3/B🔴3，族③根治）：`set_defaults(**RT)` 变量字典
        # 解包无字面键 `require_tag=`/`"require_tag":` 可抓 → 两循环全空
        # → 返回 False 放行。与 add_argument 路径共用 _has_kwargs_unpack
        # 单一事实源：正确形态不需要解包，出现 `**` 即 fail-closed。
        if _has_kwargs_unpack(args):
            return True
        for m in re.finditer(r"require_tag\s*=", args, re.I):
            start = m.end()
            seg = args[start:].split(",", 1)[0].rstrip(")")
            if _expr_is_truthy(seg):
                return True
        for m in re.finditer(r"[\"']require_tag[\"']\s*:\s*", args, re.I):
            start = m.end()
            seg = args[start:].split(",", 1)[0].rstrip("}")
            if _expr_is_truthy(seg):
                return True
    return False

# 各 rule 的额外形态锚：(文件, 必须出现的子串元组)
RULE_ANCHORS: dict[str, dict[str, tuple[str, ...]]] = {
    "require_tag_default_off": {},
    "g6_opt_in_visible": {
        "scripts/check_gates.py": ("--require-evidence-check", "skipped_gates", "G6 抽查留痕"),
    },
    "anchor_refresh_acked": {
        "scripts/check_baseline_anchors.py": ("--i-acknowledge-refresh", "--refresh", "refresh_history"),
    },
    "decision_log_readonly": {
        "scripts/reconcile_decisions.py": ("台账", "--draft-out", "decision_log.csv"),
    },
}

# R4.19（盲检 A🔴2）：每个 rule 允许被检查的站点白名单。RULE_ANCHORS 的键
# 即「声明了形态锚的文件」，require_tag_default_off 例外（通用正则式锚，
# 三处 CLI 由 ADR-001 裁决固定）。cli_sites 只能指向白名单内文件，防止
# 借「改裁决 JSON 的 cli_sites 指向无锚 dummy」整体短路形态锚检查。
_SITE_WHITELIST: dict[str, set[str]] = {
    rule: set(anchors.keys()) for rule, anchors in RULE_ANCHORS.items()
}
_SITE_WHITELIST["require_tag_default_off"] = {
    "scripts/check_gates.py", "scripts/verify_numbers.py",
    "scripts/verify_member_output.py",
}


def _read_text(path: Path) -> str:
    """统一读文本：utf-8-sig 剥 BOM；不可解码抛 UnicodeError 由调用方走契约码。

    R4.1（backlog D）：撤销 R4 的 errors="ignore"——吞字节会让畸形裁决/锚点文件
    被静默跳过校验（fail-open）。三处调用方均已捕获 (OSError, UnicodeError)。
    """
    return path.read_text(encoding="utf-8-sig")


def check(pkg_root: Path, records_path: Path) -> tuple[int, dict]:
    """只读校验主逻辑：返回 (退出码, 报告字典)。"""
    rep: dict = {
        "pkg_root": str(pkg_root),
        "records": str(records_path),
        "checked": 0,
        "violations": [],
        "structural_errors": [],
        "verdict": "",
    }

    try:
        obj = json.loads(_read_text(records_path))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as e:
        rep["structural_errors"].append(
            f"裁决文件不可读或非合法 JSON: {type(e).__name__}: {e}")
        rep["verdict"] = "RECORDS_UNREADABLE"
        return EXIT_STRUCT, rep

    # R4.20（盲检 A🟠10）：bool 是 int 子类，`True == 1` 使 schema_version:true
    # 蒙混过关。契约要求整数 1，显式排除 bool。
    _sv = obj.get("schema_version") if isinstance(obj, dict) else None
    if (not isinstance(obj, dict) or not isinstance(_sv, int)
            or isinstance(_sv, bool) or _sv != 1):
        rep["structural_errors"].append("schema_version 非 1 / 顶层非对象")
    recs = obj.get("records") if isinstance(obj, dict) else None
    if not isinstance(recs, list) or not recs:
        rep["structural_errors"].append("records 缺失 / 非数组 / 为空")
    if rep["structural_errors"]:
        rep["verdict"] = "RECORDS_SCHEMA_INVALID"
        return EXIT_STRUCT, rep

    for rec in recs:
        if not isinstance(rec, dict):
            rep["structural_errors"].append("record 非对象")
            continue
        rid = rec.get("id", "<无 id>")
        for field in ("id", "title", "status", "decided_at", "decision", "verification"):
            if not rec.get(field):
                rep["structural_errors"].append(f"{rid}: 缺必填字段 {field}")
        ver = rec.get("verification")
        if not isinstance(ver, dict) or not ver.get("rule"):
            rep["structural_errors"].append(f"{rid}: verification.rule 缺失")
            continue
        rule = ver["rule"]
        # R4.13（盲检 B🔴3）：rule 为 list/dict 时 `rule not in RULE_ANCHORS`
        # 抛 TypeError: unhashable → EXIT=1（契约仅 0/3/5）。先做类型校验，
        # 非字符串记结构错误并跳过，落契约码 3。
        if not isinstance(rule, str):
            rep["structural_errors"].append(
                f"{rid}: verification.rule 非字符串（{type(rule).__name__}）")
            continue
        if rule not in RULE_ANCHORS:
            rep["structural_errors"].append(f"{rid}: 未知 rule={rule!r}（拒绝对未知裁决放行）")
            continue
        if rec.get("status") not in ("accepted", "superseded"):
            rep["structural_errors"].append(f"{rid}: status 非法")
        rep["checked"] += 1

        sites = ver.get("cli_sites")
        if not isinstance(sites, list) or not sites:
            rep["structural_errors"].append(f"{rid}: cli_sites 缺失 / 为空")
            continue
        # R4.20（盲检 B🔴3）：白名单只验「元素合法」，不验「覆盖完整」——
        # 把已翻转的站点从 cli_sites 删掉即可完全跳过检查。ADR-001 固定
        # 三处 CLI 为不可缩水的检查范围，不足即结构错误 EXIT=3。
        if rule == "require_tag_default_off":
            listed = {r for r in sites if isinstance(r, str)}
            missing_sites = _SITE_WHITELIST[rule] - listed
            if missing_sites:
                rep["structural_errors"].append(
                    f"{rid}: cli_sites 未覆盖 ADR-001 三处 CLI"
                    f"（缺 {', '.join(sorted(missing_sites))}）——拒绝对固定站点缩水检查范围")
        for rel in sites:
            # R4.3（2026-11-20 · 盲检🔴4）：元素非字符串时 pkg_root / rel 抛
            # TypeError → EXIT=1（契约仅 0/3/5）。记结构错误并跳过该元素。
            if not isinstance(rel, str):
                rep["structural_errors"].append(
                    f"{rid}: cli_sites 元素非字符串（{type(rel).__name__}）")
                continue
            # R4.19（盲检 A🔴2）：形态锚检查范围由被检对象自报——cli_sites
            # 指向无锚 dummy.py 时 `RULE_ANCHORS[rule].get(rel, ())` 返回空元组，
            # 该文件被完全跳过，真实实现已翻仍判 OK（fail-open）。
            # 根因：不可信的 cli_sites 决定检查范围。修：对每个 rule 定义
            # **允许被检查的站点白名单**（来自 RULE_ANCHORS 声明或 ADR-001
            # 三处固定 CLI），cli_sites 元素须在白名单内，否则结构错误 EXIT=3。
            # 注意 require_tag_default_off 的 RULE_ANCHORS 为空 dict（形态锚
            # 是 RE_STORE_TRUE/RE_DEFAULT_TRUE 通用式），须用专用三站点集合。
            allowed = _SITE_WHITELIST.get(rule, set())
            if rel not in allowed:
                rep["structural_errors"].append(
                    f"{rid}: cli_sites {rel!r} 不在 rule {rule!r} 的站点白名单中"
                    f"（拒绝对无锚文件跳过检查）")
                continue
            f = pkg_root / rel
            try:
                src = _read_text(f)
            except (OSError, UnicodeError) as e:
                rep["structural_errors"].append(f"{rid}: {rel} 不可读: {type(e).__name__}")
                continue
            # R4.18（盲检🔴7）：形态锚正则/子串在**归一化源码**上匹配——
            # 全角等号 `default＝True`、全角括号等 Unicode 等价形态原先
            # 让 RE_DEFAULT_TRUE / 形态锚静默失配 → 默认值已被翻转仍判 OK。
            # 归一化只用于形态校验，不改原文件、不影响 JSON 记录读取。
            src_norm = normalize_for_extraction(src)
            # ADR-001：三处 CLI 必须保持默认关闭
            if rule == "require_tag_default_off":
                if not RE_STORE_TRUE.search(src_norm):
                    rep["violations"].append(f"{rid}: {rel} 已非 action=\"store_true\" 形态")
                if RE_DEFAULT_TRUE.search(src_norm) or has_require_tag_default_true(src_norm):
                    rep["violations"].append(f"{rid}: {rel} 出现 default=True/真值别名（默认值被翻转）")
            # 其余 rule：文件内形态锚必须齐备
            for needle in RULE_ANCHORS[rule].get(rel, ()):
                if needle not in src_norm:
                    rep["violations"].append(f"{rid}: {rel} 缺形态锚 {needle!r}")

        # 测试锚：在 tests/ 下任一 .py 中出现即可（防测试被静默删除）
        tests = ver.get("tests")
        if not isinstance(tests, list) or not tests:
            rep["structural_errors"].append(f"{rid}: tests 缺失 / 为空")
            continue
        test_src = ""
        try:
            for p in sorted((pkg_root / "tests").glob("*.py")):
                test_src += _read_text(p) + "\n"
        except (OSError, UnicodeError) as e:
            rep["structural_errors"].append(f"{rid}: tests/ 不可读: {type(e).__name__}: {e}")
        for anchor in tests:
            # R4.3（2026-11-20 · 盲检🔴4）：元素非字符串时 `anchor not in test_src`
            # 抛 TypeError → EXIT=1。记结构错误并跳过。
            if not isinstance(anchor, str):
                rep["structural_errors"].append(
                    f"{rid}: tests 元素非字符串（{type(anchor).__name__}）")
                continue
            if anchor not in test_src:
                rep["violations"].append(f"{rid}: 测试锚 {anchor!r} 在 tests/ 中消失")

    if rep["structural_errors"]:
        rep["verdict"] = "RECORDS_SCHEMA_INVALID"
        return EXIT_STRUCT, rep
    if rep["violations"]:
        rep["verdict"] = "VIOLATION"
        return EXIT_VIOLATION, rep
    rep["verdict"] = "OK"
    return EXIT_OK, rep


def main() -> int:
    ap = argparse.ArgumentParser(
        description="架构裁决机器消费端：只读校验裁决与实现是否一致（不改任何文件）")
    default_root = Path(__file__).resolve().parent.parent
    ap.add_argument("--pkg-root", default=str(default_root),
                    help="待校验的包根（默认本脚本所在专家包根；可供 fixture 覆盖）")
    ap.add_argument("--records", default=None,
                    help="裁决 JSON 路径（默认 <pkg-root>/docs/decision_records.json）")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出报告（供 CI 消费）")
    args = ap.parse_args()

    root = Path(args.pkg_root).expanduser().resolve()
    rec = Path(args.records).expanduser().resolve() if args.records \
        else root / "docs" / "decision_records.json"
    rc, rep = check(root, rec)
    if args.json:
        print(json.dumps({"exit_code": rc, **rep}, ensure_ascii=False, indent=2))
        return rc

    print(f"═══ 裁决一致性校验 ═══\n包根: {rep['pkg_root']}\n裁决: {rep['records']}")
    print(f"记录 {rep['checked']} | 违反 {len(rep['violations'])} | 结构错误 {len(rep['structural_errors'])}")
    for v in rep["violations"]:
        print(f"  ❌ 违反: {v}")
    for e in rep["structural_errors"]:
        print(f"  ❌ 结构: {e}")
    print(f"\n裁决: {rep['verdict']} → EXIT={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
