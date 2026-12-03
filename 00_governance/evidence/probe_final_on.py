# -*- coding: utf-8 -*-
"""最终算法：无窗口=单趟贪心 O(n)；有窗口=定长滑窗 O(n*limit)。"""
import random, time
from itertools import combinations
def subseq(kw, proj, max_span=None):
    m,n=len(kw),len(proj)
    if not m or m>n: return False
    if max_span is None:
        ki=0
        for ch in proj:
            if ch==kw[ki]:
                ki+=1
                if ki==m: return True
        return False
    limit=m+max_span
    for start in range(n-m+1):
        if proj[start]!=kw[0]: continue
        ki,last=1,start
        while ki<m and last-start<limit:
            nxt=proj.find(kw[ki],last+1,start+limit)
            if nxt<0: break
            last,ki=nxt,ki+1
        if ki==m and last-start<limit: return True
    return False
def brute(kw,proj,max_span=None):
    m,n=len(kw),len(proj)
    if not m or m>n: return False
    limit=(m+max_span) if max_span is not None else n+1
    for idx in combinations(range(n),m):
        if all(proj[idx[i]]==kw[i] for i in range(m)) and idx[-1]-idx[0]<limit:
            return True
    return False
random.seed(13)
alpha='轮次耗尽位置映射错AB'
bad=0
for t in range(12000):
    proj=''.join(random.choice(alpha) for _ in range(random.randint(0,12)))
    kw=''.join(random.choice('轮次耗尽映射') for _ in range(random.randint(1,4)))
    span=random.choice([None,2,4])
    g,b=subseq(kw,proj,span),brute(kw,proj,span)
    if g!=b:
        bad+=1
        if bad<6: print('MISMATCH',repr(kw),repr(proj),span,'got',g,'exp',b)
print('对拍 12000 组（kw长度>=1），不一致:',bad)
print('--- 性能 ---')
for n in (20000,100000,1000000,2000000):
    t=time.time(); g=subseq('轮次耗尽','轮'*n); e=time.time()-t
    print(f'无窗口 n={n}: time={e:.4f}s r={g}')
for n in (20000,100000,1000000):
    t=time.time(); g=subseq('位置映射错','位'*n,2); e=time.time()-t
    print(f'有窗口 n={n}: time={e:.4f}s r={g}')
