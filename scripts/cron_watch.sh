#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# cron_watch.sh —— P4 B-5 跨会话巡检包装（v1.5.9 · 2026-11-10）
# ==============================================================
# 背景：B-1 的 poll_run_dir.py 是「阶段节点人工触发」的秒级巡检；B-5 要的是
#       跨会话场景——主理人不在线时也能周期性记下「哪些产出没落盘/撞限」。
# 本脚本只做调度适配，不重写巡检判定（单一事实源 = poll_run_dir.py）：
#   - 从 spawn_manifest.jsonl 汇总活跃 task_id，逐个跑 --from-manifest 巡检
#   - 结构化结果追加到 <state-dir>/cron_watch.jsonl + 文本日志
#   - noclobber（O_EXCL）文件锁防并发 cron 叠加；只读判定，不改任何产出文件
# 边界：不自动修复、不重派、不发外部通知；跨会话告警的推送通道未排期。
#
# 用法：
#   bash scripts/cron_watch.sh --run-dir <dir> --state-dir <dir>
#        [--task-id <T-xxx>|--all] [--pkg-root <包根>]
# 退出码：0 = 全部巡检 PASS（含锁冲突跳过）；5 = 至少一个任务 NOT_READY；
#         3 = 参数/环境错误；poll_run_dir.py 的其它退出码原样透传

set -u

RUN_DIR=""
STATE_DIR=""
TASK_ID="--all"
PKG_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INTERNAL_BODY=0     # R4.27：flock 内核锁持有者二次进入标志（内部专用）
ALL_ARGS="$*"       # R4.27：参数循环会 shift 掉 $@，先存原始参数供 flock wrapper 透传

while [ $# -gt 0 ]; do
  case "$1" in
    --run-dir|--state-dir|--task-id|--pkg-root)
      [ $# -ge 2 ] || { echo "❌ $1 缺少参数值" >&2; exit 3; }
      case "$1" in
        --run-dir)   RUN_DIR="$2" ;;
        --state-dir) STATE_DIR="$2" ;;
        --task-id)   TASK_ID="$2" ;;
        --pkg-root)  PKG_ROOT="$2" ;;
      esac
      shift 2 ;;
    # R4.28（盲检 F5，族②真根治）：`--internal-body` 曾是**公开 argv**，外部
    # 直调即可跳过 flock 总闸（巡检并发叠加、绕开「锁被持有时跳过」语义）。
    # 根因：受锁区的进入判据由调用方自报（argv 里的开关）= 带内自报，与
    # R4.26 的 PID/TS 伪造锁同构。根治：内部模式除 argv 外**必须**同时携带
    # 父进程注入的一次性令牌（环境变量），令牌用包外注入绑定密钥 HMAC 派生
    # 并绑定本次锁文件 inode / 父 PID / 随机 nonce；R4.29 修正「只验形态+inode」
    # 仍可外部自报的漏洞——无密钥或 HMAC 失配 → EXIT=3 fail-closed。
    --internal-body) INTERNAL_BODY=1; shift ;;  # 内部：flock 已持有；令牌校验在参数解析完成后统一做
    -h|--help)   sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "❌ 未知参数: $1" >&2; exit 3 ;;
  esac
done

if [ -z "$RUN_DIR" ] || [ -z "$STATE_DIR" ] || [ ! -d "$RUN_DIR" ]; then
  echo "❌ --run-dir / --state-dir 必填且 run_dir 须存在" >&2; exit 3
fi
POLL="$PKG_ROOT/scripts/poll_run_dir.py"
if [ ! -f "$POLL" ]; then
  echo "❌ 巡检脚本不存在: $POLL" >&2; exit 3
fi
mkdir -p "$STATE_DIR" || { echo "❌ state_dir 不可创建" >&2; exit 3; }

