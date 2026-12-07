"""Porownanie R planu wybranego przez system ze srednim R po wszystkich planach optymalnych w etapie I (w1 = 3).
Uruchamiac z katalogu glownego projektu:
    python -m analiza_wrazliwosci.porownanie_R 2
    python -m analiza_wrazliwosci.porownanie_R 1
"""
import sys
from statistics import mean
klasa = sys.argv[1]
sys.argv = ["x", "--klasa", klasa]
from analiza_wrazliwosci import analiza_wag as aw
from backend.core import algorytm as A
EPS = 1e-9
STOI = None

def wszystkie_optymalne(dane, w1=3.0, w2=1.0):
    n = len(dane["stacje"]) - 1
    ok = A.zmiana_mozliwa(dane)
    st = [i for i in range(n + 1) if i in (0, n) or ok[i]]
    mi = {m["id"]: m for m in dane["miejsca"]}
    wol = {k: [all(m["wolne"][i] == "1" for i in range(st[j], st[j+1])) for j in range(len(st)-1)] for k, m in mi.items()}
    poz = {k: m.get("poz") for k, m in mi.items()}
    prev = None
    for o in range(len(st) - 1):
        stany = {k: -w2 for k, w in wol.items() if w[o]}
        stany[STOI] = 0.0
        cur = {}
        for s, g in stany.items():
            opts = []  # (F, cnt, sumR, minR, maxR)
            if prev is None:
                cur[s] = (g, 1, 0.0, 0.0, 0.0); continue
            if s in prev:
                f, c, sr, mn, mx = prev[s]; opts.append((f, c, sr, mn, mx))
            for q, (f, c, sr, mn, mx) in prev.items():
                if q == s: continue
                d = A.odleglosc(poz[q], poz[s]) if q is not STOI and s is not STOI else 0.0
                opts.append((f + w1, c, sr + c * d, mn + d, mx + d))
            if not opts: continue
            fm = min(x[0] for x in opts)
            sel = [x for x in opts if x[0] - fm <= EPS]
            cur[s] = (fm + g, sum(x[1] for x in sel), sum(x[2] for x in sel), min(x[3] for x in sel), max(x[4] for x in sel))
        prev = cur
    fm = min(v[0] for v in prev.values())
    sel = [v for v in prev.values() if v[0] - fm <= EPS]
    c = sum(x[1] for x in sel)
    return fm, c, sum(x[2] for x in sel) / c, min(x[3] for x in sel), max(x[4] for x in sel)

rows = []
for k in aw.wczytaj():
    if aw.trywialny(k["dane"]): continue
    pl = A.uloz_plan(k["dane"], w1=3.0)
    fm, c, sr, mn, mx = wszystkie_optymalne(k["dane"])
    assert abs(fm - pl["F1"]) < 1e-6, (k["meta"]["nr"], fm, pl["F1"])
    assert abs(mn - pl["R"]) < 1e-6, (k["meta"]["nr"], mn, pl["R"])
    rows.append((k["meta"]["dlugosc"], pl["S"], pl["Z"], pl["R"], sr, mx, c))
print("klasa", klasa, "kursow", len(rows))
for g in ("krótka", "średnia", "długa", "razem"):
    s = [r for r in rows if r[1] > 0 and (g == "razem" or r[0] == g)]
    if not s: continue
    # kursy, gdzie remis w F1 daje realny wybor (R rozne)
    wyb = [r for r in s if r[5] - r[3] > 1e-9]
    rs = mean(r[3] for r in s); ra = mean(r[4] for r in s)
    print(f"{g:8s} kursow={len(s):2d} R_system={rs:7.1f} R_srednia_opt={ra:7.1f} R_max_opt={mean(r[5] for r in s):7.1f} "
          f"zysk={(1-rs/ra)*100 if ra else 0:5.1f}%  kursy_z_wyborem={len(wyb)} mediana_liczby_planow_opt={sorted(r[6] for r in s)[len(s)//2]}")
s = [r for r in rows if r[1] > 0 and r[5] - r[3] > 1e-9]
print("tylko kursy z realnym wyborem:", len(s), "R_system=%.1f R_srednia_opt=%.1f zysk=%.1f%%" % (mean(r[3] for r in s), mean(r[4] for r in s), (1-mean(r[3] for r in s)/mean(r[4] for r in s))*100))