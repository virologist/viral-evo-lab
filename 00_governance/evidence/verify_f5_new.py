# F5 复验：外部直调 --internal-body 应被拒；正常入口应照常工作
import subprocess, sys, tempfile, os, fcntl
from pathlib import Path
PKG=Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
CRON=PKG/"scripts/cron_watch.sh"
def run(d,args):
    return subprocess.run(["bash",str(CRON),"--run-dir",str(d/"run"),"--state-dir",str(d/"state")]+args,
                          capture_output=True,text=True,timeout=60)
print("="*80); print("F5 复验（cron 内部模式令牌）"); print("="*80)
with tempfile.TemporaryDirectory() as td:
    d=Path(td); (d/"run").mkdir(); (d/"state").mkdir()
    (d/"run"/"spawn_manifest.jsonl").write_text("",encoding="utf-8")
    # 正字：正常入口
    r=run(d,[]); print(f"[正字 正常入口] EXIT={r.returncode} {'✅' if r.returncode==0 else '❌'}")
    for l in (r.stdout+r.stderr).splitlines()[-2:]: print("   |",l.strip()[:130])
    # 攻击：外部直调 internal-body
    r2=run(d,["--internal-body"])
    print(f"[攻击 外部直调--internal-body] EXIT={r2.returncode} {'✅已拦' if r2.returncode==3 else '🔴FAIL-OPEN'}")
    for l in (r2.stdout+r2.stderr).splitlines()[-2:]: print("   |",l.strip()[:130])
    # 正字：预置伪造 PID+TS 锁文件 → 照常巡检
    (d/"state"/".cron_watch.lock").write_text(f"{os.getpid()} 9999999999\n",encoding="utf-8")
    r3=run(d,[]); print(f"[正字 伪造PID/TS锁文件] EXIT={r3.returncode} {'✅照常' if r3.returncode==0 else '❌'}")
    # 正字：他人持锁 → 跳过
    import fcntl as _f
    lp=d/"state"/".cron_watch2.lock"; fd=open(lp,"a+"); _f.flock(fd.fileno(),_f.LOCK_EX|_f.LOCK_NB)
    os.rename(lp,d/"state"/".cron_watch.lock")
    r4=run(d,[]); print(f"[正字 他人持锁跳过] EXIT={r4.returncode}")
    for l in (r4.stdout+r4.stderr).splitlines()[-2:]: print("   |",l.strip()[:130])
    _f.flock(fd.fileno(),_f.LOCK_UN); fd.close()
