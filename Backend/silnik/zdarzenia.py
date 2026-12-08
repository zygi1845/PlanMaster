"""Budowa zdarzeń (wystąpień kursów) i ich statycznych własności dla danego profilu."""
from __future__ import annotations

from collections import defaultdict

from .model import BITY_TYGODNIA, Instancja, Kurs, Zdarzenie
from .profile import Profil

RODZAJE_PRAKTYCZNE = ("prakty", "zawod")


def czy_praktyczne(kurs: Kurs) -> bool:
    r = (kurs.rodzaj or "").lower()
    return any(p in r for p in RODZAJE_PRAKTYCZNE)


def podziel_na_bloki(godziny: int, dozwolone: tuple[int, ...]) -> list[int]:
    """Dzieli godziny na bloki (np. 2–3 h): 5 -> [3, 2], 4 -> [2, 2], 7 -> [3, 2, 2]."""
    if godziny <= 1 or not dozwolone:
        return [max(1, godziny)]
    najm, najw = min(dozwolone), max(dozwolone)
    wynik: list[int] = []
    n = godziny
    while n > 0:
        if n <= najw and n >= najm:
            wynik.append(n)
            break
        if n < najm:  # reszta mniejsza od najmniejszego bloku: dołóż do ostatniego
            if wynik and wynik[-1] + n <= najw:
                wynik[-1] += n
            else:
                wynik.append(n)
            break
        # zostaw resztę dającą się podzielić
        krok = najw if (n - najw) >= najm or (n - najw) == 0 else najm
        wynik.append(krok)
        n -= krok
    return wynik


def _w_oknie(start: str, koniec: str, okno: tuple[str, str]) -> bool:
    od, do = okno
    return start >= od and koniec <= do


