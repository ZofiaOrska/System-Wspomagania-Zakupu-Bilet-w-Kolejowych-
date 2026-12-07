const el = id => document.getElementById(id);

const OKNO = 4;            // tyle kafelkow naraz
const KROK = 2;            // tyle dokladamy jednym klikiem
const DNI_NAPRZOD = 30;    // dalej PKP nie ma danych

// ------------------------------- daty -------------------------------
const dwie = n => String(n).padStart(2, "0");
const dataTekst = d => `${d.getFullYear()}-${dwie(d.getMonth() + 1)}-${dwie(d.getDate())}`;
const teraz = () => { const d = new Date(); return `${dataTekst(d)} ${dwie(d.getHours())}:${dwie(d.getMinutes())}`; };
function dodajDni(data, n) {
  const [r, m, d] = data.split("-").map(Number);
  return dataTekst(new Date(r, m - 1, d + n));
}
const plData = data => data.split("-").reverse().join(".");
const DNI_SKROT = ["niedz.", "pon.", "wt.", "śr.", "czw.", "pt.", "sob."];
const DNI_PELNE = ["niedziela", "poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota"];
const MIESIACE = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września", "października", "listopada", "grudnia"];
function dzienTygodnia(data) { const [r, m, d] = data.split("-").map(Number); return new Date(r, m - 1, d).getDay(); }
const krotko = data => `${DNI_SKROT[dzienTygodnia(data)]} ${Number(data.slice(8, 10))} ${MIESIACE[Number(data.slice(5, 7)) - 1]}`;
const dlugo = data => `${DNI_PELNE[dzienTygodnia(data)]}, ${Number(data.slice(8, 10))} ${MIESIACE[Number(data.slice(5, 7)) - 1]} ${data.slice(0, 4)}`;
const czas = min => `${Math.floor(min / 60)} h ${dwie(min % 60)} min`;

// ------------------------- podpowiadanie stacji -------------------------
// male litery, bez polskich znakow (l zamiast ł itd.)
function normalizuj(t) {
  return t.toLowerCase().replace(/ł/g, "l").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}
const GLOWNA = /(glowny|glowna|gl\.?|centralna|centr\.?)$/;   // stacja glowna miasta
let stacje = [];   // [{nazwa, norm, glowna}]

function podpowiedzi(tekst) {
  const q = normalizuj(tekst).trimStart();
  const wyniki = stacje.filter(s => s.norm.startsWith(q));          // tylko od poczatku nazwy
  wyniki.sort((a, b) => {
    if (q && a.glowna !== b.glowna) return a.glowna ? -1 : 1;       // "Krakow Glowny" przed reszta
    return a.nazwa.localeCompare(b.nazwa, "pl");
  });
  return wyniki;
}

function rozwiaz(tekst) {            // wpisany tekst -> dokladna nazwa stacji albo null
  const n = normalizuj(tekst.trim());
  const s = stacje.find(x => x.norm === n);
  return s ? s.nazwa : null;
}

function Combo(input) {
  const lista = document.createElement("ul");
  lista.className = "combo-lista";
  lista.hidden = true;
  input.parentNode.appendChild(lista);
  let wyniki = [], aktywny = 0;

  const zamknij = () => { lista.hidden = true; };
  function wybierz(nazwa) { input.value = nazwa; zamknij(); }
  function zaznacz() {
    [...lista.children].forEach((li, i) => li.classList.toggle("aktywny", i === aktywny));
    const li = lista.children[aktywny];
    if (li && li.scrollIntoView) li.scrollIntoView({ block: "nearest" });
  }
  function pokaz() {
    wyniki = podpowiedzi(input.value);
    lista.innerHTML = "";
    wyniki.forEach(s => {
      const li = document.createElement("li");
      li.textContent = s.nazwa;
      li.addEventListener("mousedown", e => { e.preventDefault(); wybierz(s.nazwa); });
      lista.appendChild(li);
    });
    lista.hidden = wyniki.length === 0;
    zaznacz();
  }

  input.addEventListener("focus", () => { aktywny = 0; pokaz(); });
  input.addEventListener("input", () => { aktywny = 0; pokaz(); });
  input.addEventListener("blur", zamknij);
  input.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (lista.hidden) pokaz();
      aktywny = Math.min(aktywny + 1, wyniki.length - 1); zaznacz();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      aktywny = Math.max(aktywny - 1, 0); zaznacz();
    } else if (e.key === "Enter" && !lista.hidden && wyniki[aktywny]) {
      e.preventDefault();
      wybierz(wyniki[aktywny].nazwa);
    } else if (e.key === "Escape") {
      zamknij();
    }
  });
}

