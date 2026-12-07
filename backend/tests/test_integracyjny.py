"""Testy integracyjne: klient PKP (ze sztucznym serwerem HTTP), logowanie goscia, interfejs API oraz zadania w tle."""
import base64
import hashlib
import json
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import requests

import config
from backend import plan_service as svc
from backend.app import app
from backend.pkp import PKPError, klient, sesja_goscia
from backend.pkp.sesja_goscia import SesjaGoscia
from backend.tests.config_test import stacje_testowe, trasa_testowa


# ================================= sztuczny serwer HTTP =================================
class Odp:
    def __init__(self, status=200, tekst="", dane=None, naglowki=None):
        self.status_code, self.text, self._dane, self.headers = status, tekst, dane, naglowki or {}

    def json(self):
        return self._dane if self._dane is not None else json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class FalszywaSesja:
    """Sesja HTTP odpowiadajaca wedlug skryptu: Odp albo wyjatek do rzucenia. Zapamietuje momenty zapytan."""
    skrypt, momenty, zapytania = [], [], []

    def __init__(self):
        self.headers = {}

    def request(self, metoda, url, **kw):
        FalszywaSesja.momenty.append(time.monotonic())
        FalszywaSesja.zapytania.append((metoda, url))
        odp = FalszywaSesja.skrypt.pop(0) if len(FalszywaSesja.skrypt) > 1 else FalszywaSesja.skrypt[0]
        if isinstance(odp, Exception):
            raise odp
        return odp


@pytest.fixture
def http(monkeypatch):
    FalszywaSesja.skrypt, FalszywaSesja.momenty, FalszywaSesja.zapytania = [Odp(200, "{}")], [], []
    monkeypatch.setattr(klient.requests, "Session", FalszywaSesja)
    monkeypatch.setattr(klient, "_sesja", FalszywaSesja())
    monkeypatch.setattr(klient, "_ostatnie", [0.0])
    return FalszywaSesja


def stacja(n):
    return {"kod": 100 + n, "eva": 5100000 + n, "grm": 5200000 + n}


def czas_pkp(dt):
    return dt.strftime("%a %b %d %H:%M:%S CET %Y")


# ================================= klient: przerwy i ponowienia =================================
def test_przerwa_miedzy_kolejnymi_zapytaniami(http):
    """Kolejne zapytania do przewoznika dzieli co najmniej PRZERWA_S."""
    for _ in range(4):
        klient.pkp("GET", "http://pkp.test/x")
    odstepy = [b - a for a, b in zip(http.momenty, http.momenty[1:])]
    assert len(odstepy) == 3 and min(odstepy) >= config.PRZERWA_S - 0.01
    assert max(odstepy) <= config.PRZERWA_S + config.PRZERWA_LOSOWA_S + 0.2
    print("ODSTEPY", [round(o, 2) for o in odstepy])


def test_przerwa_wspolna_dla_wszystkich_watkow(http):
    """Czas ostatniego zapytania jest wspolny dla watkow: rownolegle wywolania tez sa rozdzielone przerwa."""
    watki = [threading.Thread(target=klient.pkp, args=("GET", "http://pkp.test/x")) for _ in range(4)]
    for w in watki:
        w.start()
    for w in watki:
        w.join()
    m = sorted(http.momenty)
    assert len(m) == 4 and min(b - a for a, b in zip(m, m[1:])) >= config.PRZERWA_S - 0.01


def test_zapytanie_bez_przerwy_nie_czeka(http):
    t = time.monotonic()
    for _ in range(3):
        klient.pkp("GET", "http://pkp.test/x", przerwa=False)
    assert time.monotonic() - t < 0.3


def test_ponowienie_po_bledzie_polaczenia(http, monkeypatch):
    """Blad polaczenia powoduje ponowienie w nowej sesji z pauza rosnaca proporcjonalnie do numeru proby."""
    http.skrypt[:] = [requests.ConnectionError(), requests.ConnectionError(), Odp(200, "ok")]
    pauzy = []
    monkeypatch.setattr(klient.time, "sleep", pauzy.append)
    assert klient.pkp("GET", "http://pkp.test/x", przerwa=False) == (200, "ok")
    assert pauzy == [config.PAUZA_PO_BLEDZIE_S * 1, config.PAUZA_PO_BLEDZIE_S * 2]