# R4.28（F5，族②真根治）：内部模式令牌校验（须在 STATE_DIR 解析/创建后做）。
# 令牌由 flock 持有父进程用**包外绑定密钥** HMAC 派生，绑定锁文件 inode /
# 父 PID / 随机 nonce；外部直调 --internal-body 无令牌或伪造令牌 → EXIT=3
# fail-closed，受锁区进入判据不再由公开 argv / 自报环境变量决定（R4.29）。
if [ "$INTERNAL_BODY" -eq 1 ]; then
  if [ -z "${CRON_INTERNAL_TOKEN:-}" ] || [ -z "${CRON_INTERNAL_INODE:-}" ]; then
    echo "❌ --internal-body 仅限 flock 持有者内部调用（缺 CRON_INTERNAL_TOKEN/INODE）" >&2
    exit 3
  fi
  CRON_TOKEN="$CRON_INTERNAL_TOKEN" CRON_INODE="$CRON_INTERNAL_INODE" \
  CRON_PARENT_PID="${CRON_INTERNAL_PARENT_PID:-}" CRON_NONCE="${CRON_INTERNAL_NONCE:-}" \
  CRON_PKG_ROOT="$PKG_ROOT" CRON_LOCK_PATH="$STATE_DIR/.cron_watch.lock" \
  python3 - <<'PYCHK' || exit 3
import hashlib as _hl, hmac as _hmac, importlib.util as _iu, os, sys
from pathlib import Path
token = os.environ["CRON_TOKEN"]
want_inode = os.environ["CRON_INODE"]
parent_pid = os.environ["CRON_PARENT_PID"]
nonce = os.environ["CRON_NONCE"]
lock_path = os.environ["CRON_LOCK_PATH"]
pkg_root = os.environ["CRON_PKG_ROOT"]
if not token or len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
    print("❌ 内部令牌形态非法", file=sys.stderr); sys.exit(3)
if (not parent_pid.isdigit() or len(nonce) != 32
        or any(c not in "0123456789abcdef" for c in nonce)):
    print("❌ 内部令牌父进程/随机数形态非法", file=sys.stderr); sys.exit(3)
try:
    cur_inode = str(os.stat(lock_path).st_ino)
except OSError:
    print("❌ 内部令牌校验失败：锁文件不存在", file=sys.stderr); sys.exit(3)
if cur_inode != want_inode:
    print("❌ 内部令牌 inode 失配（锁文件被替换/跨目录复用）", file=sys.stderr); sys.exit(3)
# R4.29：单一事实源取包外绑定密钥；只填 token/inode 的外部调用无法自证。
_spec = _iu.spec_from_file_location(
    "_tg_cron_check", str(Path(pkg_root) / "scripts" / "_text_guard.py"))
_tg = _iu.module_from_spec(_spec); _spec.loader.exec_module(_tg)
_key = _tg.wf_bind_key()
if not _key:
    print("❌ 内部令牌绑定密钥不可用：" + _tg.wf_bind_key_diag(), file=sys.stderr)
    sys.exit(3)
_expect = _hmac.new(_key.encode("utf-8"),
                    f"{want_inode}|{parent_pid}|{nonce}".encode("utf-8"),
                    _hl.sha256).hexdigest()
if not _hmac.compare_digest(token, _expect):
    print("❌ 内部令牌 HMAC 失配（外部自报令牌拒绝）", file=sys.stderr); sys.exit(3)
PYCHK
fi

