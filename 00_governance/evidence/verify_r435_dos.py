# -*- coding: utf-8 -*-
"""主代理独立复现 A路🔴1-3（has_invisible_marker_gap O(n²) DoS）。"""
import subprocess, sys, tempfile, time
from pathlib import Path
PKG=Path('/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab')
VN=PKG/'scripts'/'verify_numbers.py'
def run(text, timeout=40):
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        (d/'a.md').write_text(text,encoding='utf-8')
        (d/'pool.csv').write_text('0.15\n888\n',encoding='utf-8')
        t=time.time()
        try:
            r=subprocess.run([sys.executable,str(VN),str(d/'a.md'),'--sources',str(d/'pool.csv'),'--allow-md'],
                             capture_output=True,text=True,timeout=timeout)
            return r.returncode, round(time.time()-t,2)
        except subprocess.TimeoutExpired:
            return 124, round(time.time()-t,2)
print('=== has_invisible_marker_gap DoS：`n x ` 重复（无终止符） ===')
for kb in (2,8,16,32):
    text=('n x '*((kb*1024)//4))+'\n'
    rc,el=run(text)
    print(f'  {kb:>3}KB: EXIT={rc} time={el}s')
print('=== 正字对照 ===')
rc,el=run('正常综述文本。'*5000+'\n')
print(f'  常规32KB文本: EXIT={rc} time={el}s')
# 早停对照（词在前）
rc,el=run('n=888 '+('n x '*8000))
print(f'  早停(声明在前): EXIT={rc} time={el}s')