// ------------------------------ wyszukiwanie ------------------------------
// Widok pokazuje jeden dzien. st.cache = pociagi pobrane dla dni, st.trwa = pobierania w toku,
// st.s = pierwszy kafelek w oknie (null = do wyliczenia), st.blad = dzien, ktorego pobranie sie nie udalo
let st = null;
const lista = () => st.cache.get(st.dzien) || [];

function komunikat(tekst) { el("komunikat").textContent = tekst; }

function pobierz(data) {            // gotowe dni nie sa pobierane ponownie, trwajace pobieranie nie jest powtarzane
  const moj = st;
  if (moj.cache.has(data)) return Promise.resolve();
  if (moj.trwa.has(data)) return moj.trwa.get(data);
  const params = new URLSearchParams({ od: moj.odNazwa, do: moj.doNazwa, data, godzina: "00:00" });
  const p = (async () => {
    const odp = await fetch("/api/polaczenia?" + params);
    const dane = await odp.json();
    if (!odp.ok) throw new Error(dane.blad || "Błąd serwera");
    moj.cache.set(data, dane.pociagi);
  })().finally(() => moj.trwa.delete(data));
  moj.trwa.set(data, p);
  return p;
}

async function wczytaj(data) {      // pokazuje dzien od razu; w razie potrzeby pobiera go w tle (nic nie jest blokowane)
  const moj = st;
  st.dzien = data; st.s = null; st.blad = null;
  el("data").value = data;
  komunikat("");
  rysuj();
  try { await pobierz(data); }
  catch (err) {
    if (st !== moj) return;
    if (st.dzien === data) { st.blad = data; komunikat(err.message || "Nie udało się połączyć z serwerem."); rysuj(); }
    return;
  }
  if (st === moj && st.dzien === data) rysuj();       // przyszedl dzien, ktory teraz ogladamy
}

function dolna() {                  // najwczesniejszy indeks, do ktorego wolno cofnac okno (bez pociagow, ktore odjechaly)
  if (st.dzien !== st.dzisiaj) return 0;
  const t = teraz();
  const i = lista().findIndex(p => p.odjazd >= t);
  return i === -1 ? lista().length : i;
}

function indeksStartu(dzien) {      // od pelnej godziny poprzedzajacej podana, a dzisiaj nie wczesniej niz teraz
  const l = st.cache.get(dzien);
  let prog = `${dzien} ${st.godz}:00`;
  if (dzien === st.dzisiaj && prog < teraz()) prog = teraz();
  const i = l.findIndex(p => p.odjazd >= prog);
  return i === -1 ? l.length : i;
}

function kafelek(p) {
  const a = document.createElement("a");
  a.className = "kafelek";
  a.href = "/pociag?" + new URLSearchParams({
    kategoria: p.kategoria, numer: p.numer, nazwa: p.nazwa,
    odjazd: p.odjazd, przyjazd: p.przyjazd, od: st.odNazwa, do: st.doNazwa,
  });
  const nastepnyDzien = p.przyjazd.slice(0, 10) !== p.odjazd.slice(0, 10) ? " (+1)" : "";
  const kolumna = (klasa, etykieta, wartosc) => {
    const d = document.createElement("div");
    if (klasa) d.className = klasa;
    const e = document.createElement("span"); e.className = "et"; e.textContent = etykieta;
    const w = document.createElement("strong"); w.className = "wart"; w.textContent = wartosc;
    d.append(e, w);
    return d;
  };
  const dol = document.createElement("div");
  dol.className = "dol";
  dol.textContent = `${p.kategoria} ${p.nazwa} · ${plData(p.odjazd.slice(0, 10))} · ${czas(p.czas_jazdy_min)}`;
  a.append(
    kolumna("", "Godzina:", `${p.odjazd.slice(11)} — ${p.przyjazd.slice(11)}${nastepnyDzien}`),
    kolumna("prawo", "Numer pociągu:", String(p.numer)),
    dol,
  );
  return a;
}

