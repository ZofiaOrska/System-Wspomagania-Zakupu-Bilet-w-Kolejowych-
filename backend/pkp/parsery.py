"""Czytanie odpowiedzi PKP: godziny, typ wagonu, schemat SVG. Nic nie wysyla do sieci."""
import re
from datetime import datetime

from backend.pkp import PKPError

MIESIACE = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def pkp_czas(tekst):
    """'Thu Nov 12 10:25:00 CET 2026' (albo zapis ISO) -> datetime"""
    m = re.match(r"\w{3} (\w{3}) (\d+) (\d+):(\d+):(\d+) \w+ (\d{4})", tekst or "")
    if m:
        mies, dzien, g, mi, se, rok = m.groups()
        return datetime(int(rok), MIESIACE[mies], int(dzien), int(g), int(mi), int(se))
    try:
        return datetime.fromisoformat(str(tekst).replace("T", " ")[:19])
    except ValueError:
        raise PKPError(f"Nieoczekiwany format daty w odpowiedzi PKP: {tekst!r}")


def godzina_stacji(s, glowna, zapasowa):
    """Godzina z wpisu stacji; gdy brak (np. pierwsza/ostatnia stacja), bierzemy druga."""
    return pkp_czas(s.get(glowna) or s.get(zapasowa))


def znacznik(dt):
    return dt.strftime("%Y%m%d%H%M")


def typ_wagonu(schemat):
    if schemat.endswith("WITHOUT_COMPARTMENTS"):
        return "bez"
    if schemat.endswith("WITH_COMPARTMENTS"):
        return "przedzialowy"
    return "mieszany"


def _przesuniecie(tag):
    """Przesuniecie z atrybutu transform (translate albo matrix) w znaczniku; brak -> (0, 0)."""
    m = re.search(r'transform="\s*translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)', tag)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r'transform="\s*matrix\(\s*(?:-?[\d.]+[ ,]+){4}(-?[\d.]+)[ ,]+(-?[\d.]+)', tag)
    return (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)


def _polozenie(otwarcie_grupy, img):
    """Położenie miejsca (x, y) w układzie wagonu albo None, gdy SVG nie podaje współrzędnych."""
    x, y = re.search(r'\bx="(-?[\d.]+)"', img), re.search(r'\by="(-?[\d.]+)"', img)
    if not x or not y:
        return None
    gx, gy = _przesuniecie(otwarcie_grupy)
    ix, iy = _przesuniecie(img)
    return (float(x.group(1)) + gx + ix,
            float(y.group(1)) + gy + iy)


def parsuj_svg(svg):
    """Miejsca z SVG wagonu: nr, klasa, czy wolne, specjalne (kod miejsca specjalnego),
    xy (polozenie w wagonie, potrzebne do odleglosci delta)."""
    wynik = []
    wym = re.search(r'<svg[^>]*\bwidth="([\d.]+)"[^>]*\bheight="([\d.]+)"', svg)
    wym = (float(wym.group(1)), float(wym.group(2))) if wym else None
    for m in re.finditer(r'<g id="[^"]*-grp-[^"]*"[^>]*aria-label="([^"]*)">(.*?)</g>', svg, re.S):
        opis, cialo = m.groups()
        nr = re.search(r"Miejsce (\d+) klasa (\d)", opis)
        img = re.search(r'<image[^>]*class="place"[^>]*>', cialo)
        if not nr or not img:
            continue
        spec = re.search(r"<eic:special[^>]*>", cialo)
        ref = re.search(r'\bref="(\d+)"', spec.group(0)) if spec else None
        status = re.search(r'status="(\d)"', img.group(0))
        otwarcie = m.group(0)[:m.group(0).index(">") + 1]
        wynik.append({
            "xy": _polozenie(otwarcie, img.group(0)),
            "wym": wym,
            "nr": int(nr.group(1)), "klasa": int(nr.group(2)),
            "wolne": bool(status) and status.group(1) == "1",
            "specjalne": ref.group(1) if ref else ("1" if "rower" in opis.lower() else ""),
        })
    return wynik