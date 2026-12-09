"""Funkcja oceny wg katalogu ograniczeń:

    kara = 1000 × kolizje + 10 × średnie + lekkie,  fitness = −kara

Kolizje H1–H3 liczone są przyrostowo w Stanie, kary średnie (w tym H13 – okienka uczniów
w SP/LO) i lekkie – z całego planu w funkcji `kary`."""
from __future__ import annotations

from collections import defaultdict

from .model import Instancja, Zdarzenie
import math
import re
from collections import Counter

from .profile import MNOZNIK_KOLIZJI, MNOZNIK_SREDNICH, WAGA_TWARDA, Profil

Gen = tuple[int, int, tuple[int, ...]]  # (dzień, slot startu, indeksy sal dla kursów paczki)


def konflikty_rodzin(zd: list[Zdarzenie]) -> tuple[list[set[int]], list[set[int]]]:
    """Statyczne relacje: które rodziny zdarzeń nie mogą się nakładać w czasie
    (wspólni uczniowie albo wspólny nauczyciel, z uwzględnieniem tygodni A/B)."""
    rodziny: dict[int, Zdarzenie] = {}
    for e in zd:
        rodziny.setdefault(e.rodzina, e)
    n = max(rodziny) + 1 if rodziny else 0
    kg: list[set[int]] = [set() for _ in range(n)]
    kn: list[set[int]] = [set() for _ in range(n)]
    po_jedn: dict[int, list[int]] = defaultdict(list)
    po_naucz: dict[int, list[int]] = defaultdict(list)
    for f, e in rodziny.items():
        for j in e.maska:
            po_jedn[j].append(f)
        for t in e.nauczyciele:
            po_naucz[t].append(f)
    for f, e in rodziny.items():
        kand = set()
        for j in e.maska:
            kand.update(po_jedn[j])
        for g in kand:
            o = rodziny[g]
            if not (e.bity & o.bity):
                continue
            if any(ga.koliduje(gb) for ga in e.grupy for gb in o.grupy):
                kg[f].add(g)
        for t in e.nauczyciele:
            for g in po_naucz[t]:
                if e.bity & rodziny[g].bity:
                    kn[f].add(g)
    return kg, kn


