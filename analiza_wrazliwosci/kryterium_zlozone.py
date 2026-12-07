"""Wykresy kryteriow zlozonych z wynikow analizy wrazliwosci.
Dla kazdej klasy (1, 2) i kazdego podzialu na okna czasowe powstaje jeden wykres z dwoma panelami:
    Z - S                              (liczba zmian miejsca minus liczba odcinkow siedzacych)
    nadplata - czas siedzenia [p.p.]   (nadplata [%] minus udzial czasu na miejscu siedzacym [%])
Linie: trasa krotka, srednia, dluga oraz wszystkie lacznie (gruba czarna). Kolko = minimum danej linii.

Uruchomienie z katalogu glownego projektu:  python analiza_wrazliwosci/kryterium_zlozone.py
Wejscie:  wyniki/wyniki_wag_kl1.csv, wyniki_wag_kl2.csv (okna 2-4 h) oraz ..._prog300.csv (okna 2-5 h)
Wyjscie:  wyniki/kryterium_kl{1,2}_okna240.png, kryterium_kl{1,2}_okna300.png
"""
import os

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.size": 9})
WYNIKI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wyniki")

OKNA = {                                  # klucz: (sufiks plikow, opis w tytule)
    "240": ("", "okna 2–4 h: krótka ≤ 2 h, średnia ≤ 4 h, długa > 4 h"),
    "300": ("_prog300", "okna 2–5 h: krótka ≤ 2 h, średnia ≤ 5 h, długa > 5 h"),
}
KATEGORIE = [("krótka", "#1f77b4"), ("średnia", "#ff7f0e"), ("długa", "#2ca02c")]
KRYTERIA = [                              # (kryterium liczone dla wiersza CSV, tytul panelu, etykieta osi y)
    (lambda d: d.Z - d.S, "Z − S", "średnia wartość Z − S"),
    (lambda d: d.nadplata_proc - d.czas_siedzenia_proc, "nadpłata − udział czasu siedzenia",
     "średnia nadpłata − udział czasu siedzenia [p.p.]"),
]


def linia(ax, d, kryterium, etykieta, kolor, grubo=False):
    """Rysuje srednie kryterium w funkcji w1 i zaznacza minimum. Zwraca w1, przy ktorym wypada minimum."""
    J = kryterium(d).groupby(d.w1).mean()
    ax.plot(J.index.values, J.values, "-o", color=kolor, label=etykieta,
            lw=3 if grubo else 1.6, ms=6 if grubo else 5, zorder=3 if grubo else 2)
    ax.plot(J.idxmin(), J.min(), "o", ms=13, mfc="none", mec=kolor, mew=1.6, zorder=4)
    return float(J.idxmin())


for klucz, (sufiks, opis) in OKNA.items():
    for k in (1, 2):
        d = pd.read_csv(os.path.join(WYNIKI, f"wyniki_wag_kl{k}{sufiks}.csv"), sep=";", encoding="utf-8-sig")
        fig, ax = plt.subplots(1, 2, figsize=(11, 4.6))
        for a, (kryterium, tytul, ylab) in zip(ax, KRYTERIA):
            minima = {"wszystkie": linia(a, d, kryterium, "wszystkie", "black", grubo=True)}
            for kat, kol in KATEGORIE:
                sub = d[d.dlugosc == kat]
                minima[kat] = linia(a, sub, kryterium, f"{kat} ({sub.nr.nunique()})", kol)
            a.set_title(tytul)
            a.set_ylabel(ylab)
            a.set_xlabel("waga zmiany miejsca $w_1$ (przy $w_2=1$)")
            a.grid(alpha=.3)
            a.legend(loc="best", framealpha=.9)
            print(f"klasa {k}, okna {klucz}, {tytul}: minimum przy w1 =", minima)
        fig.suptitle(f"Klasa {k} – {opis}")
        fig.tight_layout()
        fig.savefig(os.path.join(WYNIKI, f"kryterium_kl{k}_okna{klucz}.png"), dpi=200)
        plt.close(fig)