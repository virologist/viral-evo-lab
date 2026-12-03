# F5 复验（R4.29）：正常入口须注入绑定密钥；外部直调仍被拒
import subprocess, sys, tempfile, os, fcntl
from pathlib import Path
PKG = Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
CRON = PKG / "scripts/cron_watch.sh"
KEY = "cron-fixture-bind-key-v1.5.46"

def run(d, args):
    env = dict(os.environ)
    env["VIRAL_EVO_WF_BIND_KEY"] = KEY
    return subprocess.run(["bash", str(CRON), "--run-dir", str(d / "run"),
                           "--state-dir", str(d / "state")] + args,
                          capture_output=True, text=True, env=env, timeout=60)

print("=" * 80)
print("F5 复验（cron 内部模式令牌 · R4.29 外部密钥 HMAC）")
print("=" * 80)
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    (d / "run").mkdir(); (d / "state").mkdir()
    (d / "run" / "spawn_manifest.jsonl").write_text("", encoding="utf-8")

    r = run(d, [])
    print(f"[正字 正常入口+密钥] EXIT={r.returncode} {'✅' if r.returncode == 0 else '❌'}")
    for line in (r.stdout + r.stderr).splitlines()[-2:]:
        print("   |", line.strip()[:130])

    r2 = run(d, ["--internal-body"])
    print(f"[攻击 外部直调--internal-body] EXIT={r2.returncode} {'✅已拦' if r2.returncode == 3 else '🔴FAIL-OPEN'}")
    for line in (r2.stdout + r2.stderr).splitlines()[-2:]:
        print("   |", line.strip()[:130])

    (d / "state" / ".cron_watch.lock").write_text(f"{os.getpid()} 9999999999\n", encoding="utf-8")
    r3 = run(d, [])
    print(f"[正字 伪造PID/TS锁文件] EXIT={r3.returncode} {'✅照常' if r3.returncode == 0 else '❌'}")

    lp = d / "state" / ".cron_watch2.lock"
    fd = open(lp, "a+")
    fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    os.rename(lp, d / "state" / ".cron_watch.lock")
    r4 = run(d, [])
    print(f"[正字 他人持锁跳过] EXIT={r4.returncode}")
    for line in (r4.stdout + r4.stderr).splitlines()[-2:]:
        print("   |", line.strip()[:130])
    fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
    fd.close()
