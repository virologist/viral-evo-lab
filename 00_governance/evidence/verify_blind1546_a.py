# -*- coding: utf-8 -*-
"""主代理独立复现 A 路🔴：撞限词插入常用汉字 → 投影后子串失配 → READY/0。
自包含：每 case 独立 run_dir，mtime 恒新（排除超时干扰），只测撞限检测本身。
"""
import json, subprocess, sys, tempfile
from pathlib import Path

PKG = Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
POLL = PKG / "scripts" / "poll_run_dir.py"
KEEP = "轮次耗尽"

def run_case(text: str, label: str):
    with tempfile.TemporaryDirectory(prefix="blind1546a_") as td:
        d = Path(td)
        (d / "spawn_manifest.jsonl").write_text(
            json.dumps({"task_id": "T", "member": "alice"}) + "\n", encoding="utf-8")
        (d / "T__alice.md").write_text("正文：" + text + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(POLL), str(d), "T", "--from-manifest"],
                           capture_output=True, text=True)
        hit_line = next((l for l in r.stdout.splitlines() if l.startswith("撞限")), "")
        verdict = next((l for l in r.stdout.splitlines() if l.startswith("裁决")), "")
        print(f"[{label}] EXIT={r.returncode} | {hit_line} | {verdict[:50]}")
        return r.returncode, hit_line

print("=== 正字对照（应拦 EXIT=5）===")
run_case(KEEP + "标记", "正字-原词")
print("=== R4.18 已修隔断（应拦 EXIT=5）===")
run_case("轮١次耗尽", "阿拉伯数字隔断")
run_case("轮 次耗尽", "空格隔断")
run_case("轮次耗‍尽", "ZWJ隔断")
print("=== A路🔴 常用汉字插入（期望拦=5，实测？）===")
rc_a, hit_a = run_case("轮的次耗尽标记", "插'的'")
rc_b, hit_b = run_case("轮次耗尽标记的", "尾部加'的'（对照：不破坏子串）")
print()
print("判定：插'的' EXIT=%s / 撞限计数=%s" % (rc_a, hit_a))
print("对照：尾加'的' EXIT=%s / 撞限计数=%s" % (rc_b, hit_b))