class Stan:
    """Obsadzenie siatki; pozwala tanio liczyć koszt twardy wstawienia zdarzenia."""

    def __init__(self, inst: Instancja, zd: list[Zdarzenie], kg, kn, okienka: bool = False):
        self.inst = inst
        self.zd = zd
        self.kg = kg
        self.kn = kn
        self.komorki: dict[tuple[int, int], list[int]] = defaultdict(list)
        self.sale: dict[tuple[int, int, int], list[tuple[int, int]]] = defaultdict(list)
        self.poz: list[Gen | None] = [None] * len(zd)
        self.twarde = 0
        self.rozm = [[inst.grupa_po_id[k.grupa_id].rozmiar for k in e.kursy] for e in zd]
        self.blokady = [_blokady(sala) for sala in inst.sale]
        # okienka uczniów (H13) liczone przyrostowo, żeby budowa planu i naprawa je usuwały;
        # self.twarde zawiera wtedy także self.okienka (suma luk po uczniach, heurystyka dla H13)
        self.ok = okienka
        self.okienka = 0
        self.tyg = (1, 2) if any(e.bity != 3 for e in zd) else (1,)
        self.atomy: dict[tuple[int, int, int, int], list[int]] = {}

    # -- sale -----------------------------------------------------------
    def _koszt_sali(self, r: int, wpisy: list[tuple[int, int]]) -> int:
        sala = self.inst.sale[r]
        k = 0
        for w in (1, 2):
            tu = [rozm for b, rozm in wpisy if b & w]
            if len(tu) > sala.max_grup:          # H3; brak miejsc to M1/S1 (kary, nie kolizje)
                k += len(tu) - sala.max_grup
        return k

    def _luki(self, e: Zdarzenie, d: int, s: int) -> int:
        """O ile wzrośnie suma okienek uczniów po wstawieniu e w (d, s) (może być ujemne)."""
        S = self.inst.siatka.S
        delta = 0
        for w in self.tyg:
            if not e.bity & w:
                continue
            for j, m in e.maska.items():
                b = m
                while b:
                    bit = b & -b
                    b ^= bit
                    tab = self.atomy.get((j, d, w, bit))
                    if tab is None:
                        continue                      # pierwszy blok dnia nie tworzy luki
                    zaj = [x for x in range(S) if tab[x]]
                    przed = zaj[-1] - zaj[0] + 1 - len(zaj)
                    nowe = set(zaj).union(range(s, s + e.dl))
                    po = max(nowe) - min(nowe) + 1 - len(nowe)
                    delta += po - przed
        return delta

    def _zapisz_atomy(self, e: Zdarzenie, d: int, s: int, znak: int) -> None:
        S = self.inst.siatka.S
        for w in self.tyg:
            if not e.bity & w:
                continue
            for j, m in e.maska.items():
                b = m
                while b:
                    bit = b & -b
                    b ^= bit
                    klucz = (j, d, w, bit)
                    tab = self.atomy.get(klucz)
                    if tab is None:
                        tab = self.atomy[klucz] = [0] * S
                    for x in range(s, s + e.dl):
                        tab[x] += znak
                    if znak < 0 and not any(tab):
                        del self.atomy[klucz]

    def koszt(self, e: Zdarzenie, d: int, s: int, sale: tuple[int, ...]) -> int:
        """Liczba naruszeń twardych, które doda wstawienie e w (d, s) z salami `sale`."""
        h = e.twarde_startu.get((d, s), 0) if e.twarde_startu else 0
        if self.ok:
            h += self._luki(e, d, s)
        f = e.rodzina
        kgf, knf = self.kg[f], self.kn[f]
        zd = self.zd
        rozm = self.rozm[e.idx]
        for x in range(s, s + e.dl):
            for oi in self.komorki.get((d, x), ()):
                of = zd[oi].rodzina
                if of in kgf:
                    h += 1
                if of in knf:
                    h += 1
            if sale:
                dodane: dict[int, list[tuple[int, int]]] = {}
                for ci, r in enumerate(sale):
                    if r < 0:
                        continue
                    if (d, x) in self.blokady[r]:
                        h += 1
                    przed = dodane.get(r)
                    if przed is None:
                        przed = self.sale.get((r, d, x))
                        if not przed:
                            dodane[r] = [(e.bity, rozm[ci])]
                            continue
                        przed = list(przed)
                    po = przed + [(e.bity, rozm[ci])]
                    h += self._koszt_sali(r, po) - self._koszt_sali(r, przed)
                    dodane[r] = po
        return h

    def wstaw(self, e: Zdarzenie, gen: Gen) -> int:
        d, s, sale = gen
        h = self.koszt(e, d, s, sale)
        if self.ok:
            self.okienka += self._luki(e, d, s)
            self._zapisz_atomy(e, d, s, 1)
        for x in range(s, s + e.dl):
            self.komorki[(d, x)].append(e.idx)
            for ci, r in enumerate(sale):
                if r >= 0:
                    self.sale[(r, d, x)].append((e.bity, self.rozm[e.idx][ci]))
        self.poz[e.idx] = gen
        self.twarde += h
        return h

    def usun(self, e: Zdarzenie) -> int:
        gen = self.poz[e.idx]
        if gen is None:
            return 0
        d, s, sale = gen
        for x in range(s, s + e.dl):
            self.komorki[(d, x)].remove(e.idx)
            for ci, r in enumerate(sale):
                if r >= 0:
                    self.sale[(r, d, x)].remove((e.bity, self.rozm[e.idx][ci]))
        self.poz[e.idx] = None
        if self.ok:
            self._zapisz_atomy(e, d, s, -1)
            self.okienka -= self._luki(e, d, s)
        h = self.koszt(e, d, s, sale)
        self.twarde -= h
        return h

    def konflikty(self, e: Zdarzenie) -> int:
        """Naruszenia, w których bierze udział e (przy obecnym położeniu)."""
        gen = self.poz[e.idx]
        if gen is None:
            return 0
        h = self.usun(e)
        self.wstaw(e, gen)
        return h

    def wolna_sala(self, e: Zdarzenie, ci: int, d: int, s: int, zajete: list[int], rng) -> int:
        """Najlepsza sala dla kursu ci zdarzenia e w terminie (d, s)."""
        kand = e.sale_kandydaci[ci]
        if not kand:
            return -1
        najl, najk = -1, None
        start = rng.randrange(len(kand))
        for i in range(len(kand)):
            r = kand[(start + i) % len(kand)]
            blok = self.blokady[r]
            k = 0
            for x in range(s, s + e.dl):
                if (d, x) in blok:
                    k += 1
                wpisy = list(self.sale.get((r, d, x), ()))
                wpisy += [(e.bity, self.rozm[e.idx][cj]) for cj, rr in enumerate(zajete) if rr == r]
                if not wpisy:
                    continue
                po = wpisy + [(e.bity, self.rozm[e.idx][ci])]
                k += self._koszt_sali(r, po) - self._koszt_sali(r, wpisy)
            if k == 0:
                return r
            if najk is None or k < najk:
                najl, najk = r, k
        return najl

    def dobierz_sale(self, e: Zdarzenie, d: int, s: int, rng) -> tuple[int, ...]:
        zajete: list[int] = []
        for ci in range(len(e.kursy)):
            zajete.append(self.wolna_sala(e, ci, d, s, zajete, rng))
        return tuple(zajete)


