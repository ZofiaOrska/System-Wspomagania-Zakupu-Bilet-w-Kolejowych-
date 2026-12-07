"""Scenariusz aplikacji (bez Flaska): co po kolei robimy z zapytaniem uzytkownika.

  1. lista pociagow                         -> szukaj_polaczen
  2. trasa i sklad wybranego pociagu        -> trasa (z cache)
  3. jedno miejsce na CALEJ trasie          -> miejsce_w_wagonie (wagon po wagonie, konczymy na pierwszym)
  4. gdy brak: zbieranie danych w tle       -> uruchom_plan / status_planu (odcinki x wagony + sklad)
  5. uklad planu z kilku miejsc             -> core.algorytm (DP)
  6. na zadanie: czy bilet stojacy sie da   -> weryfikuj_stanie

Pociag jest opisany krotka p = (kategoria, numer, nazwa_od, nazwa_do, odjazd 'rrrr-mm-ddTgg:mm')."""
import json
import os
import threading
import time
import uuid
from datetime import datetime

import config
from backend.core import algorytm, filtry
from backend.pkp import PKPError, klient, parsery
from backend.pkp.sesja_goscia import SesjaGoscia

with open(config.PLIK_STACJE, encoding="utf-8") as f:
    STACJE = json.load(f)                                   # {"nazwa": {"kod": ..., "eva": ..., "grm": ...}}
STACJE_PO_EVA = {v["eva"]: v for v in STACJE.values()}      # stacje laczymy po eva, nie po nazwie


class Przerwano(Exception):
    pass


# ------------------------------- 1. lista pociagow -------------------------------
def szukaj_polaczen(od, do, data, godzina):
    return klient.szukaj_polaczen(STACJE[od], STACJE[do], data, godzina)


# ------------------------------- 2. trasa i sklad -------------------------------
_cache_trasy = {}                 # odswiezenie strony pociagu nie wysyla nowych zapytan do PKP
_cache_skladu = {}


def trasa_stacje(p):
    """Sama trasa: stacje z godzinami. Bez skladu, wiec wraca od razu. Wynik trzymamy CACHE_S sekund."""
    wpis = _cache_trasy.get(p)
    if wpis and time.time() - wpis[0] < config.CACHE_S:
        return wpis[1]
    kategoria, numer, od, do, odjazd = p
    stacje_trasy, dt_od, dt_do = klient.pobierz_trase(kategoria, numer, STACJE[od], STACJE[do], odjazd)
    odp = {
        "stacje": stacje_trasy, "d": parsery.znacznik(dt_od), "a": parsery.znacznik(dt_do),
        "odjazd": dt_od.strftime("%H:%M"), "przyjazd": dt_do.strftime("%H:%M"),
        "data": dt_od.strftime("%Y-%m-%d"),
        "bilet": klient.link_do_biletu(STACJE[od], STACJE[do], odjazd),
    }
    _cache_trasy[p] = (time.time(), odp)
    return odp


def sklad(p):
    """Wagony pociagu i opcje formularza. Wynik trzymamy CACHE_S sekund."""
    wpis = _cache_skladu.get(p)
    if wpis and time.time() - wpis[0] < config.CACHE_S:
        return wpis[1]
    kategoria, numer, od, do, _ = p
    tr = trasa_stacje(p)
    wagony = klient.pobierz_sklad(kategoria, numer, STACJE[od], STACJE[do], tr["d"], tr["a"], przerwa=False)
    odp = {"wagony": wagony, "opcje": filtry.opcje_skladu(wagony)}
    _cache_skladu[p] = (time.time(), odp)
    return odp


def trasa(p):
    """Trasa razem ze skladem (potrzebna zbieraniu danych)."""
    return {**trasa_stacje(p), **sklad(p)}


