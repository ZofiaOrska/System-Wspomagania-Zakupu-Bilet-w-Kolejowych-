"""Ukladanie planu z ZEBRANYCH danych: dokladne programowanie dynamiczne (podrozdzial 3.3 pracy).

Odcinki: stacje, na ktorych nie mozna jednoczesnie wsiasc i wysiasc, sa odrzucane przed rozwiazaniem modelu
(stacje poczatkowa i koncowa przejazdu zawsze zostaja), a sasiednie odcinki rozkladowe laczone w jeden.
Miejsce jest wolne na takim odcinku, gdy jest wolne na wszystkich odcinkach rozkladowych, z ktorych sie sklada.

Stan na odcinku = konkretne miejsce (wolne na odcinku) albo STOI (bilet bez gwarancji miejsca).
Etap I:  F1 = w1 * Z - w2 * S  -> minimalizacja,
    Z = liczba zmian stanu (miejsce -> inne miejsce, miejsce -> stanie, stanie -> miejsce),
    S = liczba odcinkow przejechanych na miejscu siedzacym.
    w1 = waga zmiany miejsca, w2 = waga odcinka z miejscem (jedna zmiana jest warta w1/w2 odcinkow z miejscem).
Etap II: R = suma odleglosci delta miedzy kolejnymi miejscami przy zmianach (zmiany z udzialem stania nie licza sie)
    -> minimalizacja ssposrod planow optymalnych w etapie I.
Oba etapy realizuje jedno przejscie DP: wartoscia stanu jest para (F1, R) porownywana leksykograficznie.
Remis obu kryteriow rozstrzyga preferencja miejsca siedzacego."""

W1, W2 = 3.0, 1.0            # w1 - waga zmiany miejsca, w2 - waga odcinka z miejscem siedzacym
STOI = None
_EPS = 1e-9


def zmiana_mozliwa(dane):
    """Lista bool po stacjach: czy na stacji wolno zmienic miejsce (wsiadanie i wysiadanie dozwolone).
    Bierze 'zmiana_mozliwa' z danych albo, gdy jej nie ma, flagi wsiadanie/wysiadanie ze slownikow stacji."""
    z = dane.get("zmiana_mozliwa")
    if z is None:
        z = [s.get("wsiadanie", True) and s.get("wysiadanie", True) if isinstance(s, dict) else True
             for s in dane["stacje"]]
    return z


def odleglosc(a, b):
    """delta_jk: odleglosc (po osi skladu + w poprzek) miedzy miejscami; brak wspolrzednych -> 0."""
    if not a or not b:
        return 0.0
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _mniejsze(a, b):
    """Porzadek leksykograficzny pary (F1, R) z tolerancja na bledy zmiennoprzecinkowe."""
    if abs(a[0] - b[0]) > _EPS:
        return a[0] < b[0]
    return a[1] < b[1] - _EPS


def uloz_plan(dane, od=0, do=None, w1=W1, w2=W2):
    """dane: {"stacje", "zmiana_mozliwa", "miejsca": [{id, wagon, nr, wolne, poz?, klasa?}]}.
    Zwraca {"odcinki": [{od, do, miejsce, wagon, nr, klasa}], "Z", "S", "R", "F1", ...}; 'miejsce' None = stoi.
    od/do to indeksy stacji (domyslnie cala trasa); indeksy w wyniku odnosza sie do pelnej listy stacji."""
    n = len(dane["stacje"]) - 1
    do = n if do is None else do
    zmiana_ok = zmiana_mozliwa(dane)
    stacje = [i for i in range(od, do + 1) if i in (od, do) or zmiana_ok[i]]      # stacje wchodzace do modelu
    miejsca = {m["id"]: m for m in dane["miejsca"]}
    wolne = {mid: [all(m["wolne"][i] == "1" for i in range(stacje[k], stacje[k + 1]))
                   for k in range(len(stacje) - 1)] for mid, m in miejsca.items()}
    poz = {mid: m.get("poz") for mid, m in miejsca.items()}

    dp, skad = [], []              # dp[o][stan] = (F1, R) najlepszego planu czesciowego konczacego sie stanem na odcinku o
    for o in range(len(stacje) - 1):
        stany = {mid: -w2 for mid, w in wolne.items() if w[o]}
        stany[STOI] = 0.0
        if not dp:
            dp.append({s: (g, 0.0) for s, g in stany.items()})
            skad.append({s: None for s in stany})
            continue
        poprz = dp[-1]
        fmin = min(v[0] for v in poprz.values())
        najlepsze = [q for q, v in poprz.items() if v[0] - fmin <= _EPS]            # kandydaci do zmiany
        teraz, z_kad = {}, {}
        for s, g in stany.items():
            wybor, od_kogo = None, None
            if s in poprz:                                                             # zostajemy w tym samym stanie
                wybor, od_kogo = poprz[s], s
            for q in najlepsze:                                                        # zmiana stanu q -> s
                if q == s:
                    continue
                c = (poprz[q][0] + w1, poprz[q][1] + (odleglosc(poz[q], poz[s]) if q is not STOI and s is not STOI else 0.0))
                if wybor is None or _mniejsze(c, wybor):
                    wybor, od_kogo = c, q
            if wybor is None:
                continue
            teraz[s], z_kad[s] = (wybor[0] + g, wybor[1]), od_kogo
        dp.append(teraz)
        skad.append(z_kad)

    # najlepszy stan koncowy; remis -> miejsce siedzace, potem mniejszy identyfikator
    stan = None
    for s, v in dp[-1].items():
        if stan is None:
            stan = s
            continue
        w = dp[-1][stan]
        if _mniejsze(v, w) or (not _mniejsze(w, v) and ((stan is STOI and s is not STOI) or
                                                       (stan is not STOI and s is not STOI and str(s) < str(stan)))):
            stan = s
    F1, R = dp[-1][stan]
    wybor = []
    for z_kad in reversed(skad):
        wybor.append(stan)
        stan = z_kad[stan]
    wybor.reverse()

    odcinki = []
    for o, s in enumerate(wybor):
        if odcinki and odcinki[-1]["miejsce"] == s:
            odcinki[-1]["do"] = stacje[o + 1]
        else:
            m = miejsca.get(s)
            odcinki.append({"od": stacje[o], "do": stacje[o + 1], "miejsce": s, "wagon": m["wagon"] if m else None,
                            "nr": m["nr"] if m else None, "klasa": m.get("klasa") if m else None})
    S = sum(1 for s in wybor if s is not STOI)
    Z = len(odcinki) - 1
    return {"odcinki": odcinki, "Z": Z, "S": S, "R": round(R, 2), "F1": F1, "F": F1,
            "x1": S, "x2": Z, "dlugosc": len(stacje) - 1}
