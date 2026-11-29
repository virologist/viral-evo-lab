# viral-evo-lab v1.5.41 治理同步（R4.24 · 判据变更后首版）

- 日期：2026-11-29
- 版本：v1.5.41 / `357c071` / tag `v1.5.41`，工作树干净，已 push origin/main
- 背景：冻结判据已于本日裁决改为方案 A「连续两轮无新根因族🔴」（见 `2026-11-29_viral-evo-lab_冻结判据变更_方案A_v1.0.md` 与 R4_SUMMARY §6）。本版是判据变更后首个修复版。
- 管家节点裁决：v1.5.40 两路盲检的 7 条同族 fail-open「本轮先修再冻结」——全部用已知三族的既定修复策略修掉，升 v1.5.41 后重跑两轮盲检。

## 1. 盲检与复现

- 两路独立盲检均前台送达：A 通用 2🔴 / B 对抗红队 5🔴，去重 7 条。
- 主代理逐条自建攻击 fixture + 真实 CLI 独立复现 **7/7 坐实、零证伪**，每条附正字对照。
- 归类复核：7 条均归入已知三族（无新根因族）——族①2 条、族②3 条、族③2 条。两路盲检自身亦判零新根因族。

## 2. 修复清单

| 条 | 根因 | 族 | 修复策略 |
|---|---|---|---|
| A-1 | cron_watch 畸形 JSON（语法非法、文本含 task_id）被 `except: continue` 静默丢弃 → 「无巡检对象」EXIT=0 | ② | 汇总段+兜底段双处加文本层外部锚正则，解析失败但信号存在即 fail-closed EXIT=3；合法空 manifest 仍 EXIT=0 |
| A-2 | check_scope CJK 前邻 + U+3002 句号型分隔点漏投影 → 事故 backup 命名隐身 | ① | 字母侧投影后顾 `[A-Za-z0-9]` → CJK 常用区+扩展 A（单一事实源 `CJK_KEEP_RANGES`） |
| B-1 | _text_guard CJK 白名单含扩展区 B（0x20000+）→ U+20000 隔断撞限词 READY/0 | ① | 抽 `is_kept_cjk`（仅常用区+扩展 A），兼容区/扩展区 B+ 一并排除，两通道共用 |
| B-2 | check_scope 数字间 ASCII 分隔符（`'` U+2019/prime/`-`/`:`/`_`）不在投影集 → 黑名单字面量永假 | ③ | 数字间双投影（`.` 小数点型 + 剥离分组型），仅数字两侧生效，不进字母侧 `_DOT_SEPS` |
| B-3 | check_decision_records 形态锚只认 `default=` → `**{"default": True}` / `**kw` 绕过 | ③ | `_default_in_args` 遇 `**` 解包即 fail-closed（正确形态不需要 kwargs 解包） |
| B-4 | check_gates G1 六字段仅 phase/confidence 有类型校验，`agent_id=0`/`task_id=[]` 空壳信封 PASS | ② | 字符串字段（agent_id/task_id/deliverable_summary/status）须非空字符串 |
| B-5 | check_gates G4 远期过去 ts + 空 artifact_mtimes + artifact mtime 早于 oc → 篡改不可见（R4.22 披露残留根治） | ② | ts 落窗口外时要求外部指纹锚（真实产物必写非空 artifact_mtimes）；2 处固定 ts 存量 fixture 补真实 mtime |

## 3. 验证

- 主代理逐条独立复现 7/7 坐实，正字对照全过、零证伪。
- 回归断言复用既有 `test_gate_fuzz()`，零新增 `def test_*`，机器锚 61/61 不变。
- pytest 19/19、manifest 80 文件一致、compileall 全绿。
- 包外锚刷前 DRIFT/2 → 受控刷新 8 文件 → 刷后 22/22 OK。

## 4. 收敛状态

按新判据「连续两轮无新根因族🔴」：v1.5.41 是判据变更后首个修复版，**尚未开始两轮计数**。后续派两路独立盲检（报告须实际送达）：均无新根因族 → 连续两轮后冻结；出现新根因族 → 开 R4.25 回补升 v1.5.42 并重启计数。