# 内核 flock 锁（R4.27 盲检 A🔴5/B🔴2，族②真根治）：R4.26 用锁文件**内容**
# `PID TS` 当「上一轮活跃」凭证，任何人写一个活进程 PID + 当前 ts 即伪造
# 活锁、跳过巡检（连 manifest 语法非法 fail-closed 总闸都被绕过）。根因：
# 锁状态存在**可被攻击者写入的文件内容**里（带内自报，非外部锚）。
# 根治：改用内核 flock——锁的持有绑定内核 fd，进程退出由内核自动释放，
# 文件内容不再是凭证（预置/伪造PID/篡改TS全部无效）。实现方式：本脚本
# 正常入口用 Python fcntl.flock(LOCK_EX|LOCK_NB) 获取锁，成功则持锁期间
# subprocess 调自身 `--internal-body`（fd 全程在父 Python 持有，巡检逻辑
# 单次执行），获取失败（真有并发在跑）→ 正常跳过 EXIT=0。
# `--internal-body` 是内部模式（跳过锁段直接跑巡检），不作为公开入口契约。
LOCK="$STATE_DIR/.cron_watch.lock"
if [ "$INTERNAL_BODY" -eq 0 ]; then
  # 参数经环境变量传入（heredoc 用 <<'PY' 禁止 shell 展开，不能靠 "$@" 内联）
  CRON_LOCK="$LOCK" CRON_SCRIPT="$0" CRON_ARGS="$ALL_ARGS" CRON_PKG_ROOT="$PKG_ROOT" python3 - <<'PY'
import fcntl, os, shlex, subprocess, sys
lock_path = os.environ["CRON_LOCK"]
script = os.environ["CRON_SCRIPT"]
args = shlex.split(os.environ.get("CRON_ARGS", ""))
try:
    fd = open(lock_path, "a+")
    fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    print("⏭ 上一轮巡检仍持有内核锁，跳过本次", file=sys.stderr)
    sys.exit(0)
except OSError as e:
    print(f"❌ 无法获取巡检内核锁: {e}", file=sys.stderr)
    sys.exit(3)
# R4.29（F5 强化）：生成一次性内部令牌并注入子进程环境。令牌 = HMAC(包外绑定密钥,
# 锁文件 inode | 父 PID | 随机 nonce)；子进程（--internal-body）用同一密钥重算
# 比对。R4.28 只验「形态+inode」，外部自报假 TOKEN+正确 inode 仍可绕锁。
import hashlib as _hl, hmac as _hmac, importlib.util as _iu, uuid as _uuid
from pathlib import Path
_pkg_root = os.environ["CRON_PKG_ROOT"]
_spec = _iu.spec_from_file_location(
    "_tg_cron_parent", str(Path(_pkg_root) / "scripts" / "_text_guard.py"))
_tg = _iu.module_from_spec(_spec); _spec.loader.exec_module(_tg)
_key = _tg.wf_bind_key()
if not _key:
    print("❌ 内部令牌绑定密钥不可用：" + _tg.wf_bind_key_diag(), file=sys.stderr)
    sys.exit(3)
_lock_stat = os.fstat(fd.fileno())
_nonce = _uuid.uuid4().hex
_parent_pid = os.getpid()
_token = _hmac.new(_key.encode("utf-8"),
                   f"{_lock_stat.st_ino}|{_parent_pid}|{_nonce}".encode("utf-8"),
                   _hl.sha256).hexdigest()
_child_env = dict(os.environ)
_child_env["CRON_INTERNAL_TOKEN"] = _token
_child_env["CRON_INTERNAL_INODE"] = str(_lock_stat.st_ino)
_child_env["CRON_INTERNAL_PARENT_PID"] = str(_parent_pid)
_child_env["CRON_INTERNAL_NONCE"] = _nonce
try:
    rc = subprocess.run(["bash", script, "--internal-body", *args],
                        env=_child_env).returncode
finally:
    try:
        fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
    finally:
        fd.close()
    # 释放后清理锁文件（兼容既有「巡检结束锁不残留」契约断言；flock 本身
    # 不依赖文件存在性，清理仅为目录整洁与向后兼容）。
    try:
        os.unlink(lock_path)
    except OSError:
        pass
sys.exit(rc)
PY
  exit $?
fi

# 汇总活跃任务：优先 manifest 的 task_id；任务 ID 白名单防路径注入
if [ "$TASK_ID" = "--all" ]; then
  TASKS="$(python3 - "$RUN_DIR" <<'PY'
