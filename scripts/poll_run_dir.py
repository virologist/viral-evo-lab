#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
poll_run_dir.py —— run_dir 落盘巡检（P4 监控设计 §3 方案 B 落地 · 2026-10-15）
=============================================================================
背景：主理人此前用 TaskOutput 阻塞等待成员完成，队头一旦挂起全队陪等。
方案 B = 非阻塞轮询：每阶段跑一次本脚本做秒级巡检，对照"期望成员清单"
与实际落盘的 <task-id>__<member>.md，缺谁/谁卡了一目了然。

判定规则（确定性，看文件 + mtime + 头部撞限标注）：
    OK      <task-id>__<member>.md 存在且 mtime 距今 < yellow-min 分钟
    黄超时  存在但 mtime 距今 >= yellow-min 分钟（落盘后久未更新，留意）
    缺失    文件不存在（成员未产出或派工未达）
    红超时  存在但 >= red-min 分钟未更新
    撞限    正文含「轮次耗尽」标注（R-13a · 2026-11-09：产出不完整，
            主理人声明"文件存在且无撞限标注 = Phase 完成"——本脚本负责把
            该判据的标注侧落成机械检查，带标注 = 视为未完成；
            R4.3：原只看文件头 8 行，标注挪到第 9 行即漏检 → 改全文扫描）

期望清单来源（二选一）：
    --expected 人工逗号分隔（显式，优先）
    --from-manifest 读 <run-dir>/spawn_manifest.jsonl 自动生成
    （R-13c · 2026-11-09 接线：spawn_manifest 由 log_spawn.py 写入，
     此前只写不读——本参数补上消费端，打通断点续跑第 1 步）

退出码：0 = 期望成员全部落盘、无红超时、无撞限（黄超时仅警告，不失败）
        5 = 有缺失 / 红超时 / 撞限 / 期望清单无法确定
边界：回答"到齐没有/新鲜没有/有没有撞限"；"产出对不对"归 check_gates.py 与人。

用法：
    # 例：期望 literature-scout 与 research-diagnostician 两员产出
    python3 scripts/poll_run_dir.py research-ops/_harness_runs/T-20261015-M2 \\
        T-20261015-M2 --expected literature-scout,research-diagnostician \\
        --yellow-min 15 --red-min 30

    # 从 spawn_manifest 自动生成期望清单（断点续跑第 1 步机械化）
    python3 scripts/poll_run_dir.py research-ops/_harness_runs/T-xxx \\
        T-xxx --from-manifest

    # 典型节奏：spawn 后每 2-3 分钟跑一次；exit 0 即可进入 check_gates.py
