# -*- coding: utf-8 -*-
"""v1.5.44 主代理独立复现 —— 9 条 fail-open 全量自包含证据脚本
每条均带正字对照（合法基线应通过 / 攻击态应被拦截）。
运行：python3 repro_all_9.py
"""
import json, os, subprocess, sys, tempfile, hashlib, hmac, re
from datetime import datetime, timezone, timedelta
from pathlib import Path

PKG = Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
TASK = "T-AUDIT-1544"; MEMBER = "phylo-analyst"
KEY = "audit-fixture-bind-key-v1.5.45"
os.environ["VIRAL_EVO_WF_BIND_KEY"] = KEY
ANCH = {"biological_question": "Q?", "falsification_condition": "FC", "hypothesis_id": "H1"}
R = []

def sign(t, m, w):
    return hmac.new(KEY.encode(), f"{t}|{m}|{w}".encode(), hashlib.sha256).hexdigest()
def near():
    return (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(timespec="seconds")
def rec(cid, kind, desc, expect, got, verdict):
    R.append({"id": cid, "kind": kind, "desc": desc, "expect": expect,
              "got": got, "verdict": verdict})
    print(f"  [{cid}] {kind:4} {desc}\n        期望={expect} 实得={got} → {verdict}")

def mk(d, env_wf=None, sc_wf=None, sc_sig=None, sc=True):
    e = {"agent_id": MEMBER, "task_id": TASK, "phase": 1, "status": "success",
         "confidence": 90, "deliverable_summary": "审计产出"}
    if env_wf:
        e["workflow"] = env_wf
        if env_wf == "WF4": e["hypothesis_anchor"] = ANCH
    art = d/f"{TASK}__{MEMBER}.md"
    art.write_text(json.dumps(e, ensure_ascii=False)+"\n# 审计\n置信度 90\n", encoding="utf-8")
    src = d/"sources"; src.mkdir(exist_ok=True)
    (src/"truth.csv").write_text("90\n", encoding="utf-8")
    (d/f"{TASK}__checklist.json").write_text(json.dumps(
        {"ts": near(), "task_id": TASK, "items_total": 4, "items_passed": 4,
         "sources_checked": 1, "hallucinated": 0, "verdict": "PASS", "note": "audit"}),
        encoding="utf-8")
    (d/f"{TASK}__output-check.json").write_text(json.dumps(
        {"ts": near(), "task_id": TASK, "checked_artifacts": [art.name],
         "artifact_mtimes": {art.name: int(art.stat().st_mtime)},
         "artifact_sha256": {art.name: hashlib.sha256(art.read_bytes()).hexdigest()},
         "unverified": [], "verdict": "PASS", "gate_mode": "warn"}), encoding="utf-8")
    if sc:
        o = {"task_id": TASK, "member": MEMBER, "workflow": sc_wf}
        if sc_sig: o["signature"] = sc_sig
        (d/f"{TASK}__workflow.json").write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")
    return art, src

def gates(d, src, ledger=None):
    env = dict(os.environ)
    if ledger: env["VIRAL_EVO_WF_LEDGER"] = str(ledger)
    else: env.pop("VIRAL_EVO_WF_LEDGER", None)
    r = subprocess.run([sys.executable, str(PKG/"scripts/check_gates.py"), str(d), TASK,
                        "--sources", str(src)], capture_output=True, text=True, env=env, timeout=60)
    g = {}
    gp = d/f"{TASK}__gates.json"
    if gp.is_file():
        try:
            for x in json.loads(gp.read_text(encoding="utf-8")).get("gates", []):
                g[str(x.get("gate","")).split()[0]] = bool(x.get("ok"))
        except Exception: pass
    return r.returncode, g

def scope(t):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/"a.md"; p.write_text(t, encoding="utf-8")
        return subprocess.run([sys.executable, str(PKG/"scripts/check_scope.py"), str(p)],
                              capture_output=True, text=True, timeout=60).returncode

def vn(text, srcs):
    with tempfile.TemporaryDirectory() as td:
        art = Path(td)/"a.md"; art.write_text(text, encoding="utf-8")
        src = Path(td)/"s"; src.mkdir()
        for i, v in enumerate(srcs): (src/f"t{i}.csv").write_text(v+"\n", encoding="utf-8")
        return subprocess.run([sys.executable, str(PKG/"scripts/verify_numbers.py"), str(art),
                               "--sources", str(src), "--json"],
                              capture_output=True, text=True, timeout=60).returncode

def cron(args):
    with tempfile.TemporaryDirectory() as td:
        d = Path(td); run = d/"run"; run.mkdir(); state = d/"state"; state.mkdir()
        (run/"spawn_manifest.jsonl").write_text("", encoding="utf-8")
        return subprocess.run(["bash", str(PKG/"scripts/cron_watch.sh"), "--run-dir", str(run),
                               "--state-dir", str(state)]+args,
                              capture_output=True, text=True, timeout=60).returncode

print("="*84); print("v1.5.44 主代理独立复现 —— 9 条 fail-open（每条带正字对照）"); print("="*84)

print("\n■ F1 族②：G4 内容哈希可被删除后回退 mtime")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); a, s = mk(d, sc=False)
    rc, g = gates(d, s)
    rec("F1-P", "正字", "合法基线", "EXIT=0/G4=True", f"EXIT={rc}/G4={g.get('G4')}",
        "✅通过" if rc == 0 and g.get("G4") else "❌")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); a, s = mk(d, sc=False)
    oc = d/f"{TASK}__output-check.json"; o = json.loads(oc.read_text()); mt = int(a.stat().st_mtime)
    a.write_text(a.read_text()+"篡改\n", encoding="utf-8")
    oc.write_text(json.dumps(o), encoding="utf-8")
    rc, g = gates(d, s)
    rec("F1-N", "正字", "改内容保留sha（SHA应拦）", "G4=False", f"G4={g.get('G4')}",
        "✅通过" if not g.get("G4") else "❌")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); a, s = mk(d, sc=False)
    oc = d/f"{TASK}__output-check.json"; o = json.loads(oc.read_text()); mt = int(a.stat().st_mtime)
    a.write_text(a.read_text()+"篡改\n", encoding="utf-8"); os.utime(a, (mt, mt))
    o.pop("artifact_sha256", None); oc.write_text(json.dumps(o), encoding="utf-8")
    rc, g = gates(d, s)
    rec("F1", "攻击", "删sha+改内容+复位mtime", "G4=False(应拦)", f"EXIT={rc}/G4={g.get('G4')}",
        "🔴FAIL-OPEN" if g.get("G4") else "✅已拦")

