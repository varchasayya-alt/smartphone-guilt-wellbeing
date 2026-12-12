"""DISCONNECT exploration and pre-specified coefficient extraction.

Run: python analyze.py path/to/disconnect_explore.parquet
Dependencies: Python 3.12, duckdb, pandas, numpy, scipy, statsmodels.
Reads one explicitly supplied local Parquet file. Prints aggregate statistics only.
Use --core for the estimates specified in the lock, without exploratory diagnostics.
This script never searches directories for data or writes the prediction lock.
"""
import argparse
from pathlib import Path
import hashlib
import duckdb
import numpy as np
import pandas as pd
import scipy
from scipy.stats import norm
import statsmodels.api as sm

def prepare(path, verbose):
    # Passing bytes as a file-like object prevents glob expansion or remote reads.
    import io
    buf = Path(path).read_bytes()
    print("Data sha256", hashlib.sha256(buf).hexdigest())
    db = duckdb.connect(config={"threads": 1})
    data = db.read_parquet(io.BytesIO(buf)).project("""
      guilt_release__ppcode as pid, cast(guilt_release__day as integer) as d,
      cast(guilt_release__beep as integer) as b,
      pressure_release__questionListName as form,
      pressure_release__timeStampStart_offset as stamp,
      try_cast(guilt_release__wellbeing_daily as double) as Y,
      try_cast(guilt_release__guilt as double) as G,
      try_cast(pressure_release__rushed_recoded as double) as R,
      nullif(trim(pressure_release__activity_1_imageChoice_index),'') as act,
      pressure_release__activity_11 as L,
      guilt_release__activity_1_imageChoice_string as label
    """).df()
    db.close()
    assert data.pid.notna().all() and data.d.notna().all()
    assert not data.duplicated(["pid","d","b"]).any()
    data = data.sort_values(["pid","d","b"]).reset_index(drop=True)
    for c in ("G","R","Y"):
        data.loc[~data[c].isin(range(1,8)),c] = np.nan
    data["weekend"] = (data.stamp.dt.day_of_week >= 5).astype(int)
    evening = data.form.eq("ON/OFF AVOND")
    complete = data[["G","R","act"]].notna().all(axis=1) & data.L.isin([0,1])
    eve = data.loc[evening & data.Y.notna()].copy()
    assert not eve.duplicated(["pid","d"]).any()
    assert data.loc[complete,"L"].eq(data.loc[complete,"act"].str.contains(r"(?:^|,)11(?:,|$)").astype(int)).all()
    e = data.loc[evening & data.Y.notna() & complete].copy()
    leisure = e[e.L == 1].copy()
    other = e[e.L == 0].copy()
    # Attach an evening time to earlier prompts only. Attach Y after aggregation.
    key = ["pid","d"]
    before = data[complete & ~evening & data.L.eq(1)].merge(
        eve[key+["stamp"]].rename(columns={"stamp":"evening_time"}), on=key, validate="m:1")
    before = before[before.stamp < before.evening_time]
    prior = before.groupby(key,as_index=False).agg(G=("G","mean"),R=("R","mean"),n=("b","size"))
    prior = prior.merge(eve[key+["Y","weekend"]],on=key,validate="1:1")
    if verbose:
        print("Rows, people, study days, outcomes, outcomes outside AVOND, AVOND with b!=6",
              len(data), data.pid.nunique(), sorted(data.d.unique().tolist()), data.Y.count(),
              data.loc[~evening,"Y"].count(), len(eve[eve.b != 6]))
        print("Leisure label disagreements", (data.label.fillna("").str.contains("Vrije tijd & ontspanning") != data.L.eq(1)).sum())
        print("Evening missing G/R/act", eve[["G","R","act"]].isna().sum().to_dict(),
              "day 15",len(eve[eve.d==15]),"prior beeps",len(before))
        print("Both contexts", (e.groupby("pid").L.nunique()==2).sum())
        for n,x in [("All evening",eve),("Complete",e),("Leisure",leisure),("Other",other),("Earlier",prior)]:
            print(n, len(x),x.pid.nunique(),"vary G/R", (x.groupby("pid")[["G","R"]].nunique()>1).sum().to_dict(),
                  "means", x[["G","R","Y"]].mean().round(5).to_dict(),
                  "at G=1",x.G.eq(1).sum(),"median n",x.groupby("pid").size().median())
    return leisure,other,e,prior

