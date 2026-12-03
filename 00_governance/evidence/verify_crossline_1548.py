# -*- coding: utf-8 -*-
"""主代理补测：跨行 + 组合变体对 R4.30/31 判据（v1.5.48 基线）。"""
import subprocess, sys, tempfile
from pathlib import Path
PKG=Path('/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab')
S=PKG/'scripts'
def scope(text,label,want):
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'doc.md'; f.write_text(text,encoding='utf-8')
        r=subprocess.run([sys.executable,str(S/'check_scope.py'),str(f)],capture_output=True,text=True)
        got=r.returncode
        print(f'  [{"OK" if got==want else "BAD"}] want={want} got={got} | {label}')
def poll(text,label,want):
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        (d/'spawn_manifest.jsonl').write_text('{"task_id":"T","member":"alice"}\n',encoding='utf-8')
        (d/'T__alice.md').write_text(text,encoding='utf-8')
        r=subprocess.run([sys.executable,str(S/'poll_run_dir.py'),str(d),'T','--from-manifest'],capture_output=True,text=True)
        got=r.returncode
        print(f'  [{"OK" if got==want else "BAD"}] want={want} got={got} | {label}')
print('=== check_scope 跨行/组合（A路残留 fixture 方向） ===')
scope('事故类别：位置的映\n射错（示例）\n', '跨行插"的"', 3)   # 子序列全文应命中（max_span=2 投影后换行被剥）
scope('事故类别：位置的映\n射\n错\n', '跨行多点插入', 3)      # 投影后即完整短语（插2字在窗口内），与基线跨行口径一致拦3
scope('事故类别：位置的映射错（示例）\n', '同行正字', 3)
print('=== poll 跨行/组合 ===')
poll('轮次耗\n尽的产出不完整', '跨行插"的"', 5)
poll('本轮轮询流程耗时耗力，最终穷尽清单。', '正常长句', 0)
poll('轮的次耗尽', '攻击插字', 5)
