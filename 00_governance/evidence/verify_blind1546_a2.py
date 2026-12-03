# -*- coding: utf-8 -*-
"""主代理独立复现 A路🟠：check_scope 事故黑名单插入常用汉字。"""
import subprocess, sys, tempfile
from pathlib import Path
PKG = Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
SCOPE = PKG / "scripts" / "check_scope.py"
def run(text, label):
    with tempfile.TemporaryDirectory(prefix="blind1546a2_") as td:
        f = Path(td) / "pollution.md"
        f.write_text("事故类别：" + text + "（示例）\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCOPE), str(f)], capture_output=True, text=True)
        last = (r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout+r.stderr).strip() else ""
        print(f"[{label}] EXIT={r.returncode} | {last[:90]}")
        return r.returncode
print("=== 正字（应拦 =3）===")
run("位置映射错", "正字-原词")
print("=== 常用汉字插入（期望拦=3，实测？）===")
run("位置的映射错", "插'的'")
run("位置映x射错", "插 ASCII'x'（投影剥离，应拦）")
