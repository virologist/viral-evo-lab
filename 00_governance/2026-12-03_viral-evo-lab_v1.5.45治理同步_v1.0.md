# viral-evo-lab v1.5.45 治理同步（R4.28 · 2026-12-03）

## 版本与裁决

- 版本：`v1.5.45` = `44618d5cbaf30ced9bd82338fbdb836e18728560`（代码 / tag / HEAD / origin/main 一致，工作树 clean）。
- 触发：v1.5.44 按方案A启动第一轮盲检，三路 worker 因基础设施故障停滞无有效报告，已按停滞取消；主代理同步执行自包含证据脚本，41 项独立复现命中 **16 条 fail-open（12 类）**。全部落在既有三族、无新根因族，但直证 R4.27「真根治」为假根治（连续第四次）：内容哈希可删字段回退 mtime、sha 仅部分覆盖、包内明文 HMAC 密钥成员可自算签名、账台 last-wins 可追加覆盖、`cron --internal-body` 公开 argv 绕锁、`pre-` 前邻投影有界、复合 token 仅整数形态、事故值尾随字母旁路等。
- 裁决：依「判据改的是冻结门槛不是质量标准、fail-open 优先修」硬纪律，v1.5.44 冻结计数**未启动**，开 R4.28 整体根治，升 v1.5.45 重启计数。

## 三族根治落地

### 族① 形态/编码识别不全

- `check_scope.py`：`pre-<名>-<数字>` 前邻改语义判据，去除对归一化后前邻的依赖；事故值 / commit 片段黑名单从「精确字面量 + 否定式边界」改为语义等价投影（`1094x` / `abc1094def` / `0.2058x` 全拦）；PPID 改纯数字 token 归一 + 子串命中，并**补齐调用点**（此前 `_ppid_hit()` 仅为死代码），左右边界同步收紧防 `APP…` 误伤。
- `verify_numbers.py`：复合 token 从「token 首尾皆数字」改为「声明信号定位数值跨度，跨度整体非合法单一数值 token 即 fail-closed」；`_is_legal_number_token` 提为模块级单一事实源。攻击态 `p = 0.9__4` / `D′ = 0.9__4` / `p = 0.94__` / `20.58__%` 全拦；合法 `n=888` / `n=1,234` / `D′=0.94` / `CI [0.1, 0.2]` 正字不误伤。

### 族② 信任边界错误

- `check_gates.py` G4：`artifact_sha256` **缺一即 FAIL**，删除降级回退 mtime 分支；sha_map 与 `checked_artifacts` / `artifact_mtimes` 集合相等互校，部分覆盖时未覆盖产物改内容 + 复位 mtime 不再漏检；存量 oc 须显式 `--i-acknowledge-legacy-oc-no-sha` 才放行。
- 工作流声明：包外账台从 last-wins 改为**首条生效 + 内部矛盾即 FAIL**，追加 WF1 行覆盖权威 WF4 声明的攻击被拦。
- 绑定密钥外部化至 `VIRAL_EVO_WF_BIND_KEY` / `VIRAL_EVO_WF_BIND_KEY_FILE`，包内明文密钥删除；未注入密钥即无法验签、fail-closed。F3 攻击模型同步更正为「主理人持密钥 KA、成员猜 KB」，避免把部署误配置当成成员攻击面。
- `cron_watch.sh`：`--internal-body` 从公开 argv 改为**父进程一次性令牌 + 锁文件 inode 绑定**，外部直调 EXIT=3；flock 互斥本身（伪造 PID/TS 锁文件无效、他人持锁跳过）回归全过。
- `assemble_spawn_prompt.py`：声明 workflow 但 sidecar 落盘失败从「仅告警 EXIT=0」改为 fail-closed。

## 验证

- 主代理自包含证据：修复前 41 项复现命中 16 条 fail-open；修复后 `repro_all_9_v2.py` **41/41 全绿、0 条 fail-open**，每条均带正字对照与真实 CLI 退出码。
- 专项复验：`verify_f3_new.py` 4/4（正字 + 猜密钥 + 缺密钥）、`verify_f5_new.py` 4/4（正常入口 + 外部直调 + 伪造 PID/TS + 他人持锁）。
- pytest **19 passed**；manifest `--check` EXIT=0（80 文件）；compileall 全过；零新增 `def test_*`，机器锚 61/61 不变。
- 包外锚：刷前 8 文件 DRIFT / EXIT=5 → 受控刷新后 **22/22 OK / EXIT=0**，`source.tag=v1.5.45`、commit=`44618d5…`，tag / HEAD / origin/main 全等且工作树 clean。
- 两仓终态：专家包 `44618d5`=origin/main=tag v1.5.45；治理仓本轮同步后推至 `origin/research-ops-track`。

## 收敛计数

- 判据（方案A）：连续两轮独立盲检无**新根因族**🔴；根因族按修复策略归类。
- v1.5.44 计数因 worker 停摆与 fail-open 坐实从未启动；v1.5.45 计数从本版重启，当前 **0/2**。
- 无新根因族 → 1/2 → 2/2 宣布 R4 收敛冻结；出现新根因族 → R4.29 升 v1.5.46 重启计数。
- 硬纪律不变：每条🔴主代理独立复现 + 正字对照；fail-open 优先修；报告须实际送达主代理上下文。

## 残余风险

- 环境变量 / 密钥文件与成员同 uid 可读，仍属同一权限域；真正跨信任域需外部签名服务（HSM/KMS），超出「零新增包外锚」纪律，待主理人单独裁决。
- 部署契约已写入 `assemble_spawn_prompt.py` 与 `CHANGELOG.md`：**未配置密钥即拒绝验签，不得降级为无声明放行**。

## 证据归档

- `00_governance/evidence/R4.28_FIX_SPEC.md`：修复设计。
- `00_governance/evidence/repro_all_9.py` + `evidence_all9.json`：v1.5.44 修复前 16 条 fail-open 证据。
- `00_governance/evidence/repro_all_9_v2.py` + `evidence_all9_final.json`：v1.5.45 修复后 41/41 证据。
- `00_governance/evidence/verify_f3_new.py` / `verify_f5_new.py`：外部密钥与 cron 内部令牌专项复验。
