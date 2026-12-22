"""Night 10, separate from the Night 9B benchmark: own fold loop, own error, own coverage, own baselines, and a future swap.
Synthetic series only; nothing here is accuracy in a real shop. Coverage is how often the day fell inside the range.
Only evaluate_and_select and MODELS come from the app. usage, from backend/: python scripts/check_forecast_night10.py . <out.json>"""
import json, sys, statistics as st, random
sys.path[:0]=[sys.argv[1]]
import numpy as np
from bi_engine import forecast_eval as fe
from scripts.benchmark_forecasts import _gen_scenario
from scripts.benchmark_night9b import SCENARIOS
rows=[]; swaps=bad=0
rng=random.Random(10)
for seed_base in (100, 500):   # 100 = the published series; 500 = series nobody has scored before
    for idx,(name,days) in enumerate(SCENARIOS):
        y=[float(v) for v in _gen_scenario(name,seed=seed_base+idx,days=days)]; n=len(y)
        for h,step in ((1,2),(7,7)):
            err={"system":[], "same_day_last_week":[], "last_day":[], "avg7":[]}; hit=tot=actual=0
            for o in range(max(7,n-56), n-h+1, step):
                past=y[:o]; truth=y[o:o+h]
                sel=fe.evaluate_and_select(np.array(past),horizon=h)
                pred=[max(0.0,float(v)) for v in fe.MODELS[sel["selected_model"]](np.array(past),h)]
                if o%4==0:  # only the future is different: the selection, the residuals and the prediction may not move
                    other=np.array(past+[rng.uniform(0,9e5) for _ in range(n-o)])[:o]
                    s2=fe.evaluate_and_select(other,horizon=h); swaps+=1
                    bad+= s2["selected_model"]!=sel["selected_model"] or list(s2.get("_residuals") or [])!=list(sel.get("_residuals") or [])
                base={"same_day_last_week":[past[o-7+(k%7)] for k in range(h)],"last_day":[past[-1]]*h,"avg7":[sum(past[-7:])/7]*h}
                for k,a in enumerate(truth):
                    err["system"].append(abs(a-pred[k])); actual+=abs(a)
                    for b in base: err[b].append(abs(a-base[b][k]))
                res=sorted(float(r) for r in (sel.get("_residuals") or []))
                if len(res)>=10:
                    radius=sorted(map(abs,res))[min(len(res), int(np.ceil((len(res)+1)*(1-2*fe.TAIL))))-1]
                    lo,hi=-radius,radius
                    for a,p in zip(truth,pred): tot+=1; hit+= max(0,p+lo)<=a<=p+hi
            mae={k:sum(v)/len(v) for k,v in err.items()}; best=min(("same_day_last_week","last_day","avg7"),key=mae.get)
            rows.append(dict(seeds=seed_base,scenario=name,h=h,n=len(err["system"]),mae=round(mae["system"],1),avg7=round(mae["avg7"],1),best=best,best_mae=round(mae[best],1),
                wape=round(100*sum(err["system"])/actual,1) if actual else None,beats_best=mae["system"]<mae[best]-1e-9,beats_avg7=mae["system"]<mae["avg7"]-1e-9,cov=round(100*hit/tot,1) if tot else None,cov_n=tot))
out=dict(tail=fe.TAIL,nominal=round(100*(1-2*fe.TAIL),1),future_swaps=swaps,future_changed_anything=bad,rows=rows)
for sb in (100,500):
    for h in (1,7):
        r=[x for x in rows if x["seeds"]==sb and x["h"]==h]; c=[x["cov"] for x in r if x["cov"] is not None]
        print(f"seeds {sb} h={h}: beats best rule {sum(x['beats_best'] for x in r)}/{len(r)}, beats 7-day avg {sum(x['beats_avg7'] for x in r)}/{len(r)}, days scored {sum(x['n'] for x in r)}, median WAPE {st.median(x['wape'] for x in r if x['wape'] is not None)}, coverage median {st.median(c)} min {min(c)} max {max(c)} of nominal {out['nominal']}")
print("future swaps",swaps,"changed",bad); json.dump(out,open(sys.argv[2],"w"),indent=1)
