"""Algorytm genetyczny z naprawą lokalną (algorytm memetyczny), wspólny dla wszystkich typów szkół.

- osobnik: dla każdego zdarzenia gen (dzień, slot startu, sale),
- populacja startowa: losowo-zachłanna konstrukcja (zdarzenia najtrudniejsze najpierw),
- selekcja turniejowa, krzyżowanie równomierne po kursach (wszystkie wystąpienia kursu
  od jednego rodzica), mutacja przesuwająca zdarzenie albo zmieniająca salę,
- naprawa: kilkanaście kroków min-konfliktów na każdym potomku,
- na końcu szlifowanie najlepszego planu pod kątem ograniczeń miękkich.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

from .model import Instancja, Zdarzenie
from .nn import cechy_kandydatow
from .ocena import Gen, Stan, konflikty_rodzin, miekkie, zbuduj_stan
from .profile import WAGA_TWARDA, Profil
from .zdarzenia import zbuduj_zdarzenia


@dataclass
class Osobnik:
    geny: list[Gen]
    fitness: float = float("-inf")
    twarde: int = 0
    miekkie: float = 0.0

    def kopia(self) -> "Osobnik":
        return Osobnik(list(self.geny), self.fitness, self.twarde, self.miekkie)


@dataclass
class Parametry:
    populacja: int = 24
    pokolenia: int = 400
    p_krzyzowania: float = 0.8
    p_mutacji: float = 0.4
    turniej: int = 3
    elita: int = 2
    kroki_naprawy: int = 40
    kandydatow: int = 24
    limit_czasu: float = 120.0           # sekundy na całość
    udzial_szlifu: float = 0.25          # część czasu na szlifowanie najlepszego planu
    seed: int | None = None
    bez_poprawy_stop: int = 80           # pokolenia bez poprawy (przy zerze naruszeń twardych)
    metoda: str = "hybryda"              # PlanMaster NN: hybryda (domyślnie) / nn_a / hybryda_ls / ag
    katalog_modeli: str | None = None    # nn_a.pt, nn_b.pt
    temperatura_nn: float = 0.0          # 0 = NN-A wybiera najlepszego kandydata, > 0 = losuje (różnorodność)


METODY = {
    "hybryda": "Hybryda: NN-A → algorytm genetyczny → NN-B",
    "nn_a": "Sama sieć NN-A (budowa planu, najlepsza z wielu prób)",
    "hybryda_ls": "NN-A → algorytm genetyczny → przeszukiwanie lokalne (zamiast NN-B)",
    "ag": "Sam algorytm genetyczny (losowa populacja startowa)",
}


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
        from .nn import wczytaj_polityki
        self.nn_a, self.nn_b = wczytaj_polityki(self.par.katalog_modeli, self.par.temperatura_nn, self.par.seed)
        self.postep = 1.0                 # część ułożonych zdarzeń (cecha dla NN-A)

    # ------------------------------------------------------------------
    def _ocen(self, o: Osobnik, stan: Stan | None = None) -> Osobnik:
        if stan is None:
            stan = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, o.geny)
        m, _ = miekkie(self.inst, self.profil, self.zd, o.geny)
        o.twarde, o.miekkie = stan.twarde, m
        o.fitness = -(WAGA_TWARDA * stan.twarde + m)
        return o

    def _najlepsze_miejsce(self, st: Stan, e: Zdarzenie, obecne: Gen | None = None, polityka=None) -> Gen:
        starty = e.starty
        if len(starty) > self.par.kandydatow:
            kand = self.rng.sample(starty, self.par.kandydatow)
        else:
            kand = list(starty)
        if obecne is not None:
            kand.append((obecne[0], obecne[1]))
        geny, koszty, surowe = [], [], []
        D, S = self.inst.siatka.D, self.inst.siatka.S
        for d, s in kand:
            obecny = obecne is not None and (d, s) == (obecne[0], obecne[1])
            sale = obecne[2] if obecny else st.dobierz_sale(e, d, s, self.rng)
            h = st.koszt(e, d, s, sale)
            ks = e.koszt_startu.get((d, s), 0.0)
            geny.append((d, s, sale))
            koszty.append(WAGA_TWARDA * h + ks + self.rng.random())
            surowe.append((h, ks, d, s, obecny))
        if polityka is None:
            return geny[min(range(len(koszty)), key=koszty.__getitem__)]
        cechy = []
        if polityka.jest_siecia:
            cechy = cechy_kandydatow(surowe, [WAGA_TWARDA * h + ks for h, ks, *_ in surowe], D, S, e.dl,
                                     len(e.kursy), self.postep if obecne is None else 1.0, len(starty))
        return geny[polityka.wybierz(cechy, koszty)]

    def _konstrukcja(self) -> Osobnik:
        st = Stan(self.inst, self.zd, self.kg, self.kn)
        kolejnosc = sorted(self.zd, key=lambda e: -(e.priorytet + 3 * self.rng.random()))
        for i, e in enumerate(kolejnosc):
            self.postep = i / len(kolejnosc)
            st.wstaw(e, self._najlepsze_miejsce(st, e, polityka=self.nn_a))
        self.postep = 1.0
        o = Osobnik([st.poz[e.idx] for e in self.zd])
        self._napraw(o, st, self.par.kroki_naprawy * 3)
        return self._ocen(o, st)

    def _losowy(self) -> Osobnik:
        """Losowy plan (populacja startowa samego AG)."""
        geny = []
        for e in self.zd:
            d, s = self.rng.choice(e.starty)
            geny.append((d, s, tuple(self.rng.choice(k) if k else -1 for k in e.sale_kandydaci)))
        return self._ocen(Osobnik(geny))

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
        if self.rng.random() > self.par.p_krzyzowania:
            return a.kopia()
        geny = list(a.geny)
        for idxs in self.rodziny.values():
            if self.rng.random() < 0.5:
                for i in idxs:
                    geny[i] = b.geny[i]
        return Osobnik(geny)

    def _mutuj(self, o: Osobnik) -> None:
        if self.rng.random() > self.par.p_mutacji:
            return
        for _ in range(self.rng.randint(1, 3)):
            e = self.rng.choice(self.zd)
            d, s, sale = o.geny[e.idx]
            if self.rng.random() < 0.7 or not any(len(k) > 1 for k in e.sale_kandydaci):
                d, s = self.rng.choice(e.starty)
            sale = tuple(self.rng.choice(k) if k else -1 for k in e.sale_kandydaci)
            o.geny[e.idx] = (d, s, sale)

    # -- szlifowanie -------------------------------------------------------
    def _szlifuj(self, o: Osobnik, do_kiedy: float, polityka=None) -> Osobnik:
        """Przesunięcia pojedynczych zdarzeń bez nowych naruszeń twardych, przyjmowane gdy nie pogarszają oceny."""
        st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, o.geny)
        najl = self._ocen(o.kopia(), st)
        proby = 0
        while time.time() < do_kiedy:
            proby += 1
            e = self.rng.choice(self.zd)
            stare = st.poz[e.idx]
            st.usun(e)
            twarde_przed = st.twarde
            if polityka is not None and polityka.jest_siecia:
                d, s, sale = self._najlepsze_miejsce(st, e, stare, polityka=polityka)
            else:
                d, s = self.rng.choice(e.starty)
                sale = st.dobierz_sale(e, d, s, self.rng)
            if (d, s, sale) == stare or st.koszt(e, d, s, sale) > st.koszt(e, *stare):
                st.wstaw(e, stare)
                continue
            st.wstaw(e, (d, s, sale))
            geny = [st.poz[x.idx] for x in self.zd]
            m, _ = miekkie(self.inst, self.profil, self.zd, geny)
            fit = -(WAGA_TWARDA * st.twarde + m)
            if fit >= najl.fitness:
                najl = Osobnik(geny, fit, st.twarde, m)
            else:
                st.usun(e)
                st.wstaw(e, stare)
            assert st.twarde >= 0 and twarde_przed >= 0
        self.log(f"{'NN-B' if polityka is not None and polityka.jest_siecia else 'Przeszukiwanie lokalne'}: "
                 f"{proby} prób, ocena {najl.fitness:.1f}")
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

        metoda = par.metoda if par.metoda in METODY else "hybryda"
        self.log(f"Metoda: {METODY[metoda]}")
        if metoda != "ag":
            self.log(self.nn_a.opis)
        if metoda == "hybryda":
            self.log(self.nn_b.opis)
        if metoda == "nn_a":
            return self._tylko_nn_a(t0)
        if metoda == "ag":
            koniec_ga = t0 + par.limit_czasu

        rozmiar_pop = par.populacja if len(self.zd) <= 600 else max(6, min(par.populacja, 6000 // len(self.zd) + 4))
        pop: list[Osobnik] = []
        for i in range(rozmiar_pop):
            pop.append(self._losowy() if metoda == "ag" else self._konstrukcja())
            if time.time() > koniec_ga and len(pop) >= 2:
                break
        najl = max(pop, key=lambda o: o.fitness).kopia()
        self.log(f"Populacja startowa: {len(pop)}, najlepszy: twarde={najl.twarde}, miękkie={najl.miekkie:.1f}")

        bez_poprawy = 0
        for gen in range(par.pokolenia):
            if time.time() > koniec_ga:
                break
            pop.sort(key=lambda o: -o.fitness)
            nowa = [o.kopia() for o in pop[:par.elita]]
            while len(nowa) < len(pop):
                dziecko = self._krzyzuj(self._turniej(pop), self._turniej(pop))
                self._mutuj(dziecko)
                st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, dziecko.geny)
                self._napraw(dziecko, st, par.kroki_naprawy)
                nowa.append(self._ocen(dziecko, st))
            pop = nowa
            biezacy = max(pop, key=lambda o: o.fitness)
            if biezacy.fitness > najl.fitness + 1e-9:
                najl = biezacy.kopia()
                bez_poprawy = 0
                self.log(f"Pokolenie {gen}: twarde={najl.twarde}, miękkie={najl.miekkie:.1f}")
            else:
                bez_poprawy += 1
            if gen % 10 == 0:
                self.historia.append({"pokolenie": gen, "twarde": najl.twarde, "miekkie": round(najl.miekkie, 2),
                                      "czas": round(time.time() - t0, 2)})
            if najl.twarde == 0 and bez_poprawy >= par.bez_poprawy_stop:
                break

        if metoda == "ag":
            self.czas = time.time() - t0
            self.log(f"Koniec po {self.czas:.1f} s: twarde={najl.twarde}, miękkie={najl.miekkie:.1f}")
            return najl
        # jeśli zostały naruszenia twarde: długa naprawa najlepszego planu
        if najl.twarde > 0:
            st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, najl.geny)
            kand = najl.kopia()
            self._napraw(kand, st, 10 ** 7, do_kiedy=time.time() + par.limit_czasu * par.udzial_szlifu / 2)
            kand = self._ocen(kand, st)
            if kand.fitness > najl.fitness:
                najl = kand
            self.log(f"Naprawa końcowa: twarde={najl.twarde}")
        # szlifowanie: swój udział czasu (albo mniej, jeśli limit się kończy)
        najl = self._szlifuj(najl, min(t0 + par.limit_czasu, time.time() + par.limit_czasu * par.udzial_szlifu),
                             polityka=self.nn_b if metoda == "hybryda" else None)
        self.czas = time.time() - t0
        self.log(f"Koniec po {self.czas:.1f} s: twarde={najl.twarde}, miękkie={najl.miekkie:.1f}")
        return najl

    def _tylko_nn_a(self, t0: float) -> Osobnik:
        """Sama NN-A: wiele budów planu w limicie czasu, wynik = najlepsza."""
        najl = None
        prob = 0
        while prob == 0 or time.time() < t0 + self.par.limit_czasu:
            o = self._konstrukcja()
            prob += 1
            if najl is None or o.fitness > najl.fitness:
                najl = o
                self.log(f"Próba {prob}: twarde={o.twarde}, miękkie={o.miekkie:.1f}")
        self.czas = time.time() - t0
        self.log(f"Koniec po {self.czas:.1f} s ({prob} prób): twarde={najl.twarde}, miękkie={najl.miekkie:.1f}")
        return najl
