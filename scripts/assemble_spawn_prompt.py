#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
成员 spawn 人设装配器（viral-evo-lab 定制版 = shared-core 公共版 + V1 增量）
==========================================================================
⚠ 来源声明（v3.4.1 R9，2026-10-14；B10 2026-11-07 刷新）：
    本文件 = shared-core 公共版（联邦真源 plugins/shared-core/assemble_spawn_prompt.py）
    + 本包 V1 增量（约 105 行：git tag 版本探测 _detect_team_version /
    V1 关键数字模式 _V1_PATTERNS / _v1_extract / spawn 前自动核验 _auto_verify_payload）。
    其余 4 个无差异包已改为 shim 转调 shared-core；本包因有实质增量，**独立维护**。
    同步纪律：shared-core 公共逻辑演进时，须评估本包是否需要跟进（diff 公共版与本文件，
    公共段变更按需合并；V1 增量段保持私有）。合并记录写 CHANGELOG。
    当前状态（2026-11-07，P3-R2 订正）：联邦真源已升级至 v2.6.0 Batch5A（685 行，
    含 check_task_package_v5 结构化校验 + load_dynamic_members 动态成员层 +
    vendor 兜底态包根反推，vendor 镜像 hash f2ced4c2…，与联邦真源字节一致）；
    本文件为定制版（行数随迭代变化，禁在文档内硬编码，以 wc -l 实测为准），
    任务包校验已通过 _load_v5_checker 消费 vendor 版 V5（A1），
    其余 V5 能力（动态成员层）暂未接入（v1.5.1 backlog）。
    与 vendor 的行数差异属预期（双实现分叉，防漂移由 tests/test_vendor_core.py 门禁）。

用途（公共能力）：把「成员 MD 人设 + 技能资源绝对路径 + task_payload + 输出契约」确定性地
拼装成一份可直接作为 Agent 工具 prompt 的 spawn 文案，供主理人下发。

为什么要这个脚本：
    WorkBuddy 平台在 TeamCreate + Agent(name=成员ID) 时**不会**自动把
    agents/<member>.md 注入被 spawn 的 teammate（实测：团队配置文件中
    agentType=general-purpose，prompt 仅含主理人下发内容）。
    因此「成员专业产出」必须由主理人显式注入人设。手工复制 MD 易漏、易旧，
    交给脚本做确定性装配 + 白名单校验。

边界（严格守）：
    本脚本只做「结构拼装 / 路径解析 / 白名单校验」这类确定性工作；
    「派谁 / 任务怎么写 / 产出是否合格」仍是 LLM 与人的判断，脚本不介入。

用法：
    # 1. 只装配人设骨架（主理人自己补任务段）
    python3 assemble_spawn_prompt.py --member contradiction-analyst

    # 2. 装配人设 + 任务段（推荐，一次成型）
    python3 assemble_spawn_prompt.py --member contradiction-analyst \
        --phase 2 --task-id T-20260929-001 --task-file /tmp/phase2_task.md

    # 3. 同时校验任务包四要素是否齐全
    python3 assemble_spawn_prompt.py --member contradiction-analyst \
        --task-file /tmp/phase2_task.md --check-task-package

    # 4. 列出本团队全部合法成员 ID（路由白名单）
    python3 assemble_spawn_prompt.py --list-members

    # 5. 写到文件（长 prompt 建议落盘后再由主理人粘贴/引用）
    python3 assemble_spawn_prompt.py --member contradiction-analyst --out /tmp/spawn.md

    # 6. 声明工作流（WF4 等分析类必用；落 sidecar 供门禁交叉核验）
    python3 assemble_spawn_prompt.py --member phylo-analyst --workflow WF4 \
        --task-id T-20261109-001 --run-dir <run-dir> --out <run-dir>/spawn__phylo-analyst.md

退出码：
    0 = 成功；2 = 成员 ID 不在白名单；3 = 文件缺失；4 = 任务包要素缺失；
    7 = 写目标命中只读区（v1.5.5 R-10a 守卫；L3 三轮补记退出码表）

spawn 平台现实（LRN-003 实录 · 2026-10-15）：
    成员 ID 不可作 Agent 工具的 subagent_type（报 not available）。
    标准流程 = 本脚本装配产出全文 → Agent(name=<成员ID>, subagent_type="general-purpose",
    prompt=<装配产物>)。name 传成员 ID 保 traceability；prompt 即人设。
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 常量

LOG_PREFIX = "[assemble_spawn_prompt]"

# 任务包四要素（Anthropic 委派协议；缺一即补齐再 spawn）
TASK_PACKAGE_FIELDS = ["objective", "output_format", "constraints", "task_boundary"]

# ---------------------------------------------------------------- A1（2026-11-07）
# vendor V5 结构化校验接入：优先 importlib 加载 vendor/shared-core 版的
# check_task_package_v5（JSON 结构解析 + 五要素 + 三件套 + 占位值拒收）；
# vendor 缺失时回退旧子串校验（_legacy_check_task_package）并告警。
# 回退开关 --legacy-package-check 可强制走旧校验（回滚用）。
_VENDOR_CORE_REL = Path("vendor") / "shared-core" / "assemble_spawn_prompt.py"


import importlib.util  # noqa: E402