def test_wyczerpanie_prob_zglasza_pkperror(http, monkeypatch):
    http.skrypt[:] = [requests.ConnectionError()]
    pauzy = []
    monkeypatch.setattr(klient.time, "sleep", pauzy.append)
    with pytest.raises(PKPError, match="polaczenia"):
        klient.pkp("GET", "http://pkp.test/x", przerwa=False)
    assert len(http.zapytania) == config.PROBY_POLACZENIA == 4
    assert pauzy == [3.0, 6.0, 9.0, 12.0]


# ================================= klient: odczyt odpowiedzi =================================
def polaczenie(nr, kat="IC", wyjazd="2026-12-06 10:00:00", elementow=1):
    x = {"nrPociagu": nr, "kategoriaPociagu": kat, "nazwaPociagu": f"Pociag {nr}", "dataWyjazdu": wyjazd,
         "dataPrzyjazdu": "2026-12-06 12:00:00", "czasJazdy": 120}
    return {"idPolaczenia": nr, "pociagi": [x] * elementow}


def test_szukaj_polaczen_filtruje_i_sortuje(http):
    """Zostaja tylko bezposrednie pociagi TLK i IC, posortowane wedlug godziny odjazdu."""
    http.skrypt[:] = [Odp(200, json.dumps({"polaczenia": [
        polaczenie(2, "TLK", "2026-12-06 14:00:00"), polaczenie(1, "IC", "2026-12-06 09:00:00"),
        polaczenie(3, "EIC"), polaczenie(4, "IC", elementow=2), polaczenie(0, "IC")]}))]
    wynik = klient.szukaj_polaczen(stacja(1), stacja(2), "2026-12-06", "08:00")
    assert [p["numer"] for p in wynik] == [1, 2]
    assert wynik[0]["kategoria"] == "IC" and wynik[0]["czas_jazdy_min"] == 120


def test_szukaj_polaczen_bledy(http):
    http.skrypt[:] = [Odp(200, json.dumps({"bledy": [{"opisy": "zle dane"}]}))]
    with pytest.raises(PKPError, match="blad"):
        klient.szukaj_polaczen(stacja(1), stacja(2), "2026-12-06", "08:00")
    http.skrypt[:] = [Odp(500, "<html>awaria</html>")]
    with pytest.raises(PKPError, match="nieczytelna"):
        klient.szukaj_polaczen(stacja(1), stacja(2), "2026-12-06", "08:00")


def odpowiedz_trasy(n=5):
    t0 = datetime(2026, 12, 6, 10, 0)
    wpisy = []
    for i in range(n):
        w = {"stacja": 5100000 + i, "nazwaStacji": f"Stacja {i}", "peron": "2", "tor": "1",
             "dozwoloneWsiadanie": i != 2, "dozwoloneWysiadanie": True}
        if i > 0:
            w["dataPrzyjazdu"] = czas_pkp(t0 + timedelta(minutes=30 * i - 2))
        if i < n - 1:
            w["dataWyjazdu"] = czas_pkp(t0 + timedelta(minutes=30 * i))
        wpisy.append(w)
    return json.dumps({"trasePrzejezdu": {"trasaPrzejazdu": wpisy}})


def test_pobierz_trase_wycina_fragment_i_czyta_flagi(http):
    http.skrypt[:] = [Odp(200, odpowiedz_trasy())]
    stacje, dt_od, dt_do = klient.pobierz_trase("IC", 1, stacja(1), stacja(3), "2026-12-06T10:30")
    assert [s["nazwa"] for s in stacje] == ["Stacja 1", "Stacja 2", "Stacja 3"]
    assert [s["wsiadanie"] for s in stacje] == [True, False, True]       # flagi dozwoloneWsiadanie
    assert stacje[0]["minuty_do_nastepnej"] == 28
    assert dt_od == datetime(2026, 12, 6, 10, 30) and dt_do == datetime(2026, 12, 6, 11, 28)


@pytest.mark.parametrize("od,do,odpowiedz", [(9, 3, Odp(200, odpowiedz_trasy())),        # stacji nie ma na trasie
                                              (3, 1, Odp(200, odpowiedz_trasy())),        # odwrotny kierunek
                                              (1, 3, Odp(503, "")),                       # blad serwera
                                              (1, 3, Odp(200, '{"cos": 1}'))])            # inny format odpowiedzi