def _blokady(sala) -> set[tuple[int, int]]:
    if sala.dostepnosc is None:
        return set()
    return {(d, x) for d, wiersz in enumerate(sala.dostepnosc) for x, ok in enumerate(wiersz) if not ok}


def _dost(tab, d: int, x: int) -> bool:
    if d >= len(tab) or x >= len(tab[d]):
        return True
    return bool(tab[d][x])


def zbuduj_stan(inst: Instancja, zd: list[Zdarzenie], kg, kn, geny: list[Gen], okienka: bool = False) -> Stan:
    st = Stan(inst, zd, kg, kn, okienka)
    for e, g in zip(zd, geny):
        st.wstaw(e, g)
    return st


# ----------------------------------------------------------------------
# H13 oraz kary średnie i lekkie (liczone z całego planu)
# ----------------------------------------------------------------------
_PRZEDMIOTY_S6 = re.compile(r"(^|[^a-ząćęłńóśźż])wf([^a-ząćęłńóśźż]|$)|wychowanie fizyczne|religi|etyk|wychowawc",
                            re.IGNORECASE)
_FORMA = re.compile(r"\s*\((w|c|ć|ćw|cw|l|lab|p|ps|s|k)\)\s*$", re.IGNORECASE)
_STATYCZNE: dict[int, tuple] = {}


def _czy_wyklad(k) -> bool:
    r = (k.rodzaj or "").lower()
    return r.startswith("wyk") or r in ("w", "lecture")


def _statyczne(inst: Instancja, profil: Profil, zd: list[Zdarzenie]) -> dict:
    """Własności zdarzeń niezależne od planu (liczone raz na listę zdarzeń)."""
    zapis = _STATYCZNE.get(id(zd))
    if zapis is not None and zapis[0] is zd and zapis[1] is profil:
        return zapis[2]
    D, S = inst.siatka.D, inst.siatka.S
    wyk = [all(_czy_wyklad(k) for k in e.kursy) for e in zd]
    spec = []
    klucze_s21 = []
    tyg_godz: dict[tuple[int, int], float] = defaultdict(float)
    godz_naucz: dict[int, float] = defaultdict(float)
    for e in zd:
        nazwy = [inst.przedm_po_id[k.przedmiot_id].nazwa if k.przedmiot_id in inst.przedm_po_id else ""
                 for k in e.kursy]
        spec.append(any(_PRZEDMIOTY_S6.search(n) for n in nazwy))
        kl = set()
        for k, n in zip(e.kursy, nazwy):
            baza = _FORMA.sub("", n).strip().lower()
            for j in inst.grupa_po_id[k.grupa_id].maska:
                kl.add((j, baza))
            tyg_godz[(k.grupa_id, k.przedmiot_id)] += e.dl
        klucze_s21.append(kl)
        waga = 1.0 if e.bity == 3 else 0.5
        for t in e.nauczyciele:
            godz_naucz[t] += e.dl * waga
    # S11: oczekiwane godziny nauczyciela w dniu, proporcjonalnie do dostępności
    oczekiwane: dict[int, list[int]] = {}
    for n in inst.nauczyciele:
        h = godz_naucz.get(n.id, 0.0)
        if not h or n.zwarte_dni:
            continue
        dost = [sum(1 for x in range(S) if _pref_n(n.dostepnosc, d, x) > 0) for d in range(D)]
        suma = sum(dost)
        if suma:
            oczekiwane[n.id] = [round(h * a / suma) for a in dost]
    wynik = {
        "wyk": wyk, "spec": spec, "s21": klucze_s21, "tyg_godz": dict(tyg_godz), "oczekiwane": oczekiwane,
        "tygodnie": (1, 2) if any(e.bity != 3 for e in zd) else (1,),
        "rozm": [[inst.grupa_po_id[k.grupa_id].rozmiar for k in e.kursy] for e in zd],
        "dni_tyg": [inst.siatka.dzien_tygodnia(d) for d in range(D)],
    }
    _STATYCZNE.clear()
    _STATYCZNE[id(zd)] = (zd, profil, wynik)
    return wynik