import json, re, sys
from pathlib import Path
# R4.2（盲检🟠）：原 errors="replace" 会把 UTF-16 manifest 吞成 U+FFFD → 全部
# JSON 行解析失败 → TASKS 空 → "本轮无巡检对象"，监控静默失效。改用严格读；
# 不可解码时明示错误并非零退出，禁止静默降级为"无任务"。
# 说明：heredoc 内 __file__ 指向 <stdin>，故从 argv[1]（RUN_DIR）定位脚本目录不可靠，
# 这里内联与 _text_guard.has_forbidden 同款 Unicode 类别检测，保持单一判定口径。
import unicodedata
_ALLOWED_WS = set("\t\n\r\v\f")
def _emoji(cp):
    return 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF
def _bad_text(s):
    # R4.3：与 _text_guard.has_forbidden 同款 span 判定——把连续 emoji/Cf 视为
    # 一段；非 ZWJ 的 Cf 一律拒绝；emoji/ZWJ 段紧贴 ASCII 数字（夹断数字串）拒绝。
    n = len(s); i = 0
    while i < n:
        ch = s[i]
        if ch in _ALLOWED_WS:
            i += 1; continue
        if ch == "\ufffd" or unicodedata.category(ch) == "Cc":
            return True
        if _emoji(ord(ch)) or unicodedata.category(ch) == "Cf":
            j = i; non_zwj = False
            while j < n and (_emoji(ord(s[j])) or s[j] == "\u200d" or unicodedata.category(s[j]) == "Cf"):
                if unicodedata.category(s[j]) == "Cf" and s[j] != "\u200d":
                    non_zwj = True
                j += 1
            left = s[i-1] if i > 0 else ""
            right = s[j] if j < n else ""
            if non_zwj or left.isdigit() or right.isdigit():
                return True
            i = j; continue
        i += 1
    return False
p = Path(sys.argv[1]) / "spawn_manifest.jsonl"
ids = []
if p.is_file():
    try:
        txt = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as e:
        txt = None; err = f"{type(e).__name__}: {e}"
    if txt is not None and _bad_text(txt):
        txt = None; err = "含 Cc/Cf/U+FFFD 不可见字符（疑二进制污染）"
    if txt is None:
        print(f"[cron_watch] manifest 不可解码（{err}）——拒绝静默跳过巡检", file=sys.stderr)
        sys.exit(3)
    for line in txt.splitlines():
        if not line.strip():
            continue
        try: ev = json.loads(line)
        except Exception:
            # R4.24（盲检 A🔴1，族②）：畸形 JSON 行（语法非法）被静默丢弃，
            # 但文本层含 task_id 信号（如 `{"task_id": "T-REAL", ...` 缺右括号）
            # → ids 空 → 下方误判「无巡检对象」EXIT=0，跨会话巡检整体失效。
            # R4.25（盲检 A🔴4/B🔴2，族②根治）：R4.24 的文本锚
            # `["']task_id["']\s*:` 仍是形态枚举——`{"task_id" "T-REAL"}`（无
            # 冒号）/ `{"\u0074ask_id": ...}`（Unicode 转义键）/ `{task_id: ...}`
            # （裸键）均不命中 → ids 空 → 误判「无巡检对象」EXIT=0。根治
            # （fail-closed 总闸，族②）：manifest 中**任何非空行**无法解析为
            # 合法 JSON 对象即不可信——巡检意图无从证明其不存在，一律
            # EXIT=3，不依赖任何信号形态（task_id/冒号/引号/转义）。
            print("[cron_watch] manifest 含语法非法行（巡检意图无法排除）"
                  f"（行: {line[:80]!r}）——拒绝静默跳过巡检", file=sys.stderr)
            sys.exit(3)
        t = ev.get("task_id") if isinstance(ev, dict) else None
        if isinstance(t, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", t) and t not in ids:
            ids.append(t)
        elif isinstance(t, str) and t.strip():
            # R4.3（盲检🟠B）：manifest 里有 task_id 但被白名单过滤（超长/非法字符）
            # → 原实现静默丢弃 → ids 空 → 下方「本轮无巡检对象」EXIT=0，监控失效。
            # 与「manifest 根本没有 task_id」区分开：前者是异常，拒绝静默跳过。
            print(f"[cron_watch] manifest 中 task_id 非法（长度/字符集不合规）: {t[:80]!r}",
                  file=sys.stderr)
            sys.exit(3)
print(" ".join(ids))
PY
)"
# R4.3（2026-11-20 · 盲检🔴5）：命令替换 `VAR="$(python3 ...)"` 会吞掉内联
# python 的 sys.exit(3)——赋值语句成功 → $?=0 → 空 TASKS → 下方 exit 0
# "本轮无巡检对象"，监控静默失效（实测 UTF-16 manifest 下 EXIT=0）。
# 立即捕获内联 python 真实退出码，非零则原样透传，禁止静默降级。
TASKS_RC=$?
if [ "${TASKS_RC}" -ne 0 ]; then
  echo "❌ manifest 汇总失败（内联校验 EXIT=${TASKS_RC}）——拒绝静默跳过巡检" >&2
  exit "${TASKS_RC}"