# ------------------------------- 3. jedno miejsce na calej trasie -------------------------------
def miejsce_w_wagonie(p, wagon, schemat, d, a, klasy):
    """Pierwsze wolne miejsce (slownik z parsuj_svg) w wagonie na calej trasie albo None."""
    kategoria, numer, od, do, _ = p
    lista = klient.pobierz_miejsca_wagonu(kategoria, numer, wagon, schemat, d, a, STACJE[od], STACJE[do])
    return filtry.pierwsze_pasujace(lista or [], klasy)


def cena_przejazdu(p, klasa, od=None, do=None, odjazd=None):
    """Cena (grosze) biletu na przejazd od -> do (domyslnie caly przejazd pociagu p) albo None."""
    kategoria, numer, o, d, odj = p
    return klient.cena_przejazdu(kategoria, numer, STACJE[od or o], STACJE[do or d], odjazd or odj, klasa)


# ------------------------------- 4. zbieranie danych kursu -------------------------------
def _znacznik(iso):
    return parsery.znacznik(datetime.fromisoformat(iso))

def _scal_kolejnosc(kolejnosc, nowa):
    """Wstawia do wspólnej kolejności wagony, których jeszcze w niej nie ma, w miejscu zgodnym z ich
    sąsiadami z danego odcinka (kolejność z jednego odcinka jest fizyczną kolejnością w składzie)."""
    for i, w in enumerate(nowa):
        if w in kolejnosc:
            continue
        poprzedni = next((x for x in reversed(nowa[:i]) if x in kolejnosc), None)
        if poprzedni is not None:
            kolejnosc.insert(kolejnosc.index(poprzedni) + 1, w)
            continue
        nastepny = next((x for x in nowa[i + 1:] if x in kolejnosc), None)
        if nastepny is not None:
            kolejnosc.insert(kolejnosc.index(nastepny), w)
        else:
            kolejnosc.append(w)


def zbierz_dane(p, stacje_trasy, opcje, postep=None, anuluj=None):
    """Dla kazdego odcinka miedzy SASIEDNIMI stacjami pytamy o sklad i o miejsca kazdego wagonu.
    Miejsce wolne na A->C = wolne na wszystkich odcinkach pomiedzy, wiec odcinki elementarne wystarczaja.
    Zwraca {"stacje": [...], "miejsca": [{id, wagon, nr, klasa, wolne}], "zapytania": n}.
    wolne = lancuch znakow, jeden na odcinek: '1' wolne, '0' zajete, '-' wagonu nie ma."""
    kategoria, numer = p[0], p[1]
    n_pelne = len(stacje_trasy) - 1
    # zapytania dotycza odcinkow miedzy stacjami, na ktorych cos sie dzieje (wsiadanie lub wysiadanie);
    # stacje bez obu (np. techniczne) sa tylko wyswietlane, a ich odcinki dziedzicza dane z odcinka obejmujacego
    aktywne = [i for i, s in enumerate(stacje_trasy) if s["wsiadanie"] or s["wysiadanie"] or i in (0, n_pelne)]
    n = len(aktywne) - 1
    brak = [stacje_trasy[i]["nazwa"] for i in aktywne if stacje_trasy[i]["eva"] not in STACJE_PO_EVA]
    if brak:
        raise ValueError("Brak kodow PKP dla stacji: " + ", ".join(brak))

    miejsca, zapytania, szacunek = {}, [0], [0]

    def licz():
        zapytania[0] += 1
        if postep:
            postep(zapytania[0], max(zapytania[0], szacunek[0]))

    kolejnosc = []                                    # kolejnosc wagonow w skladzie (do odleglosci miedzy miejscami)
    for k in range(n):
        if anuluj and anuluj():
            raise Przerwano()
        i, j = aktywne[k], aktywne[k + 1]
        a_st, b_st = STACJE_PO_EVA[stacje_trasy[i]["eva"]], STACJE_PO_EVA[stacje_trasy[j]["eva"]]
        d = _znacznik(stacje_trasy[i]["odjazd"] or stacje_trasy[i]["przyjazd"])
        a = _znacznik(stacje_trasy[j]["przyjazd"] or stacje_trasy[j]["odjazd"])

        wagony = klient.pobierz_sklad(kategoria, numer, a_st, b_st, d, a)
        wagony = filtry.wybierz_wagony(wagony, opcje["klasy"])
        _scal_kolejnosc(kolejnosc, [w["numer"] for w in wagony])
        licz()
        if k == 0:                                    # po pierwszym odcinku znamy realna liczbe wagonow
            szacunek[0] = n * (1 + max(len(wagony), 1))
        for w in wagony:
            if anuluj and anuluj():
                raise Przerwano()
            lista = klient.pobierz_miejsca_wagonu(kategoria, numer, w["numer"], w["schemat"], d, a, a_st, b_st)
            licz()
            for m in lista or []:
                if not filtry.kwalifikuje(m, opcje["klasy"]):
                    continue
                klucz = f"{w['numer']}-{m['nr']}"
                rekord = miejsca.setdefault(klucz, {"id": klucz, "wagon": w["numer"], "nr": m["nr"],
                                                    "klasa": m["klasa"], "xy": m.get("xy"), "wym": m.get("wym"), "wolne": ["-"] * n_pelne})
                for o in range(i, j):                 # odcinki rozkladowe miedzy stacjami i, j maja ten sam stan
                    rekord["wolne"][o] = "1" if m["wolne"] else "0"

    for m in miejsca.values():
        m["wolne"] = "".join(m["wolne"])
    _dodaj_polozenia(miejsca, kolejnosc)
    return {"stacje": [s["nazwa"] for s in stacje_trasy],
            "zmiana_mozliwa": [bool(s["wsiadanie"] and s["wysiadanie"]) for s in stacje_trasy],
            "miejsca": sorted(miejsca.values(), key=lambda m: (m["wagon"], m["nr"])),
            "zapytania": zapytania[0]}


