// Strona pociagu: trasa + sklad (1 zapytanie /api/trasa), potem szukanie jednego miejsca na calej trasie
// wagon po wagonie (/api/wagon). Gdy go nie ma, ukladamy przejazd z kilku miejsc (/api/plan/...),
// a na zadanie sprawdzamy mozliwosc zakupu biletu stojacego (/api/weryfikuj).
const q = new URLSearchParams(location.search);
const $ = (id) => document.getElementById(id);
const baza = new URLSearchParams({
  kategoria: q.get("kategoria") || "", numer: q.get("numer") || "", od: q.get("od") || "",
  do: q.get("do") || "", odjazd: q.get("odjazd") || "",
});
const REZERWACJA_S = 15 * 60;             // czas tymczasowej rezerwacji w PKP (zgodnie z komunikatem w oknie "Uwaga")

let trasa = null;
let przebieg = 0;                         // numer biezacego szukania (zeby przerwac poprzednie)
let zadanieId = null;
let zegary = [];                          // aktywne odliczania (czas wyszukiwania, rezerwacja)

const pauza = (ms) => new Promise((r) => setTimeout(r, ms));
const mmss = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const hhmm = (iso) => (iso || "").slice(11, 16);
async function json(r) {                  // serwer czasem zwraca strone HTML z bledem zamiast JSON
  try { return await r.json(); } catch (e) { throw new Error(`Błąd serwera (${r.status}).`); }
}
const zl = (grosze) => `${(grosze / 100).toFixed(2).replace(".", ",")} zł`;
function el(tag, klasa, tekst) {
  const e = document.createElement(tag);
  if (klasa) e.className = klasa;
  if (tekst !== undefined) e.textContent = tekst;
  return e;
}
function zegar(fn, ms = 1000) { const id = setInterval(fn, ms); zegary.push(id); return id; }
function stopZegary() { zegary.forEach(clearInterval); zegary = []; }
function blad(tekst) { const b = $("blad"); b.textContent = tekst; b.hidden = false; }
function minuty(m) {
  if (m === null || m === undefined) return "";
  return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`;
}
function czasTrwania(od, do_) {            // "09:21", "11:02" -> "01:41h"
  const f = (t) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5));
  let d = f(do_) - f(od); if (d < 0) d += 1440;
  return `${String(Math.floor(d / 60)).padStart(2, "0")}:${String(d % 60).padStart(2, "0")}h`;
}

const IKONA_FOTEL = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#f07b1d" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3v9a2 2 0 0 0 2 2h8"/><path d="M7 3h3v8"/><path d="M9 14v6M17 14v6M7 20h12"/></svg>';
const IKONA_STOI = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#f07b1d" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="5" r="2.2"/><path d="M12 8v7M8 11l4-1 4 1M12 15l-3 6M12 15l3 6"/></svg>';

// ---------------- trasa po lewej ----------------
function rysujTrase(t) {
  $("tytul").textContent = `${baza.get("od")} → ${baza.get("do")}`;
  const p = $("podtytul");
  p.replaceChildren(el("b", "", `${baza.get("kategoria")} ${baza.get("numer")} ${q.get("nazwa") || ""}`.trim()),
    document.createTextNode(` · ${t.data} · ${t.odjazd} – ${t.przyjazd} · ${t.stacje.length} stacji`));
  $("wczytywanie").hidden = true;
  const box = $("stacje");
  box.replaceChildren();
  t.stacje.forEach((s, i) => {
    const row = el("div", "p-st");
    const nazwa = el("div"); nazwa.append(el("b", "", s.nazwa), el("small", "", `peron ${s.peron || "–"} · tor ${s.tor || "–"}`));
    row.append(el("span", "d"), nazwa, el("span", "g", hhmm(s.odjazd || s.przyjazd)));
    box.appendChild(row);
    if (i < t.stacje.length - 1) box.appendChild(el("div", "p-gap", minuty(s.minuty_do_nastepnej)));
  });
}

// ---------------- klasa: jedyna opcja uzytkownika ----------------
function ustawKlasy(o) {
  const wylacz = (id, ok, powod) => {
    const c = $(id);
    c.disabled = !ok;
    if (!ok) { c.checked = false; c.parentElement.title = powod; c.parentElement.classList.add("nieaktywna"); }
  };
  wylacz("k1", o.klasa1, "Ten pociąg nie ma wagonów 1. klasy na tej trasie");
  wylacz("k2", o.klasa2, "Ten pociąg nie ma wagonów 2. klasy na tej trasie");

}
// zaznaczona jedna klasa = tylko ta klasa; nic nie zaznaczone = obojetnie, bierzemy obie klasy
const wybraneKlasy = () => { const w = [1, 2].filter((k) => $("k" + k).checked); return w.length ? w : [1, 2]; };

// ---------------- elementy wyniku ----------------
function komunikat(klasa, tytul, podpis) {
  const m = el("div", `p-msg ${klasa}`);
  m.appendChild(el("i"));
  const t = el("div", "", tytul);
  if (podpis) t.appendChild(el("small", "", podpis));
  m.appendChild(t);
  return m;
}
// panel z paskiem, czasem od startu i przyciskiem Anuluj; czas tylko informacyjny, bez liczby zapytan
function panelPostepu(opis, poAnulowaniu) {
  const root = el("div", "p-postep");
  const czas = el("p", "", "Minęło 00:00");
  const pasek = el("b");
  const bar = el("div", "p-bar"); bar.appendChild(pasek);
  const anuluj = el("button", "p-btn", "Anuluj");
  root.append(el("p", "", opis), czas, bar, anuluj);
  const t0 = Date.now();
  zegar(() => { czas.textContent = `Minęło ${mmss((Date.now() - t0) / 1000)}`; });
  anuluj.onclick = poAnulowaniu;
  return { root, ustaw: (u) => { pasek.style.width = `${Math.round(Math.max(0.03, Math.min(1, u)) * 100)}%`; } };
}
function szukanie(wl) { $("szukaj").disabled = wl || !trasa || !trasa.wagony.length; }

async function anulujSzukanie(wynik) {
  przebieg++; stopZegary();
  if (zadanieId) { try { await fetch("/api/plan/anuluj?id=" + zadanieId, { method: "POST" }); } catch (e) { /* brak sieci */ } }
  wynik.replaceChildren(el("p", "p-sekcja", "Wyszukiwanie przerwane."));
  szukanie(false);
}

// ---------------- 1. jedno miejsce na calej trasie ----------------
async function szukaj() {
  const moj = ++przebieg;
  stopZegary(); zadanieId = null;
  const wynik = $("wynik");
  const klasy = wybraneKlasy();
  if (!klasy.length) { wynik.replaceChildren(komunikat("p-no", "Wybierz co najmniej jedną klasę.")); return; }
  const wagony = trasa.wagony.filter((w) => w.klasy.some((k) => klasy.includes(k)));
  if (!wagony.length) { wynik.replaceChildren(komunikat("p-no", "Żaden wagon w tym pociągu nie spełnia wybranych opcji.")); return; }

  szukanie(true);
  const panel = panelPostepu("To powinno zająć kilka sekund", () => anulujSzukanie(wynik));
  wynik.replaceChildren(el("p", "p-sekcja", "Wyszukiwanie miejsca..."), panel.root);
  try {
    for (let i = 0; i < wagony.length; i++) {
      if (moj !== przebieg) return;
      panel.ustaw(i / wagony.length);
      const p = new URLSearchParams(baza);
      p.set("d", trasa.d); p.set("a", trasa.a);
      p.set("wagon", wagony[i].numer); p.set("schemat", wagony[i].schemat);
      p.set("klasy", klasy.join(","));
      const r = await fetch("/api/wagon?" + p);
      const d = await json(r);
      if (moj !== przebieg) return;
      if (!r.ok) throw new Error(d.blad || "Błąd serwera.");
      if (d.znaleziono) {                              // pierwsze pasujace miejsce - koniec
        stopZegary();
        const w = el("div", "p-wiersz");
        w.appendChild(el("i", "p-ok"));
        w.firstChild.style.background = "#1fa64a";
        const tx = el("div", "tx", "Przejazd bezpośredni jest dostępny");
        tx.appendChild(el("small", "", `wagon ${wagony[i].numer}, miejsce ${d.miejsce}, ${d.klasa}. klasa`));
        w.appendChild(tx);
        if (d.cena != null) w.appendChild(el("span", "pr", zl(d.cena)));   // cena z PKP (sprawdzCenyLite), gdy jest
        const a = el("a", "p-kup", "KUP BILET"); a.href = trasa.bilet; a.target = "_blank"; a.rel = "noopener";
        w.appendChild(a);
        wynik.replaceChildren(el("p", "p-wynik", "Wynik:"), w);
        szukanie(false);
        return;
      }
    }
    await ulozPlan(moj, klasy);                        // nie ma jednego miejsca - uklad z kilku miejsc
  } catch (e) {
    stopZegary();
    wynik.replaceChildren(komunikat("p-no", e.message || "Nie udało się połączyć z serwerem."));
    szukanie(false);
  }
}

// ---------------- 2. plan z kilku miejsc (zbieranie danych w tle) ----------------
async function ulozPlan(moj, klasy) {
  stopZegary();
  const wynik = $("wynik");
  const brak = komunikat("p-no", "Nie ma jednego miejsca na całej trasie",
    `W wybranej klasie żadne miejsce nie jest wolne od ${baza.get("od")} do ${baza.get("do")}.`);
  const panel = panelPostepu("To powinno zająć do kilku minut", () => anulujSzukanie(wynik));
  wynik.replaceChildren(el("p", "p-wynik", "Wynik:"), brak, el("p", "p-sekcja", "Trwa wyszukiwanie przejazdu z podziałem na odcinki..."), panel.root);
  try {
    const p = new URLSearchParams(baza);
    p.set("klasy", klasy.join(","));
    const start = await fetch("/api/plan/start?" + p, { method: "POST" });
    const sd = await json(start);
    if (!start.ok) throw new Error(sd.blad || "Błąd serwera.");
    zadanieId = sd.id;
    for (;;) {
      await pauza(3000);
      if (moj !== przebieg) return;
      const r = await fetch("/api/plan/status?id=" + zadanieId);
      const d = await json(r);
      if (!r.ok) throw new Error(d.blad || "Błąd serwera.");
      if (d.stan === "blad") throw new Error(d.blad);
      if (d.stan === "anulowane") return;
      if (d.stan === "gotowe") { stopZegary(); pokazPlan(d.plan, brak); szukanie(false); return; }
      panel.ustaw(d.razem ? d.zrobione / d.razem : 0);
    }
  } catch (e) {
    stopZegary();
    wynik.replaceChildren(komunikat("p-no", e.message || "Nie udało się połączyć z serwerem."));
    szukanie(false);
  }
}

function kafelek(o) {
  const t = el("div", "p-t");
  t.dataset.od = o.od; t.dataset.do = o.do;
  const tl = el("div", "p-tl");
  tl.append(el("span", "p"), el("span", "", o.stacja_od), el("em", "", o.odjazd),
            el("span", "p"), el("span", "", o.stacja_do), el("em", "", o.przyjazd),
            el("div", o.stoi ? "m stoi" : "m", o.stoi ? "Miejsce stojące · bez gwarancji miejsca" : `Wagon ${o.wagon} · miejsce ${o.miejsce} · ${o.klasa}. klasa`));
  const cn = el("div", "p-cn");
  cn.appendChild(el("b", "", o.cena != null ? zl(o.cena) : ""));          // cena odcinka z PKP, gdy serwer ja poda
  const dl = el("span"); dl.innerHTML = o.stoi ? IKONA_STOI : IKONA_FOTEL;
  dl.appendChild(document.createTextNode(czasTrwania(o.odjazd, o.przyjazd)));
  cn.appendChild(dl);
  const kup = el("a", "p-kup", "KUP BILET"); kup.href = o.bilet; kup.target = "_blank"; kup.rel = "noopener";
  t.append(tl, cn, kup);
  return t;
}

function pokazPlan(plan, brak) {
  const wynik = $("wynik");
  const kaf = el("div", "p-kaf");
  plan.odcinki.forEach((o) => kaf.appendChild(kafelek(o)));
  wynik.replaceChildren(el("p", "p-wynik", "Wynik:"), brak,
    el("p", "p-sekcja", `Dostępny przejazd z ${plan.odcinki.length} ${plan.odcinki.length === 1 ? "odcinka" : "odcinków"}:`), kaf);
  if (!plan.odcinki.some((o) => o.stoi)) return;
  const wer = el("button", "p-wer", "Zweryfikuj możliwość zakupu biletu stojącego");
  kaf.appendChild(wer);
  wer.onclick = () => {
    $("okno").hidden = false;
    $("okno-nie").onclick = () => { $("okno").hidden = true; };
    $("okno-tak").onclick = () => { $("okno").hidden = true; weryfikuj(plan, kaf, wer); };
  };
}

// ---------------- 3. weryfikacja biletow stojacych (adres e-mail jest stala po stronie serwera) ----------------
async function weryfikuj(plan, kaf, wer) {
  wer.disabled = true; wer.textContent = "W trakcie weryfikacji";
  const przerwij = new AbortController();
  $("okno-wer").hidden = false;                                  // kolko posrodku ekranu + przycisk Anuluj
  $("wer-anuluj").onclick = () => {
    przerwij.abort();
    fetch("/api/weryfikuj/anuluj?id=" + zadanieId, { method: "POST" }).catch(() => {});   // serwer konczy po biezacym odcinku
  };
  kaf.querySelectorAll(".p-sv").forEach((e) => e.remove());
  kaf.querySelectorAll(".p-rez, .p-nota, .p-msg").forEach((e) => e.remove());
  try {
    const r = await fetch("/api/weryfikuj", { method: "POST", headers: { "content-type": "application/json" },
                                              body: JSON.stringify({ id: zadanieId }), signal: przerwij.signal });
    const d = await json(r);
    if (!r.ok) throw new Error(d.blad || "Błąd serwera.");
    let ktorykolwiekMozliwy = false;
    d.wyniki.forEach((x) => {
      const t = kaf.querySelector(`.p-t[data-od="${x.od}"][data-do="${x.do}"]`);
      if (!t) return;
      const s = el("div", "p-sv");
      if (x.status === "mozliwy") {
        ktorykolwiekMozliwy = true;
        s.classList.add("good");
        s.textContent = `✓ Bilet stojący da się kupić (stan z ${d.sprawdzono.slice(0, 5)})`;
      } else if (x.status === "odmowa") {
        s.classList.add("bad");
        s.textContent = x.kod === 577
          ? `✗ Nie można wystawić biletu bez miejsca z powodu zbyt dużej frekwencji (stan z ${d.sprawdzono.slice(0, 5)})`
          : `✗ PKP odmawia wystawienia biletu bez miejsca (kod ${x.kod}, stan z ${d.sprawdzono.slice(0, 5)})`;
        const k = t.querySelector(".p-kup"); k.classList.add("x"); k.textContent = "NIEDOSTĘPNY";
      } else {
        s.classList.add("wait");
        s.textContent = `? Nie udało się sprawdzić${x.komunikat ? " – " + x.komunikat : ""}`;
      }
      t.appendChild(s);
    });
    kaf.appendChild(el("p", "p-nota", "Wynik dotyczy chwili sprawdzenia – pula miejsc stojących zmienia się w czasie."));
    wer.textContent = "Zweryfikuj ponownie"; wer.disabled = false;
    kaf.appendChild(wer);
    if (ktorykolwiekMozliwy) odliczajRezerwacje(kaf, d.pozostalo_s || REZERWACJA_S);
  } catch (e) {
    wer.textContent = "Zweryfikuj możliwość zakupu biletu stojącego"; wer.disabled = false;
    const s = komunikat("p-no", e.name === "AbortError" ? "Weryfikację anulowano." : (e.message || "Nie udało się połączyć z serwerem."));
    kaf.appendChild(s);
  } finally {
    $("okno-wer").hidden = true;
  }
}

// odliczanie tymczasowej rezerwacji: czas na oplacenie podany przez PKP (pozostalo_s), a gdy go brak - REZERWACJA_S
function odliczajRezerwacje(kaf, sekundy) {
  const rez = el("p", "p-rez");
  kaf.insertBefore(rez, kaf.querySelector(".p-nota"));
  const koniec = Date.now() + sekundy * 1000;
  const odswiez = () => {
    const zostalo = Math.round((koniec - Date.now()) / 1000);
    if (zostalo <= 0) { rez.textContent = "Blokada miejsca stojącego wygasła."; stopZegary(); return; }
    rez.textContent = `Blokada miejsca stojącego wygaśnie za ${mmss(zostalo)}`;
  };
  odswiez();
  zegar(odswiez);
}

async function start() {
  try {
    const r = await fetch("/api/trasa?" + baza);
    const d = await json(r);
    if (!r.ok) throw new Error(d.blad || "Błąd serwera.");
    trasa = d;
    rysujTrase(d);
    ustawKlasy(d.opcje);
    if (!d.wagony.length) $("wynik").appendChild(komunikat("p-no", "PKP nie podaje składu tego pociągu – nie sprawdzimy miejsc."));
    else $("szukaj").disabled = false;
  } catch (e) {
    $("wczytywanie").hidden = true;
    blad(e.message || "Nie udało się połączyć z serwerem.");
  }
}
$("szukaj").addEventListener("click", () => {
  if ([1, 2].some((k) => $("k" + k).checked)) { szukaj(); return; }      // wybrano klase - szukamy od razu
  $("okno-klasa").hidden = false;                                         // brak wyboru klasy - najpierw ostrzezenie
  $("okno-klasa-nie").onclick = () => { $("okno-klasa").hidden = true; };
  $("okno-klasa-ok").onclick = () => { $("okno-klasa").hidden = true; szukaj(); };
});

// mozna wybrac jedna klase albo zadnej (obojetnie); dwoch naraz nie
for (const [id, drugi] of [["k1", "k2"], ["k2", "k1"]]) {
  $(id).addEventListener("change", () => {
    if ($(id).checked) $(drugi).checked = false;
    przebieg++; stopZegary(); szukanie(false);          // zmiana klasy w trakcie szukania przerywa je
  });
}
start();