def test_pobierz_trase_bledy(http, od, do, odpowiedz):
    http.skrypt[:] = [odpowiedz]
    with pytest.raises(PKPError):
        klient.pobierz_trase("IC", 1, stacja(od), stacja(do), "2026-12-06T10:30")


def test_pobierz_sklad(http):
    sk = {"wagony": [1, 2, 3], "wagonySchemat": {"1": "1,WITH_COMPARTMENTS", "2": "2,WITHOUT_COMPARTMENTS",
                                                 "3": "3,MIXED"},
          "wagonyNiedostepne": [3], "klasa1": [1], "klasa2": [1, 2], "wagonyUdogodnienia": {"2": ["309"]}}
    http.skrypt[:] = [Odp(200, json.dumps(sk))]
    w = klient.pobierz_sklad("IC", 1, stacja(1), stacja(2), "202612061000", "202612061200", przerwa=False)
    assert [x["numer"] for x in w] == [1, 2]                              # wagon niedostepny pominiety
    assert w[0]["klasy"] == [1, 2] and w[1]["klasy"] == [2]
    assert (w[0]["typ"], w[1]["typ"], w[1]["rower"]) == ("przedzialowy", "bez", True)


def test_pobierz_sklad_bledy(http):
    http.skrypt[:] = [Odp(404, "")]
    assert klient.pobierz_sklad("IC", 1, stacja(1), stacja(2), "a", "b", przerwa=False) == []
    http.skrypt[:] = [Odp(500, "")]
    with pytest.raises(PKPError):
        klient.pobierz_sklad("IC", 1, stacja(1), stacja(2), "a", "b", przerwa=False)
    http.skrypt[:] = [Odp(200, "nie json")]
    with pytest.raises(PKPError):
        klient.pobierz_sklad("IC", 1, stacja(1), stacja(2), "a", "b", przerwa=False)


def test_pobierz_miejsca_wagonu(http, monkeypatch):
    monkeypatch.setattr(config, "PRZERWA_S", 0)
    monkeypatch.setattr(config, "PRZERWA_LOSOWA_S", 0)
    svg = '<svg width="10" height="10"><g id="a-grp-1" aria-label="Miejsce 5 klasa 2"><image class="place" x="1" y="2" status="1"/></g></svg>'
    http.skrypt[:] = [Odp(200, svg)]
    assert klient.pobierz_miejsca_wagonu("IC", 1, 1, "s", "d", "a", stacja(1), stacja(2))[0]["nr"] == 5
    http.skrypt[:] = [Odp(404, "")]
    assert klient.pobierz_miejsca_wagonu("IC", 1, 1, "s", "d", "a", stacja(1), stacja(2)) is None
    http.skrypt[:] = [Odp(200, "<html>blokada</html>")]
    with pytest.raises(PKPError):
        klient.pobierz_miejsca_wagonu("IC", 1, 1, "s", "d", "a", stacja(1), stacja(2))


def test_cena_przejazdu(monkeypatch):
    odpowiedzi = [(200, json.dumps({"polaczenia": [{"idPolaczenia": 5, "pociagi": [
        {"nrPociagu": 146, "dataWyjazdu": "2026-12-06 14:53:00", "stacjaWyjazdu": 1, "stacjaPrzyjazdu": 2,
         "kategoriaPociagu": "IC"}]}]})),
        (200, json.dumps({"cenyPolaczen": [{"ceny": [
            {"klasa": 2, "rodzajMiejscaKod": 1, "cena": 3445}, {"klasa": 2, "rodzajMiejscaKod": 1, "cena": 2000},
            {"klasa": 1, "rodzajMiejscaKod": 1, "cena": 7000}]}]}))]
    monkeypatch.setattr(klient, "pkp", lambda *a, **k: odpowiedzi.pop(0))
    assert klient.cena_przejazdu("IC", 146, stacja(1), stacja(2), "2026-12-06T14:53", 2) == 2000


def test_cena_przejazdu_blad_nie_przerywa(monkeypatch):
    def blad(*a, **k):
        raise PKPError("brak polaczenia")
    monkeypatch.setattr(klient, "pkp", blad)
    assert klient.cena_przejazdu("IC", 146, stacja(1), stacja(2), "2026-12-06T14:53", 2) is None


def test_link_do_biletu():
    link = klient.link_do_biletu(stacja(1), stacja(2), "2026-12-06T14:53")
    assert "dwyj=2026-12-06" in link and "swyj=101" in link and "sprzy=102" in link and "time=14%3A53" in link