def _dodaj_polozenia(miejsca, kolejnosc):
    """poz = (położenie wzdłuż składu, położenie w poprzek). Wagony ustawione w kolejności składu,
    każdy zajmuje długość swojego rysunku (dłuższy bok SVG)."""
    wymiary = {m["wagon"]: m["wym"] for m in miejsca.values() if m.get("wym")}
    przesuniecie, suma = {}, 0.0
    for w in kolejnosc:
        if w in wymiary:
            przesuniecie[w] = suma
            suma += max(wymiary[w])
    for m in miejsca.values():
        wym = wymiary.get(m["wagon"])
        if not m["xy"] or wym is None or m["wagon"] not in przesuniecie:
            m["poz"] = None
        elif wym[0] >= wym[1]:
            m["poz"] = (przesuniecie[m["wagon"]] + m["xy"][0], m["xy"][1])
        else:
            m["poz"] = (przesuniecie[m["wagon"]] + m["xy"][1], m["xy"][0])
        m.pop("xy")
        m.pop("wym", None)


# ------------------------------- 5. zadania w tle -------------------------------
# Zbieranie to n odcinkow x (sklad + wagony) zapytan z przerwa, wiec trwa minuty - dziala w watku,
# a strona co chwile pyta o postep.
_zadania = {}                    # id -> stan zadania
_klucze = {}                     # (pociag, opcje) -> id (to samo zapytanie nie startuje drugi raz)
_blokada = threading.Lock()


def _klucz_opcji(o):
    return tuple(sorted(o["klasy"]))


