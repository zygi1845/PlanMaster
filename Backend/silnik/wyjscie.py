"""Zapis wyników: pliki planów dla okna "Plany" PlanMastera, przydziały (format szkolny-kreator), raport."""
from __future__ import annotations

import json
import os
from collections import defaultdict

from .model import NAZWA_TYGODNIA, Instancja, Zdarzenie
from .ocena import Gen, kary, zbuduj_stan
from .profile import MNOZNIK_KOLIZJI, MNOZNIK_SREDNICH
from .profile import Profil

PELNE_NAZWY = {"Pn": "Poniedziałek", "Wt": "Wtorek", "Sr": "Środa", "Cz": "Czwartek",
               "Pt": "Piątek", "So": "Sobota", "Nd": "Niedziela"}
KOLEJNOSC = ["Pn", "Wt", "Sr", "Cz", "Pt", "So", "Nd"]


def zapisz_json(dane, sciezka: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(sciezka)), exist_ok=True)
    with open(sciezka, "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=2)


def _kolumny(inst: Instancja) -> tuple[list[str], list[str | None], list[int]]:
    """Kolumny widoku (dni tygodnia), zjazd każdego dnia siatki i kolumna każdego dnia."""
    s = inst.siatka
    dni_tyg = [s.dzien_tygodnia(d) for d in range(s.D)]
    zjazdy = [s.zjazd(d) for d in range(s.D)]
    if any(zjazdy):
        uzyte = sorted(set(dni_tyg), key=KOLEJNOSC.index)
        return uzyte, zjazdy, [uzyte.index(x) for x in dni_tyg]
    return dni_tyg, [None] * s.D, list(range(s.D))


def plany_dla_okna(inst: Instancja, zd: list[Zdarzenie], geny: list[Gen]) -> tuple[dict, dict, dict, dict]:
    kol, zjazdy, kolumna = _kolumny(inst)
    S = inst.siatka.S
    pusty = lambda: [[[] for _ in range(S)] for _ in range(len(kol))]
    klasy: dict[str, list] = {}
    naucz: dict[str, list] = {}
    sale: dict[str, list] = {}

    def klucz(nazwa: str, d: int) -> str:
        return f"{nazwa} · {zjazdy[d]}" if zjazdy[d] else nazwa

    # kolejność kluczy: wszystkie jednostki / nauczyciele / sale, także bez zajęć (bez zjazdów)
    if not any(zjazdy):
        for j in inst.jednostki:
            klasy[j.nazwa] = pusty()
        for n in inst.nauczyciele:
            naucz[n.nazwa] = pusty()
        for r in inst.sale:
            sale[r.nazwa] = pusty()

    for e, (d, s, sale_idx) in zip(zd, geny):
        tydz = NAZWA_TYGODNIA.get(e.bity, "")
        c = kolumna[d]
        for ci, k in enumerate(e.kursy):
            g = inst.grupa_po_id[k.grupa_id]
            przedm = inst.przedm_po_id[k.przedmiot_id].nazwa
            n = inst.naucz_po_id[k.nauczyciel_id].nazwa
            r = sale_idx[ci] if ci < len(sale_idx) else -1
            sala = inst.sale[r].nazwa if r >= 0 else ""
            dzielona = g.rodzaj != "whole"
            etykieta = przedm + (f" ({g.nazwa})" if dzielona else "") + (f" [tydz. {tydz}]" if tydz else "")
            wpis = {"subject": etykieta, "teacher": n, "room": sala, "class": g.nazwa,
                    "group": g.nazwa if dzielona else "", "week": tydz, "kind": k.rodzaj,
                    "przedmiot": przedm, "dzien": inst.siatka.dni[d]}
            for x in range(s, s + e.dl):
                for j in g.maska:
                    jn = inst.jedn_po_id[j].nazwa if j in inst.jedn_po_id else str(j)
                    klasy.setdefault(klucz(jn, d), pusty())[c][x].append(wpis)
                naucz.setdefault(klucz(n, d), pusty())[c][x].append(wpis)
                if sala:
                    sale.setdefault(klucz(sala, d), pusty())[c][x].append(wpis)

    siatka = {
        "typ": inst.typ,
        "kolumny": [PELNE_NAZWY.get(x, x) for x in kol],
        "godziny": (inst.meta.get("etykiety_godzin")
                    or [f"{a}-{b}" for a, b in inst.siatka.sloty]),
        "dni_siatki": inst.siatka.dni,
        "zjazdy": sorted({z for z in zjazdy if z}, key=lambda z: int(z[1:])),
    }
    return dict(sorted(klasy.items(), key=lambda kv: _klucz_sort(kv[0]))), naucz, sale, siatka


def _klucz_sort(nazwa: str):
    if " · Z" in nazwa:
        a, z = nazwa.rsplit(" · Z", 1)
        return (a, int(z) if z.isdigit() else 0)
    return (nazwa, 0)


def przydzialy(inst: Instancja, zd: list[Zdarzenie], geny: list[Gen]) -> list[dict]:
    wynik = []
    for e, (d, s, sale_idx) in zip(zd, geny):
        for ci, k in enumerate(e.kursy):
            r = sale_idx[ci] if ci < len(sale_idx) else -1
            wynik.append({"courseId": k.id, "day": d, "slot": s,
                          "roomId": inst.sale[r].id if r >= 0 else None})
    return wynik


def raport(inst: Instancja, profil: Profil, zd, kg, kn, geny, alg=None) -> dict:
    st = zbuduj_stan(inst, zd, kg, kn, geny)
    h13, sr, lk, szcz = kary(inst, profil, zd, geny, szczegoly=True)
    # rozbicie naruszeń twardych (pary liczone z obu stron, stąd // 2)
    twarde = defaultdict(int)
    for e in zd:
        d, s, _ = st.poz[e.idx]
        for x in range(s, s + e.dl):
            for oi in st.komorki.get((d, x), ()):
                if oi == e.idx:
                    continue
                of = zd[oi].rodzina
                twarde["kolizje_grup"] += of in kg[e.rodzina]
                twarde["kolizje_nauczycieli"] += of in kn[e.rodzina]
    twarde["kolizje_grup"] //= 2
    twarde["kolizje_nauczycieli"] //= 2
    twarde["sale_i_dostepnosc"] = st.twarde - twarde["kolizje_grup"] - twarde["kolizje_nauczycieli"]
    twarde["okienka_uczniow_H13"] = round(h13, 2)
    kolizje = st.twarde + h13

    # obciążenie nauczycieli vs pensum
    godz = defaultdict(float)
    for e in zd:
        waga = 1.0 if e.bity == 3 else 0.5
        for t in e.nauczyciele:
            godz[t] += e.dl * waga
    pensum = []
    for n in inst.nauczyciele:
        h = godz.get(n.id, 0.0)
        wpis = {"nauczyciel": n.nazwa, "godziny_w_planie": round(h, 2)}
        if n.pensum is not None:
            cel = n.pensum * (n.etat or 1.0)
            wpis["pensum_x_etat"] = round(cel, 2)
            wpis["roznica"] = round(h - cel, 2)
        if n.pensum_roczne:
            roczne = h * (1 if profil.pensum_semestralne else profil.tygodni_w_roku)
            wpis["godziny_rocznie_szac"] = round(roczne, 1)
            wpis["pensum_roczne"] = n.pensum_roczne
        pensum.append(wpis)

    wynik = {
        "typ_szkoly": inst.typ,
        "profil": profil.opis,
        "naruszenia_twarde": round(kolizje),
        "naruszenia_twarde_rozbicie": dict(twarde),
        "kara_miekka": round(MNOZNIK_SREDNICH * sr + lk, 2),
        "kara_miekka_rozbicie": {**szcz["srednie_pkt"], **szcz["lekkie_pkt"]},
        "ocena": {
            "wzor": f"{MNOZNIK_KOLIZJI} × kolizje + {MNOZNIK_SREDNICH} × średnie + lekkie",
            "kolizje": round(kolizje, 2), "srednie_pkt": round(sr, 2), "lekkie_pkt": round(lk, 2),
            "kara": round(MNOZNIK_KOLIZJI * kolizje + MNOZNIK_SREDNICH * sr + lk, 2),
        },
        "zdarzen": len(zd),
        "kursow": len(inst.kursy),
        "ostrzezenia": sorted(set(inst.ostrzezenia)),
        "pensum": pensum,
    }
    if alg is not None:
        wynik["czas_s"] = round(getattr(alg, "czas", 0.0), 2)
        from .algorytm import METODY
        wynik["metoda"] = alg.par.metoda
        wynik["metoda_opis"] = METODY.get(alg.par.metoda, alg.par.metoda)
        wynik["nn_a"] = alg.nn_a.opis
        wynik["nn_b"] = alg.nn_b.opis
        wynik["historia"] = alg.historia
    return wynik


def zapisz_wszystko(katalog: str, inst: Instancja, profil: Profil, zd, kg, kn, geny, alg=None) -> dict:
    klasy, naucz, sale, siatka = plany_dla_okna(inst, zd, geny)
    zapisz_json(klasy, os.path.join(katalog, "class_schedules.json"))
    zapisz_json(naucz, os.path.join(katalog, "teacher_schedules.json"))
    zapisz_json(sale, os.path.join(katalog, "room_schedules.json"))
    zapisz_json(siatka, os.path.join(katalog, "siatka.json"))
    rap = raport(inst, profil, zd, kg, kn, geny, alg)
    zapisz_json(rap, os.path.join(katalog, "raport.json"))
    zapisz_json({
        "instance": inst.nazwa,
        "assignments": przydzialy(inst, zd, geny),
        "quality": {"naruszeniaTwarde": rap["naruszenia_twarde"], "karaMiekka": rap["kara_miekka"]},
        "solver": {"nazwa": "PlanMaster GA", "typ": inst.typ, "czas": rap.get("czas_s")},
    }, os.path.join(katalog, "plan.json"))
    return rap
