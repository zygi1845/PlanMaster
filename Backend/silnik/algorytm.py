"""Algorytm genetyczny z naprawą lokalną (algorytm memetyczny), wspólny dla wszystkich typów szkół.

- osobnik: dla każdego zdarzenia gen (dzień, slot startu, sale),
- populacja startowa: losowo-zachłanna konstrukcja (zdarzenia najtrudniejsze najpierw),
- ocena wg katalogu: kara = 1000 × kolizje + 10 × średnie + lekkie (fitness = −kara),
- selekcja turniejowa, krzyżowanie równomierne (każdy gen (termin, sale) od jednego z rodziców
  z prawdopodobieństwem 0,5),
- mutacja: dziecko mutowane z p = 0,2; każdy gen z p = 2/G (co najmniej jeden), jeden z trzech
  ruchów po 1/3: przeniesienie terminu, zmiana sali, zamiana terminów dwóch zajęć,
- koniec po S = 50 pokoleniach bez poprawy (albo po limicie czasu),
- naprawa: kilkanaście kroków min-konfliktów na każdym potomku,
- na końcu szlifowanie najlepszego planu pod kątem ograniczeń miękkich.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

from .model import Instancja, Zdarzenie
from .ocena import Gen, Stan, konflikty_rodzin, ocen, zbuduj_stan
from .profile import MNOZNIK_SREDNICH, WAGA_TWARDA, Profil
from .zdarzenia import zbuduj_zdarzenia


@dataclass
class Osobnik:
    geny: list[Gen]
    fitness: float = float("-inf")
    twarde: float = 0          # kolizje (H1, H2, H3, H13)
    srednie: float = 0.0       # punkty średnie (przed mnożnikiem 10)
    lekkie: float = 0.0        # punkty lekkie

    @property
    def miekkie(self) -> float:
        return MNOZNIK_SREDNICH * self.srednie + self.lekkie

    def opis(self) -> str:
        return (f"kolizje={self.twarde:g}, średnie={self.srednie:.1f}, lekkie={self.lekkie:.1f}, "
                f"kara={-self.fitness:.1f}")

    def kopia(self) -> "Osobnik":
        return Osobnik(list(self.geny), self.fitness, self.twarde, self.srednie, self.lekkie)


@dataclass
class Parametry:
    populacja: int = 24
    pokolenia: int = 400
    p_krzyzowania: float = 0.8
    p_mutacji: float = 0.2               # p_dziecko: prawdopodobieństwo mutacji potomka
    p_genu: float | None = None          # None = 2/G (G = liczba genów), co najmniej jeden gen
    turniej: int = 3
    elita: int = 2
    kroki_naprawy: int = 40
    kandydatow: int = 24
    limit_czasu: float = 120.0           # sekundy na całość
    udzial_szlifu: float = 0.25          # część czasu na szlifowanie najlepszego planu
    seed: int | None = None
    bez_poprawy_stop: int = 50           # stagnacja S: pokolenia bez poprawy




class AlgorytmGenetyczny:
    def __init__(self, inst: Instancja, profil: Profil, par: Parametry | None = None, log=print):
        self.inst = inst
        self.profil = profil
        self.par = par or Parametry()
        self.rng = random.Random(self.par.seed)
        self.log = log or (lambda *a, **k: None)
        self.zd: list[Zdarzenie] = zbuduj_zdarzenia(inst, profil)
        self.kg, self.kn = konflikty_rodzin(self.zd)
        self.rodziny: dict[int, list[int]] = {}
        for e in self.zd:
            self.rodziny.setdefault(e.rodzina, []).append(e.idx)
        self.historia: list[dict] = []
        self._domena = [set(e.starty) for e in self.zd]
        # H13 jest karą średnią, więc Stan (kolizje) nie liczy okienek; opcja zostaje do badań
        self.okienka = False

    # ------------------------------------------------------------------
    def _ocen(self, o: Osobnik, stan: Stan | None = None) -> Osobnik:
        o.fitness, o.twarde, o.srednie, o.lekkie = ocen(self.inst, self.profil, self.zd, self.kg, self.kn,
                                                        o.geny, stan)
        return o

    def _najlepsze_miejsce(self, st: Stan, e: Zdarzenie, obecne: Gen | None = None) -> Gen:
        starty = e.starty
        if len(starty) > self.par.kandydatow:
            kand = self.rng.sample(starty, self.par.kandydatow)
        else:
            kand = list(starty)
        if obecne is not None:
            kand.append((obecne[0], obecne[1]))
        geny, koszty = [], []
        for d, s in kand:
            obecny = obecne is not None and (d, s) == (obecne[0], obecne[1])
            sale = obecne[2] if obecny else st.dobierz_sale(e, d, s, self.rng)
            h = st.koszt(e, d, s, sale)
            ks = e.koszt_startu.get((d, s), 0.0)
            geny.append((d, s, sale))
            koszty.append(WAGA_TWARDA * h + ks + self.rng.random())
        return geny[min(range(len(koszty)), key=koszty.__getitem__)]

    def _konstrukcja(self) -> Osobnik:
        st = Stan(self.inst, self.zd, self.kg, self.kn, self.okienka)
        kolejnosc = sorted(self.zd, key=lambda e: -(e.priorytet + 3 * self.rng.random()))
        for e in kolejnosc:
            st.wstaw(e, self._najlepsze_miejsce(st, e))
        o = Osobnik([st.poz[e.idx] for e in self.zd])
        self._napraw(o, st, self.par.kroki_naprawy * 3)
        return self._ocen(o, st)

    def _napraw(self, o: Osobnik | None, st: Stan, kroki: int, do_kiedy: float | None = None) -> None:
        """Naprawa min-konfliktów: przenosi zdarzenia biorące udział w kolizjach w lepsze miejsca."""
        if st.twarde == 0 or kroki <= 0:
            return
        konfl = [e.idx for e in self.zd if st.konflikty(e) > 0]
        w_liscie = set(konfl)
        for krok in range(kroki):
            if st.twarde == 0 or not konfl:
                break
            if do_kiedy is not None and krok % 50 == 0 and time.time() > do_kiedy:
                break
            i = self.rng.randrange(len(konfl))
            e = self.zd[konfl[i]]
            if st.konflikty(e) == 0:
                konfl[i] = konfl[-1]
                konfl.pop()
                w_liscie.discard(e.idx)
                continue
            stare = st.poz[e.idx]
            st.usun(e)
            nowe = self._najlepsze_miejsce(st, e, stare)
            if st.wstaw(e, nowe) > 0:
                d, s, _ = nowe
                for x in range(s, s + e.dl):
                    for oi in st.komorki.get((d, x), ()):
                        if oi not in w_liscie:
                            w_liscie.add(oi)
                            konfl.append(oi)
        if o is not None:
            o.geny = [st.poz[e.idx] for e in self.zd]

    # -- operatory -------------------------------------------------------
    def _turniej(self, pop: list[Osobnik]) -> Osobnik:
        return max(self.rng.sample(pop, min(self.par.turniej, len(pop))), key=lambda o: o.fitness)

    def _krzyzuj(self, a: Osobnik, b: Osobnik) -> Osobnik:
        """Krzyżowanie równomierne: każdy gen (termin, sale) od rodzica b z p = 0,5."""
        if self.rng.random() > self.par.p_krzyzowania:
            return a.kopia()
        losuj = self.rng.random
        return Osobnik([gb if losuj() < 0.5 else ga for ga, gb in zip(a.geny, b.geny)])

    def _mutuj(self, o: Osobnik) -> None:
        """Mutacja dziecka (p_dziecko); każdy gen z p_gen = 2/G, co najmniej jeden.
        Ruchy po 1/3: przeniesienie terminu, zmiana sali, zamiana terminów dwóch zajęć."""
        if self.rng.random() > self.par.p_mutacji:
            return
        G = len(self.zd)
        p_gen = self.par.p_genu if self.par.p_genu else 2.0 / G
        wybrane = [i for i in range(G) if self.rng.random() < p_gen] or [self.rng.randrange(G)]
        for i in wybrane:
            e = self.zd[i]
            d, s, sale = o.geny[i]
            ruch = self.rng.randrange(3)
            if ruch == 1 and any(len(k) > 1 for k in e.sale_kandydaci):
                ci = self.rng.choice([c for c, k in enumerate(e.sale_kandydaci) if len(k) > 1])
                sale = tuple(self.rng.choice(e.sale_kandydaci[ci]) if c == ci else r for c, r in enumerate(sale))
                o.geny[i] = (d, s, sale)
                continue
            if ruch == 2 and self._zamien_terminy(o, e):
                continue
            d, s = self.rng.choice(e.starty)
            o.geny[i] = (d, s, sale)

    def _zamien_terminy(self, o: Osobnik, e: Zdarzenie) -> bool:
        """Zamiana terminów z losowym zdarzeniem tej samej długości, jeśli oba terminy są w domenach."""
        for _ in range(8):
            f = self.rng.choice(self.zd)
            if f is e or f.dl != e.dl:
                continue
            de, se, sale_e = o.geny[e.idx]
            df, sf, sale_f = o.geny[f.idx]
            if (de, se) == (df, sf):
                continue
            if (df, sf) in self._domena[e.idx] and (de, se) in self._domena[f.idx]:
                o.geny[e.idx] = (df, sf, sale_e)
                o.geny[f.idx] = (de, se, sale_f)
                return True
        return False

    # -- szlifowanie -------------------------------------------------------
    def _szlifuj(self, o: Osobnik, do_kiedy: float) -> Osobnik:
        """Przesunięcia pojedynczych zdarzeń bez nowych naruszeń twardych, przyjmowane gdy nie pogarszają oceny."""
        st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, o.geny, self.okienka)
        najl = self._ocen(o.kopia(), st)
        proby = 0
        while time.time() < do_kiedy:
            proby += 1
            e = self.rng.choice(self.zd)
            stare = st.poz[e.idx]
            st.usun(e)
            twarde_przed = st.twarde
            d, s = self.rng.choice(e.starty)
            sale = st.dobierz_sale(e, d, s, self.rng)
            if (d, s, sale) == stare or st.koszt(e, d, s, sale) > st.koszt(e, *stare):
                st.wstaw(e, stare)
                continue
            st.wstaw(e, (d, s, sale))
            geny = [st.poz[x.idx] for x in self.zd]
            fit, kol, sr, lk = ocen(self.inst, self.profil, self.zd, self.kg, self.kn, geny, st)
            if fit >= najl.fitness:
                najl = Osobnik(geny, fit, kol, sr, lk)
            else:
                st.usun(e)
                st.wstaw(e, stare)
            assert st.twarde >= 0 and twarde_przed >= 0
        self.log(f"Szlifowanie: {proby} prób, ocena {najl.fitness:.1f}")
        return najl

    # ------------------------------------------------------------------
    def uruchom(self) -> Osobnik:
        t0 = time.time()
        par = self.par
        koniec_ga = t0 + par.limit_czasu * (1 - par.udzial_szlifu)
        self.log(f"Typ szkoły: {self.profil.typ} – {self.profil.opis}")
        self.log(f"Zdarzeń: {len(self.zd)}, kursów: {len(self.inst.kursy)}, "
                 f"dni: {self.inst.siatka.D}, slotów: {self.inst.siatka.S}")
        if not self.zd:
            return Osobnik([], 0.0)

        self.log("Metoda: algorytm genetyczny")
        rozmiar_pop = par.populacja if len(self.zd) <= 600 else max(6, min(par.populacja, 6000 // len(self.zd) + 4))
        pop: list[Osobnik] = []
        for i in range(rozmiar_pop):
            pop.append(self._konstrukcja())
            if time.time() > koniec_ga and len(pop) >= 2:
                break
        najl = max(pop, key=lambda o: o.fitness).kopia()
        self.log(f"Populacja startowa: {len(pop)}, najlepszy: {najl.opis()}")

        bez_poprawy = 0
        for gen in range(par.pokolenia):
            if time.time() > koniec_ga:
                break
            pop.sort(key=lambda o: -o.fitness)
            nowa = [o.kopia() for o in pop[:par.elita]]
            while len(nowa) < len(pop):
                dziecko = self._krzyzuj(self._turniej(pop), self._turniej(pop))
                self._mutuj(dziecko)
                st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, dziecko.geny, self.okienka)
                self._napraw(dziecko, st, par.kroki_naprawy)
                nowa.append(self._ocen(dziecko, st))
            pop = nowa
            biezacy = max(pop, key=lambda o: o.fitness)
            if biezacy.fitness > najl.fitness + 1e-9:
                najl = biezacy.kopia()
                bez_poprawy = 0
                self.log(f"Pokolenie {gen}: {najl.opis()}")
            else:
                bez_poprawy += 1
            if gen % 10 == 0:
                self.historia.append({"pokolenie": gen, "kolizje": najl.twarde, "srednie": round(najl.srednie, 2),
                                      "lekkie": round(najl.lekkie, 2), "kara": round(-najl.fitness, 2),
                                      "czas": round(time.time() - t0, 2)})
            if bez_poprawy >= par.bez_poprawy_stop:
                break

        # jeśli zostały naruszenia twarde: długa naprawa najlepszego planu
        if najl.twarde > 0:  # naprawa usuwa kolizje H1–H3 (H13 poprawia szlifowanie)
            st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, najl.geny, self.okienka)
            kand = najl.kopia()
            self._napraw(kand, st, 10 ** 7, do_kiedy=time.time() + par.limit_czasu * par.udzial_szlifu / 2)
            kand = self._ocen(kand, st)
            if kand.fitness > najl.fitness:
                najl = kand
            self.log(f"Naprawa końcowa: kolizje={najl.twarde:g}")
        # szlifowanie: swój udział czasu (albo mniej, jeśli limit się kończy)
        najl = self._szlifuj(najl, min(t0 + par.limit_czasu, time.time() + par.limit_czasu * par.udzial_szlifu))
        self.czas = time.time() - t0
        self.log(f"Koniec po {self.czas:.1f} s: {najl.opis()}")
        return najl