def zbuduj_zdarzenia(inst: Instancja, profil: Profil) -> list[Zdarzenie]:
    siatka = inst.siatka
    D, S = siatka.D, siatka.S
    dni_tyg = [siatka.dzien_tygodnia(d) for d in range(D)]

    # paczki kursów synchronizowanych
    paczki: dict[str, list[Kurs]] = defaultdict(list)
    for k in inst.kursy:
        if k.nauczyciel_id not in inst.naucz_po_id:
            inst.ostrzezenia.append(f"Kurs {k.id}: brak nauczyciela {k.nauczyciel_id} – pominięty")
            continue
        if k.grupa_id not in inst.grupa_po_id:
            inst.ostrzezenia.append(f"Kurs {k.id}: brak grupy {k.grupa_id} – pominięty")
            continue
        paczki[k.sync or f"k{k.id}"].append(k)

    zdarzenia: list[Zdarzenie] = []
    for rodzina, paczka in enumerate(paczki.values()):
        k0 = paczka[0]
        # długości bloków kolejnych wystąpień
        if (profil.bloki_praktyczne and len(paczka) == 1 and k0.dlugosc == 1
                and czy_praktyczne(k0) and k0.godziny >= 2):
            dlugosci = podziel_na_bloki(k0.godziny, profil.bloki_praktyczne)
        else:
            ile = min(max(1, k.godziny // max(1, k.dlugosc)) for k in paczka)
            dlugosci = [k0.dlugosc] * ile
        grupy = [inst.grupa_po_id[k.grupa_id] for k in paczka]
        if profil.max_grupa_praktyczna:
            for k, g in zip(paczka, grupy):
                if czy_praktyczne(k) and g.rozmiar > profil.max_grupa_praktyczna:
                    inst.ostrzezenia.append(
                        f"Zajęcia praktyczne {k.id} ({g.nazwa}): grupa {g.rozmiar} os. > {profil.max_grupa_praktyczna}")
        maska: dict[int, int] = {}
        for g in grupy:
            for j, m in g.maska.items():
                maska[j] = maska.get(j, 0) | m
        nauczyciele = sorted({k.nauczyciel_id for k in paczka})
        sale_kand = [_sale_dla_kursu(inst, k, inst.grupa_po_id[k.grupa_id].rozmiar) for k in paczka]

        for nr, dl in enumerate(dlugosci):
            e = Zdarzenie(
                idx=len(zdarzenia), kursy=paczka, nr=nr, dl=dl,
                bity=BITY_TYGODNIA.get(k0.tydzien, 3), nauczyciele=nauczyciele,
                maska=maska, grupy=grupy, sale_kandydaci=sale_kand, rodzina=rodzina,
            )
            _policz_starty(inst, profil, e, D, S, dni_tyg)
            e.priorytet = (10 * (len(paczka) - 1) + 4 * (dl - 1) + len(maska)
                           + 30.0 / max(1, len(e.starty)))
            zdarzenia.append(e)
    return zdarzenia


def _sale_dla_kursu(inst: Instancja, k: Kurs, rozmiar: int) -> list[int]:
    if not inst.sale:
        return []
    typu = [i for i, s in enumerate(inst.sale) if k.typ_sali is None or s.typ == k.typ_sali]
    if not typu:
        inst.ostrzezenia.append(f"Kurs {k.id}: brak sali typu '{k.typ_sali}' – dopuszczono dowolną salę")
        typu = list(range(len(inst.sale)))
    pasujace = [i for i in typu if inst.sale[i].pojemnosc >= rozmiar]
    if not pasujace:
        inst.ostrzezenia.append(f"Kurs {k.id}: grupa {rozmiar} os. większa od sal typu '{k.typ_sali}'")
        pasujace = typu
    return pasujace


def _policz_starty(inst: Instancja, profil: Profil, e: Zdarzenie, D: int, S: int, dni_tyg: list[str]) -> None:
    siatka = inst.siatka
    naucz = [inst.naucz_po_id[t] for t in e.nauczyciele]
    starty: list[tuple[int, int]] = []
    koszty: dict[tuple[int, int], float] = {}
    awaryjne: dict[tuple[int, int], float] = {}
    awaryjne_t: dict[tuple[int, int], int] = {}
    for d in range(D):
        okno_t = profil.okna_twarde.get(dni_tyg[d])
        okno_m = profil.okna_miekkie.get(dni_tyg[d])
        for s in range(0, S - e.dl + 1):
            if profil.bloki_od_parzystych and e.dl % 2 == 0 and s % 2:
                continue
            twarde = 0
            miekkie = 0.0
            for x in range(s, s + e.dl):
                start, koniec = siatka.sloty[x]
                if okno_t and not _w_oknie(start, koniec, okno_t):
                    twarde += 1
                if okno_m and not _w_oknie(start, koniec, okno_m):
                    miekkie += profil.waga_okna_miekkiego
                if profil.prog_poznych is not None and x >= profil.prog_poznych:
                    miekkie += profil.waga_poznych
                for n in naucz:
                    pref = _pref(n.dostepnosc, d, x)
                    if pref <= 0:
                        twarde += 1
                    else:
                        miekkie += (5 - min(5, pref)) * profil.waga_preferencji
            if twarde == 0:
                starty.append((d, s))
                koszty[(d, s)] = miekkie
            else:
                awaryjne[(d, s)] = miekkie
                awaryjne_t[(d, s)] = twarde
    if not starty:
        inst.ostrzezenia.append(
            f"Zajęcia {e.kursy[0].id}: brak terminu zgodnego z dostępnością – plan będzie miał naruszenia")
        najm = min(awaryjne_t.values())
        starty = [p for p, t in awaryjne_t.items() if t == najm]
        koszty = awaryjne
        e.twarde_startu = awaryjne_t
    e.starty = starty
    e.koszt_startu = koszty


def _pref(dost: list[list[int]], d: int, s: int) -> int:
    if not dost or d >= len(dost) or s >= len(dost[d]):
        return 5
    return int(dost[d][s])