# ================================= logowanie goscia i weryfikacja biletu =================================
class FalszywePKPSSO:
    def __init__(self, status_rejestracji=303, csrf=True, state_ok=True):
        self.headers, self.zapis, self.status, self.csrf, self.state_ok = {}, {}, status_rejestracji, csrf, state_ok
        self.logowan = 0

    def get(self, url, params=None, headers=None):
        if url.endswith("/oauth/register"):
            self.zapis.update(params)
            self.logowan += 1
            return Odp(200, '<input type="hidden" name="_csrf" value="TOKEN">' if self.csrf else "<form></form>")
        self.zapis["verifier"] = params["code_verifier"]
        return Odp(200, dane={"access_token": "AT", "expires_in": 3600})

    def post(self, url, data=None, allow_redirects=False, **kw):
        state = self.zapis["state"] if self.state_ok else "inny"
        return Odp(self.status, naglowki={"Location": f"https://ebilet.test/#code=KOD&state={state}"})


def sesja_z(falsz):
    s = SesjaGoscia("gosc@example.com")
    s.s = falsz
    return s


def test_logowanie_goscia_oauth_pkce():
    falsz = FalszywePKPSSO()
    s = sesja_z(falsz)
    s.zaloguj()
    assert s.token == "AT" and s.wygasa > time.time() + 3000
    skrot = hashlib.sha256(falsz.zapis["verifier"].encode()).digest()
    assert falsz.zapis["code_challenge"] == base64.urlsafe_b64encode(skrot).rstrip(b"=").decode()    # PKCE: S256


@pytest.mark.parametrize("falsz,komunikat", [(FalszywePKPSSO(csrf=False), "_csrf"),
                                             (FalszywePKPSSO(status_rejestracji=200), "oczekiwano 303"),
                                             (FalszywePKPSSO(state_ok=False), "state")])
def test_logowanie_goscia_bledy(falsz, komunikat):
    with pytest.raises(RuntimeError, match=komunikat):
        sesja_z(falsz).zaloguj()


def test_token_odnawiany_po_wygasnieciu():
    falsz = FalszywePKPSSO()
    s = sesja_z(falsz)
    s._naglowki()
    s._naglowki()
    assert falsz.logowan == 1
    s.wygasa = 0
    s._naglowki()
    assert falsz.logowan == 2