def _pref_n(dost, d: int, x: int) -> int:
    if not dost or d >= len(dost) or x >= len(dost[d]):
        return 5
    return int(dost[d][x])


def kary(inst: Instancja, profil: Profil, zd: list[Zdarzenie], geny: list[Gen],
         szczegoly: bool = False) -> tuple[float, float, float, dict]:
    """Zwraca (kolizje spoza Stanu – obecnie 0, punkty średnie, punkty lekkie, rozbicie).
    H13 (okienka uczniów w SP/LO) jest na poziomie średnim: h13_godzina pkt za godzinę."""
    st = _statyczne(inst, profil, zd)
    S = inst.siatka.S
    tryb = profil.tryb
    szkola = tryb in ("SP", "LO")
    uczelnia = tryb == "U"
    zjazdy = tryb == "Z"
    tygodnie = st["tygodnie"]
    mt = 1.0 / len(tygodnie)
    wyk, rozm = st["wyk"], st["rozm"]

    m10 = terminy = 0.0
    uzycie: dict[tuple[int, int, int], list[int]] = {}
    zajec: dict[tuple[int, int, int], dict[int, int]] = {}
    naucz: dict[tuple[int, int], set[int]] = defaultdict(set)
    przedm: dict[tuple[int, int, int], int] = defaultdict(int)
    przedm_sloty: dict[tuple[int, int, int], set[int]] = defaultdict(set)
    przedm_blok: dict[tuple[int, int, int], int] = defaultdict(int)
    sale_przedm: dict[tuple[int, int], Counter] = defaultdict(Counter)
    oblozenie: dict[tuple[int, int, int, int], int] = defaultdict(int)
    wyklad_w_sali: set[tuple[int, int, int, int]] = set()

    for e, (d, s, sale) in zip(zd, geny):
        m10 += e.koszt_sredni_startu.get((d, s), 0.0)
        terminy += e.koszt_lekki_startu.get((d, s), 0.0)
        for w in tygodnie:
            if not e.bity & w:
                continue
            for j, m in e.maska.items():
                tab = uzycie.get((j, d, w))
                if tab is None:
                    tab = uzycie[(j, d, w)] = [0] * S
                for x in range(s, s + e.dl):
                    tab[x] |= m
                if uczelnia:
                    licz = zajec.setdefault((j, d, w), {})
                    b = m
                    while b:
                        bit = b & -b
                        licz[bit] = licz.get(bit, 0) + 1
                        b ^= bit
        for t in e.nauczyciele:
            naucz[(t, d)].update(range(s, s + e.dl))
        for ci, k in enumerate(e.kursy):
            kl = (k.grupa_id, k.przedmiot_id, d)
            przedm[kl] += e.dl
            przedm_sloty[kl].update(range(s, s + e.dl))
            if e.dl > przedm_blok[kl]:
                przedm_blok[kl] = e.dl
            r = sale[ci] if ci < len(sale) else -1
            if r < 0:
                continue
            sale_przedm[(k.grupa_id, k.przedmiot_id)][r] += 1
            for w in tygodnie:
                if e.bity & w:
                    for x in range(s, s + e.dl):
                        oblozenie[(r, d, x, w)] += rozm[e.idx][ci]
                        if wyk[e.idx]:
                            wyklad_w_sali.add((r, d, x, w))

    # sale: M1 (poza wykładami), S1 (wykłady na uczelni i zjazdach)
    m1 = s1 = 0.0
    for klucz, osob in oblozenie.items():
        nad = osob - inst.sale[klucz[0]].pojemnosc
        if nad > 0:
            if klucz in wyklad_w_sali and (uczelnia or zjazdy):
                s1 += nad * mt
            else:
                m1 += nad * mt

    # uczniowie / studenci: H13 lub S4, S18, S23; pierwsza i ostatnia godzina dnia klasy (S6, S17)
    h13 = s4 = s18 = s23 = 0.0
    dni_klasy: dict[tuple[int, int], list[int]] = defaultdict(list)
    granice: dict[tuple[int, int, int], tuple[int, int]] = {}
    for (j, d, w), tab in uzycie.items():
        jedn = inst.jedn_po_id.get(j)
        atomow = jedn.atomow if jedn else max(tab).bit_length()
        limit = profil.limit_dzienny(bool(jedn and jedn.sportowa))
        luka_max = n_max = 0
        pierwsza, ostatnia = S, -1
        for i in range(atomow):
            bit = 1 << i
            zaj = [x for x in range(S) if tab[x] & bit]
            if not zaj:
                continue
            n = len(zaj)
            luka = zaj[-1] - zaj[0] + 1 - n
            luka_max = max(luka_max, luka)
            n_max = max(n_max, n)
            pierwsza, ostatnia = min(pierwsza, zaj[0]), max(ostatnia, zaj[-1])
        if n_max == 0:
            continue
        granice[(j, d, w)] = (pierwsza, ostatnia)
        if szkola:
            h13 += luka_max * mt
        else:
            s4 += luka_max * mt * profil.s4_godzina
        if n_max > limit:
            s18 += (n_max - limit) * mt * profil.s18_godzina
        dni_klasy[(j, w)].append(n_max)
        if uczelnia:
            licz = zajec.get((j, d, w))
            if licz and max(licz.values()) <= 2:
                s23 += mt * profil.s23_dzien
    if profil.max_roznica_dni is not None:
        for lista in dni_klasy.values():
            if len(lista) >= 2:
                nad = max(lista) - min(lista) - profil.max_roznica_dni
                if nad > 0:
                    s18 += nad * mt * profil.s18_roznica

    # nauczyciele: M3 (U) / S3 (pozostałe), S11, S19
    m3 = s3 = s11 = s19 = 0.0
    dni_z_okienkiem: dict[int, int] = defaultdict(int)
    godz_w_dniu: dict[int, dict[int, int]] = defaultdict(dict)
    for (t, d), sloty in naucz.items():
        n = inst.naucz_po_id[t]
        godz_w_dniu[t][d] = len(sloty)
        if tryb == "SP" and len(sloty) > 8:
            s19 += (len(sloty) - 8) * profil.s19_godzina
        if n.tryb_okienek == "allowed":
            continue
        luka = max(sloty) - min(sloty) + 1 - len(sloty)
        if not luka:
            continue
        dni_z_okienkiem[t] += 1
        h = luka if n.tryb_okienek == "avoid" else max(0, luka - 1)
        if uczelnia:
            m3 += h * profil.m3_godzina
        else:
            s3 += h * profil.s3_godzina
    for t, ile in dni_z_okienkiem.items():
        nad = ile - (0 if inst.naucz_po_id[t].tryb_okienek == "avoid" else 3)
        if nad > 0:
            if uczelnia:
                m3 += nad * profil.m3_dzien
            else:
                s3 += nad * profil.s3_dzien
    for t, ocz in st["oczekiwane"].items():
        fakt = godz_w_dniu.get(t, {})
        s11 += sum(abs(fakt.get(d, 0) - o) for d, o in enumerate(ocz)) * profil.s11_godzina

    # przedmioty: M11, S5 (SP, LO), S22; sale: S9
    m11 = s5 = s22 = s9 = 0.0
    tyg_godz = st["tyg_godz"]
    for kl, h in przedm.items():
        g, p, d = kl
        blok = przedm_blok[kl]
        if szkola:
            pr = inst.przedm_po_id.get(p)
            lim = pr.limit_dzienny if pr is not None and pr.limit_dzienny < 99 else profil.limit_przedmiotu_domyslny
            lim = max(lim, blok)  # jeden blok (np. 3 h praktyk) zawsze wolno
            if h > lim:
                m11 += (h - lim) * profil.m11_godzina
            tyg = tyg_godz.get((g, p), h)
            lim5 = max(1 if tyg <= 4 else math.ceil(tyg / 4), blok)
            if h > lim5:
                s5 += (h - lim5) * profil.s5_godzina
        if h >= 2:
            sl = sorted(przedm_sloty[kl])
            przerw = sum(1 for a, b in zip(sl, sl[1:]) if b != a + 1)
            s22 += przerw * profil.s22_rozbicie
    for licznik in sale_przedm.values():
        if len(licznik) > 1:
            s9 += (sum(licznik.values()) - max(licznik.values())) * profil.s9_odstepstwo

    # S6 (SP, LO), S17 (Z), S21 (U): zależne od położenia względem innych zajęć
    s6 = s17 = s21 = 0.0
    if szkola or zjazdy or uczelnia:
        pierwszy_wyklad: dict[tuple[int, str], int] = {}
        if uczelnia:
            for e, (d, s, _) in zip(zd, geny):
                if wyk[e.idx]:
                    for kl in st["s21"][e.idx]:
                        if d * S + s < pierwszy_wyklad.get(kl, 10 ** 9):
                            pierwszy_wyklad[kl] = d * S + s
        dni_tyg = st["dni_tyg"]
        for e, (d, s, _) in zip(zd, geny):
            srodek = None
            if (szkola and st["spec"][e.idx]) or (zjazdy and wyk[e.idx] and dni_tyg[d] in ("So", "Nd")):
                srodek = False
                for j in e.maska:
                    for w in tygodnie:
                        gr = granice.get((j, d, w))
                        if gr and gr[0] < s and s + e.dl - 1 < gr[1]:
                            srodek = True
                if srodek:
                    if szkola:
                        s6 += profil.s6_lekcja
                    else:
                        s17 += profil.s17_wyklad
            if uczelnia and not wyk[e.idx]:
                if any(d * S + s < pierwszy_wyklad[kl] for kl in st["s21"][e.idx] if kl in pierwszy_wyklad):
                    s21 += profil.s21_zajecia

    srednie = (m1 * profil.m1_osoba + m3 + m10 + m11 + h13 * profil.h13_godzina)
    lekkie = (s1 * profil.s1_osoba + terminy + s3 + s4 + s5 + s6 + s9 + s11 + s17 + s18
              + s19 + s21 + s22 + s23)
    if not szczegoly:
        return 0.0, srednie, lekkie, {}
    r = lambda v: round(v, 2)
    rozbicie = {
        "srednie_pkt": {
            "H13_okienka_uczniow": r(h13 * profil.h13_godzina),
            "M1_za_malo_miejsc_w_sali": r(m1 * profil.m1_osoba), "M3_okienka_nauczycieli": r(m3),
            "M10_dostepnosc_1": r(m10), "M11_przedmiot_ponad_limit_dzienny": r(m11),
        },
        "lekkie_pkt": {
            "S1_za_malo_miejsc_na_wykladzie": r(s1 * profil.s1_osoba),
            "S2_S13_S15_S16_terminy": r(terminy), "S3_okienka_nauczycieli": r(s3),
            "S4_okienka_studentow": r(s4), "S5_przedmiot_nierowno_w_tygodniu": r(s5),
            "S6_wf_religia_w_srodku_dnia": r(s6), "S9_stala_sala": r(s9),
            "S11_nierowne_dni_nauczyciela": r(s11), "S17_wyklad_w_srodku_dnia": r(s17),
            "S18_godziny_w_dniu": r(s18), "S19_nauczyciel_ponad_8h": r(s19),
            "S21_cwiczenia_przed_wykladem": r(s21), "S22_rozbite_godziny": r(s22),
            "S23_dni_z_1_2_zajeciami": r(s23),
        },
    }
    return 0.0, srednie, lekkie, rozbicie


def miekkie(inst: Instancja, profil: Profil, zd: list[Zdarzenie], geny: list[Gen],
            szczegoly: bool = False) -> tuple[float, dict]:
    """Część kary spoza Stanu: 1000 × H13 + 10 × średnie + lekkie (oraz rozbicie)."""
    h13, sr, lk, rozb = kary(inst, profil, zd, geny, szczegoly)
    return MNOZNIK_KOLIZJI * h13 + MNOZNIK_SREDNICH * sr + lk, rozb


def ocen(inst, profil, zd, kg, kn, geny, stan: Stan | None = None) -> tuple[float, float, float, float]:
    """Zwraca (fitness, kolizje, punkty średnie, punkty lekkie)."""
    if stan is None:
        stan = zbuduj_stan(inst, zd, kg, kn, geny)
    h13, sr, lk, _ = kary(inst, profil, zd, geny)
    kolizje = stan.twarde - stan.okienka + h13
    return -(MNOZNIK_KOLIZJI * kolizje + MNOZNIK_SREDNICH * sr + lk), kolizje, sr, lk