fi
else
  if ! printf '%s' "$TASK_ID" | grep -Eq '^[A-Za-z0-9_-]{1,64}$'; then
    echo "❌ task_id 非法（仅允许字母数字下划线连字符）: $TASK_ID" >&2; exit 3
  fi
  TASKS="$TASK_ID"
fi

if [ -z "$TASKS" ]; then
  # R4.10（盲检 A🟠7）：manifest 含 task_id 字段却全被白名单过滤 = 监控静默失效，
  # 不得以「无任务」跳过；显式 EXIT=3 让失效可见。
  if python3 -c 'import json,sys
raw=open(sys.argv[1],encoding="utf-8-sig").read()
# R4.25（盲检 A🔴4/B🔴2，族②根治）：与汇总段同一 fail-closed 总闸——
# 任何非空行无法解析为合法 JSON 即不可信（巡检意图无法排除），EXIT=3。
# 不再依赖 task_id 信号形态（冒号/引号/转义键枚举补不完）。
for ln in raw.splitlines():
    if not ln.strip(): continue
    try: json.loads(ln)
    except Exception: raise SystemExit(0)
rows=[]
for line in raw.splitlines():
    line=line.strip()
    if not line: continue
    try: d=json.loads(line)
    except Exception: continue
    rows.extend(d if isinstance(d,list) else [d])
raise SystemExit(0 if any(isinstance(x,dict) and "task_id" in x for x in rows) else 1)' "$RUN_DIR/spawn_manifest.jsonl" 2>/dev/null; then
    echo "❌ manifest 含 task_id 字段但全部非法——拒绝静默跳过巡检" >&2; exit 3
  fi
  echo "⏭ manifest 无 task_id 字段，本轮无巡检对象" >&2; exit 0
fi

WORST=0
for t in $TASKS; do
  OUT="$(python3 "$POLL" "$RUN_DIR" "$t" --from-manifest 2>&1)"
  RC=$?
  [ "$RC" -gt "$WORST" ] && WORST="$RC"
  TS="$(date '+%Y-%m-%dT%H:%M:%S%z')"
  printf '%s\n' "{\"ts\":\"$TS\",\"task_id\":\"$t\",\"exit\":$RC,\"summary\":\"$(printf '%s' "$OUT" | tail -1 | sed 's/"/\\"/g')\"}" \
    >> "$STATE_DIR/cron_watch.jsonl"
  printf '\n=== %s %s (EXIT=%s) ===\n%s\n' "$TS" "$t" "$RC" "$OUT" >> "$STATE_DIR/cron_watch.log"
  echo "[$TS] $t EXIT=$RC"
done

# cron 场景只需 0/5 二值；poll 的其他退出码透传（便于排障）
if [ "$WORST" -eq 0 ]; then exit 0; fi
if [ "$WORST" -eq 5 ]; then exit 5; fi
exit "$WORST"