def test_wygenerowanie_biletu_stojacego():
    falsz = FalszywePKPSSO()
    s = sesja_z(falsz)
    s.token, s.wygasa = "AT", time.time() + 1000
    koniec = (datetime.now(ZoneInfo("Europe/Warsaw")) + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
    falsz.post = lambda url, json=None, headers=None, **kw: Odp(200, dane={"cenaBilet": 1500, "czasNaOplacenie": koniec})
    ok, wynik = s.czy_stojacy_mozliwy(1, 2, 146, "2026-12-06 14:53:00", 2)
    assert ok and wynik["cena"] == 1500 and 800 <= wynik["pozostalo_s"] <= 900
    falsz.post = lambda url, json=None, headers=None, **kw: Odp(200, dane={"bledy": [{"kod": 577}]})
    assert s.czy_stojacy_mozliwy(1, 2, 146, "2026-12-06 14:53:00", 2) == (False, 577)


def test_pozostaly_czas_transakcji_bez_danych():
    assert sesja_goscia._pozostalo_s({}) is None
    assert sesja_goscia._pozostalo_s({"czasNaOplacenie": "to nie data"}) is None


# ================================= interfejs API =================================
@pytest.fixture
def api():
    # zadania i pamiec podreczna sa globalne - czyscimy je, zeby test nie dostal wyniku z poprzedniego testu
    for pamiec in (svc._cache_trasy, svc._cache_skladu, svc._zadania, svc._klucze):
        pamiec.clear()
    return app.test_client()


def parametry(nazwy, **inne):
    return {"od": nazwy[0], "do": nazwy[-1], "kategoria": "IC", "numer": "146", "odjazd": "2026-12-06T10:00", **inne}


def test_api_lista_stacji(api):
    r = api.get("/api/stacje")
    lista = r.get_json()
    assert r.status_code == 200 and len(lista) == 538 and lista == sorted(lista) and "Wrocław Główny" in lista


@pytest.mark.parametrize("args,komunikat", [
    ({"od": "Nieistniejaca", "do": "Wrocław Główny", "data": "2099-01-01", "godzina": "10:00"}, "stacje z listy"),
    ({"od": "Wrocław Główny", "do": "Wrocław Główny", "data": "2099-01-01", "godzina": "10:00"}, "takie same"),
    ({"od": "Warszawa Centralna", "do": "Wrocław Główny", "data": "01.01.2099", "godzina": "10:00"}, "date i godzine"),
    ({"od": "Warszawa Centralna", "do": "Wrocław Główny", "data": "2020-01-01", "godzina": "10:00"}, "przeszłości"),
])
def test_api_polaczenia_odrzuca_bledne_zadania(api, args, komunikat):
    r = api.get("/api/polaczenia", query_string=args)
    assert r.status_code == 400 and komunikat in r.get_json()["blad"]


def test_api_polaczenia_sukces_i_blad_przewoznika(api, monkeypatch):
    args = {"od": "Warszawa Centralna", "do": "Wrocław Główny", "godzina": "10:00",
            "data": (date.today() + timedelta(days=1)).isoformat()}
    monkeypatch.setattr(svc, "szukaj_polaczen", lambda *a: [{"numer": 1}])
    r = api.get("/api/polaczenia", query_string=args)
    assert r.status_code == 200 and r.get_json() == {"pociagi": [{"numer": 1}]}

    def blad(*a):
        raise PKPError("PKP nie odpowiada")
    monkeypatch.setattr(svc, "szukaj_polaczen", blad)
    r = api.get("/api/polaczenia", query_string=args)
    assert r.status_code == 502 and "PKP" in r.get_json()["blad"]


@pytest.mark.parametrize("zmiana", [{"kategoria": "EIC"}, {"numer": "abc"}, {"odjazd": "wczoraj"}, {"od": "Nigdzie"}])
def test_api_odrzuca_bledne_parametry_pociagu(api, zmiana):
    nazwy = stacje_testowe(3)
    for adres in ("/api/trasa", ):
        assert api.get(adres, query_string={**parametry(nazwy), **zmiana}).status_code == 400
    assert api.post("/api/plan/start", query_string={**parametry(nazwy), **zmiana}).status_code == 400


def test_api_wagon_walidacja(api):
    nazwy = stacje_testowe(3)
    ok = parametry(nazwy, d="202612061000", a="202612061200", wagon="1", schemat="1,WITH_COMPARTMENTS", klasy="2")
    assert api.get("/api/wagon", query_string={**ok, "schemat": "1;DROP"}).status_code == 400
    assert api.get("/api/wagon", query_string={**ok, "d": "jutro"}).status_code == 400
    assert api.get("/api/wagon", query_string={**ok, "klasy": ""}).status_code == 400


def test_api_wagon_znajduje_miejsce(api, monkeypatch):
    nazwy = stacje_testowe(3)
    monkeypatch.setattr(klient, "pobierz_miejsca_wagonu", lambda *a: [
        {"nr": 7, "klasa": 2, "wolne": False, "specjalne": ""}, {"nr": 8, "klasa": 2, "wolne": True, "specjalne": ""}])
    monkeypatch.setattr(klient, "cena_przejazdu", lambda *a: 3445)
    r = api.get("/api/wagon", query_string=parametry(nazwy, d="202612061000", a="202612061200", wagon="1",
                                                     schemat="1,WITH_COMPARTMENTS", klasy="2"))
    assert r.get_json() == {"znaleziono": True, "miejsce": 8, "klasa": 2, "cena": 3445}


def test_api_nieznane_zadanie(api):
    assert api.get("/api/plan/status", query_string={"id": "brak"}).status_code == 404
    assert api.post("/api/weryfikuj", json={"id": "brak"}).status_code == 400


# ================================= zadania w tle =================================
class Scenariusz:
    """Trasa z 9 stacjami (8 odcinkow). Miejsce 1 jest wolne na odcinkach 0-1, miejsce 2 na odcinkach 4-5,
    miejsce 3 jest zajete. Dla w1 = 0.5 plan to: miejsce 1, stanie, miejsce 2, stanie."""

    def __init__(self, opoznienie=0.0):
        self.nazwy = stacje_testowe(9)
        self.eva = [svc.STACJE[n]["eva"] for n in self.nazwy]
        self.opoznienie, self.zapytania = opoznienie, 0
        self.wolne = {1: {0, 1}, 2: {4, 5}, 3: set()}

    def trasa(self, kategoria, numer, od, do, odjazd):
        t0 = datetime.fromisoformat(odjazd)
        return trasa_testowa(self.nazwy), t0, t0 + timedelta(minutes=160)

    def sklad(self, *a, **k):
        self.zapytania += 1
        return [{"numer": 1, "schemat": "1,WITH_COMPARTMENTS", "klasy": [2], "typ": "przedzialowy", "rower": False}]

    def miejsca(self, kategoria, numer, wagon, schemat, d, a, od, do):
        self.zapytania += 1
        time.sleep(self.opoznienie)
        k = self.eva.index(od["eva"])
        return [{"nr": nr, "klasa": 2, "wolne": k in odc, "specjalne": "", "xy": (10 * nr, 5), "wym": (400, 100)}
                for nr, odc in self.wolne.items()]


@pytest.fixture
def pkp(monkeypatch):
    def zaloz(opoznienie=0.0, w1=0.5):
        s = Scenariusz(opoznienie)
        monkeypatch.setattr(klient, "pobierz_trase", s.trasa)
        monkeypatch.setattr(klient, "pobierz_sklad", s.sklad)
        monkeypatch.setattr(klient, "pobierz_miejsca_wagonu", s.miejsca)
        monkeypatch.setattr(klient, "cena_przejazdu", lambda *a: 1000)
        oryginal = svc.algorytm.uloz_plan
        monkeypatch.setattr(svc.algorytm, "uloz_plan", lambda dane: oryginal(dane, w1=w1))
        return s
    return zaloz


def start(api, s, **inne):
    r = api.post("/api/plan/start", query_string=parametry(s.nazwy, klasy="2", **inne))
    assert r.status_code == 200
    return r.get_json()["id"]


def czekaj(api, zid, stany=("gotowe", "blad", "anulowane"), limit=15):
    koniec = time.time() + limit
    while time.time() < koniec:
        st = api.get("/api/plan/status", query_string={"id": zid}).get_json()
        if st["stan"] in stany:
            return st
        time.sleep(0.05)
    raise AssertionError("zadanie nie zakonczylo sie w czasie")


def test_przeplyw_wyznaczania_planu(api, pkp):
    """Od zadania uzytkownika do gotowego planu: zbieranie danych w tle, algorytm, ceny, odnosniki do zakupu."""
    s = pkp()
    st = czekaj(api, start(api, s))
    assert st["stan"] == "gotowe"
    plan = st["plan"]
    assert [(o["stoi"], o["miejsce"]) for o in plan["odcinki"]] == [(False, 1), (True, None), (False, 2), (True, None)]
    assert (plan["Z"], plan["S"], plan["F1"]) == (3, 4, -2.5)
    assert plan["zapytania"] == 8 * (1 + 1)                 # n * (1 + W)
    assert s.zapytania == plan["zapytania"] + 1             # plus skład całej trasy pobrany przed zbieraniem
    assert all(o["cena"] == 1000 and o["bilet"].startswith("https://ebilet.intercity.pl") for o in plan["odcinki"])


def test_to_samo_zadanie_nie_startuje_ponownie(api, pkp, monkeypatch):
    """Identyczne zadanie w ciagu CACHE_S otrzymuje ten sam identyfikator i nie powtarza zapytan do PKP;
    po uplywie tego czasu zbieranie rozpoczyna sie od nowa."""
    s = pkp()
    pierwszy = start(api, s)
    czekaj(api, pierwszy)
    zapytan = s.zapytania
    assert start(api, s) == pierwszy and s.zapytania == zapytan
    monkeypatch.setattr(config, "CACHE_S", 0)
    drugi = start(api, s)
    assert drugi != pierwszy
    czekaj(api, drugi)
    assert s.zapytania == 2 * zapytan


def test_anulowanie_zbierania_danych(api, pkp):
    s = pkp(opoznienie=0.1)
    zid = start(api, s)
    time.sleep(0.35)
    assert api.post("/api/plan/anuluj", query_string={"id": zid}).get_json() == {"ok": True}
    st = czekaj(api, zid)
    assert st["stan"] == "anulowane"
    zrobione = s.zapytania
    assert 0 < zrobione < 16
    time.sleep(0.4)
    assert s.zapytania == zrobione                          # po anulowaniu nie wychodza kolejne zapytania
    assert start(api, s) != zid                             # anulowane zadanie mozna uruchomic ponownie


def test_brak_skladu_konczy_zadanie_bledem(api, pkp, monkeypatch):
    s = pkp()
    monkeypatch.setattr(klient, "pobierz_sklad", lambda *a, **k: [])
    st = czekaj(api, start(api, s))
    assert st["stan"] == "blad" and "skladu" in st["blad"]


def test_blad_przewoznika_konczy_zadanie_bledem_i_mozna_powtorzyc(api, pkp, monkeypatch):
    s = pkp()

    def blad(*a):
        raise PKPError("Blad polaczenia z PKP (ConnectionError).")
    monkeypatch.setattr(klient, "pobierz_miejsca_wagonu", blad)
    zid = start(api, s)
    st = czekaj(api, zid)
    assert st["stan"] == "blad" and "polaczenia" in st["blad"]
    monkeypatch.setattr(klient, "pobierz_miejsca_wagonu", s.miejsca)
    assert czekaj(api, start(api, s))["stan"] == "gotowe"


# ================================= weryfikacja biletow stojacych =================================
class FalszywaSesjaPKP:
    wyniki, wywolania, zdarzenie = [], [], None

    def __init__(self, email):
        pass

    def czy_stojacy_mozliwy(self, *a):
        FalszywaSesjaPKP.wywolania.append(a)
        if FalszywaSesjaPKP.zdarzenie:
            FalszywaSesjaPKP.zdarzenie.set()
        w = FalszywaSesjaPKP.wyniki.pop(0)
        if isinstance(w, Exception):
            raise w
        return w


@pytest.fixture
def weryfikacja(api, pkp, monkeypatch):
    s = pkp()
    FalszywaSesjaPKP.wyniki, FalszywaSesjaPKP.wywolania, FalszywaSesjaPKP.zdarzenie = [], [], None
    monkeypatch.setattr(svc, "SesjaGoscia", FalszywaSesjaPKP)
    monkeypatch.setattr(config, "PRZERWA_WERYFIKACJA_S", 0.2)
    zid = start(api, s)
    assert czekaj(api, zid)["stan"] == "gotowe"
    return zid


def test_weryfikacja_statusy_odcinkow_stojacych(api, weryfikacja):
    FalszywaSesjaPKP.wyniki = [(True, {"cena": 1500, "pozostalo_s": 800}), (False, 577)]
    r = api.post("/api/weryfikuj", json={"id": weryfikacja}).get_json()
    assert [w["status"] for w in r["wyniki"]] == ["mozliwy", "odmowa"]
    assert r["wyniki"][0]["cena"] == 1500 and r["wyniki"][1]["kod"] == 577
    assert r["pozostalo_s"] == 800 and r["sprawdzono"]
    assert len(FalszywaSesjaPKP.wywolania) == 2             # tylko odcinki stojace: dwa z czterech odcinkow planu


def test_weryfikacja_blad_polaczenia_daje_status_niezweryfikowany(api, weryfikacja):
    FalszywaSesjaPKP.wyniki = [RuntimeError("brak sieci"), (True, {"cena": 1500, "pozostalo_s": 600})]
    r = api.post("/api/weryfikuj", json={"id": weryfikacja}).get_json()
    assert [w["status"] for w in r["wyniki"]] == ["niezweryfikowany", "mozliwy"]


def test_anulowanie_weryfikacji_nie_zaklada_kolejnych_transakcji(api, weryfikacja, monkeypatch):
    monkeypatch.setattr(config, "PRZERWA_WERYFIKACJA_S", 3)
    FalszywaSesjaPKP.wyniki = [(True, {"cena": 1500, "pozostalo_s": 800}), (True, {"cena": 1500, "pozostalo_s": 800})]
    FalszywaSesjaPKP.zdarzenie = threading.Event()
    wynik = {}
    watek = threading.Thread(target=lambda: wynik.update(r=api.post("/api/weryfikuj", json={"id": weryfikacja}).get_json()))
    watek.start()
    assert FalszywaSesjaPKP.zdarzenie.wait(5)
    api.post("/api/weryfikuj/anuluj", query_string={"id": weryfikacja})
    watek.join(10)
    assert len(FalszywaSesjaPKP.wywolania) == 1             # druga transakcja nie zostala zalozona
    assert wynik["r"]["wyniki"][0]["status"] == "mozliwy"