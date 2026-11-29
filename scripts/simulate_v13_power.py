"""Power simulation for the v0.13 delivery-injection design draft. No model/API call.

Primary outcome per society: designated recipients (k=3) who reuse within the window.
Beta-binomial clustering within society; block-paired T-C difference; exact
sign-flip permutation test, two-sided 0.05.

    python3 scripts/simulate_v13_power.py
"""
import random, itertools
random.seed(13)
def society(p, icc, k=3):
    # beta-binomial: society-level propensity
    if p<=0: return 0
    a=p*(1-icc)/icc; b=(1-p)*(1-icc)/icc
    q=random.betavariate(a,b)
    return sum(random.random()<q for _ in range(k))
def signflip_p(diffs, sims=2000):
    obs=abs(sum(diffs)); nz=[d for d in diffs if d]
    if not nz: return 1.0
    if len(nz)<=14:
        cnt=tot=0
        for signs in itertools.product([1,-1],repeat=len(nz)):
            tot+=1; cnt+= abs(sum(s*d for s,d in zip(signs,nz)))>=obs-1e-9
        return cnt/tot
    cnt=sum(abs(sum(d*random.choice((1,-1)) for d in nz))>=obs-1e-9 for _ in range(sims))
    return (cnt+1)/(sims+1)
def power(n, pT, pC=0.03, icc=0.3, reps=400):
    hits=0
    for _ in range(reps):
        diffs=[society(pT,icc)-society(pC,icc) for _ in range(n)]
        hits+= signflip_p(diffs)<0.05
    return hits/reps
print('blocks', [12,16,20,24])
for pT in [0.15,0.25,0.35,0.45]:
    print(pT, [round(power(n,pT),2) for n in [12,16,20,24]])