def opisz_plan(plan, tr, dane, ceny=None):
    """Plan w postaci gotowej dla strony: nazwy stacji, wagon/miejsce, link do zakupu odcinka."""
    st = tr["stacje"]
    odcinki = []
    ceny = ceny or {}
    for o in plan["odcinki"]:
        a, b = st[o["od"]], st[o["do"]]
        odcinki.append({
            "od": o["od"], "do": o["do"], "stacja_od": a["nazwa"], "stacja_do": b["nazwa"],
            "wagon": o["wagon"], "miejsce": o["nr"], "stoi": o["miejsce"] is None, "klasa": o["klasa"],
            "cena": ceny.get((o["od"], o["do"])),
            "odjazd": (a["odjazd"] or a["przyjazd"] or "")[11:16],
            "przyjazd": (b["przyjazd"] or b["odjazd"] or "")[11:16],
            "bilet": klient.link_do_biletu(STACJE_PO_EVA[a["eva"]], STACJE_PO_EVA[b["eva"]],
                                           a["odjazd"] or a["przyjazd"]),
        })
    return {"odcinki": odcinki, "Z": plan["Z"], "S": plan["S"], "R": plan["R"], "F1": round(plan["F1"], 2),
            "dlugosc": plan["dlugosc"], "zapytania": dane["zapytania"]}


def _pobierz_ceny(p, plan, tr, klasy, anuluj):
    """Ceny dla koncowego ukladu odcinkow: jedno zapytanie o cene na odcinek planu. Odcinek ze stania liczymy
    w klasie 2 (gdy wybrana), inaczej w najnizszej wybranej."""
    ceny = {}
    for o in plan["odcinki"]:
        if anuluj():
            raise Przerwano()
        a, b = tr["stacje"][o["od"]], tr["stacje"][o["do"]]
        klasa = o["klasa"] or (2 if 2 in klasy else min(klasy))
        ceny[(o["od"], o["do"])] = klient.cena_przejazdu(
            p[0], p[1], STACJE_PO_EVA[a["eva"]], STACJE_PO_EVA[b["eva"]], (a["odjazd"] or a["przyjazd"])[:16], klasa)
    return ceny


def _zadanie(zid, p, opcje, klucz):
    z = _zadania[zid]
    try:
        tr = trasa(p)
        if not tr["wagony"]:
            raise PKPError("PKP nie podaje skladu tego pociagu - nie sprawdzimy miejsc.")
        wagony = filtry.wybierz_wagony(tr["wagony"], opcje["klasy"])
        if not wagony:
            raise PKPError("Zaden wagon w tym pociagu nie spelnia wybranych opcji.")
        z["razem"] = (sum(1 for s in tr["stacje"] if s["wsiadanie"] or s["wysiadanie"]) - 1) * (1 + len(wagony))

        def postep(zrobione, razem):
            z["zrobione"], z["razem"] = zrobione, razem

        dane = zbierz_dane(p, tr["stacje"], opcje, postep=postep, anuluj=lambda: z["anuluj"])
        plan = algorytm.uloz_plan(dane)
        z["razem"] = z["zrobione"] + 1 if z["zrobione"] >= z["razem"] else z["razem"]       # pasek: ceny to jeszcze krok
        ceny = _pobierz_ceny(p, plan, tr, opcje["klasy"], lambda: z["anuluj"])
        # DIAGNOSTYKA (mozna usunac): dokladnie te dane, z ktorych ulozono plan
        with open(os.path.join(config.KORZEN, "ostatnie_dane.json"), "w", encoding="utf-8") as f:
            json.dump({**dane, "zebrano": datetime.now().isoformat(timespec="seconds")}, f, ensure_ascii=False)
        z.update(plan_surowy=plan, trasa=tr, wynik=opisz_plan(plan, tr, dane, ceny), stan="gotowe", koniec=time.time())
    except Przerwano:
        z["stan"] = "anulowane"
    except (PKPError, ValueError) as e:
        z.update(stan="blad", blad=str(e))
    except Exception as e:                                   # nic nie ma prawa zostawic zadania "w toku"
        z.update(stan="blad", blad=f"Blad wewnetrzny: {type(e).__name__}")
    finally:
        with _blokada:
            if z["stan"] != "gotowe":
                _klucze.pop(klucz, None)                     # nieudane zapytanie mozna powtorzyc


