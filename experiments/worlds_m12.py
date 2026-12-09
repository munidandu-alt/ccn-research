"""Generator-only worlds; learners receive integer triples, never tables."""
import random
WORLDS=("D4","C8","Q8","Z2^3","S","R")
PAIRS=tuple((a,b) for a in range(8) for b in range(8))
REGIMES=(4,8,16,24,32,48,56,64)

def world(kind,seed):
    rng=random.Random(seed)
    def q(a,b):
        i,j=a%4,b%4
        sign=(a//4)^(b//4)
        if i==0: k=j
        elif j==0: k=i
        elif i==j: k=0; sign^=1
        else:
            k=6-i-j
            sign^=int((i,j) not in ((1,2),(2,3),(3,1)))
        return k+4*sign
    ops={"D4":lambda a,b: (a%4+(-1 if a//4 else 1)*(b%4))%4+4*((a//4)^(b//4)),
         "C8":lambda a,b:(a+b)%8,"Q8":q,"Z2^3":lambda a,b:a^b,
         "S":min}
    if kind=="R":
        while True:
            t=[[rng.randrange(8) for b in range(8)] for a in range(8)]
            if any(t[t[a][b]][c]!=t[a][t[b][c]] for a in range(8) for b in range(8) for c in range(8)): break
    else: t=[[ops[kind](a,b) for b in range(8)] for a in range(8)]
    p=list(range(8)); rng.shuffle(p)
    out={}
    for a,b in PAIRS: out[p[a],p[b]]=p[t[a][b]]
    return out

def split(table,seed,count):
    if count not in REGIMES: raise ValueError("Invalid regime")
    pairs=list(PAIRS); random.Random(seed).shuffle(pairs)
    return [(*k,table[k]) for k in pairs[:count]], [(*k,table[k]) for k in pairs[count:]]

def observations(rows,seed,repeats=16,noise=0.):
    rng=random.Random(seed)
    data=list(rows)*repeats; rng.shuffle(data)
    for i in rng.sample(range(len(data)),round(len(data)*noise)):
        a,b,c=data[i]; data[i]=(a,b,(c+rng.randrange(1,8))%8)
    return data