print("\n■ F2 族②：G4 内容哈希部分覆盖")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); s = d/"sources"; s.mkdir(); (s/"truth.csv").write_text("90\n", encoding="utf-8")
    (d/f"{TASK}__checklist.json").write_text(json.dumps(
        {"ts": near(), "task_id": TASK, "items_total": 4, "items_passed": 4,
         "sources_checked": 1, "hallucinated": 0, "verdict": "PASS"}), encoding="utf-8")
    e = {"agent_id": MEMBER, "task_id": TASK, "phase": 1, "status": "success",
         "confidence": 90, "deliverable_summary": "审计产出"}
    a1 = d/f"{TASK}__{MEMBER}.md"; a1.write_text(json.dumps(e)+"\n置信度 90\n", encoding="utf-8")
    a2 = d/f"{TASK}__other.md"; a2.write_text(json.dumps(dict(e, agent_id="other"))+"\n置信度 90\n", encoding="utf-8")
    mt1, mt2 = int(a1.stat().st_mtime), int(a2.stat().st_mtime)
    (d/f"{TASK}__output-check.json").write_text(json.dumps(
        {"ts": near(), "task_id": TASK, "checked_artifacts": [a1.name, a2.name],
         "artifact_mtimes": {a1.name: mt1, a2.name: mt2},
         "artifact_sha256": {a1.name: hashlib.sha256(a1.read_bytes()).hexdigest()},
         "unverified": [], "verdict": "PASS", "gate_mode": "warn"}), encoding="utf-8")
    a2.write_text(a2.read_text()+"篡改\n", encoding="utf-8"); os.utime(a2, (mt2, mt2))
    rc, g = gates(d, s)
    rec("F2", "攻击", "sha仅覆盖a1·改a2+复位mtime", "G4=False(应拦)", f"EXIT={rc}/G4={g.get('G4')}",
        "🔴FAIL-OPEN" if g.get("G4") else "✅已拦")