function rysuj() {
  const dzien = st.dzien;
  el("wyniki").hidden = !dzien;
  el("szukam").hidden = !(dzien && !st.cache.has(dzien) && st.blad !== dzien);    // kolko tylko gdy dzien sie laduje
  if (!dzien) return;
  const gotowy = st.cache.has(dzien);
  if (gotowy && st.s === null) st.s = indeksStartu(dzien);

  const l = gotowy ? lista() : [];
  const okno = gotowy ? l.slice(st.s, st.s + OKNO) : [];
  el("naglowek-dnia").textContent = krotko(dzien);
  el("naglowek-dnia").title = dlugo(dzien);
  el("kafelki").replaceChildren(...okno.map(kafelek));
  el("brak").textContent = !gotowy ? (st.blad === dzien ? "Nie udało się pobrać połączeń na ten dzień." : "")
    : l.length === 0 ? "Brak bezpośrednich połączeń TLK/IC tego dnia."
    : okno.length === 0 ? "Brak kolejnych połączeń tego dnia po wybranej godzinie." : "";

  // przyciski gora/dol: tylko w obrebie wybranego dnia
  const moznaWczesniej = gotowy && st.s > dolna(), moznaPozniej = gotowy && l.length > st.s + OKNO;
  el("wczesniejsze").hidden = !gotowy;                 // przyciski pojawiaja sie dopiero, gdy lista pociagow jest wyswietlona
  el("pozniejsze").hidden = !gotowy;
  el("wczesniejsze").disabled = !moznaWczesniej;
  el("pozniejsze").disabled = !moznaPozniej;
  el("wczesniejsze").title = moznaWczesniej ? "" : (dzien === st.dzisiaj ? "Wcześniejsze połączenia już odjechały" : "To pierwsze połączenie tego dnia");
  el("pozniejsze").title = moznaPozniej ? "" : "To ostatnie połączenie tego dnia";

  // przyciski boczne: dzien wczesniej / pozniej - zawsze dostepne (w granicach zakresu), takze w trakcie ladowania
  const wstecz = dodajDni(dzien, -1), naprzod = dodajDni(dzien, 1);
  const moznaWstecz = wstecz >= st.dzisiaj, moznaNaprzod = naprzod <= st.limit;
  el("dzien-wstecz").textContent = krotko(wstecz);
  el("dzien-naprzod").textContent = krotko(naprzod);
  el("dzien-wstecz").disabled = !moznaWstecz;
  el("dzien-naprzod").disabled = !moznaNaprzod;
  el("dzien-wstecz").title = moznaWstecz ? "" : "Nie można wybrać dnia z przeszłości";
  el("dzien-naprzod").title = moznaNaprzod ? "" : `PKP udostępnia połączenia na ${DNI_NAPRZOD} dni naprzód`;
}

function odswiezZakresDaty() {        // najstarsza mozliwa data = dzisiaj (sprawdzane na biezaco)
  const dzisiaj = teraz().slice(0, 10);
  el("data").min = dzisiaj;
  el("data").max = dodajDni(dzisiaj, DNI_NAPRZOD);
}

async function szukaj(e) {
  e.preventDefault();
  odswiezZakresDaty();
  const odNazwa = rozwiaz(el("od").value), doNazwa = rozwiaz(el("do").value);
  if (!odNazwa || !doNazwa) { komunikat("Wybierz stacje z listy podpowiedzi."); return; }
  const data = el("data").value, godzina = el("godzina").value;
  const dzisiaj = teraz().slice(0, 10), limit = dodajDni(dzisiaj, DNI_NAPRZOD);
  if (!data || !godzina) { komunikat("Podaj datę i godzinę."); return; }
  if (data < dzisiaj) { komunikat("Trasa z przeszłości. Wybierz dzisiejszą lub późniejszą datę."); return; }
  if (data > limit) { komunikat(`PKP udostępnia połączenia na ${DNI_NAPRZOD} dni naprzód.`); return; }
  el("od").value = odNazwa;
  el("do").value = doNazwa;

  st = { odNazwa, doNazwa, godz: godzina.slice(0, 2), dzien: null, cache: new Map(), trwa: new Map(),
         s: null, blad: null, dzisiaj, limit };
  await wczytaj(data);
}

function przejdzDzien(delta) {         // przyciski boczne: dziala od razu, takze gdy poprzedni dzien jeszcze sie laduje
  const nowy = dodajDni(st.dzien, delta);
  if (nowy < st.dzisiaj || nowy > st.limit) return;
  wczytaj(nowy);
}

function wczesniej() {                 // gora: w obrebie dnia, bez zapytan do PKP
  st.s = Math.max(st.s - KROK, Math.min(st.s, dolna()));
  rysuj();
}

function pozniej() {                   // dol: w obrebie dnia, bez zapytan do PKP
  const koniec = Math.min(st.s + OKNO + KROK, lista().length);
  st.s = Math.max(koniec - OKNO, st.s);
  rysuj();
}

// ---------------------------------- start ----------------------------------
async function start() {
  const odp = await fetch("/api/stacje");
  stacje = (await odp.json()).map(n => ({ nazwa: n, norm: normalizuj(n), glowna: GLOWNA.test(normalizuj(n)) }));
  Combo(el("od"));
  Combo(el("do"));
  odswiezZakresDaty();
  el("data").value = teraz().slice(0, 10);
  el("godzina").value = teraz().slice(11);          // domyslnie aktualna godzina
  el("data").addEventListener("focus", odswiezZakresDaty);
  el("formularz").addEventListener("submit", szukaj);
  el("wczesniejsze").addEventListener("click", wczesniej);
  el("pozniejsze").addEventListener("click", pozniej);
  el("dzien-wstecz").addEventListener("click", () => przejdzDzien(-1));
  el("dzien-naprzod").addEventListener("click", () => przejdzDzien(1));
}
start();