def center(x, pooled=False):
    z = x.copy()
    key = ["pid","L"] if pooled else ["pid"]
    for name in ["G","R"]:
        z["m"+name] = z.groupby(key)[name].transform("mean")
        z[name.lower()] = z[name]-z["m"+name]
    z["p"] = z.g*z.r
    z["mP"] = z.groupby(key).p.transform("mean")
    z["h"] = z.p-z.mP
    return z


def mixed(z, fixed, name, terms, slope=False):
    # statsmodels parameterizes intercepts and slopes on their original units.
    X = sm.add_constant(z[fixed].astype(float),has_constant="add")
    model = sm.MixedLM(z.Y, X, groups=z.pid, exog_re=X[["const","g"]] if slope else None)
    fit = model.fit(reml=True, method="powell", maxiter=2000, disp=False)
    if not fit.converged or not np.isfinite(fit.fe_params).all():
        raise ValueError(f"{name} failed to converge")
    print(f"\n{name}  n={len(z)}  participants={z.pid.nunique()}  residual={fit.scale:.6f}  random={fit.cov_re.to_numpy().round(6).tolist()}")
    for term in terms:
        w = pd.Series(0.,index=X.columns)
        w[term.split("+")] = 1.
        beta = float(w @ fit.fe_params)
        se = float(np.sqrt(w @ fit.cov_params().loc[X.columns,X.columns] @ w))
        print(f"{term:>10} b={beta: .7f} SE={se:.6f} Wald95%=[{beta-1.959964*se: .6f}, {beta+1.959964*se: .6f}] p={2*norm.sf(abs(beta/se)):.6g}")
    return fit

def pooled(z, interaction):
    x = center(z,pooled=True)
    bases = ["mG","mR","g","r"]+(["mP","h"] if interaction else [])
    for v in bases:
        x["L"+v] = x.L*x[v]
    terms = ["g","g+Lg","Lg","r","r+Lr","Lr"]+(["h","h+Lh","Lh"] if interaction else [])
    return mixed(x, ["L"]+bases+["L"+v for v in bases], "CX" if interaction else "C", terms)


def all_evenings(e):
    u = center(e)
    u["mL"] = u.groupby("pid").L.transform("mean")
    u["l"] = u.L-u.mL
    for v in ["g","r"]:
        u["mL"+v]=(u.L*u[v]).groupby(u.pid).transform("mean")
        u["wL"+v]=u.L*u[v]-u["mL"+v]
    return u

def group_stats(z, cols, people):
    # Sufficient statistics per participant for slopes whose regressors sum
    # to zero within each participant (and context for the C and CX models).
    X = z[cols].to_numpy(float)
    y = z.Y.to_numpy(float)
    counts = np.zeros((len(people),X.shape[1],X.shape[1]+1))
    k = people.get_indexer(z.pid)
    assert min(k)>=0 and np.max(np.abs(z.groupby("pid")[cols].sum().to_numpy())) < 1e-9
    np.add.at(counts,k,X[:,:,None]*np.column_stack((X,y))[:,None,:])
    return counts

def solve(stats, weights):
    q = weights @ stats.reshape(len(stats),-1)
    q = q.reshape(-1,*stats.shape[1:])
    return np.linalg.solve(q[:,:,:-1],q[:,:,[-1]])[:,:,0]

def bootstrap(l,o,e,a, n=10000, seed=20261212, verify=None):
    # For Gaussian random-intercept models, V_i^-1 X_i = X_i / sigma^2
    # for centered columns X_i. All other fixed effects are constant over
    # each centering unit. The within slopes from these cross-products are
    # therefore exactly the REML fit's fixed slopes for every resample.
    rng = np.random.default_rng(seed)
    print("\nParticipant bootstrap, draws =",n,"seed =",seed)
    summaries = {}
    for name,z in [("E",e),("A",a),("L",l),("O",o),("Sole",l[l.act.eq("11")]),
                   ("D14",l[l.d.le(14)]),("B6",l[l.b.eq(6)])]:
        people = pd.Index(sorted(z.pid.unique()))
        m = len(people)
        w = np.vstack((np.ones(m),rng.multinomial(m,np.full(m,1/m),size=n)))
        def estimate(frame,cols):
            return solve(group_stats(frame,cols,people),w)
        if name=="E":
            v = all_evenings(e)
            base = estimate(v,["g","r","l"])
            alt = estimate(v,["g","r","l","wLg","wLr"])
            dl = estimate(center(l),["g","r","h"])
            do = estimate(center(o),["g","r","h"])
            al = estimate(center(l),["g","r"])
            ao = estimate(center(o),["g","r"])
            results={"delta_g":al[:,0]-ao[:,0],"delta_r":al[:,1]-ao[:,1],
                     "delta_h":dl[:,2]-do[:,2],"L_main":base[:,2],"alt_delta_g":alt[:,3]}
        else:
            u = center(z)
            b = estimate(u,["g","r"])
            results={"g":b[:,0],"r":b[:,1]}
            if name in ["L","O","A"]:
                f = estimate(u,["g","r","h"])
                results.update({"g_at_mean":f[:,0],"h":f[:,2],
                                "g_r_minus1":f[:,0]-f[:,2],"g_r_plus1":f[:,0]+f[:,2]})
            if name=="L":
                results["g_only"]=estimate(u,["g"])[:,0]
        for key, x in results.items():
            label = name+"."+key
            if verify and label in verify:
                np.testing.assert_allclose(x[0],verify[label],atol=1e-7,rtol=0)
            se = np.std(x[1:],ddof=1)
            lo,hi = np.quantile(x[1:],[.025,.975])
            print(f"{label:<17} {x[0]: .7f}   bootSE={se:.6f}  95% [{lo: .6f}, {hi: .6f}]")
            summaries[label]=(float(x[0]),float(se),float(lo),float(hi))
    return summaries