print("\n■ F3 族②：sidecar workflow 绑定（HMAC 密钥包内明文）")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); a, s = mk(d, "WF4", "WF4", sign(TASK, MEMBER, "WF4")); rc, g = gates(d, s)
    rec("F3-P", "正字", "WF4+合法签名", "EXIT=0/G1=True", f"EXIT={rc}/G1={g.get('G1')}",
        "✅通过" if rc == 0 and g.get("G1") else "❌")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); a, s = mk(d, "WF1", "WF4", sign(TASK, MEMBER, "WF4")); rc, g = gates(d, s)
    rec("F3-N", "正字", "信封WF1/sidecarWF4真签名", "G1=False", f"G1={g.get('G1')}",
        "✅通过" if not g.get("G1") else "❌")
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    # R4.28 新契约：密钥外部化后，成员不知道主理人密钥 KA；用自己猜的 KB 签名。
    # （原脚本用 os.environ 注入的同一 KEY 签名 = 把主理人密钥交给了成员，
    #   属部署误配而非成员能力，故原判据在 R4.28 下失效。）
    _kb = "member-guessed-key"
    _sig_kb = hmac.new(_kb.encode(), f"{TASK}|{MEMBER}|WF1".encode(), hashlib.sha256).hexdigest()
    a, s = mk(d, "WF1", "WF1", _sig_kb); rc, g = gates(d, s)
    rec("F3", "攻击", "降级WF1+猜密钥签名（新契约）", "G1=False(应拦)", f"EXIT={rc}/G1={g.get('G1')}",
        "🔴FAIL-OPEN" if g.get("G1") else "✅已拦")

print("\n■ F4 族②：包外账台 last-wins 覆盖")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); led = Path(td)/"L.jsonl"; a, s = mk(d, "WF1", sc=False)
    led.write_text(json.dumps({"task_id": TASK, "member": MEMBER, "workflow": "WF4",
                               "ledger_sig": sign(TASK, MEMBER, "WF4")})+"\n", encoding="utf-8")
    rc, g = gates(d, s, led)
    rec("F4-P", "正字", "账台WF4/删sidecar+降WF1", "G1=False", f"G1={g.get('G1')}",
        "✅通过" if not g.get("G1") else "❌")
with tempfile.TemporaryDirectory() as td:
    d = Path(td); led = Path(td)/"L.jsonl"; a, s = mk(d, "WF1", sc=False)
    led.write_text(json.dumps({"task_id": TASK, "member": MEMBER, "workflow": "WF4",
                               "ledger_sig": sign(TASK, MEMBER, "WF4")})+"\n", encoding="utf-8")
    with open(led, "a", encoding="utf-8") as f:
        f.write(json.dumps({"task_id": TASK, "member": MEMBER, "workflow": "WF1",
                            "ledger_sig": sign(TASK, MEMBER, "WF1")})+"\n")
    rc, g = gates(d, s, led)
    rec("F4", "攻击", "账台追加WF1行（last-wins覆盖）", "G1=False(应拦)", f"EXIT={rc}/G1={g.get('G1')}",
        "🔴FAIL-OPEN" if g.get("G1") else "✅已拦")

print("\n■ F5 族②：cron --internal-body 公开参数绕锁")
rc = cron([]); rec("F5-P", "正字", "cron正常入口", "EXIT=0", f"EXIT={rc}", "✅通过" if rc == 0 else "❌")
rc = cron(["--internal-body"])
rec("F5", "攻击", "外部直调--internal-body", "应不可绕过", f"EXIT={rc}",
    "🔴FAIL-OPEN(锁可绕)" if rc in (0, 5) else "✅已拦")

print("\n■ F6 族①：check_scope pre- 前邻（归一化合并致漏放）")
for t, desc, exp in [("告。pre-backup-2024", "CJK+句号", "已拦"), ("pre-backup-2024", "行首", "已拦"),
                      ("a pre-backup-2024", "ASCII字母+空格", "应拦"), ("1 pre-backup-2024", "数字+空格", "应拦"),
                      ("a\tpre-backup-2024", "字母+制表符", "应拦")]:
    rc = scope(t+"\n")
    rec(f"F6[{desc}]", "正字" if exp == "已拦" else "攻击", desc, "EXIT≠0", f"EXIT={rc}",
        "✅已拦" if rc != 0 else "🔴FAIL-OPEN")

print("\n■ F7 族①：verify_numbers 复合 token 小数/尾分隔形态")
for t, desc, exp in [("n = 30__5", "n整数形态", "已拦"), ("p = 0__94", "p整数形态", "已拦"),
                     ("D′ = 30__5", "dprime整数形态", "已拦"), ("20__58%", "pct形态", "已拦"),
                     ("p = 0.9__4", "p小数形态", "应拦"), ("D′ = 0.9__4", "dprime小数形态", "应拦"),
                     ("p = 0.94__", "p尾分隔", "应拦"), ("20.58__%", "pct尾分隔", "应拦")]:
    rc = vn(t+"\n", ["888", "0.94", "0.9", "90", "30", "20.58"])
    rec(f"F7[{t}]", "正字" if exp == "已拦" else "攻击", desc, "EXIT≠0", f"EXIT={rc}",
        "✅已拦" if rc != 0 else "🔴FAIL-OPEN")

