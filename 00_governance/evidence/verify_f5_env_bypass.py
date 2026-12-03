# F5 追加复现（R4.29）：外部自报 TOKEN+INODE+PID+NONCE 不得绕过 flock
import hashlib, hmac, json, subprocess, sys, tempfile, os
from pathlib import Path
PKG = Path("/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab")
CRON = PKG / "scripts/cron_watch.sh"
KEY = "cron-fixture-bind-key-v1.5.46"
R = []

def rec(cid, got, ok):
    R.append({"id": cid, "got": f"EXIT={got}", "verdict": "PASS" if ok else "FAIL"})
    print(f"[{cid}] EXIT={got} {'✅' if ok else '❌'}")

def run(d, args, *, key=None, extra=None):
    env = dict(os.environ)
    env.pop("VIRAL_EVO_WF_BIND_KEY", None)
    env.pop("VIRAL_EVO_WF_BIND_KEY_FILE", None)
    for k in ("CRON_INTERNAL_TOKEN", "CRON_INTERNAL_INODE",
              "CRON_INTERNAL_PARENT_PID", "CRON_INTERNAL_NONCE"):
        env.pop(k, None)
    if key:
        env["VIRAL_EVO_WF_BIND_KEY"] = key
    if extra:
        env.update(extra)
    cmd = ["bash", str(CRON), "--run-dir", str(d / "run"),
           "--state-dir", str(d / "state")] + args
    return subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)

print("=" * 80)
print("F5 R4.29 复现（内部令牌必须 HMAC 外部密钥）")
print("=" * 80)
with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    (d / "run").mkdir()
    (d / "state").mkdir()
    (d / "run" / "spawn_manifest.jsonl").write_text("", encoding="utf-8")
    lock = d / "state" / ".cron_watch.lock"

    r0 = run(d, [], key=KEY)
    rec("正字-主理人密钥正常入口", r0.returncode, r0.returncode == 0)

    r1 = run(d, ["--internal-body"], key=KEY)
    rec("正字-外部直调无令牌", r1.returncode, r1.returncode == 3)

    # R4.28 真 fail-open：攻击者自行创建锁文件并自报全部带内字段。
    lock.write_text("1 9999999999\n", encoding="utf-8")
    inode = str(lock.stat().st_ino)
    fake = "0" * 64
    nonce = "1" * 32
    forged = {
        "CRON_INTERNAL_TOKEN": fake,
        "CRON_INTERNAL_INODE": inode,
        "CRON_INTERNAL_PARENT_PID": str(os.getpid()),
        "CRON_INTERNAL_NONCE": nonce,
    }
    r2 = run(d, ["--internal-body"], key=None, extra=forged)
    rec("攻击-无密钥全字段自报", r2.returncode, r2.returncode == 3)
    for line in (r2.stdout + r2.stderr).splitlines()[-4:]:
        print("   |", line.strip()[:140])

    # 用错误密钥自算 HMAC 也须失败（成员猜不到主理人外部密钥）。
    wrong = "wrong-key-" + "2" * 32
    expect = hmac.new(wrong.encode(),
                      f"{inode}|{os.getpid()}|{nonce}".encode(),
                      hashlib.sha256).hexdigest()
    forged2 = dict(forged, CRON_INTERNAL_TOKEN=expect)
    r3 = run(d, ["--internal-body"], key=KEY, extra=forged2)
    rec("攻击-猜错密钥自算HMAC", r3.returncode, r3.returncode == 3)

    # 正字：主理人密钥 + 正确 HMAC 构成的内部令牌应通过（模拟父进程注入）。
    good = hmac.new(KEY.encode(),
                    f"{inode}|{os.getpid()}|{nonce}".encode(),
                    hashlib.sha256).hexdigest()
    forged3 = dict(forged, CRON_INTERNAL_TOKEN=good)
    r4 = run(d, ["--internal-body"], key=KEY, extra=forged3)
    rec("对照-正确密钥正确HMAC", r4.returncode, r4.returncode == 0)

print("=" * 80)
print(f"总计 {len(R)} 项：PASS {sum(1 for x in R if x['verdict'] == 'PASS')} / FAIL {sum(1 for x in R if x['verdict'] == 'FAIL')}")
Path("/tmp/veo_repro/evidence_r429.json").write_text(
    json.dumps(R, ensure_ascii=False, indent=2), encoding="utf-8")