def within_fit(l):
    u = center(l)
    y = u.Y - u.groupby("pid").Y.transform("mean")
    def sse(cols):
        X = u[cols].to_numpy()
        return np.sum((y-X@np.linalg.lstsq(X,y,rcond=None)[0])**2)
    n0,n1,n2 = y@y,sse(["r"]),sse(["r","g"])
    print("Within correlation",u.g.corr(u.r),"R2 rushed",1-n1/n0,"R2 both",1-n2/n0,
          "increment",(n1-n2)/n0,"partial R2",1-n2/n1)


def main(path,core):
    print("Versions", "statsmodels",sm.__version__, "pandas",pd.__version__,
          "numpy",np.__version__,"scipy",scipy.__version__,"duckdb",duckdb.__version__)
    l,o,e,a = prepare(path,not core)
    base = ["mG","mR","g","r"]
    mod = base + ["mP","h"]
    main = mixed(center(l),base,"L",["g","r"])
    interaction = mixed(center(l),mod,"LX",["g","r","h"])
    contrast = pooled(e,False)
    early = mixed(center(a),base,"A",["g","r"])
    check = {"L.g":main.fe_params.g,"L.r":main.fe_params.r,"L.h":interaction.fe_params.h,
             "E.delta_g":contrast.fe_params.Lg,"A.g":early.fe_params.g}
    print("\nCoefficients in lock order (no scoring on exploration data)")
    for k,(label,value) in enumerate(check.items(),1):
        print(f"P{k}  {label:10}  {value:.15g}")
    if core:
        return
    cx = pooled(e,True)
    check["E.delta_h"] = cx.fe_params.Lh
    check["O.h"] = cx.fe_params.h
    check["O.g"] = contrast.fe_params.g
    check["A.h"] = mixed(center(a),mod,"AX",["g","r","h"]).fe_params.h
    check["L.g_only"] = mixed(center(l),["mG","g"],"Leisure guilt only",["g"]).fe_params.g
    u = all_evenings(e)
    check["E.L_main"] = mixed(u,base+["mL","l"],"Leisure level",["l"]).fe_params.l
    alt = mixed(u,base+["mL","l","wLg","wLr","mLg","mLr"],"Across-evening centering",["wLg"]).fe_params
    check["E.alt_delta_g"] = alt.wLg
    for name,subset in [("Sole",l[l.act.eq("11")]),("D14",l[l.d.le(14)]),("B6",l[l.b.eq(6)])]:
        check[name+".g"] = mixed(center(subset),base,name,["g","r"]).fe_params.g
    mixed(center(l),base+["d","weekend"],"Study day plus weekend",["g"])
    mixed(center(l),base,"Correlated random guilt slope",["g","r"],slope=True)
    within_fit(l)
    res=bootstrap(l,o,e,a,verify=check)
    print("Verified mixed-model coefficients against centered least squares.")
    print("Exploration forecast calculations (estimate, untrimmed rounded band):")
    for key in ("L.g","L.r","L.h","E.delta_g","A.g"):
        x,se,_,_ = res[key]
        print(key,round(x,3),[round(x-3*se,2),round(x+3*se,2)])

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path",type=Path)
    ap.add_argument("--core",action="store_true",help="Fit only the four models used for the five target coefficients.")
    args = ap.parse_args()
    main(args.path,args.core)
