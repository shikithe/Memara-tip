"""Read-only MemaraSix form_v1. python3 memarasix_form_v1.py input.json
Input: kickoff (ISO with zone), home_base, away_base (baseline lambdas),
HA, HD, AA, AD (home/away attack/defence, last five newest first).
Each row: date (ISO kickoff), id, source, x (team xG for attack or
xGA for defence), opp (opponent pre-match xGA or xG respectively),
avg (corresponding league mean), lineup (similarity to today's unit),
style, venue, tactics (similarity 0..1), optional context (0..1).
Use consistent non-penalty xG in rows and comparisons. Never input
post-target information. Missing entries may be null. Outputs probabilities 0..1.
"""
import json, sys, math
from datetime import datetime


def number(v, low=0, high=10):
    if type(v) not in (float, int) or not low <= v <= high:
        raise ValueError("input outside range")
    return v


def instant(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("missing zone")
    return t


def unit(rows, kickoff):
    seen, trace, omitted = set(), [], []
    prev = kickoff
    for i, r in enumerate(rows[:5]):
        if not r or any(r.get(k) is None for k in
                        "id date source x opp avg lineup style venue tactics".split()):
            omitted.append(i)
            continue
        t = instant(r["date"])
        if t >= prev or r["id"] in seen or not r["source"]:
            raise ValueError("future, unordered, duplicate or unsourced match")
        prev = t
        seen.add(r["id"])
        ratio = number(r["avg"], .01) / number(r["opp"], .01)
        strength = max(.5, min(1.5, ratio))
        similarity = [number(r[k], 0, 1) for k in ("lineup","style","venue","tactics")]
        w = (.30*strength + sum(a*b for a,b in zip((.30,.15,.10,.10),similarity))
             + .05*(1-i/4)) * number(r.get("context", 1), 0, 1)
        # Strength affects weight once. Centre against expected opponent rate
        # using weighted mean so a strong schedule alone cannot depress form.
        trace.append(dict(id=r["id"], weight=w, delta=number(r["x"])-r["opp"]))
    total = sum(v["weight"] for v in trace)
    delta = (sum(v["weight"]*v["delta"] for v in trace)/total
             if total and sum(v["weight"]>0 for v in trace)>=3 else None)
    return dict(delta=delta, trace=trace, omitted=omitted)


def markets(h,a):
    s=h+a
    return {"2+":1-math.exp(-s)*(1+s), "3+":1-math.exp(-s)*(1+s+s*s/2),
            "GG":(1-math.exp(-h))*(1-math.exp(-a))}


def predict(d):
    t=instant(d["kickoff"])
    parts={k:unit(d.get(k,[]),t) for k in ("HA","HD","AA","AD")}
    h,a=[number(d[k]) for k in ("home_base","away_base")]
    out=dict(parts=parts, baseline=markets(h,a), status="insufficient")
    if any(v["delta"] is None for v in parts.values()):
        return out
    def blend(base,attack,defence):
        recent=max(0,d["league_mean"]+(parts[attack]["delta"]+parts[defence]["delta"])/2)
        return .6*base+.4*recent
    number(d["league_mean"],.01)  # league goals per team per match
    x,y=blend(h,"HA","AD"),blend(a,"AA","HD")
    return dict(out,status="shadow",lambdas=[x,y],form=markets(x,y))


def test():
    def row(i,opp=1.4,lineup=1):
        return dict(id=i,date=f"2026-01-{10-i:02d}T12:00Z",source="synthetic",
                    x=1.4,opp=opp,avg=1.4,lineup=lineup,style=1,venue=1,tactics=1)
    rows=[row(i) for i in range(5)]
    d=dict(kickoff="2026-01-11T12:00Z",home_base=1.4,away_base=1.4,league_mean=1.4,
           HA=rows.copy(),HD=rows,AA=rows,AD=rows)
    p=predict(d)
    assert p["form"]==p["baseline"]
    d["HA"][0]=row(0,1.6)
    d["HA"][4]=row(4,.9)
    def weights():
        tr=predict(d)["parts"]["HA"]["trace"]
        return tr[4]["weight"],tr[0]["weight"]
    strong,weak=weights()
    assert strong>weak and predict(d)["form"]["3+"]>p["form"]["3+"]
    d["HA"][4]=row(4,.9,.1)
    reduced,_=weights()
    assert reduced<weak
    assert predict(dict(d,HD=rows[:2]))["status"]=="insufficient"
    for bad in [rows[:1]*5,[dict(row(0),date=d["kickoff"])], [row(0,lineup=2)]]:
        try:
            predict(dict(d,HA=bad))
        except ValueError:
            continue
        raise AssertionError("invalid row accepted")
    assert math.isclose(markets(1,2)["3+"],1-8.5*math.exp(-3))
    assert markets(0,0)=={"2+":0,"3+":0,"GG":0}
    print("PASS synthetic",strong,weak,reduced)


if __name__=="__main__":
    if sys.argv[1]=="--test":
        test()
    else:
        with open(sys.argv[1],encoding="utf8") as f:
            print(json.dumps(predict(json.load(f)),allow_nan=False))
