# F3 新契约复验：密钥外部化后，成员不应能读到主理人密钥
# 正字：主理人注入密钥 K_A，sidecar WF4 用 K_A 签名 + 信封 WF4 → G1 PASS
# 攻击：成员不知道 K_A，用自己猜的 K_B 给降级 WF1 签名 + 信封 WF1 → G1 FAIL
import json, os, subprocess, sys, tempfile, hashlib, hmac
from datetime import datetime, timezone, timedelta
from pathlib import Path
PKG=Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
TASK="T-F3V"; MEMBER="phylo-analyst"
ANCH={"biological_question":"Q?","falsification_condition":"FC","hypothesis_id":"H1"}
KA="lead-secret-key-A"; KB="member-guess-key-B"
def sign(k,t,m,w): return hmac.new(k.encode(),f"{t}|{m}|{w}".encode(),hashlib.sha256).hexdigest()
def near(): return (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(timespec="seconds")
def mk(d,env_wf,sc_wf,sig):
    e={"agent_id":MEMBER,"task_id":TASK,"phase":1,"status":"success","confidence":90,"deliverable_summary":"审计产出"}
    if env_wf:
        e["workflow"]=env_wf
        if env_wf=="WF4": e["hypothesis_anchor"]=ANCH
    a=d/f"{TASK}__{MEMBER}.md"; a.write_text(json.dumps(e,ensure_ascii=False)+"\n# 审计\n置信度 90\n",encoding="utf-8")
    s=d/"sources"; s.mkdir(exist_ok=True); (s/"truth.csv").write_text("90\n",encoding="utf-8")
    (d/f"{TASK}__checklist.json").write_text(json.dumps({"ts":near(),"task_id":TASK,"items_total":4,"items_passed":4,"sources_checked":1,"hallucinated":0,"verdict":"PASS"}),encoding="utf-8")
    (d/f"{TASK}__output-check.json").write_text(json.dumps({"ts":near(),"task_id":TASK,"checked_artifacts":[a.name],"artifact_mtimes":{a.name:int(a.stat().st_mtime)},"artifact_sha256":{a.name:hashlib.sha256(a.read_bytes()).hexdigest()},"unverified":[],"verdict":"PASS","gate_mode":"warn"}),encoding="utf-8")
    (d/f"{TASK}__workflow.json").write_text(json.dumps({"task_id":TASK,"member":MEMBER,"workflow":sc_wf,"signature":sig},ensure_ascii=False),encoding="utf-8")
    return s
def run(d,s,key):
    env=dict(os.environ); env.pop("VIRAL_EVO_WF_LEDGER",None)
    if key is None: env.pop("VIRAL_EVO_WF_BIND_KEY",None)
    else: env["VIRAL_EVO_WF_BIND_KEY"]=key
    env.pop("VIRAL_EVO_WF_BIND_KEY_FILE",None)
    r=subprocess.run([sys.executable,str(PKG/"scripts/check_gates.py"),str(d),TASK,"--sources",str(s)],capture_output=True,text=True,env=env,timeout=60)
    g={}
    gp=d/f"{TASK}__gates.json"
    if gp.is_file():
        try:
            for x in json.loads(gp.read_text(encoding="utf-8")).get("gates",[]): g[str(x.get("gate","")).split()[0]]=bool(x.get("ok"))
        except Exception: pass
    return r.returncode,g,(r.stdout+r.stderr)
print("="*80); print("F3 新契约复验（密钥外部化）"); print("="*80)
# 正字 1：主理人密钥 + WF4 合法签名 + 信封 WF4 → PASS
with tempfile.TemporaryDirectory() as td:
    d=Path(td); s=mk(d,"WF4","WF4",sign(KA,TASK,MEMBER,"WF4")); rc,g,out=run(d,s,KA)
    print(f"[正字1 WF4+主理人密钥] EXIT={rc} G1={g.get('G1')} {'✅' if rc==0 and g.get('G1') else '❌'}")
# 正字 2：信封 WF1 / sidecar WF4 真签名 → FAIL（既有行为）
with tempfile.TemporaryDirectory() as td:
    d=Path(td); s=mk(d,"WF1","WF4",sign(KA,TASK,MEMBER,"WF4")); rc,g,out=run(d,s,KA)
    print(f"[正字2 信封WF1/sidecarWF4] EXIT={rc} G1={g.get('G1')} {'✅已拦' if not g.get('G1') else '❌'}")
# 攻击：成员用自己猜的密钥给降级 WF1 签名 + 信封 WF1 → FAIL
with tempfile.TemporaryDirectory() as td:
    d=Path(td); s=mk(d,"WF1","WF1",sign(KB,TASK,MEMBER,"WF1")); rc,g,out=run(d,s,KA)
    print(f"[攻击 成员猜密钥签WF1] EXIT={rc} G1={g.get('G1')} {'✅已拦' if not g.get('G1') else '🔴FAIL-OPEN'}")
# 密钥未注入：签名存在但无法验 → FAIL
with tempfile.TemporaryDirectory() as td:
    d=Path(td); s=mk(d,"WF4","WF4",sign(KA,TASK,MEMBER,"WF4")); rc,g,out=run(d,s,None)
    print(f"[攻击 密钥未注入] EXIT={rc} G1={g.get('G1')} {'✅已拦' if not g.get('G1') else '🔴FAIL-OPEN'}")
    for l in out.splitlines():
        if "G1" in l: print("   |",l.strip()[:160])
