# viral-evo-lab v1.5.46 治理同步（R4.29 · 2026-12-03）

## 版本与裁决

- 版本：`v1.5.46` = `40e88fee8e4a791d6d546c08a44b9fbf29f0bdca`（代码 / tag / HEAD / origin/main 一致，工作树 clean）。
- 触发：v1.5.45 推送后按方案A重启盲检，A/B 两路 worker 启动约 2.6 分钟后，主代理并行复核发现 R4.28 的 F5 修复未根治：`cron_watch.sh --internal-body` 只校验令牌形态与锁文件 inode；外部自建锁文件并自报任意 64 位 TOKEN + 正确 inode 即 EXIT=0 进入巡检主体，绕过 flock 总闸。
- 归类：族②信任边界错误，**同族变体，无新根因族**；但属明确 fail-open，按「fail-open 优先修 / 判据只改冻结门槛不改质量标准」硬纪律，v1.5.45 冻结计数不启动，开 R4.29，两路无产出盲检取消且不采信。

## 修复

- `cron_watch.sh`：内部令牌由「sha256(inode|父PID|nonce) 且只验形态+inode」改为 `HMAC-SHA256(包外绑定密钥, inode|父PID|随机nonce)`。父进程用 `_text_guard.wf_bind_key()` 单一事实源生成令牌并注入 PID / nonce；子进程用同一密钥重算、inode 二次核验、`hmac.compare_digest` 比对。缺密钥 / 猜错密钥 / 外部自报全部字段一律 EXIT=3 fail-closed。
- 正常入口仍由内核 flock 持锁，并发跳过语义不变；伪造 PID/TS 锁文件仍无效。
- `assemble_spawn_prompt.py`：部署契约补第 ④ 条——同一绑定密钥亦用于 cron 内部令牌，未注入时正常巡检入口 fail-closed EXIT=3，不静默降级为无令牌内部模式。

## 验证

- `verify_f5_env_bypass.py` **5/5**：修复前 1 条 fail-open 已转拦；正字正常入口 EXIT=0、无令牌直调 EXIT=3、无密钥全字段自报 EXIT=3、猜错密钥自算 HMAC EXIT=3、正确密钥 HMAC 对照 EXIT=0。
- `verify_f5_new.py` 4/4、`verify_f3_new.py` 4/4、`repro_all_9_v2.py` 41/41 保持。
- pytest **19 passed**；manifest `--check` EXIT=0（80 文件）；compileall OK；零新增 `def test_*`、机器锚 61/61 不变。
- 包外锚：刷前 7 文件 DRIFT/EXIT=5 → 受控刷新后 **22/22 OK/EXIT=0**，`source.tag=v1.5.46`、commit=`40e88fe…`，tag / HEAD / origin/main 全等且工作树 clean。
- 两仓终态：专家包 `40e88fe`=origin/main=tag v1.5.46；治理仓本轮同步后推至 `origin/research-ops-track`。

## 收敛计数与残余风险

- 方案A：连续两轮独立盲检无**新根因族**🔴。v1.5.44/45 计数均未启动；v1.5.46 从本版重启，当前 **0/2**。
- 第一轮尝试（2026-12-03）：A/B 两路 worker 运行 1m19s / 1m21s 无 fixture、无结论，限期催回仍无有效报告，已取消且按 LRN-028 不采信；不宣布冻结。当前唯一有效证据为主代理独立复现与全链验证。
- 无新根因族 → 1/2 → 2/2 宣布 R4 收敛冻结；出现新根因族 → R4.30 升 v1.5.47 重启计数。
- 硬纪律不变：每条🔴主代理独立复现 + 正字对照；fail-open 优先修；报告须实际送达主代理上下文。
- 残余风险不变：绑定密钥与成员同 uid 可读仍属同权限域，真正跨信任域需 HSM/KMS，待主理人裁决；账台「首条前插入」已在 `check_gates.load_workflow_ledger` 注释披露，属同族已知披露项。

## 证据归档

- `evidence/verify_f5_env_bypass.py` + `evidence_r429.json`：R4.29 绕过复现与修复后 5/5 证据。
- `evidence/verify_f5_new.py`：F5 常规四项复验（已注入绑定密钥）。
- `evidence/R4.28_EVIDENCE_INDEX.md`：已补 R4.29 追加证据索引。
