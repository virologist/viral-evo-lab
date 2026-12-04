# 2026-12-04 viral-evo-lab v1.5.54 治理同步（R4.37）

## 一、定版事实
- 包仓：`cbb83c6` = tag `v1.5.54` = HEAD = origin/main，worktree clean。
- 测试：pytest 19/19（测试函数数 17，3 条新回归断言，零新增 `def test_*`）；CLI 冒烟 20 py + 2 sh 全过；compileall OK。
- manifest：80 文件一致（`--check` EXIT=0）。
- 包外锚：22/22 OK，`source.commit=cbb83c6`、`source.tag=v1.5.54`，8 处受控刷新（3 版本 + manifest + check_gates + install_cron_watch + reconcile_decisions + test_gate_fuzz）。
- E2E 业务主链路从头实测：assemble(WF4) → log_spawn → poll(READY) → verify(PASS, 数字 1/1 溯源) → write_checklist → check_gates 注入绑定密钥后 **G1–G5 全 PASS、G6 按 ADR-002 默认 SKIP、裁决 PASS**。

## 二、本轮指令与处置
管家指令三段，逐段处置完毕：
1. **清理冗余 + 规范化结构**：移走 67 个运行时产物至 `/tmp/viral-evo-lab-cleanup-backup-20261204-101455`（可完全恢复），文件数 157→90。核实所有移走项均不在 git 追踪（81）/manifest（80）/包外锚（22）内，零影响。`.gitignore` 显式治理 `.pytest_cache/`、`.remember/`。
2. **彻底解决遗留问题（可修直修 / 不确定列清单）**：
   - 已修 3 条独立复现坐实的确定性 bug（reconcile 逐行判定、正则单一事实源、cron 缺值退出码）+ 5 项低风险清理/文档订正。
   - 8 项不确定或影响面大的问题列清单交管家审核（详见审计报告 §7.4），未擅改。
   - **误报更正**：审计报「cron_watch.sh 注释过期」实为守卫第 11 项正向口径锚，回退；LRN-028 实证。
3. **全功能内测后推送 GitHub**：全链绿后 push 包仓 main + tag v1.5.54 完成。

## 三、交管家审核清单（摘要）
- **P1**：check_gates↔vmo exclude 口径统一；池归一化缓存（族④同族面，1.2MB×60≈11s）。
- **P2**：账台多成员分派规则；team-lead 快通道 MD 指令冲突；多角色 MD 直写 method_library；包外锚扩至核心脚本。
- **P3**：冻结判据补「同族面累计上限/收敛窗口」；HMAC 密钥跨信任域（HSM/KMS）。

## 四、方案 A 计数
保持 **0/2**（起于 v1.5.52 第二轮族④同族面命中）。本轮属审计落地 + 清理，非盲检轮，不计数。下一步：对 v1.5.54 执行两轮独立盲检，无新根因族即 2/2 冻结。

## 五、证据索引
- 审计报告（含 §7 R4.37 完整处置）：`viral-evo-lab-audit/2026-12-04_专家团系统性回顾与代码库审计_v1.0.md`
- 包仓 CHANGELOG v1.5.54 条目；决策日志末行（2026-12-04T10:30）。
- 备份目录（可恢复）：`/tmp/viral-evo-lab-cleanup-backup-20261204-101455`
