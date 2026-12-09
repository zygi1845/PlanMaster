"""PlanMaster NN: plan układa wyłącznie sieć neuronowa, bez algorytmu genetycznego.

- NN-A buduje plan: zdarzenia po kolei (najtrudniejsze najpierw), sieć wybiera termin
  spośród kandydatów; budowa powtarzana w limicie czasu, zostaje najlepszy plan,
- NN-B poprawia najlepszy plan: dla wylosowanego zdarzenia (przy kolizjach częściej
  zdarzenia w kolizji) sieć wybiera nowe miejsce; ruch, który pogarsza ocenę, jest cofany,
- ocena planu jest ta sama co w programie z samym AG (ocena.ocen): kara = 1000 × kolizje
  + 10 × punkty średnie + punkty lekkie wg katalogu ograniczeń, fitness = −kara.
Bez wytrenowanych plików nn_a.pt / nn_b.pt działają polityki zastępcze (heurystyka
zachłanna / losowe przesunięcia) – log i raport mówią, która wersja zadziałała.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

from .model import Instancja, Zdarzenie
from .nn import cechy_kandydatow
from .ocena import Gen, Stan, konflikty_rodzin, ocen, zbuduj_stan
from .profile import MNOZNIK_SREDNICH, WAGA_TWARDA, Profil
from .zdarzenia import zbuduj_zdarzenia


@dataclass
class Osobnik:
    geny: list[Gen]
    fitness: float = float("-inf")
    twarde: float = 0          # kolizje (H1, H2, H3)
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
    kandydatow: int = 24
    limit_czasu: float = 120.0           # sekundy na całość
    udzial_szlifu: float = 0.5           # część czasu na poprawianie planu przez NN-B
    seed: int | None = None
    metoda: str = "siec"                 # jedyna metoda tego programu
    katalog_modeli: str | None = None    # nn_a.pt, nn_b.pt
    temperatura_nn: float = 0.3          # 0 = NN-A zawsze najlepszy kandydat, > 0 = losuje (różne plany)
    udzial_kolizji_nn_b: float = 0.8     # jak często NN-B bierze zdarzenie w kolizji (gdy są kolizje)
    maskowanie: bool = True              # sieć wybiera tylko spośród terminów z najmniejszą liczbą kolizji


METODY = {
    "siec": "Sama sieć neuronowa: NN-A buduje plan, NN-B go poprawia (bez AG)",
}


class UkladanieSiecia:
    def __init__(self, inst: Instancja, profil: Profil, par: Parametry | None = None, log=print):
        self.inst = inst
        self.profil = profil
        self.par = par or Parametry()
        self.rng = random.Random(self.par.seed)
        self.log = log or (lambda *a, **k: None)
        self.zd: list[Zdarzenie] = zbuduj_zdarzenia(inst, profil)
        self.kg, self.kn = konflikty_rodzin(self.zd)
        self.historia: list[dict] = []
        # H13 jest karą średnią, więc Stan (kolizje) nie liczy okienek (jak w programie AG)
        self.okienka = False
        from .nn import wczytaj_polityki
        self.nn_a, self.nn_b = wczytaj_polityki(self.par.katalog_modeli, self.par.temperatura_nn, self.par.seed)
        self.postep = 1.0                 # część ułożonych zdarzeń (cecha dla NN-A)

    # ------------------------------------------------------------------
    def _ocen(self, o: Osobnik, stan: Stan | None = None) -> Osobnik:
        """Wspólna ocena (ocena.ocen): kara = 1000 × kolizje + 10 × średnie + lekkie, fitness = −kara."""
        o.fitness, o.twarde, o.srednie, o.lekkie = ocen(self.inst, self.profil, self.zd, self.kg, self.kn,
                                                        o.geny, stan)
        return o

    def _najlepsze_miejsce(self, st: Stan, e: Zdarzenie, obecne: Gen | None = None, polityka=None,
                           maska: bool = True) -> Gen:
        starty = e.starty
        if len(starty) > self.par.kandydatow:
            kand = self.rng.sample(starty, self.par.kandydatow)
        else:
            kand = list(starty)
        if obecne is not None and (obecne[0], obecne[1]) not in kand:
            kand.append((obecne[0], obecne[1]))
        D, S = self.inst.siatka.D, self.inst.siatka.S

        def ocen_kandydatow(lista):
            wyn = []
            for d, s in lista:
                obecny = obecne is not None and (d, s) == (obecne[0], obecne[1])
                sale = obecne[2] if obecny else st.dobierz_sale(e, d, s, self.rng)
                wyn.append(((d, s, sale), st.koszt(e, d, s, sale), e.koszt_startu.get((d, s), 0.0), obecny))
            return wyn

        oc = ocen_kandydatow(kand)
        if self.par.maskowanie and maska:
            # wszystkie wylosowane terminy kolidują: sprawdź pozostałe możliwe terminy
            if min(h for _, h, _, _ in oc) > 0 and len(starty) > len(kand):
                juz = set(kand)
                oc += ocen_kandydatow([t for t in starty if t not in juz])
            # maska: sieć wybiera tylko spośród terminów z najmniejszą liczbą kolizji
            hmin = min(h for _, h, _, _ in oc)
            oc = [x for x in oc if x[1] == hmin]
        geny = [g for g, _, _, _ in oc]
        koszty = [WAGA_TWARDA * h + ks + self.rng.random() for _, h, ks, _ in oc]
        if polityka is None:
            return geny[min(range(len(koszty)), key=koszty.__getitem__)]
        cechy = []
        if polityka.jest_siecia:
            surowe = [(h, ks, g[0], g[1], ob) for g, h, ks, ob in oc]
            cechy = cechy_kandydatow(surowe, [WAGA_TWARDA * h + ks for _, h, ks, _ in oc], D, S, e.dl,
                                     len(e.kursy), self.postep if obecne is None else 1.0, len(starty))
        return geny[polityka.wybierz(cechy, koszty)]

    def _konstrukcja(self) -> Osobnik:
        """NN-A buduje cały plan (bez naprawy heurystycznej)."""
        st = Stan(self.inst, self.zd, self.kg, self.kn, self.okienka)
        kolejnosc = sorted(self.zd, key=lambda e: -(e.priorytet + 3 * self.rng.random()))
        for i, e in enumerate(kolejnosc):
            self.postep = i / len(kolejnosc)
            st.wstaw(e, self._najlepsze_miejsce(st, e, polityka=self.nn_a))
        self.postep = 1.0
        return self._ocen(Osobnik([st.poz[e.idx] for e in self.zd]), st)

    def wybierz_zdarzenie(self, st: Stan, konfl: list[int]) -> Zdarzenie:
        """Zdarzenie do przesunięcia przez NN-B: przy kolizjach częściej jedno z kolidujących."""
        if konfl and st.twarde > 0 and self.rng.random() < self.par.udzial_kolizji_nn_b:
            return self.zd[self.rng.choice(konfl)]
        return self.rng.choice(self.zd)

    def kolidujace(self, st: Stan) -> list[int]:
        return [e.idx for e in self.zd if st.konflikty(e) > 0] if st.twarde > 0 else []

    def _wyrzucanie(self, st: Stan, e: Zdarzenie, polityka) -> dict[int, Gen]:
        """Naprawa kolizji łańcuchem ruchów sieci: e idzie w termin wybrany przez sieć (bez maski),
        zajęcia, z którymi tam koliduje, są przenoszone przez sieć (z maską). Zwraca stare położenia."""
        zapis = {e.idx: st.poz[e.idx]}
        st.usun(e)
        g = self._najlepsze_miejsce(st, e, None, polityka=polityka, maska=False)
        st.wstaw(e, g)
        d, s, _ = g
        ofiary = []
        for x in range(s, s + e.dl):
            for f in st.komorki.get((d, x), ()):
                if f != e.idx and f not in zapis and f not in ofiary and st.konflikty(self.zd[f]) > 0:
                    ofiary.append(f)
        for f in ofiary[:6]:
            zf = self.zd[f]
            zapis[f] = st.poz[f]
            st.usun(zf)
            st.wstaw(zf, self._najlepsze_miejsce(st, zf, None, polityka=polityka))
        return zapis

    def _cofnij(self, st: Stan, zapis: dict[int, Gen]) -> None:
        for i in zapis:
            st.usun(self.zd[i])
        for i, g in zapis.items():
            st.wstaw(self.zd[i], g)

    def _popraw(self, o: Osobnik, do_kiedy: float) -> Osobnik:
        """NN-B: przesunięcia pojedynczych zdarzeń; ruch gorszy od obecnego planu jest cofany."""
        st = zbuduj_stan(self.inst, self.zd, self.kg, self.kn, o.geny, self.okienka)
        najl = self._ocen(o.kopia(), st)
        siec = self.nn_b.jest_siecia
        proby = 0
        konfl = self.kolidujace(st)
        while time.time() < do_kiedy:
            proby += 1
            if proby % 50 == 0:
                konfl = self.kolidujace(st)
            e = self.wybierz_zdarzenie(st, konfl)
            if self.par.maskowanie and st.twarde > 0 and self.rng.random() < 0.5 and st.konflikty(e) > 0:
                zapis = self._wyrzucanie(st, e, self.nn_b if siec else None)
                if st.twarde > najl.twarde:
                    self._cofnij(st, zapis)
                    continue
                kand = self._ocen(Osobnik([st.poz[x.idx] for x in self.zd]), st)
                if kand.fitness >= najl.fitness:
                    if kand.twarde < najl.twarde:
                        self.log(f"NN-B (łańcuch): {kand.opis()}")
                    najl = kand
                else:
                    self._cofnij(st, zapis)
                continue
            stare = st.poz[e.idx]
            st.usun(e)
            if siec:
                d, s, sale = self._najlepsze_miejsce(st, e, stare, polityka=self.nn_b)
            else:
                d, s = self.rng.choice(e.starty)
                sale = st.dobierz_sale(e, d, s, self.rng)
            if (d, s, sale) == stare:
                st.wstaw(e, stare)
                continue
            st.wstaw(e, (d, s, sale))
            if self.par.maskowanie and st.twarde > najl.twarde:
                # ruch dodał kolizję – odrzucony bez liczenia pełnej oceny
                st.usun(e)
                st.wstaw(e, stare)
                continue
            kand = self._ocen(Osobnik([st.poz[x.idx] for x in self.zd]), st)
            if kand.fitness >= najl.fitness:
                if kand.fitness > najl.fitness and kand.twarde < najl.twarde:
                    self.log(f"NN-B: {kand.opis()}")
                najl = kand
            else:
                st.usun(e)
                st.wstaw(e, stare)
            if proby % 500 == 0:
                self.historia.append({"etap": "NN-B", "proba": proby, "kolizje": najl.twarde, "srednie": round(najl.srednie, 2),
                                      "lekkie": round(najl.lekkie, 2), "kara": round(-najl.fitness, 2), "czas": round(time.time() - self.t0, 2)})
        self.log(f"{'NN-B' if siec else 'Polityka zastępcza NN-B (losowe przesunięcia)'}: "
                 f"{proby} prób, {najl.opis()}")
        return najl

    # ------------------------------------------------------------------
    def uruchom(self) -> Osobnik:
        self.t0 = t0 = time.time()
        par = self.par
        self.log(f"Typ szkoły: {self.profil.typ} – {self.profil.opis}")
        self.log(f"Zdarzeń: {len(self.zd)}, kursów: {len(self.inst.kursy)}, "
                 f"dni: {self.inst.siatka.D}, slotów: {self.inst.siatka.S}")
        if not self.zd:
            return Osobnik([], 0.0)
        self.log(f"Metoda: {METODY['siec']}")
        self.log(self.nn_a.opis)
        self.log(self.nn_b.opis)

        koniec_a = t0 + par.limit_czasu * (1 - par.udzial_szlifu)
        najl, prob = None, 0
        while prob == 0 or time.time() < koniec_a:
            o = self._konstrukcja()
            prob += 1
            if najl is None or o.fitness > najl.fitness:
                najl = o
                self.log(f"NN-A, budowa {prob}: {o.opis()}")
                self.historia.append({"etap": "NN-A", "proba": prob, "kolizje": o.twarde, "srednie": round(o.srednie, 2),
                                      "lekkie": round(o.lekkie, 2), "kara": round(-o.fitness, 2), "czas": round(time.time() - t0, 2)})
        self.log(f"NN-A: {prob} budów planu, najlepszy: {najl.opis()}")

        najl = self._popraw(najl, t0 + par.limit_czasu)
        self.czas = time.time() - t0
        self.log(f"Koniec po {self.czas:.1f} s: {najl.opis()}")
        return najl


# nazwa zgodna z resztą silnika (wejscie / wyjscie / testy)
AlgorytmGenetyczny = UkladanieSiecia
