"""Reguly wyboru miejsc: tylko klasa (1, 2 albo obie). Miejsca specjalne odrzucamy. Bez zapytan do PKP i bez Flaska."""


def pasuje_miejsce(m, klasy):
    """m: miejsce z parsuj_svg. klasy: zbior {1, 2}. Miejsca specjalne (dla niepelnosprawnych, rowerowe itd.) odpadaja."""
    return bool(m["wolne"]) and m["klasa"] in klasy and not m["specjalne"]


def pierwsze_pasujace(miejsca, klasy):
    for m in miejsca:
        if pasuje_miejsce(m, klasy):
            return m
    return None


def opcje_skladu(wagony):
    """Co w ogole jest w tym pociagu - do wylaczania pol w formularzu."""
    return {"klasa1": any(1 in w["klasy"] for w in wagony), "klasa2": any(2 in w["klasy"] for w in wagony)}


def wybierz_wagony(wagony, klasy):
    """Wagony do sprawdzenia (ta sama regula co w pociag.js): wagon ma miejsca w wybranej klasie."""
    return [w for w in wagony if any(k in klasy for k in w["klasy"])]


def kwalifikuje(m, klasy):
    """Czy miejsce w ogole bierzemy pod uwage (klasa, nie-specjalne) - niezaleznie od tego, czy jest wolne."""
    return pasuje_miejsce({**m, "wolne": True}, klasy)
