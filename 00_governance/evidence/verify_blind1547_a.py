# -*- coding: utf-8 -*-
"""主代理独立复现 A路🔴（DoS）+ 🟠3（poll 无窗口误伤）。"""
import subprocess, sys, tempfile, time, json
from pathlib import Path
PKG=Path('/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab')
POLL=PKG/'scripts'/'poll_run_dir.py'
def run(d, task, member='alpha', timeout=35):
    t=time.time()
    try:
        r=subprocess.run([sys.executable,str(POLL),str(d),task,'--expected',member],
                         capture_output=True,text=True,timeout=timeout)
        rc=r.returncode; verdict=next((l for l in r.stdout.splitlines() if l.startswith('裁决')),'')[:40]
    except subprocess.TimeoutExpired:
        rc=124; verdict='TIMEOUT'
    return rc, round(time.time()-t,2), verdict
print('=== 🔴 DoS：连续「轮」N 个 ===')
with tempfile.TemporaryDirectory(prefix='b1547dos_') as td:
    d=Path(td)
    for n in (2000,5000,10000,20000,100000):
        (d/'T-DOS__alpha.md').write_text('轮'*n+'\n',encoding='utf-8')
        rc,el,v=run(d,'T-DOS')
        print(f'  n={n:>6}: EXIT={rc} time={el}s {v}')
    # 正字对照：常规正文 55000 字符 + 早停
    (d/'T-CTL__alpha.md').write_text('机制说明与治理规范综述。'*5000,encoding='utf-8')
    rc,el,v=run(d,'T-CTL'); print(f'  对照 常规55000字: EXIT={rc} time={el}s {v}')
    (d/'T-EARLY__alpha.md').write_text('轮次耗尽'+'轮'*100000,encoding='utf-8')
    rc,el,v=run(d,'T-EARLY'); print(f'  对照 早停(词在前): EXIT={rc} time={el}s {v}')
print('=== 🟠3 poll 无窗口误伤（正常文档） ===')
with tempfile.TemporaryDirectory(prefix='b1547fp_') as td:
    d=Path(td)
    cases=[('本轮查询次数统计及资源耗尽告警属于通用机制说明','应拦?正常文档'),
           ('本轮流程依次记录耗时，最终穷尽样本','应拦?正常文档'),
           ('轮的次耗尽，产出不完整','真撞限'),
           ('轮询调度与超时重试机制','正常')]
    for txt,label in cases:
        (d/'T-C__alpha.md').write_text(txt+'\n',encoding='utf-8')
        rc,el,v=run(d,'T-C')
        print(f'  [{label}] EXIT={rc} | {txt}')
