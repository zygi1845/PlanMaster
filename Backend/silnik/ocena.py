"""Funkcja oceny: ograniczenia twarde (liczone przyrostowo w Stanie) i miękkie (liczone z całego planu)."""
from __future__ import annotations

from collections import defaultdict

from .model import Instancja, Zdarzenie
from .profile import WAGA_TWARDA, Profil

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

    def __init__(self, inst: Instancja, zd: list[Zdarzenie], kg, kn):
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

    # -- sale -----------------------------------------------------------
    def _koszt_sali(self, r: int, wpisy: list[tuple[int, int]]) -> int:
        sala = self.inst.sale[r]
        k = 0
        for w in (1, 2):
            tu = [rozm for b, rozm in wpisy if b & w]
            if len(tu) > sala.max_grup:
                k += len(tu) - sala.max_grup
            elif sala.max_grup > 1 and sum(tu) > sala.pojemnosc:
                k += 1
        return k

    def koszt(self, e: Zdarzenie, d: int, s: int, sale: tuple[int, ...]) -> int:
        """Liczba naruszeń twardych, które doda wstawienie e w (d, s) z salami `sale`."""
        h = e.twarde_startu.get((d, s), 0) if e.twarde_startu else 0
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


def zbuduj_stan(inst: Instancja, zd: list[Zdarzenie], kg, kn, geny: list[Gen]) -> Stan:
    st = Stan(inst, zd, kg, kn)
    for e, g in zip(zd, geny):
        st.wstaw(e, g)
    return st


# ----------------------------------------------------------------------
# ograniczenia miękkie
# ----------------------------------------------------------------------
def miekkie(inst: Instancja, profil: Profil, zd: list[Zdarzenie], geny: list[Gen],
            szczegoly: bool = False) -> tuple[float, dict]:
    S = inst.siatka.S
    tygodnie = (1, 2) if any(e.bity != 3 for e in zd) else (1,)
    mnoznik_tyg = 1.0 / len(tygodnie)

    preferencje = 0.0
    uzycie: dict[tuple[int, int, int], list[int]] = {}
    naucz: dict[tuple[int, int], set[int]] = defaultdict(set)
    przedm: dict[tuple[int, int, int], int] = defaultdict(int)
    przedm_blok: dict[tuple[int, int, int], int] = defaultdict(int)

    for e, (d, s, _) in zip(zd, geny):
        preferencje += e.koszt_startu.get((d, s), 0.0)
        for w in tygodnie:
            if e.bity & w:
                for j, m in e.maska.items():
                    tab = uzycie.get((j, d, w))
                    if tab is None:
                        tab = uzycie[(j, d, w)] = [0] * S
                    for x in range(s, s + e.dl):
                        tab[x] |= m
        for t in e.nauczyciele:
            naucz[(t, d)].update(range(s, s + e.dl))
        for k in e.kursy:
            klucz = (k.grupa_id, k.przedmiot_id, d)
            przedm[klucz] += e.dl
            if e.dl > przedm_blok[klucz]:
                przedm_blok[klucz] = e.dl

    okienka_u = 0.0
    ponad_limit = 0.0
    for (j, d, w), tab in uzycie.items():
        jedn = inst.jedn_po_id.get(j)
        atomow = jedn.atomow if jedn else max(tab).bit_length()
        limit = profil.limit_dzienny(bool(jedn and jedn.sportowa))
        for i in range(atomow):
            bit = 1 << i
            zaj = [x for x in range(S) if tab[x] & bit]
            if not zaj:
                continue
            n = len(zaj)
            okienka_u += (zaj[-1] - zaj[0] + 1 - n) * mnoznik_tyg
            if n > limit:
                ponad_limit += (n - limit) * mnoznik_tyg

    okienka_n = 0.0
    dni_pracy: dict[int, int] = defaultdict(int)
    for (t, d), sloty in naucz.items():
        n = inst.naucz_po_id[t]
        dni_pracy[t] += 1
        luka = max(sloty) - min(sloty) + 1 - len(sloty)
        if luka:
            okienka_n += luka * (profil.waga_okienek_naucz_avoid if n.tryb_okienek == "avoid"
                                 else profil.waga_okienek_nauczycieli)
    zwarte = sum(profil.waga_zwartych_dni * ile for t, ile in dni_pracy.items()
                 if inst.naucz_po_id[t].zwarte_dni)

    limit_przedm = 0.0
    for (g, p, d), h in przedm.items():
        pr = inst.przedm_po_id.get(p)
        if pr is None:
            continue
        limit = max(pr.limit_dzienny, przedm_blok[(g, p, d)])  # jeden blok (np. 3 h praktyk) zawsze wolno
        if h > limit:
            waga = pr.waga_limitu if pr.waga_limitu is not None else profil.waga_limitu_przedmiotu
            limit_przedm += (h - limit) * waga

    suma = (preferencje
            + okienka_u * profil.waga_okienek_uczniow
            + ponad_limit * profil.waga_max_dziennie
            + okienka_n + zwarte + limit_przedm)
    if not szczegoly:
        return suma, {}
    return suma, {
        "preferencje_i_okna": round(preferencje, 2),
        "okienka_uczniow_h": round(okienka_u, 2),
        "lekcje_ponad_limit_dzienny_h": round(ponad_limit, 2),
        "kara_okienek_nauczycieli": round(okienka_n, 2),
        "kara_dni_pracy": round(zwarte, 2),
        "kara_limitu_przedmiotu": round(limit_przedm, 2),
    }


def ocen(inst, profil, zd, kg, kn, geny, stan: Stan | None = None) -> tuple[float, int, float]:
    if stan is None:
        stan = zbuduj_stan(inst, zd, kg, kn, geny)
    m, _ = miekkie(inst, profil, zd, geny)
    return -(WAGA_TWARDA * stan.twarde + m), stan.twarde, m
