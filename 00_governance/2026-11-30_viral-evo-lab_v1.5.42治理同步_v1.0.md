# viral-evo-lab v1.5.42 治理同步（R4.25 · 三族根治一次性收口）

- **日期**：2026-11-30
- **版本**：v1.5.42 / commit `160da2c` == tag `v1.5.42` == origin/main（release-sync 已推）
- **包外锚**：刷前 DRIFT(2) → 受控刷新 8 文件 → 刷后 22/22 OK
- **动因**：管家节点裁决「一次性根治收口」——v1.5.41 两路盲检（A5+B5 去重 8 条）全部独立复现坐实、零新根因族，但全是 R4.24 补丁式修复在相邻路径复现（码点枚举/复用集合/带内自报锚），三族根治手段未贯彻。本版不再逐条打补丁，按族根治，打断「补丁→邻界」循环。

## 三族根治对照（8 条 → 7 处根治点）

| 族 | 条目 | 根治手段 | 落点 |
|---|---|---|---|
| ① | A🔴2/B🔴1 扩展A隔断 | CJK_KEEP_RANGES 收窄常用区（扩展区匹配域内无合法用途，仓内扫描零使用） | `_text_guard.py:189` |
| ① | B🔴1 DANDA/2E3C/扩展B前邻 | FULL STOP 语义动态集 + `pre-名-日期` 前邻无界伴随模式 | `check_scope.py` `_fullstop_seps`/PATTERNS |
| ① | B🔴5 分隔符枚举不全 | 数字间任意单字符无界双投影（点型→`.`/分组型→剥离） | `check_scope.py` check_file |
| ② | A🔴5/B🔴4 G4 自报 mtimes | 窗口外 ts 一律 fail-closed，删除带内自报豁免；存量 fixture 真实化 `_near_iso()` | `check_gates.py` G4 段 |
| ② | A🔴4/B🔴2 cron 形态锚 | 语法非法行 fail-closed 总闸（不依赖 task_id 冒号/引号/转义形态） | `cron_watch.sh` 两段 |
| ③ | A🔴1 `_` 复合 token | 无界复合判据（数字+任意非数字非空白非点非逗号+数字），仅 norm 侧（防误伤上标折叠） | `verify_numbers.py` `_COMPOUND` |
| ③ | A🔴3/B🔴3 `set_defaults(**RT)` | `**` fail-closed 抽 `_has_kwargs_unpack` 单一事实源跨两路径 | `check_decision_records.py` |

## 验证与回归
- 8 条攻击态全部转 fail-closed，正字对照全部保持（含上标 `8²8`→精确未溯源 5、合法 `n=30`→0、未注入最小包→OK/0）
- 回归复用 `test_gate_fuzz` 零新增测试函数（机器锚 61/61）
- pytest 19/19 · manifest 80 一致 · compileall 全绿 · check_scope 全仓基线与 HEAD 等价

## 修复过程发现的次生问题（已同步修复）
1. **投影时序 bug**：无界点型投影最初落在 compact 扫描之后 → 投影结果从未被扫描（自测暴露），移入 compact 管线。
2. **norm 侧检测纪律**：复合 token 判据最初原文+norm 双查，误伤上标变体 `8²8`（NFKC 折叠为 `828` 合法数字，应走精确未溯源 5 而非隔断 3）——改为仅 norm 侧，回归实证后固化为注释纪律。
3. **`_near_iso` 偏移**：-5s 会让 drift≈5s>2s 容差误触发 ts_touched，改 -1s。
4. **测试基建**：`_rc`（sys.executable）无法直调 .sh → cron 断言新增 `_rc_sh`（bash 直调）；合法 manifest 正字改用「合法 JSON 无 task_id」形态（含 task_id 会走完整巡检因产物缺失 NOT_READY=5，属正常路径非解析层行为）。

## 收敛状态
判据变更（R4_SUMMARY §6）后的两轮计数从 v1.5.42 重新开始。下一步：派 v1.5.42 两路独立盲检，均无新根因族 → 计数 1/2、2/2 → 宣布 R4 收敛冻结；出现新根因族 → R4.26 升 v1.5.43 重启计数。
