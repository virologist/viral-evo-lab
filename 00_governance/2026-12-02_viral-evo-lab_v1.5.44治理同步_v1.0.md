# viral-evo-lab v1.5.44 治理同步（R4.27 · 2026-12-02）

## 版本与裁决
- 版本：`v1.5.44` = `617b0b3`（代码/tag/HEAD/origin/main 一致，工作树 clean）
- 触发：v1.5.43 第一轮两路独立盲检（A 通用 7🔴 / B 对抗 5🔴，去重 8 条）全部主代理独立复现坐实（8/8、零证伪、附正字对照），归族全在已知三族（族①1/族②6/族③1），形式「无新根因族」。
- 裁决：管家节点依 §6.2「归类争议由管家裁决」裁定「开 R4.27 真根治，升 v1.5.44 重启计数」。理由：7 条直证 R4.26「真根治」为假根治（HMAC 靠自报标记判正式性、无界 run 排除点逗号、复合 token 只覆盖 n/p、cron 把 PID/TS 当外部锚、G4 用可写 mtime 互为锚），属根治承诺未兑现非同族新变体；判据改的是冻结门槛不是质量标准，fail-open 优先修的硬纪律不放松。连续第三次「根治承诺未兑现」。

## 三族根治落地（8 处）
### 族①形态/编码识别不全 → 完整数值 token 归一化
1. `check_scope.py`：数字间分隔符投影从 `[^\d\s.,]+`（排除点逗号）改为「单字符非点逗号 或 任意 ≥2 字符 run（含点逗号）」语义并集；`20..58%`/`20,,58%`/`20.//58%` 命中，正字 `20..58 无%` clean，保留 R4.25 单字符语境（U+066B）。

### 族③实现口径漂移 → 单一事实源全覆盖
2. `verify_numbers.py`：复合 token 谓词从硬编码 `[nNpP]` 改为「声明信号（赋值符/`[dD]′`/`CI[`/`%` 后缀）+ 完整数值 token 语义判定」，覆盖 PATTERNS 全部 5 类声明（n/p/dprime/ci/pct）；`D′=30__5`/`20__58%` 拦，合法 `n=888`/`n=1,234`/`D′=30.5`/`20.58%` 不误伤。

### 族②信任边界错误 → 不可伪造外部锚/fail-closed
3. `cron_watch.sh`：锁从文件内容 PID+TS（可伪造活锁）改为内核 flock（Python fcntl 持锁期间 subprocess 跑巡检），锁绑定内核 fd、进程退出自动释放；伪造活锁文件+非法 manifest → EXIT=3 不再绕过，真并发 → 跳过 0。
4. `check_baseline_anchors.py`：包根无 git HEAD 时不再跳过溯源，除非显式 fixture 开关 `--i-acknowledge-fixture-no-head-commit`，否则 tag-only 锚结构错 EXIT=3（删 .git 不能降级合法）。
5. `check_gates.py` G4（5a/5b）：oc 缺 `ts` 从免检改 fail-closed；`verify_member_output.py` 落 oc 加 `artifact_sha256` 内容哈希，G4 优先比对——mtime 可 touch 回拨但内容哈希不能，改内容+复位 mtime 被拦（成员重算哈希写回 oc 属更高威胁模型，如实披露）。
6. `check_gates.py` sidecar（6a/6b）：正式性判据从自报 `declared_by`/`source` 改结构判定（task_id+member+workflow 三字段即正式），删签名+标记绕过 → G1 FAIL；引入包外工作流声明账台 `VIRAL_EVO_WF_LEDGER`（成员不可写，与基线锚同构），assemble 双写 HMAC 签名账台行，账台模式下以账台为唯一权威，删 sidecar + 信封省略 workflow 仍以已声明 WF4 执行锚定校验；未设账台维持存量兼容。

## 验证
- pytest 19 passed（含本轮回归：sidecar 签名、oc ts、G4 sha、cron 锁清理、多语分隔符投影）
- manifest `--check` EXIT=0（80 文件重生成）、compileall 全过、`-W error` 无告警
- 包外锚刷前 DRIFT EXIT=5 → 受控刷新后 22/22 OK/EXIT=0，`source.tag=v1.5.44`、commit=617b0b3
- 两仓终态：专家包 617b0b3=origin/main=tag v1.5.44 工作树 clean；治理仓本轮同步后=origin/research-ops-track

## 收敛计数
- 判据（方案A）：连续两轮独立盲检无**新根因族**🔴。
- v1.5.44 计数从本版重启（v1.5.40/41/42/43 结果均不计入）：待本版两路独立盲检。
- 无新根因族 → 1/2 再派第二轮 → 2/2 宣布 R4 收敛冻结；出现新根因族 → R4.28 升 v1.5.45 重启计数。
- 保留硬纪律：每条🔴主代理独立复现 + 正字对照；fail-open 优先修；报告须实际送达主代理上下文。