"""
import argparse
import re
import json
import sys
import time
from pathlib import Path

# R4.2（2026-11-19 · 盲检🔴3）：统一严格读守卫——撞限检测原用 errors="replace"
# 会把 UTF-16 的「轮次耗尽」标注吞成 U+FFFD → 误判 READY 放行不完整产出。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _text_guard import (  # noqa: E402
    read_text_checked, cjk_keyword_subsequence)

# R-13a：撞限标注识别串（与主理人 MD 撞限协议条款逐字对应）
HIT_LIMIT_MARK = "轮次耗尽"



def _read_manifest_with_retry(mf: Path, retries: int = 3, base_delay: float = 2.0):
    """R-10b（2026-11-09）：manifest 读取带 3 次指数退避重试（尝试 3 次，间隔 2s/4s，最多等 6s）。

    背景：P4 B-4 原为「未排期」；任务 B 指令要求「默认 3 次指数退避并记录
    原因」。落点选择：巡检是最需要重试的场景（OneDrive 同步窗口/并发写入
    可致瞬时读失败）。每次失败原因写 stderr；重试耗尽返回 (None, 原因)。
    """
    import time as _t
    last_err = ""
    for attempt in range(retries):
        try:
            txt = mf.read_text(encoding="utf-8")
            return txt, ""
        except (OSError, UnicodeDecodeError) as e:
            # L3 三轮🟡4：UnicodeDecodeError 是 ValueError 子类，原仅捕 OSError
            # 会让非 UTF-8 manifest 直接 traceback 击穿退出码契约
            last_err = f"第 {attempt + 1}/{retries} 次读取失败: {type(e).__name__}: {e}"
            if attempt < retries - 1:
                delay = base_delay * (2 ** attempt)
                print(f"⚠ {last_err}，{delay:.0f}s 后重试…", file=sys.stderr)
                _t.sleep(delay)
            else:
                print(f"⚠ {last_err}——重试耗尽", file=sys.stderr)
    return None, last_err

def load_expected_from_manifest(run_dir: Path) -> tuple[list[str] | None, str]:
    """R-13c：从 spawn_manifest.jsonl 读期望成员清单。

    返回 (成员列表, 错误串)。成功时错误串为空；失败时列表为 None。
    manifest 缺失/空/全部行畸形 = 无法生成清单（调用方裁决，不静默放行）。
    """
    mf = run_dir / "spawn_manifest.jsonl"
    if not mf.is_file():
        return None, f"spawn_manifest.jsonl 不存在: {mf}"
    txt, rerr = _read_manifest_with_retry(mf)
    if txt is None:
        return None, f"spawn_manifest.jsonl 读取失败（重试耗尽）: {rerr}"
    # L3 盲检 Y1：重试已取回全文，二次裸读会架空重试且引入 TOCTOU——改用 txt
    # L3 盲检 Y7：UTF-8 BOM 首行会使首条记录 JSON 解析失败被静默跳过——读时剥 BOM
    members: list[str] = []
    bad = 0
    for line in txt.lstrip("\ufeff").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            bad += 1
            continue
        if isinstance(obj, dict):
            m = obj.get("member")
            if isinstance(m, str) and m.strip():
                m = m.strip()
                # L3 盲检 Y7+三轮🟡2：member 会拼进 {task_id}__{member}.md——
                # 白名单 [a-z0-9-]+ 与 9 名成员 ID 形态精确对齐（一剑封喉：
                # 空格/大写/路径成分/特殊字符全部拦掉，消除跨平台大小写分裂）
                if (len(m) > 64  # 四轮🟢3：长度上限（防超长标识符进文件名）
                        or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", m)):
                    # R4.19（盲检 A🔴3）：非法 member（含 `../evil` 路径注入）
                    # 此前只 warning 后静默跳过 → 期望清单缩减为合法子集 →
                    # 成员未产出/撞限全漏检仍 READY。契约明示「期望清单无法
                    # 确定 → EXIT=5」，与 cron_watch 非法 task_id fail-closed
                    # 同口径：有 member 字段但值非法 = 清单不可信，直接失败。
                    return None, (f"spawn_manifest.jsonl 含非法 member {m!r}"
                                  f"（路径穿越/特殊字符），期望清单无法确定: {mf}")
                members.append(m)
            else:
                # R4.20（盲检 B🔴7）：原 `elif "event" in obj or "type" in obj`
                # 只按键存在性判定「非 spawn」，于是 `type:"spawn"` +
                # 非字符串 member 被静默跳过、期望清单缩水仍 READY。
                # R4.21（盲检 B🔴4）：`obj.get("event", obj.get("type"))` 让
                # event 键优先——`type:"spawn"` + `event:"evidence_check"` 仍被
                # 当非 spawn 跳过；且「除 spawn 外任意字符串」是黑名单不是
                # 白名单。根因修：只有**显式列出的已知非 spawn 事件**且
                # event/type 两键都不含 spawn 语义才可跳过；任一键是 spawn
                # 语义（含尾随空白变体，strip 后判定）即畸形 fail-closed。
                ev = obj.get("event")
                ty = obj.get("type")
                vals = [v.strip() for v in (ev, ty) if isinstance(v, str)]
                is_spawn = any(v in ("spawn", "spawn_agent") for v in vals)
                known_nonspawn = {"evidence_check", "gate_check", "verification",
                                  "check", "review", "heartbeat"}
                # 非 spawn 事件记录可只有 event 键（evidence_check 等无 type），
                # 故只要求「存在的键值都在已知非 spawn 白名单内」，不要求两键齐全。
                if (not is_spawn and vals
                        and all(v in known_nonspawn for v in vals)):
                    continue
                bad += 1
        else:
            bad += 1
    if not members:
        return None, f"spawn_manifest.jsonl 无有效 member 记录（畸形行 {bad}）: {mf}"
    if bad:
        # R4.20（盲检 B🟠2）：畸形行只 warning 会缩水期望清单 → 漏检未产出/
        # 撞限成员。与非法 member 同口径：清单不确定即 fail-closed EXIT=5。
        return None, (f"spawn_manifest.jsonl 含 {bad} 条畸形行（期望清单无法确定）: {mf}")
    # 去重保序
    seen: set[str] = set()
    uniq = [m for m in members if not (m in seen or seen.add(m))]
    return uniq, ""


def head_hit_limit(f: Path, lines: int = 8) -> bool:
    """R-13a：读产出判断是否带撞限标注。

    L3 盲检 Y3 修正（2026-11-09）：
      - 窗口 3→8 行（模板头部可能占多行，标注被挤出 3 行窗口会漏检）
      - 读失败从「偏放行」改「偏保守」：OSError → True（视为撞限嫌疑，
        交人工裁决）。漏放不完整产出比多问一句人工更危险（守卫方向）。
      - 空文件（0 字节）不算撞限（成员可能还在写，mtime 新鲜度另行判定）。
      - R4.2（盲检🔴3）：原 errors="replace" 把 UTF-16 的中文撞限标注吞成 U+FFFD
        → 误判 READY。改用统一严格读：解码失败/含 NOL/U+FFFD 一律保守判 True
        （疑似撞限，交人工），不放行不完整产出。
      - R4.3（盲检🟠C）：原只看前 8 行——标注被挪到第 9 行即漏检 → 不完整产出
        被判 READY。撞限标注是成员显式写入的产出内容，位置不应受限；改为
        **全文扫描**。保留 lines 参数仅为兼容旧签名。
      - R4.6（盲检🔴）：R4.3 的全文扫描仍限 max_chars=200000——标注被挪到
        200k 之后（实测 200100 字节处）即漏检 → READY fail-open。成员产出是
        小规模 md，容量上限的 DoS 防护价值远低于「漏放不完整产出」风险；移除
        截断限制，全文严格读。保留严格解码守卫（不可解码仍保守判撞限）。
    """
    try:
        if f.stat().st_size == 0:
            return False
    except OSError:
        return True  # stat 都读不到——保守判定，人工复核
    head, err = read_text_checked(f)
    if head is None:
        return True  # 不可解码/控制字符污染 ≠ 没标注——保守判定，人工复核
    # R4.18（盲检🔴4，根因级）：撞限词是纯 CJK，插入任何非 CJK（Nd/No/Lm/
    # Co/Zs/ASCII 符号）都是隔断。改用纯 CJK 投影 normalize_for_cjk_keyword，
    # 类别永不遗漏（R4.13~17 逐类别补 S*/P*/Cf/M*/L* 仍被 Nd/空格绕过）。
    # R4.30（盲检 A🔴，族①）：插入**常用区汉字**（轮的次耗尽）投影后仍全
    # CJK，精确子串「轮次耗尽」失配 → READY/0 fail-open。升级为子序列
    # 语义判据（单一事实源 cjk_keyword_subsequence）：关键词字符按序出现
    # 即命中，任意插入字符不再隔断。
    # R4.31（盲检 A🟠，poll 误伤回归 + 族④）：R4.30 不设跨度上限导致正常
    # 长句的松散词序（"本轮查询次数统计及资源耗尽告警"）被误判撞限 EXIT=5
    # fail-close。加 max_span=6——撞限标注是紧凑短语（实测插 1~6 个填充字
    # 仍命中），正常长句散落的「轮…次…耗…尽」跨度 >6 不命中。实测 6 同时
    # 拦全攻击态、放行两个正常文档、正字保持；8 会误伤。
    return cjk_keyword_subsequence(HIT_LIMIT_MARK, head, max_span=6)


def main() -> int:
    ap = argparse.ArgumentParser(description="run_dir 落盘巡检：期望成员清单 vs 实际落盘，秒级非阻塞")
    ap.add_argument("run_dir", help="演练运行目录（如 research-ops/_harness_runs/T-xxx）")
    ap.add_argument("task_id", help="任务 ID（如 T-20261015-M2）")
    ap.add_argument("--expected",
                    help="期望落盘的成员清单，逗号分隔（如 literature-scout,research-diagnostician）")
    ap.add_argument("--from-manifest", action="store_true",
                    help="从 <run-dir>/spawn_manifest.jsonl 自动生成期望清单（与 --expected 二选一）")
    ap.add_argument("--yellow-min", type=int, default=15, help="黄超时阈值（分钟，默认 15）")
    ap.add_argument("--red-min", type=int, default=30, help="红超时阈值（分钟，默认 30）")
    args = ap.parse_args()
    # R3（2026-11-17 · F2 修复）：task_id 拼路径前白名单校验——{task_id}__
    # 直接进 glob/写盘文件名，含 "/" / ".." 可越界读写（盲检已复现读 run_dir 外
    # 文件报 OK）。白名单 [A-Za-z0-9][A-Za-z0-9_-]* 与存量形态（T-20261015-M2、
    # T-FUZZ 等）完全兼容；显式拒绝路径成分与 shell 元字符。
    import re as _re
    if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", args.task_id):
        print(f"❌ task_id 含非法字符（仅允许字母/数字/下划线/连字符，且不以 _- 开头，长度 ≤128）: "
              f"{args.task_id!r}", file=sys.stderr)
        return 5

    run_dir = Path(args.run_dir)
    if not run_dir.is_dir():
        print(f"❌ run_dir 不存在: {run_dir}", file=sys.stderr)
        return 5

    # 期望清单：--expected 显式优先；否则 --from-manifest；两者皆无 = 参数错误
    # L3 盲检 O2：同传时 manifest 被静默忽略——打警告消歧
    if args.expected and args.from_manifest:
        print("⚠ 同时传入 --expected 与 --from-manifest：以 --expected 为准（manifest 忽略）", file=sys.stderr)
    if args.expected:
        expected = [m.strip() for m in args.expected.split(",") if m.strip()]
        # R2 回补：与 --from-manifest 的成员 ID 白名单对齐（[a-z0-9][a-z0-9-]*），
        # 防止含 "/" / ".." 的成员名被拼进 f"{task_id}__{member}.md" 指向包外路径。
        _allowed = set("abcdefghijklmnopqrstuvwxyz0123456789-")
        bad = [m for m in expected
               if not m or m[0] == "-" or any(c not in _allowed for c in m)]
        if bad:
            print(f"❌ --expected 含非法成员 ID: {bad}（仅允许 [a-z0-9][a-z0-9-]*）",
                  file=sys.stderr)
            return 5
    elif args.from_manifest:
        expected, err = load_expected_from_manifest(run_dir)
        if expected is None:
            print(f"❌ {err}", file=sys.stderr)
            return 5
    else:
        print("❌ 须指定 --expected 或 --from-manifest（二选一）", file=sys.stderr)
        return 5
    if not expected:
        print("❌ 期望清单为空", file=sys.stderr)
        return 5

    now = time.time()
    ok, missing, yellow, red, hitlimit = [], [], [], [], []
    for member in expected:
        f = run_dir / f"{args.task_id}__{member}.md"
        if not f.is_file():
            missing.append(member)
            continue
        if head_hit_limit(f):
            hitlimit.append(member)
            continue
        age_min = (now - f.stat().st_mtime) / 60
        if age_min < -1:
            # R4.22（盲检 A🔴3，根因级）：mtime 落到未来不可信——age_min 为负
            # 使红/黄超时判据恒假，未来 mtime 的陈旧产出被误判 READY/0。
            # 留 60 秒时钟漂移容差，超出即按「mtime 异常」保守计入红超时。
            red.append(f"{member}(mtime 在未来 {(-age_min):.0f}min)")
        elif age_min >= args.red_min:
            red.append(f"{member}({age_min:.0f}min)")
        elif age_min >= args.yellow_min:
            yellow.append(f"{member}({age_min:.0f}min)")
        else:
            ok.append(member)

    print(f"═══ 落盘巡检 {args.task_id} ═══")
    print(f"OK    ({len(ok)}): {', '.join(ok) if ok else '—'}")
    print(f"超时  ({len(yellow) + len(red)}): "
          f"黄[>= {args.yellow_min}min] {', '.join(yellow) if yellow else '—'} | "
          f"红[>= {args.red_min}min] {', '.join(red) if red else '—'}")
    print(f"缺失  ({len(missing)}): {', '.join(missing) if missing else '—'}")
    print(f"撞限  ({len(hitlimit)}): {', '.join(hitlimit) if hitlimit else '—'}")

    if missing or red or hitlimit:
        reasons = []
        if missing:
            reasons.append(f"缺失 {len(missing)}")
        if red:
            reasons.append(f"红超时 {len(red)}")
        if hitlimit:
            reasons.append(f"撞限 {len(hitlimit)}")
        print(f"\n裁决: NOT_READY（{' / '.join(reasons)}）→ 勿进 G 闸，先派工补位或人工介入")
        if hitlimit:
            print("  ⛔ 撞限成员产出不完整（正文带「轮次耗尽」标注）——按撞限协议续跑或人工裁决，不得收 envelope")
        return 5
    print("\n裁决: READY → 可跑 check_gates.py 收 envelope")
    if yellow:
        print(f"  ⚠️  黄超时成员建议人工确认是否已收工（落盘后 {args.yellow_min}+ 分钟无更新）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