def uruchom_plan(p, opcje):
    """Startuje zbieranie w tle. Zwraca id zadania (to samo, gdy identyczne zadanie juz trwa albo jest swieze)."""
    klucz = (p, _klucz_opcji(opcje))
    with _blokada:
        zid = _klucze.get(klucz)
        z = _zadania.get(zid)
        if z and (z["stan"] == "zbieram" or (z["stan"] == "gotowe" and time.time() - z["koniec"] < config.CACHE_S)):
            return zid
        zid = uuid.uuid4().hex[:12]
        _zadania[zid] = {"stan": "zbieram", "zrobione": 0, "razem": 0, "anuluj": False, "p": p, "opcje": opcje}
        _klucze[klucz] = zid
    threading.Thread(target=_zadanie, args=(zid, p, opcje, klucz), daemon=True).start()
    return zid


def status_planu(zid):
    """None gdy nieznane zadanie, inaczej slownik dla strony."""
    z = _zadania.get(zid)
    if not z:
        return None
    odp = {"stan": z["stan"], "zrobione": z["zrobione"], "razem": z["razem"]}
    if z["stan"] == "blad":
        odp["blad"] = z["blad"]
    if z["stan"] == "gotowe":
        odp["plan"] = z["wynik"]
    return odp

def anuluj_weryfikacje(zid):
    z = _zadania.get(zid)
    if z:
        z["wer_anuluj"] = True
        
def anuluj_plan(zid):
    z = _zadania.get(zid)
    if z and z["stan"] == "zbieram":
        z["anuluj"] = True


# ------------------------------- 6. weryfikacja biletow stojacych -------------------------------
def weryfikuj_stanie(zid, email, sesja=None):
    """Sprawdza, czy PKP wystawi bilet na odcinki STOJACE z gotowego planu. Tylko na zadanie uzytkownika:
    kazde udane sprawdzenie zaklada u PKP transakcje (blokuje miejsce stojace na kilkanascie minut).
    Zwraca liste {od, do, status, kod, cena}; status: 'mozliwy' | 'odmowa' | 'niezweryfikowany'.
    None, gdy plan nie jest gotowy."""
    z = _zadania.get(zid)
    if not z or z["stan"] != "gotowe":
        return None
    klasy, numer, stacje = z["opcje"]["klasy"], z["p"][1], z["trasa"]["stacje"]
    wyniki, sprawdzone = [], 0
    z["wer_anuluj"] = False
    for o in z["plan_surowy"]["odcinki"]:
        if o["miejsce"] is not None:
            continue
        if z["wer_anuluj"]:                          # uzytkownik anulowal - nie zakladamy kolejnych rezerwacji
            break
        w = {"od": o["od"], "do": o["do"], "status": "niezweryfikowany", "kod": None, "cena": None, "pozostalo_s": None}
        wyniki.append(w)
        try:
            if sesja is None:
                sesja = SesjaGoscia(email)
            if sprawdzone:
                for _ in range(int(config.PRZERWA_WERYFIKACJA_S * 5)):      # przerwa przerywana anulowaniem
                    if z["wer_anuluj"]:
                        break
                    time.sleep(0.2)
                if z["wer_anuluj"]:
                    break
            sprawdzone += 1
            a, b = stacje[o["od"]], stacje[o["do"]]
            wyjazd = (a["odjazd"] or a["przyjazd"]).replace("T", " ") + ":00"
            ok, wartosc = sesja.czy_stojacy_mozliwy(
                STACJE_PO_EVA[a["eva"]]["kod"], STACJE_PO_EVA[b["eva"]]["kod"], int(numer), wyjazd,
                2 if 2 in klasy else min(klasy))
        except Exception as e:                       # siec, logowanie, blokada bota - nie wywracamy planu
            w["komunikat"] = f"{type(e).__name__}: {e}"
            continue
        if ok:
            w["status"], w["cena"], w["pozostalo_s"] = "mozliwy", wartosc["cena"], wartosc["pozostalo_s"]
        else:
            w["status"], w["kod"] = "odmowa", wartosc            # np. 577
    return wyniki