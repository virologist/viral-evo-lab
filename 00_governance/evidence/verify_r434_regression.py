# -*- coding: utf-8 -*-
"""主代理独立复现 A 路 4🔴+2🟠：R4.33 豁免分支是否制造 fail-open。
判据：伪造声明（池中无值）必须 EXIT=3（fail-closed）；EXIT=0 且 checked=0 即 fail-open。
"""
import subprocess, sys, tempfile
from pathlib import Path
PKG=Path('/Users/biodog/.workbuddy/plugins/marketplaces/my-experts/plugins/viral-evo-lab')
VN=PKG/'scripts'/'verify_numbers.py'
def run(src, pool='0.15\n0.25\n'):
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        (d/'a.md').write_text(src,encoding='utf-8')
        (d/'pool.csv').write_text(pool,encoding='utf-8')
        r=subprocess.run([sys.executable,str(VN),str(d/'a.md'),'--sources',str(d/'pool.csv'),'--allow-md'],
                         capture_output=True,text=True)
        return r.returncode
cases=[
 ('CI ⬰[0.1, 0.94]\n','🔴1 CI括号隔断失效',3),
 ('摘要"p量=0,111"引述。\n','🔴2 引号豁免放行伪造',3),
 ('环比5p量=0,111异常。\n','🔴3 词边界豁免放行伪造',3),
 ('样本n值=999例伪造。\n','🔴4 值豁免波及n声明(提取接住→池外5)',5),
 ('p值=0,111\n','🟠1 p声明+n式千分位值(非法格式拦3)',3),
 ('环比5p=0.94\n','🟠2 前缀数字p声明(提取接住→池外5)',5),
]
bad=0
for src,label,want in cases:
    got=run(src)
    ok = got==want
    if not ok: bad+=1
    print(f'  [{"OK" if ok else "BAD"}] want={want} got={got} | {label}')
    if not ok and want==3 and got==0:
        print('        → 🔴 fail-open 坐实')
# 正字对照（必须保持）
print('--- 正字对照（须保持 0/3）---')
for src,label,want in [
    ('H5Nx 糖基化位点演化前沿 2024-2026\n','品系名正字',0),
    ('NP 蛋白与 NA 抑制剂综述\n','蛋白缩写正字',0),
    ('p 值小于 0.05\n','无终止符统计描述',0),
    ('n = 888\n','合法声明(池无)',5),
    ('CI [0.1, 0.2]\n','合法区间(池无)',5),
]:
    got=run(src)
    ok=got==want
    if not ok: bad+=1
    print(f'  [{"OK" if ok else "BAD"}] want={want} got={got} | {label}')
print(f'\n不符合预期: {bad}')