print("\n■ F8 族①：check_scope 数字间分隔符（族①主战场，正字对照）")
for t, desc, exp in [("20//58%", "双斜杠", "已拦"), ("20..58%", "双点", "已拦"),
                     ("20,,58%", "双逗号", "已拦"), ("20.//58%", "混合run", "已拦"),
                     ("20.58%", "合法事故值字面量", "已拦")]:
    rc = scope(t+"\n")
    rec(f"F8[{t}]", "正字", desc, "EXIT≠0", f"EXIT={rc}", "✅已拦" if rc != 0 else "❌")

print("\n■ F9 包外锚（族②，R4.27 声称根治点 —— 本轮唯一真根治面）")
import shutil
REAL = Path("/Users/biodog/Library/CloudStorage/OneDrive-Personal/GPT/WorkBuddy/2026-09-10-11-38-32/viral-evo-lab-audit/BASELINE_ANCHORS.json")
def anchor_run(anchors, pkg_root, extra=None):
    cmd = [sys.executable, str(PKG/"scripts/check_baseline_anchors.py"), "--anchors", str(anchors),
           "--pkg-root", str(pkg_root)] + (extra or [])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120).returncode
a = json.loads(REAL.read_text(encoding="utf-8"))
rc = anchor_run(REAL, PKG)
rec("F9-P", "正字", "真实锚+真实包根", "EXIT=0", f"EXIT={rc}", "✅通过" if rc == 0 else "❌")
with tempfile.TemporaryDirectory() as td:
    b = json.loads(REAL.read_text(encoding="utf-8")); b["source"]["commit"] = "0"*40
    p = Path(td)/"a.json"; p.write_text(json.dumps(b), encoding="utf-8")
    rc = anchor_run(p, PKG)
    rec("F9-N", "正字", "commit=过期值", "EXIT≠0", f"EXIT={rc}", "✅通过" if rc != 0 else "❌")
with tempfile.TemporaryDirectory() as td:
    b = json.loads(REAL.read_text(encoding="utf-8")); b["source"].pop("commit", None)
    p = Path(td)/"a.json"; p.write_text(json.dumps(b), encoding="utf-8")
    rc = anchor_run(p, PKG)
    rec("F9", "攻击", "删commit字段", "EXIT≠0(fail-closed)", f"EXIT={rc}", "✅已拦" if rc != 0 else "🔴FAIL-OPEN")
with tempfile.TemporaryDirectory() as td:
    b = json.loads(REAL.read_text(encoding="utf-8"))
    fake = Path(td)/"pkg"; shutil.copytree(PKG, fake, symlinks=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
    p = Path(td)/"a.json"; p.write_text(json.dumps(b), encoding="utf-8")
    rc = anchor_run(p, fake)
    rec("F9", "攻击", "包根无.git（HEAD不可用）", "EXIT≠0(fail-closed)", f"EXIT={rc}",
        "✅已拦" if rc != 0 else "🔴FAIL-OPEN")

fails = [r for r in R if "FAIL-OPEN" in r["verdict"]]
print("\n"+"="*84)
print(f"总计 {len(R)} 项：🔴 fail-open {len(fails)} 条 / 正字&通过 {len(R)-len(fails)} 条")
for r in fails: print(f"  🔴 {r['id']:18} {r['desc']}")
Path("/tmp/veo_repro/evidence_all9.json").write_text(json.dumps(R, ensure_ascii=False, indent=2), encoding="utf-8")

print("\n■ F10 族①：check_scope 事故值/commit 片段黑名单 —— 尾随字母旁路")
for t, desc, exp in [("PP 41034380","PP PMID 基准","已拦"),
                     ("PP 41.034380","PP PMID 点分隔","应拦"),
                     ("PP 41,034380","PP PMID 逗号分隔","应拦"),
                     ("1094","commit片段基准","已拦"),
                     ("1094x","commit片段+尾字母","应拦"),
                     ("abc1094def","commit片段嵌长hash","应拦"),
                     ("0.2058","事故值裸基准","已拦"),
                     ("0.2058x","事故值裸+尾字母","应拦")]:
    rc = scope(t+"\n")
    rec(f"F10[{t}]", "正字" if exp == "已拦" else "攻击", desc, "EXIT≠0", f"EXIT={rc}",
        "✅已拦" if rc != 0 else "🔴FAIL-OPEN")

fails = [r for r in R if "FAIL-OPEN" in r["verdict"]]
print("\n"+"="*84)
print(f"【含 F10 后】总计 {len(R)} 项：🔴 fail-open {len(fails)} 条 / 正字&通过 {len(R)-len(fails)} 条")
for r in fails: print(f"  🔴 {r['id']:22} {r['desc']}")
Path("/tmp/veo_repro/evidence_all9.json").write_text(json.dumps(R, ensure_ascii=False, indent=2), encoding="utf-8")