def _load_text_guard():
    """R4.26：加载同目录 _text_guard 的 workflow sidecar 绑定签名（单一事实源）。"""
    here = Path(__file__).resolve().parent
    try:
        spec = importlib.util.spec_from_file_location("_text_guard_wf", here / "_text_guard.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _load_guard():
    """R-10a：加载同目录 guard_readonly（只读区写盘守卫）；加载失败不阻断（降级为无守卫）。"""
    here = Path(__file__).resolve().parent
    try:
        spec = importlib.util.spec_from_file_location("guard_readonly", here / "guard_readonly.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as e:  # L3 盲检 Y6：放宽捕获面（半损坏/None loader 也降级不崩溃）
        print(f"⚠ guard_readonly 加载失败（守卫降级）: {type(e).__name__}: {e}", file=sys.stderr)
        return None

def _load_verify_numbers():
    """R4.6（盲检🔴 A6/B1）：加载同目录 verify_numbers，复用数字 token 边界
    匹配单一事实源。V1 自动核验原用 `c in pool` 子串匹配——task_payload 的
    p=0.94 被权威池的 0.9441 洗白（假阴性），float_candidates 也是 own copy
    易漂移。加载失败返回 None（降级为本地严格实现，不静默放行）。
    """
    here = Path(__file__).resolve().parent
    try:
        spec = importlib.util.spec_from_file_location("_vn_for_assemble", here / "verify_numbers.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if callable(getattr(mod, "pool_has_number", None)) and callable(getattr(mod, "float_candidates", None)):
            return mod
    except Exception as e:  # noqa: BLE001 — 模块损坏不应炸装配主流程
        print(f"⚠ verify_numbers 加载失败（数字匹配降级）: {type(e).__name__}: {e}", file=sys.stderr)
    return None


def _load_v5_module(expert_dir: Path):
    """从 vendor 版装配器加载整个模块；失败返回 None。

    R4.23（盲检 A🔴4/B🔴3）：原只返回 check_task_package_v5 函数，导致本包
    `_v5_type_precheck` 自行用贪心正则另取一次 JSON，与 vendor 的三形态解析
    口径漂移（围栏/前置散文使两处取到不同对象，类型混淆被放行）。改为返回
    模块，校验与预检共用 vendor 的 `_extract_task_json` 单一事实源。
    """
    core = expert_dir / _VENDOR_CORE_REL
    if not core.is_file():
        return None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_vendor_assemble_core", core)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = getattr(mod, "check_task_package_v5", None)
        if callable(fn):
            return mod
    except Exception as e:  # noqa: BLE001 — vendor 损坏不应炸装配主流程
        log(f"⚠ vendor V5 加载失败（{e}），回退旧校验")
    return None


def _load_v5_checker(expert_dir: Path):
    """兼容包装：返回 vendor 的 check_task_package_v5 函数（供其它调用方）。"""
    mod = _load_v5_module(expert_dir)
    return getattr(mod, "check_task_package_v5", None) if mod else None


def _legacy_check_task_package(task_text: str) -> tuple[bool, list[str]]:
    """旧子串包含校验（v1.5.x 前行为，仅作 vendor 缺失回退）。

    已知缺陷（vendor v2.6.0 注释原文）：字段名出现在正文散文里也算已填——
    只应在 --legacy-package-check 显式回退时使用。
    """
    low = task_text.lower()
    missing = [f for f in TASK_PACKAGE_FIELDS if f not in low]
    return (not missing), missing


def _v5_type_precheck(task_text: str, extractor) -> list[str]:
    """R4.22 + R4.23：V5 任务包核心字段类型预检——补 vendor 类型混淆盲区。

    R4.23（盲检 A🔴4/B🔴3，根因级）：原用 `re.search(r"\\{.*\\}")` 贪婪另取
    一次 JSON，与 vendor 三形态解析口径漂移（围栏/前置散文使两处取到不同
    对象）→ 预检解析失败静默返回 [] → 类型混淆放行。改为复用 vendor 的
    `_extract_task_json`（单一事实源），解析失败即 fail-closed 返回结构错误。
    """
    obj = extractor(task_text)
    if not isinstance(obj, dict):
        return ["任务包 JSON 无法按 vendor 同款解析（围栏/散文/前置对象使结构不明）——类型预检拒绝放行"]
    problems: list[str] = []
    core = ("objective", "output_format", "task_boundary")
    for f in core:
        if f in obj and not isinstance(obj[f], str):
            problems.append(f"要素 {f} 类型非法（{type(obj[f]).__name__}，须字符串）")
    if "constraints" in obj:
        c = obj["constraints"]
        if not isinstance(c, list) or any(not isinstance(x, str) for x in c):
            problems.append(f"要素 constraints 类型非法（须字符串数组）")
    ac = obj.get("acceptance_criteria")
    if isinstance(ac, list):
        for idx, item in enumerate(ac, 1):
            if not isinstance(item, dict):
                continue  # vendor 已报「验收项不是对象」
            for k in ("check", "judge_mode", "threshold"):
                if k in item and not isinstance(item[k], str):
                    problems.append(f"验收项 #{idx} {k} 类型非法（{type(item[k]).__name__}，须字符串）")
    return problems


def check_task_package_auto(task_text: str, expert_dir: Path,
                            force_legacy: bool = False) -> tuple[bool, list[str], str]:
    """任务包校验统一入口。返回 (ok, problems, mode)；mode ∈ {v5, legacy, legacy-forced}。"""
    if force_legacy:
        ok, miss = _legacy_check_task_package(task_text)
        return ok, miss, "legacy-forced"
    mod = _load_v5_module(expert_dir)
    if mod is not None:
        fn = getattr(mod, "check_task_package_v5")
        ok, problems = fn(task_text)
        # R4.22 + R4.23（盲检 A🔴10/A🔴4/B🔴3，根因级·本包自治加固）：
        # 联邦 vendor V5 的枚举/引用校验用肯定式判据跳过非字符串；本调用层
        # 做类型预检，且 R4.23 起复用 vendor 的 _extract_task_json 单一事实源
        # （消除双实现解析口径漂移），解析失败 fail-closed。
        extractor = getattr(mod, "_extract_task_json")
        type_problems = _v5_type_precheck(task_text, extractor)
        if type_problems:
            ok = False
            problems = list(problems) + type_problems
        return ok, problems, "v5"
    log("⚠ vendor V5 校验器缺失（vendor/shared-core/assemble_spawn_prompt.py 不在位），"
        "回退旧子串校验——该模式可被散文糊弄，建议恢复 vendor 文件")
    ok, miss = _legacy_check_task_package(task_text)
    return ok, miss, "legacy"


def log(msg: str) -> None:
    """统一日志输出到 stderr，避免污染 stdout 的 prompt 正文。"""
    print(f"{LOG_PREFIX} {msg}", file=sys.stderr)


def _detect_team_version(expert_dir: Path) -> str | None:
    """从 git tag 探测最近 v* 版本号（v1.2.2 → '1.2.2'）；失败返回 None。"""
    try:
        import subprocess
        r = subprocess.run(
            ["git", "-C", str(expert_dir), "tag", "--list", "v*", "--sort=-creatordate"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode != 0:
            return None
        tags = [t for t in r.stdout.strip().splitlines() if t.startswith("v")]
        if not tags:
            return None
        return tags[0].lstrip("v")
    except (OSError, subprocess.TimeoutExpired, FileNotFoundError):
        return None


# V1 关键数字模式（B5 2026-11-07：与 verify_numbers.py PATTERNS 逐条同源——
# dprime 统一为 D[′'] 单引号/双 prime 二选一口径；修改任一侧须同步另一侧）
# R4.8：与 verify_numbers.PATTERNS 逐条同源（大小写不敏感 / [=:] / CI 可选分隔符）
# R4.36（族③口径根治）：与 verify_numbers.PATTERNS 同步补 `[值]?`/`[′']?`
# 惯用后缀——降级路径也须识别 `n值=`/`D值=`/`D′值=`，杜绝两口径漂移。
_V1_PATTERNS = [
    ("pct",    re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")),
    ("n_eq",   re.compile(r"(?<![A-Za-z])n\s*[值]?\s*[=:]\s*(\d{2,6})(?![A-Za-z])", re.I)),
    ("p_val",  re.compile(r"(?<![A-Za-z])p\s*[值]?\s*[=:]\s*(0\.\d+|\d\.\d+e-?\d+|\d\.\d+)(?![A-Za-z])", re.I)),
    ("dprime", re.compile(r"[dD]\s*[′']?\s*[值]?\s*[=:]\s*([+-]?\d\.\d+)")),
    ("ci",     re.compile(r"CI\s*[值]?\s*(?:[=:]\s*)?[\[（(]\s*([+-]?\d\.\d+)\s*,\s*([+-]?\d\.\d+)\s*[\]）)]", re.I)),
]
_V1_EXCLUDE_YEAR = re.compile(r"^20\d{2}$")  # C6（2026-11-07）：与 verify_numbers.py YEAR 同步，2030+ 不再失效
_V1_EXCLUDE_VERSION = re.compile(r"^[vV]\d+(\.\d+){1,2}$|^\d+\.\d+\.\d+$")


def _v1_extract(payload: str) -> list[tuple[str, str]]:
    """R4.10：改走 verify_numbers.prepare_numbers 单一入口（原自带正则副本无
    NFKC/隔断/声明守卫，p = 0,94 / n = 1 2 3 / 全角声明静默漏检 → V1 零告警）。"""
    vn = _load_verify_numbers()
    if vn is not None and callable(getattr(vn, "prepare_numbers", None)):
        _ok, nums, _why = vn.prepare_numbers(payload, 2)
        out, seen = [], set()
        for item in nums:
            kind, v = item[0], item[1]
            if not v or _V1_EXCLUDE_YEAR.match(v) or _V1_EXCLUDE_VERSION.match(v):
                continue
            key = (kind, v)
            if key not in seen:
                seen.add(key); out.append((kind, v))
        return out
    # 降级：模块加载失败时用本地 PATTERNS（R4.8 同步口径）
    out, seen = [], set()
    for kind, pat in _V1_PATTERNS:
        for m in pat.finditer(payload):
            vals = list(m.groups())
            vals = [vals[0], vals[1]] if kind == "ci" else [vals[0]]
            for v in vals:
                if not v or _V1_EXCLUDE_YEAR.match(v) or _V1_EXCLUDE_VERSION.match(v):
                    continue
                key = (kind, v)
                if key not in seen:
                    seen.add(key); out.append((kind, v))
    return out

def _auto_verify_payload(expert_dir: Path, payload: str, research_ops: str) -> dict:
    """
    V1：spawn 前自动核验 task_payload 中的关键数字。
    权威源：context_stack/confirmed_hypotheses.json 引用的 CSV/JSON 目录（由 RESEARCH_OPS_DIR 推）。
    缺失/未设置 → 静默跳过（不阻塞 spawn，记 stderr）。
    """
    if not research_ops:
        log("V1 跳过：未设 RESEARCH_OPS_DIR，task_payload 数字未自动核验")
        return {"unverified": [], "warning_text": None, "skipped": True}
    # 权威源默认 = research-ops 的 M*/output 目录；若不存在则用 research-ops 全仓
    sources = []
    ctx = Path(research_ops) / "context_stack"
    for sub in ("outputs", "data", "results"):
        d = ctx / sub
        if d.is_dir():
            sources.append(str(d))
    # 也尝试找 research-ops 下任何含 csv/json 的子目录
    if not sources:
        for d in sorted(Path(research_ops).rglob("output*")):
            if d.is_dir() and d.suffix == "":
                sources.append(str(d))
    if not sources:
        log(f"V1 跳过：未找到权威源目录（{research_ops} 下无 outputs/data/results）")
        return {"unverified": [], "warning_text": None, "skipped": True}

    # R4.10（盲检 A🔴5）：先过 prepare_numbers 单一入口——隔断/声明失配时
    # 原 _v1_extract 返回空 → V1 零告警（fail-open）。现 fail 时写哨兵进
    # unverified，装配层照常告警（与 G2 消费同口径）。
    _vn_mod = _load_verify_numbers()
    if _vn_mod is not None and callable(getattr(_vn_mod, "prepare_numbers", None)):
        ok_p, nums, why_p = _vn_mod.prepare_numbers(payload, 2)
        if not ok_p and nums == []:
            return {"unverified": [{"kind": "split_number",
                                    "value": f"<{why_p}:V1正则会失配>"}],
                    "warning_text": None, "skipped": False}
    else:
        # 降级路径：模块加载失败时仍须本地守卫——含数字声明却零提取 = 正则失配，
        # 写哨兵告警而非静默 PASS（与 prepare_numbers 单一入口同语义）。
        nums = _v1_extract(payload)
        if not nums:
            import re as _re
            # R4.36（族③口径根治）：与 verify_numbers.DECL_HINT 同步补 `[值]?`。
            hint = _re.search(
                r"(?<![A-Za-z])[np]\s*[值]?\s*[=:]|[dD]\s*[′']?\s*[值]?\s*[=:]|CI\s*[值]?\s*[\[（(]|\d{1,3}\s*%",
                payload, _re.I)
            if hint:
                return {"unverified": [{"kind": "split_number",
                                        "value": "<V1降级:声明零提取>"}],
                        "warning_text": None, "skipped": False}
    # prepare_numbers 返回 (kind, value, norm) 三元组；下游按 (kind, value) 消费
    nums = [(item[0], item[1]) for item in nums]
    if not nums:
        return {"unverified": [], "warning_text": None}
    # 加载权威源池
    pool_chunks = []
    for sp in sources:
        pth = Path(sp)
        if pth.is_dir():
            for f in sorted(pth.rglob("*")):
                if f.suffix.lower() in (".csv", ".json") and f.is_file():
                    try:
                        pool_chunks.append(f.read_text(encoding="utf-8-sig"))
                    except (OSError, UnicodeError):
                        # R4.1：畸形注入源跳过，不吞字节进上下文
                        pass
    pool = "\n".join(pool_chunks)
    unverified = []
    _vn = _load_verify_numbers()
    for kind, val in nums:
        # R4.6：优先复用 verify_numbers 的 token 边界匹配 + 浮点候选单一事实源，
        # 杜绝 0.94⊂0.9441 子串洗白。降级路径也用等价的边界正则（不用子串）。
        if _vn is not None:
            cands = _vn.float_candidates(val)
            hit = any(_vn.pool_has_number(pool, c) for c in cands)
        else:
            cands = {val}
            try:
                f = float(val)
                cands |= {f"{f:.2f}", f"{f:.3f}", f"{f:.4f}"} if f >= 1 else {f"{f:.3f}", f"{f:.4f}", f"{f:.5f}"}
            except ValueError:
                pass
            hit = any(re.search(r"(?<![\d.])" + re.escape(c) + r"(?![\d.])", pool)
                      for c in cands)
        if not hit:
            unverified.append({"kind": kind, "value": val})
    return {"unverified": unverified, "warning_text": None, "skipped": False}


# ---------------------------------------------------------------- 路径与元数据

def resolve_expert_dir(explicit: str | None) -> Path:
    """
    解析专家包根目录。
    优先级：命令行显式传入 > 脚本文件位置反推（scripts/ 的上两级）> 环境变量。
    禁止猜测：三者都拿不到就报错退出，绝不用相对路径硬编码。
    """
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if not p.is_dir():
            log(f"❌ 传入的专家包目录不存在：{p}")
            sys.exit(3)
        return p

    env = os.environ.get("EXPERT_DIR")
    if env:
        p = Path(env).expanduser().resolve()
        if p.is_dir():
            return p
        log(f"⚠️ 环境变量 EXPERT_DIR 指向的目录不存在，回退脚本位置反推：{env}")

    inferred = Path(__file__).resolve().parent.parent
    if (inferred / "agents").is_dir():
        return inferred

    log("❌ 无法解析专家包目录。请用 --expert-dir 显式传入。")
    sys.exit(3)


def load_plugin(expert_dir: Path) -> dict:
    """读取 plugin.json（权威元数据：成员白名单、技能清单）。"""
    candidates = [
        expert_dir / ".codebuddy-plugin" / "plugin.json",
        expert_dir / ".claude-plugin" / "plugin.json",
        expert_dir / "plugin.json",
    ]
    for c in candidates:
        if c.is_file():
            try:
                obj = json.loads(c.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as e:
                # R3.2：非 UTF-8 plugin.json 与解析失败同通道（既有码 3）。
                log(f"❌ plugin.json 解析失败：{c} -> {e}")
                sys.exit(3)
            # R4.3（2026-11-20 · 盲检🔴3）：顶层非对象（如 []）时
            # load_member_ids 内 plugin.get 抛 AttributeError → EXIT=1（契约无 1）。
            # 结构不符按解析失败同口径 EXIT=3。
            if not isinstance(obj, dict):
                log(f"❌ plugin.json 顶层非对象（{type(obj).__name__}）：{c}")
                sys.exit(3)
            return obj
    log(f"❌ 未找到 plugin.json， searched: {[str(c) for c in candidates]}")
    sys.exit(3)


def load_member_ids(plugin: dict) -> list[str]:
    """从 plugin.json 提取成员白名单（teamInfo.memberAgents 优先，回退 members）。"""
    # R4.3（2026-11-20 · 盲检🔴3）：嵌套结构类型不可信——
    # teamInfo 为 list → .get 抛 AttributeError；members 元素为 str → m.get 抛
    # AttributeError；memberAgents 为 dict → 遍历出 str key 混入白名单。
    # 全部加 isinstance 挡板，畸形形态按"该项不可用"跳过（fail-closed），不崩。
    team_info = plugin.get("teamInfo") or {}
    if not isinstance(team_info, dict):
        team_info = {}
    ma = team_info.get("memberAgents") or []
    ids = list(ma) if isinstance(ma, (list, tuple)) else []
    if not ids:
        members = plugin.get("members", [])
        ids = [m.get("id") for m in members
               if isinstance(m, dict) and m.get("id")] if isinstance(members, list) else []
    return [i for i in ids if isinstance(i, str) and i]


# ---------------------------------------------------------------- 成员 MD 解析

def load_member_md(expert_dir: Path, member_id: str) -> str:
    """读取成员 MD 全文（人设注入的主体）。"""
    md = expert_dir / "agents" / f"{member_id}.md"
    if not md.is_file():
        log(f"❌ 成员 MD 不存在：{md}")
        sys.exit(3)
    try:
        return md.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        # R3.2（2026-11-17 第二轮盲检回补）：非 UTF-8 成员 MD 此前 traceback
        # + EXIT=1。按「MD 无效」同通道转既有码 3。
        log(f"❌ 成员 MD 非 UTF-8 编码，无法读取：{md}（{e}）")
        sys.exit(3)


def parse_frontmatter(md_text: str) -> tuple[dict, str]:
    """
    拆分 frontmatter 与正文。
    返回 (frontmatter_dict, body)。解析失败时 frontmatter 为空字典（不阻断）。
    """
    if not md_text.startswith("---"):
        return {}, md_text
    parts = md_text.split("---", 2)
    if len(parts) < 3:
        return {}, md_text
    fm_raw, body = parts[1], parts[2]
    fm = {}
    # 极简 YAML 解析：只取本脚本关心的 key（name/skills/maxTurns/profession/displayName）
    for key in ("name", "maxTurns"):
        m = re.search(rf"^{key}:\s*(.+)$", fm_raw, re.M)
        if m:
            fm[key] = m.group(1).strip().strip('"')
    m = re.search(r"^skills:\s*\[(.+?)\]", fm_raw, re.M)
    if m:
        fm["skills"] = [s.strip().strip('"') for s in m.group(1).split(",")]
    return fm, body.lstrip("\n")


def resolve_skill_paths(expert_dir: Path, skills: list[str] | None) -> list[str]:
    """
    把 skills 名称解析为 references/skill 的绝对路径清单。
    只做路径解析（确定性），不做「该不该加载」的语义判断——那归成员自己按需。

    A-2/N1（C19 跨包根治 · 本包私有 core 同步移植）：未知技能 fail-loud。
    skills/<name>/ 目录与扁平 <name>.md 两处都找不到即 exit 3（沿用本文件 :57 的
    「3 = 文件缺失」口径），杜绝 preflight 判红但装配器仍静默空注入。
    合法技能的解析结果与顺序不变；V1 定制增量与 vendor V5 加载链不受影响。
    """
    if not skills:
        return []
    paths: list[str] = []
    for sk in skills:
        found = False
        # 技能目录可能在 skills/<name>/ 下
        base = expert_dir / "skills" / sk
        if base.is_dir():
            found = True
            paths.append(str(base / "SKILL.md"))
            ref_dir = base / "references"
            if ref_dir.is_dir():
                for f in sorted(ref_dir.rglob("*.md")):
                    paths.append(str(f))
        else:
            # 退化为 skills 根目录同级扫描（兼容扁平布局）
            flat = sorted((expert_dir / "skills").rglob(f"{sk}.md"))
            if flat:
                found = True
            for f in flat:
                paths.append(str(f))
        if not found:
            log(f"❌ 未知技能 {sk!r}：包根 {expert_dir} 下 skills/{sk}/ 目录与 "
                f"skills/**/{sk}.md 均未找到，拒绝静默空注入")
            sys.exit(3)
    # 去重保序
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def resolve_shared_refs(expert_dir: Path) -> list[str]:
    """收集专家包级共享资源（references/ config/ scripts/），供成员按需取用。"""
    out: list[str] = []
    for sub in ("references", "config"):
        d = expert_dir / sub
        if d.is_dir():
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.suffix in (".md", ".yaml", ".yml", ".json"):
                    out.append(str(f))
    s = expert_dir / "scripts"
    if s.is_dir():
        for f in sorted(s.glob("*.py")):
            out.append(str(f))
    return out


# ---------------------------------------------------------------- 任务包校验
# （P3-R1 2026-11-07：原 check_task_package 子串实现已删——被
#   check_task_package_auto（V5 优先/legacy 回退）完全替代，旧函数无调用方）

# ---------------------------------------------------------------- 装配

def _write_workflow_sidecar(run_dir: str | None, task_id: str | None,
                            member_id: str, workflow: str) -> str:
    """L3（2026-11-09 · A-1 修复）：落工作流声明 sidecar。

    背景：A-1 审计发现 `workflow` 字段**全包无任何生产者**——G1 的假说锚定
    校验（WF4 必带 hypothesis_anchor）在真实链路上是**死代码**。
    更隐蔽的是：即便成员愿意写，成员也可自报 `WF1` 规避锚定校验
    （自报不可信 = 自证清白）。

    本函数把「主理人下发时声明的 workflow」落为机器可读 sidecar：
        <run-dir>/<task_id>__workflow.json
    门禁（G1）据此做**双向交叉核验**：
        信封自报 workflow  ↔  sidecar 权威声明
    - 两者一致 → 以 sidecar 为准执行锚定校验（成员无法降级规避）
    - 两者不一致 → G1 FAIL（成员擅自改写任务性质）
    - 无 sidecar（存量链路）→ 退回「只信信封」旧行为，不误阻断存量产出

    声明值只做**形态规范化**（去空白、转大写），不做语义判断——
    语义判定归 check_gates.py 的 normalize_workflow（单一事实源）。

    返回 sidecar 路径；未落盘条件（无 run_dir / 无 task_id / 无 workflow）返回空串。

    R4.28（F3/F4）部署契约（主理人必读，否则防线会静默失效）：
      ① 必须注入绑定密钥：VIRAL_EVO_WF_BIND_KEY（字面量）或
         VIRAL_EVO_WF_BIND_KEY_FILE（**包外、成员不可读**的文件路径，推荐形态）。
         未注入 → 本函数落「正式壳 + 空签名」→ 门禁按 fail-closed 判 G1 FAIL
         （**不会**静默退回无签名放行）。密钥不进包 = 成员读不到 = 算不出签名。
      ② 建议同时设置 VIRAL_EVO_WF_LEDGER（**包外、成员不可写**的账台路径）。
         账台是「成员连密钥也拿到时」的唯一兜底：sidecar 签名挡不住持钥伪造，
         账台的「首条生效 + 内部矛盾即 FAIL」能挡住（成员改不动账台）。
         未设账台 → 仅 sidecar 一道防线（历史兼容路径，不阻断存量产出）。
      ③ 账台按**成员逐次下发**会追加多行；同 task 不同 member 的多行按当前
         规格判「账台内部矛盾」（见 check_gates.load_workflow_ledger 注释的
         残余风险 2 与处置选项）——多成员分派前请先裁决该语义。
      ④ R4.29：同一绑定密钥亦用于 cron_watch.sh 内部令牌 HMAC；未注入密钥时
         正常巡检入口 fail-closed EXIT=3，不会静默降级为无令牌内部模式。
    """
    if not (run_dir and task_id and workflow):
        return ""
    wf_norm = " ".join(workflow.split())   # 折叠内部多余空白
    # R4.26（盲检 B🔴5，族②根治兑现·防「改写 sidecar」）：sidecar 与成员产出
    # 同处可写 run_dir，成员把 WF4 改成 WF1 即丢掉锚定义务。加 HMAC 绑定
    # （覆盖 task_id/member/workflow），门禁失配即 fail-closed。
    # R4.28（盲检 F3，族②真根治）：绑定密钥**外部化**（VIRAL_EVO_WF_BIND_KEY /
    # _FILE），包内不再保留明文密钥——R4.26/R4.27 声称的「不可自算」实为
    # 「密钥在包里」，成员读到即可自算 WF1 签名，绑定形同虚设。
    # 未注入密钥时 wf_sidecar_signature 返回空串 → 本函数**照常落盘**
    # （正式壳 + 空签名），而不是不落盘：门禁读到「正式 sidecar 缺有效
    # signature」即 fail-closed（G1 FAIL）；若改走「不落盘」，sidecar 缺失
    # 会被判成存量链路 → 退回「只信信封」，成员自报 workflow 反而能降级
    # 规避锚定——**不落盘比落空签名更危险**。此处显式告警，不静默降级。
    _tg = _load_text_guard()
    _sig = _tg.wf_sidecar_signature(task_id, member_id, wf_norm) if _tg else ""
    if not _sig:
        # 诊断措辞与门禁侧共用同一单一事实源（_text_guard.wf_bind_key_diag）——
        # 「忘了注入」与「路径写错/文件无权限」是两回事，不能混报。
        _diag = (_tg.wf_bind_key_diag() if _tg else "验签设施 _text_guard 不可用")
        log("⚠️  工作流绑定密钥不可用"
            f"（{_diag}）——sidecar 无签名，门禁将 fail-closed"
            "（请主理人注入绑定密钥后重新下发）")
    payload = {
        "task_id": task_id,
        "member": member_id,
        "workflow": wf_norm,
        "declared_by": "team-lead",
        "source": "assemble_spawn_prompt.py --workflow",
        "signature": _sig,
    }
    _g = _load_guard()
    if _g: _g.guard_or_exit(str(Path(run_dir).expanduser() / f"{task_id}__workflow.json"))  # R-10a 只读区守卫
    out = Path(run_dir).expanduser() / f"{task_id}__workflow.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    # R4.27（盲检 A🔴2，族②真根治·堵「删 sidecar + 信封省略 workflow」）：
    # sidecar 与产物同处成员可写 run_dir，成员删整个 sidecar + 信封省略
    # workflow 即让 WF4 锚定义务凭空消失（check_gates 无从知晓任务本为 WF4）。
    # 根治：权威声明**双写**到包外账台（环境变量 VIRAL_EVO_WF_LEDGER 指定，
    # 部署约定为成员不可写路径，与包外基线锚同构）。账台行带 HMAC 签名，
    # check_gates 在账台模式下强制核对：账台有声明而 sidecar 缺失/不符 → FAIL。
    # 未设置账台时维持存量兼容（测试不设账台，行为不变）。
    # R4.28（F3）：账台签名与 sidecar 签名同源（同一注入密钥）；未注入密钥时
    # 账台行的 ledger_sig 为空 → 门禁判 LEDGER_KEY_MISSING（无法验签）→
    # fail-closed，与 sidecar 通道同理。
    ledger = os.environ.get("VIRAL_EVO_WF_LEDGER", "").strip()
    if ledger:
        try:
            entry = dict(payload)
            entry["ledger_sig"] = _tg.wf_sidecar_signature(
                task_id, member_id, wf_norm) if _tg else ""
            with open(Path(ledger).expanduser(), "a", encoding="utf-8") as lf:
                lf.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as e:
            log(f"⚠️  工作流声明账台写入失败（门禁账台模式将 fail-closed）: {e}")
    return str(out)


def assemble(expert_dir: Path, member_id: str, fm: dict, body: str,
             task_text: str | None, phase: int | None,
             task_id: str | None, run_dir: str | None,
             member_ids: list[str] | None = None,
             research_ops: str = "",
             workflow: str = "") -> str:
    """拼装最终 spawn prompt。结构固定，便于审计与 diff。"""
    skills = fm.get("skills") or []
    skill_paths = resolve_skill_paths(expert_dir, skills)
    shared = resolve_shared_refs(expert_dir)
    if not research_ops:
        research_ops = os.environ.get("RESEARCH_OPS_DIR", "")

    # ---- 团队版本号（E1 · 2026-10-14）：从 git tag 探测最近含 v* 的 tag ----
    team_ver = _detect_team_version(expert_dir)

    # ---- V1（2026-10-14）：spawn 前自动核验 task_payload 关键数字 ----
    # 边界：仅做数字存在性核对（确定性 grep），不判断数字合理性
    if task_text and os.environ.get("VERIFY_NUMBERS_AUTO", "1") != "0":
        payload_verdict = _auto_verify_payload(expert_dir, task_text, research_ops)
        if payload_verdict["unverified"]:
            log(f"⚠️  V1 警告：task_payload 含 {len(payload_verdict['unverified'])} 个未溯源数字：")
            for u in payload_verdict["unverified"][:5]:
                log(f"    {u['kind']}: {u['value']}")
            log(f"  处置：spawn 仍继续（确定性 grep ≠ 语义判断），但主理人必须显式 ACK 或修改 task_payload")
            # 写入 spawn prompt 头部 + checklist hint（避免 f-string 嵌套反斜杠）
            sample = ", ".join(
                f"{u['kind']}:{u['value']}"
                for u in payload_verdict["unverified"][:3]
            )
            payload_verdict["warning_text"] = (
                f"⚠️ V1 自动核验：task_payload 含 {len(payload_verdict['unverified'])} 个未溯源数字"
                f"（{sample} 等）— 成员须把这些数字标 [待人工核验] 或在权威源中找到证据后重传"
            )
        else:
            payload_verdict["warning_text"] = None
    else:
        payload_verdict = {"unverified": [], "warning_text": None}

    lines: list[str] = []
    if team_ver:
        lines.append(f"【团队规范版本】v{team_ver}（本 prompt 据此版本装配；若你读到本行为过时规范，请上报主理人）")
        lines.append("")
    if payload_verdict.get("warning_text"):
        lines.append(payload_verdict["warning_text"])
        lines.append("")
    lines.append(f"你是下面这份角色定义所描述的专家。请完整代入该角色，严格遵守其输出规范与接口契约。")
    lines.append("")
    lines.append("=" * 20 + " 角色定义（专家包成员 MD 全文） " + "=" * 20)
    lines.append(f"---\nname: {fm.get('name', member_id)}")
    if skills:
        lines.append(f"skills: [{', '.join(skills)}]")
    if fm.get("maxTurns"):
        lines.append(f"maxTurns: {fm['maxTurns']}")
    lines.append("---")
    lines.append("")
    lines.append(body.rstrip())
    lines.append("=" * 20 + " 角色定义结束 " + "=" * 20)
    lines.append("")

    # R2-5（2026-10-15）：团队契约全员同版注入（正本 references/team-contract.md，
    # 成员 MD 已去重——9 份复制粘贴段收敛为单一事实源，每 spawn 省 ~1.2KB 重复）
    tc = expert_dir / "skills/viral-evo-core/references/team-contract.md"
    if tc.is_file():
        try:
            tc_text = tc.read_text(encoding="utf-8").rstrip()
        except UnicodeDecodeError as e:
            # R3.2（2026-11-17 第二轮盲检回补）：非 UTF-8 契约正本此前 traceback
            # + EXIT=1。契约注入属增强项（缺失时本就静默跳过），解码失败降级为
            # 提示行，装配产物保持完整、EXIT 契约不破。
            tc_text = f"（⚠ 契约正本非 UTF-8 无法注入：{e}）"
        lines.append("=" * 20 + " 团队契约（全员同版） " + "=" * 20)
        lines.append(tc_text)
        lines.append("=" * 20 + " 团队契约结束 " + "=" * 20)
        lines.append("")

    lines.append("【专家包资源索引】（禁止全量阅读——先读 SKILL.md 索引表，按需取用）")
    lines.append(f"- {expert_dir}/skills/viral-evo-core/SKILL.md  ← 方法库入口（内含 references/ 场景索引 + 团队工具清单）")
    lines.append(f"- {expert_dir}/skills/viral-evo-core/references/  ← 11 份参考（按 SKILL.md 索引按需 Read）")
    lines.append(f"- {expert_dir}/scripts/  ← 团队工具（清单与用途见 SKILL.md「团队工具与契约」节）")
    lines.append("")

    # ---- R11（2026-10-14）：项目知识态注入（活跃/废弃假说 + 知识地图）----
    # 目的：spawn 时刻拦截"引用已废弃结论/幻觉数字"（B5 2026-11-07：注释去项目
    # 叙事——机制为通用防线，具体事故记录归工作空间 research-ops 侧 ledger）。
    # 缺失时静默跳过（不阻塞装配），但打印 stderr 提醒。
    research_ops = os.environ.get("RESEARCH_OPS_DIR", "")
    if research_ops:
        hyp = Path(research_ops) / "context_stack/confirmed_hypotheses.json"
        # 注入给模型看的是 .md 渲染视图；真源为 knowledge_index.json（禁直编）
        kidx = Path(research_ops) / "context_stack/knowledge_index.md"
        inj: list[str] = []
        if hyp.is_file():
            try:
                d = json.loads(hyp.read_text(encoding="utf-8"))
                # R4.2（2026-11-19 · 盲检🔴4）：合法 JSON 但顶层非对象（如 []）时
                # d.get 抛 AttributeError → EXIT=1（契约无 1）。与 hypothesis_watch
                # load_json_obj 同源防护：结构不符即跳过注入（降级），不炸装配。
                if not isinstance(d, dict):
                    raise ValueError(f"confirmed_hypotheses.json 顶层须为对象，实为 {type(d).__name__}")
                ah = d.get("active_hypotheses", [])
                if not isinstance(ah, list):
                    raise ValueError(f"active_hypotheses 须为数组，实为 {type(ah).__name__}")
                ah = [h for h in ah if isinstance(h, dict)]  # 非对象元素skip（防 h.get 崩溃）
                active = [h.get("id") for h in ah if h.get("status") != "deprecated"]
                deprec = [h.get("id") for h in ah if h.get("status") == "deprecated"]
                inj.append("【项目知识态·硬约束】（引用结论前必查；违反=虚报）")
                inj.append(f"- 活跃假说（可引用）：{', '.join(x or '?' for x in active) or '（无）'}")
                inj.append(f"- 已废弃假说（🔴禁止引用为当前结论，只能作历史陈述）："
                           f"{', '.join(x or '?' for x in deprec) or '（无）'}")
                inj.append(f"- 权威源：{hyp}")
                inj.append("- 任务产出中的关键数字（n=/百分比/p=/D′值）必须能在权威源 CSV 中 grep 到；"
                           "找不到 = 标注[待人工核验]，禁止直接当作事实陈述")
            except (OSError, json.JSONDecodeError, UnicodeDecodeError,
                    AttributeError, TypeError, ValueError) as e:
                # R3.1/R4.2：非 UTF-8 / 结构畸形假说池同前，跳过注入不炸装配。
                log(f"confirmed_hypotheses.json 解析失败，跳过注入：{e}")
        if kidx.is_file():
            inj.append(f"- 知识地图（结论→证据链→文件路径）：{kidx}")
        if inj:
            lines.extend(inj)
            lines.append("")
    else:
        log("未设置 RESEARCH_OPS_DIR，跳过知识态注入（建议：export RESEARCH_OPS_DIR=<research-ops 绝对路径>）")

    if task_id or phase is not None:
        lines.append("【任务标识】")
        if task_id:
            lines.append(f"- task_id: {task_id}")
        if phase is not None:
            lines.append(f"- phase: {phase}")
        lines.append("")

    # L3（2026-11-09 · A-1 修复）：工作流声明注入——让 workflow 有真实生产者。
    # 此前 workflow 全包无生产者 → G1 假说锚定校验是死代码；且成员自报
    # workflow 可降级规避。此处由主理人在装配时声明（权威），成员回传时
    # 原样带入信封，门禁再做双向交叉核验。
    if workflow:
        wf_norm = " ".join(workflow.split())
        lines.append("【工作流声明】")
        lines.append(f"- workflow: {wf_norm}")
        if "WF4" in wf_norm.upper() or "ANALYSIS" in wf_norm.upper() or "分析" in wf_norm:
            lines.append("- ⚠️ 本任务属**分析类（WF4）**：上行信封**必须**含 `hypothesis_anchor` 对象，"
                         "字段为 `hypothesis_id`（或 `no_hypothesis_justification`）、"
                         "`biological_question`、`falsification_condition`；缺失或空值一律判 FAIL 打回。")
        lines.append("- 回传时须把上述 `workflow` 值**原样**写入上行信封顶层字段 `workflow`（不得改写、不得省略）"
                     "——门禁会与主理人下发声明做双向比对，改写即判 FAIL。")
        lines.append("")

    if task_text:
        lines.append("=" * 20 + " 任务包（task_payload） " + "=" * 20)
        lines.append(task_text.strip())
        lines.append("=" * 20 + " 任务包结束 " + "=" * 20)
        lines.append("")
    else:
        lines.append("【任务包】（主理人请在下方补全四要素后下发）")
        lines.append("- objective: <一句话目标>")
        lines.append("- output_format: <输出结构 + 回传 schema>")
        lines.append("- constraints: [<边界与红线>]")
        lines.append("- task_boundary: <做什么/不做什么/输入是什么>")
        lines.append("")

    # 合法下游白名单：防止成员在产出中建议不存在的下游成员（E1 已删 next_agent_hint 字段）
    # （实测出现成员建议 solution-architect / prior-art / ip-strategist 等本团没有的角色）
    lines.append("【本团合法成员名单】（主理人路由专用；成员无路由权，勿自创成员名）")
    for m in member_ids:
        mark = " ← 你" if m == member_id else ""
        lines.append(f"- {m}{mark}")
    lines.append("")

    lines.append("【推荐工具白名单】（本团成员惯例用法，仅供参考）")
    lines.append("- Read / Write / Edit: 读写文件（Write 受 run_dir 限制）")
    lines.append("- Bash: 跑脚本/查文件/执行命令（每个工具的实际调用频次由成员自决，无强制统计）")
    lines.append("- WebSearch / WebFetch: 外部检索（literature-scout 主用）")
    lines.append("- Agent: 派子任务（harness 团队场景）")
    lines.append("")
    lines.append("【回传要求·双通道】")
    if run_dir:
        artifact = f"{run_dir}/{task_id or 'T-UNKNOWN'}__{member_id}.md"
        lines.append(f"通道1（主·必须）：把完整产出写入文件 `{artifact}`。"
                     f"优先用 Write 工具；若无 Write 权限，改用 Bash heredoc "
                     f"（`cat > \"{artifact}\" << 'ARTEOF' ... ARTEOF`）。"
                     f"这是主理人读取产出的可靠通道。")
        lines.append("通道2（辅）：写完后用 SendMessage 给 team-lead 回传「一句话摘要 + 上述文件绝对路径」。")
        lines.append("⚠️ 严禁只 SendMessage 不落盘：实测中仅靠消息回传存在丢失风险，"
                     "主理人将按文件为准；文件缺失视为该成员本轮未交付。")
    else:
        lines.append("完成后用 SendMessage 把完整产出回传给 team-lead；"
                     "回传正文最前必须附上你角色定义中规定的上行信封 JSON。")
        lines.append("（提示：建议主理人用 --run-dir 启用落盘契约，回传更可靠）")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def _autodetect_research_ops() -> str:
    """C1（2026-10-14）：自动探测 research-ops 路径（取代裸环境变量依赖）
    探测顺序：env > CWD/research-ops > 专家包同级 research-ops > 静默跳过
    """
    env_v = os.environ.get("RESEARCH_OPS_DIR", "").strip()
    if env_v and Path(env_v).is_dir():
        return env_v
    cwd_ro = Path.cwd() / "research-ops"
    if cwd_ro.is_dir():
        return str(cwd_ro.resolve())
    expert_parent = Path(__file__).resolve().parent.parent.parent
    sibling = expert_parent / "research-ops"
    if sibling.is_dir():
        return str(sibling.resolve())
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(
        description="成员 spawn 人设装配器：把成员 MD + 技能路径 + task_payload 拼成 spawn prompt")
    ap.add_argument("--expert-dir", default=None,
                    help="专家包根目录（默认：本脚本位置反推）")
    ap.add_argument("--member", help="成员 Agent ID（MD 文件名，不含 .md）")
    ap.add_argument("--task-file", help="任务包文本文件路径（推荐）")
    ap.add_argument("--phase", type=int, help="阶段号")
    ap.add_argument("--task-id", help="任务 ID，如 T-20260929-001")
    ap.add_argument("--out", help="输出到文件（默认 stdout）")
    ap.add_argument("--no-autodetect", action="store_true",
                    help="禁用 RESEARCH_OPS_DIR 自动探测（C1）")
    ap.add_argument("--check-task-package", action="store_true",
                    help="校验任务包（优先 vendor V5 结构化校验：JSON 五要素+三件套+占位值拒收；"
                         "vendor 缺失回退旧子串校验并告警），缺则 exit 4")
    ap.add_argument("--legacy-package-check", action="store_true",
                    help="强制走旧子串包含校验（A1 回退开关；正常情况勿用）")
    ap.add_argument("--run-dir", default=None,
                    help="本轮运行目录；传入后会在 prompt 中注入「产出落盘契约」"
                         "（成员必须把产出写入 <run-dir>/<task_id>__<member-id>.md）")
    ap.add_argument("--workflow", default="",
                    help="工作流声明（如 WF1..WF7 / analysis）。A-1 修复："
                         "WF4 等分析类任务必填——注入 prompt 并落 sidecar 供门禁交叉核验")
    ap.add_argument("--list-members", action="store_true",
                    help="列出白名单成员 ID 后退出")
    args = ap.parse_args()
    # R3（2026-11-17 · F2 修复）：--task-id 可选；提供时拼 sidecar 文件名
    # <task_id>__workflow.json，同受白名单约束（防 ../ 越界落盘）。
    if args.task_id:
        import re as _re
        if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", args.task_id):
            print(f"❌ --task-id 含非法字符（仅允许字母/数字/下划线/连字符，且不以 _- 开头，长度 ≤128）: "
                  f"{args.task_id!r}", file=sys.stderr)
            return 2

    expert_dir = resolve_expert_dir(args.expert_dir)
    plugin = load_plugin(expert_dir)
    member_ids = load_member_ids(plugin)
    # C1：自动探测 RESEARCH_OPS_DIR（除非禁用）
    if not args.no_autodetect and not os.environ.get("RESEARCH_OPS_DIR"):
        auto = _autodetect_research_ops()
        if auto:
            os.environ["RESEARCH_OPS_DIR"] = auto
            log(f"✅ C1 自动探测 RESEARCH_OPS_DIR = {auto}")

    if args.list_members:
        print("\n".join(member_ids))
        return 0

    if not args.member:
        log("❌ 缺少 --member（或用 --list-members 查看白名单）")
        return 3

    # 确定性路由白名单校验：非法成员 ID 直接拒绝，不进入 spawn
    if args.member not in member_ids:
        log(f"❌ 成员 ID 不在白名单：{args.member}")
        log(f"   白名单（来自 plugin.json teamInfo.memberAgents）：{member_ids}")
        return 2

    md_text = load_member_md(expert_dir, args.member)
    fm, body = parse_frontmatter(md_text)

    task_text = None
    if args.task_file:
        tf = Path(args.task_file).expanduser()
        if not tf.is_file():
            log(f"❌ 任务包文件不存在：{tf}")
            return 3
        try:
            task_text = tf.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            # R3.1（2026-11-17 盲检回补）：非 UTF-8 任务包此前 traceback + EXIT=1。
            # 按既有「任务包不存在=3」同通道：读不了=任务包无效。
            log(f"❌ 任务包非 UTF-8 编码，无法读取：{e}")
            return 3

        if args.check_task_package:
            ok, problems, mode = check_task_package_auto(
                task_text, expert_dir, force_legacy=args.legacy_package_check)
            if not ok:
                if mode == "v5":
                    log(f"❌ 任务包 V5 结构化校验未通过（{len(problems)} 项）：")
                    for p in problems[:10]:
                        log(f"   - {p}")
                else:
                    log(f"❌ 任务包缺要素：{problems}（四要素：{TASK_PACKAGE_FIELDS}）")
                return 4
            log(f"✅ 任务包校验通过（mode={mode}）")

    run_dir = None
    if args.run_dir:
        rd = Path(args.run_dir).expanduser().resolve()
        _g = _load_guard()
        if _g: _g.guard_or_exit(rd)  # R-10a 只读区守卫（拦归档区）
        # L3 三轮 🔴-1 修复（2026-11-09）：v1.5.5 接守卫时误把本幂等 mkdir 当作
        # 写盘点替换掉了——新任务 run_dir 不存在 → sidecar 落盘 FileNotFoundError
        # （EXIT=1 未声明 + 主产物丢失）。守卫通过后照常幂等建目录。
        rd.mkdir(parents=True, exist_ok=True)   # 幂等建目录，成员只需写文件
        run_dir = str(rd)
        log(f"✅ 运行目录就绪：{run_dir}")

    prompt = assemble(expert_dir, args.member, fm, body,
                      task_text, args.phase, args.task_id, run_dir, member_ids,
                      research_ops=os.environ.get("RESEARCH_OPS_DIR", ""),
                      workflow=args.workflow)

    # L3（2026-11-09 · A-1 修复）：落工作流声明 sidecar（门禁交叉核验的权威源）
    if args.workflow:
        sc = _write_workflow_sidecar(run_dir, args.task_id, args.member, args.workflow)
        if sc:
            log(f"✅ 工作流声明 sidecar：{sc}")
        else:
            log("⚠️  已声明 workflow 但未落 sidecar（缺 --run-dir 或 --task-id）"
                "——门禁将退回「只信信封」旧行为")

    if args.out:
        _g = _load_guard()
        if _g: _g.guard_or_exit(Path(args.out).expanduser())  # R-10a 只读区守卫
        Path(args.out).expanduser().write_text(prompt, encoding="utf-8")
        log(f"✅ 已写入：{args.out}（{len(prompt)} 字符）")
    else:
        print(prompt)

    log(f"✅ 装配完成：member={args.member} | expert_dir={expert_dir} "
        f"| skills={fm.get('skills') or []}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
