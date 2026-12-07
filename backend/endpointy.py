"""Adresy naszego serwera, ktore wola nasza strona (/api/...). Tylko sprawdzamy parametry,
wolamy plan_service i zwracamy JSON. Zadnej logiki wyboru miejsc."""
import re
import time
from datetime import date

from flask import Blueprint, jsonify, request

import config
from backend import plan_service as svc
from backend.pkp import PKPError

bp = Blueprint("api", __name__)
STACJE = svc.STACJE


# ------------------------------ walidacja parametrow ------------------------------
def sprawdz_parametry(args):
    """Zwraca ((kategoria, numer, nazwa_od, nazwa_do, odjazd), None) albo (None, komunikat)."""
    od, do = args.get("od", ""), args.get("do", "")
    kategoria, numer, odjazd = args.get("kategoria", ""), args.get("numer", ""), args.get("odjazd", "")
    if od not in STACJE or do not in STACJE or od == do:
        return None, "Nieprawidlowe stacje."
    if kategoria not in ("TLK", "IC") or not numer.isdigit():
        return None, "Nieprawidlowy pociag."
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", odjazd):
        return None, "Nieprawidlowa godzina odjazdu."
    odjazd = odjazd[:10] + "T" + odjazd[11:16]            # lista pociagow daje spacje, dalej uzywamy 'T'
    return (kategoria, int(numer), od, do, odjazd), None


def opcje_z_args(a):
    """Jedyna opcja formularza: klasy (1, 2 albo obie)."""
    return {"klasy": {int(k) for k in a.get("klasy", "2").split(",") if k in ("1", "2")} or {2}}


# ------------------------------ strona glowna ------------------------------
@bp.get("/api/stacje")
def stacje():
    return jsonify(sorted(STACJE))


@bp.get("/api/polaczenia")
def polaczenia():
    od, do = request.args.get("od", ""), request.args.get("do", "")
    data, godzina = request.args.get("data", ""), request.args.get("godzina", "")
    if od not in STACJE or do not in STACJE:
        return jsonify(blad="Wybierz stacje z listy."), 400
    if od == do:
        return jsonify(blad="Stacja poczatkowa i koncowa sa takie same."), 400
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data) or not re.fullmatch(r"\d{2}:\d{2}", godzina):
        return jsonify(blad="Podaj date i godzine."), 400
    if data < date.today().isoformat():
        return jsonify(blad="Trasa z przeszłości. Wybierz dzisiejszą lub późniejszą datę."), 400
    try:
        return jsonify(pociagi=svc.szukaj_polaczen(od, do, data, godzina))
    except PKPError as e:
        return jsonify(blad=str(e)), 502


# ------------------------------ strona pociagu: jedno miejsce na calej trasie ------------------------------
@bp.get("/api/trasa")
def api_trasa():
    p, blad = sprawdz_parametry(request.args)
    if blad:
        return jsonify(blad=blad), 400
    try:
        return jsonify(svc.trasa(p))
    except PKPError as e:
        return jsonify(blad=str(e)), 502


@bp.get("/api/wagon")
def api_wagon():
    p, blad = sprawdz_parametry(request.args)
    if blad:
        return jsonify(blad=blad), 400
    a = request.args
    schemat = a.get("schemat", "")
    if not (re.fullmatch(r"\d{12}", a.get("d", "")) and re.fullmatch(r"\d{12}", a.get("a", ""))
            and a.get("wagon", "").isdigit()
            and re.fullmatch(r"[\d,]+,(WITH_COMPARTMENTS|WITHOUT_COMPARTMENTS|MIXED)", schemat)):
        return jsonify(blad="Nieprawidlowe parametry wagonu."), 400
    klasy = {int(k) for k in a.get("klasy", "").split(",") if k in ("1", "2")}
    if not klasy:
        return jsonify(blad="Wybierz klase."), 400
    try:
        m = svc.miejsce_w_wagonie(p, int(a["wagon"]), schemat, a["d"], a["a"], klasy)
    except PKPError as e:
        return jsonify(blad=str(e)), 502
    if m is None:
        return jsonify(znaleziono=False, miejsce=None)
    return jsonify(znaleziono=True, miejsce=m["nr"], klasa=m["klasa"], cena=svc.cena_przejazdu(p, m["klasa"]))


# ------------------------------ plan z kilku miejsc ------------------------------
@bp.post("/api/plan/start")
def plan_start():
    p, blad = sprawdz_parametry(request.args)
    if blad:
        return jsonify(blad=blad), 400
    return jsonify(id=svc.uruchom_plan(p, opcje_z_args(request.args)))


@bp.get("/api/plan/status")
def plan_status():
    odp = svc.status_planu(request.args.get("id", ""))
    if odp is None:
        return jsonify(blad="Nieznane zadanie."), 404
    return jsonify(odp)


@bp.post("/api/plan/anuluj")
def plan_anuluj():
    svc.anuluj_plan(request.args.get("id", ""))
    return jsonify(ok=True)


# ------------------------------ weryfikacja biletow stojacych ------------------------------
@bp.post("/api/weryfikuj/anuluj")
def weryfikuj_anuluj():
    svc.anuluj_weryfikacje(request.args.get("id", ""))
    return jsonify(ok=True)

@bp.post("/api/weryfikuj")
def api_weryfikuj():
    dane = request.get_json(silent=True) or {}
    wyniki = svc.weryfikuj_stanie(dane.get("id", ""), config.EMAIL_WERYFIKACJI)
    if wyniki is None:
        return jsonify(blad="Najpierw uloz plan."), 400
    ile = [w["pozostalo_s"] for w in wyniki if w["status"] == "mozliwy" and w["pozostalo_s"]]
    return jsonify(wyniki=wyniki, sprawdzono=time.strftime("%H:%M:%S"), pozostalo_s=min(ile) if ile else None)