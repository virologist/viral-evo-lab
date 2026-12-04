# -*- coding: utf-8 -*-
"""主代理独立复现 A路🔴4/5 + 🟠 与 B路🟠（误伤/口径漂移面）。"""
import subprocess, sys, tempfile
from pathlib import Path
PKG=Path('/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab')
VN=PKG/'scripts'/'verify_numbers.py'
def run(src, pool='0.15\n888\n0.9441\n'):
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        (d/'a.md').write_text(src,encoding='utf-8')
        (d/'pool.csv').write_text(pool,encoding='utf-8')
        r=subprocess.run([sys.executable,str(VN),str(d/'a.md'),'--sources',str(d/'pool.csv'),'--allow-md'],
                         capture_output=True,text=True)
        return r.returncode
cases=[
 # A路🔴4/5（fail-close 误伤，池含值→应为 0）
 ('p 值[注3] 经校正后报告。','0','A🔴4 脚注括号'),
 ('NP 蛋白[注1] 为关键抗原。','0','A🔴5a 蛋白缩写+注'),
 ('NA 抑制剂[5] 有效。','0','A🔴5b NA+注'),
 # A路🟠（正字声明应走核验=5）
 ('CI值 = [0.1, 0.94]','5','A🟠6 CI值声明'),
 ('p值 = 1.00 边界。','5','A🟠7 p值=1.00'),
 ('D′值 = 0.94','5','A🟠8/B🟠1 D′值声明'),
 ('d值=0.94','5','B🟠1a d值声明'),
 ('p = +0.94','5','B🟠2a 正号p'),
 ('CI [-0.9, 0.94]','5','B🟠2b 负值CI'),
 ('D′ = -1.5','5','B🟠2c 负D′'),
 ('CI [+0.1, +0.2]','5','B🟠2d 正号CI'),
 # B路🟠1 隐身（fail-open：池外值应5却0）
 ('d值=0.94','5','B🟠1 隐身复核'),
]
bad=0
for src,want,label in cases:
    got=run(src)
    ok=got==int(want)
    if not ok: bad+=1
    print(f'  [{"OK" if ok else "BAD"}] want={want} got={got} | {label}')
print(f'\n不符: {bad}')
