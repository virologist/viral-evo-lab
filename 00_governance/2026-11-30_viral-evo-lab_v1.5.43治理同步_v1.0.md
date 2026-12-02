# viral-evo-lab v1.5.43 治理同步（R4.26 · 兑现 R4.25「无界根治」承诺）

- **日期**：2026-11-30
- **版本**：v1.5.43 / commit `bddc3ea` == tag `v1.5.43` == origin/main（release-sync 已推）
- **包外锚**：刷前 DRIFT(5) → 受控刷新 → 刷后 22/22 OK（source.tag=v1.5.43, source.commit=bddc3ea）
- **动因**：v1.5.42 两路盲检（A3+B5 去重 6 条）全部逐条独立复现坐实、零证伪、均附正字对照；归族全在已知三族（族①3/族②3），形式「无新根因族」。但坐实 R4.25 声称的「无界语义判据」实现仍是**单字符有界量词 / ASCII 名类枚举**——属「根治承诺未兑现」而非同族新变体。依 §6.2「归类争议由管家节点裁决」，管家裁决「开 R4.26 兑现根治，升 v1.5.43 重启计数」。

## 六条根治对照（3 族 × 2）

| 族 | 盲检条目 | 根因 | 根治手段 | 落点 |
|---|---|---|---|---|
| ① | A🔴1/B🔴2 数字间多字符分隔符 | R4.25「无界」实为 `[^\d\s.,]` 单字符量词，`20//58%`/`20··58%` 绕过 | `[^\d\s.,]+` 任意长度 run 整体投影（compact+strip 双语境同口径） | `check_scope.py` |
| ① | A🔴2/B🔴1 复合 token 多分隔符 | `_COMPOUND` 单字符且排除逗号，`30__5`/`30,,5` 洗白并传导 G2 | 无界 run `[^\d\s]+` + 合法 token 白名单（整数/小数/标准千分位） | `verify_numbers.py` |
| ① | A🔴3 `pre-` 名仅 ASCII | R4.25 前邻无界但名字段仍 `[A-Za-z0-9_-]*`，`pre-备份-2024` 躲过 | 名字段 `\S*` 无界语义判据 | `check_scope.py` PATTERNS |
| ② | B🔴3 包外锚删 commit 刷绿 | `if "commit" in src` 使删键跳过 HEAD 溯源（篡改+改锚+删commit→OK/0） | HEAD 可用时 commit 必填非空=HEAD；tag-only 仅显式开关 `--i-acknowledge-fixture-no-head-commit` | `check_baseline_anchors.py` |
| ② | B🔴4 cron 预置锁绕过 | 空锁即「跳过 EXIT=0」，绕过 R4.25 manifest 语法 fail-closed 总闸 | 锁写 `PID TS`，PID 存活+TS 新鲜(≤300s)才跳过；陈旧/未知锁清理后 EXIT=3 | `cron_watch.sh` |
| ② | B🔴5 workflow sidecar 覆写/删除 | sidecar 与成员产出同处可写 run_dir，改 WF4→WF1 或删除即丢锚定义务 | ①信封自报 WF4 即强制锚（不依赖 sidecar）；②sidecar HMAC 绑定（task_id/member/workflow），失配/缺签名→G1 FAIL | `check_gates.py` + `assemble_spawn_prompt.py` + `_text_guard.py` |

## 验证与回归
- 6 条攻击态全部转 fail-closed（check_scope EXIT=3 / verify_numbers EXIT=3 / 锚 EXIT=3 / cron EXIT=3 / sidecar G1 FAIL），正字对照全部保持：`20//58` 无% clean、合法千分位 `1,234`/小数 `30.5`/`888` PASS、未篡改锚 OK/0、活锁跳过/0、合法签名 WF4 G1 PASS。
- 回归复用 `test_gate_fuzz` 单函数零新增（机器锚 61/61），tag-only fixture 经显式开关保留存量兼容。
- pytest 19/19 · manifest 80 一致 · compileall 全绿 · check_scope 全仓 22 处基线（HEAD 既有 ZWJ 历史遗留，非本轮引入）。
- 如实披露：HMAC 密钥在包内（成员逆向包脚本重算签名属更高威胁模型；真正不可伪造需包外私钥，超出本包零新增机器锚纪律）。

## 收敛状态
判据变更（R4_SUMMARY §6）后的两轮计数从 v1.5.43 重新计。本版为 R4.26 回补，不计入盲检轮次。下一步：派 v1.5.43 两路独立盲检（第一轮），无新根因族→计数 1/2→再派第二轮；出现新根因族→R4.27 升 v1.5.44 重启计数。
