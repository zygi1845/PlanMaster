"""Przykład z generatora (szkolny-kreator, ScheduleRequest) -> pliki okien aplikacji
(class.json, subjects.json, teachers.json, rooms.json, hourplan.json, school_config.json),
żeby dane dało się przeglądać i edytować w oknach PlanMastera.

Model okien jest prostszy niż ScheduleRequest: każdy oddział / rocznik staje się osobnym
"typem klasy", przedmiot dzielony na grupy dostaje liczbę grup, a grupa obejmująca kilka
oddziałów (np. WF łączony, grupy językowe międzyoddziałowe) jest rozbijana na oddziały.
Różnice wypisywane są jako ostrzeżenia."""
from __future__ import annotations

import json
import os
import shutil
from collections import defaultdict
from datetime import datetime

from .model import DNI_TYGODNIA, NAZWA_TYGODNIA, BITY_TYGODNIA
from .wejscie import WARIANTY_ZJAZDU, kolumny_dni, wczytaj_json, wykryj_typ, z_schedule_request

PLIKI_APLIKACJI = ("class.json", "subjects.json", "teachers.json", "rooms.json", "hourplan.json",
                   "school_config.json", "weights_config.json", "availability.json")
SKROT_RODZAJU = {"wyklad": "W", "cwiczenia": "C", "laboratorium": "L", "projekt": "P", "seminarium": "S"}
DNI_ANG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _zapisz(katalog: str, nazwa: str, dane) -> None:
    with open(os.path.join(katalog, nazwa), "w", encoding="utf-8") as f:
        json.dump(dane, f, ensure_ascii=False, indent=1)


def _konfiguracja_dni(inst) -> dict:
    """LiczbaDni albo Zjazdy (studia zaoczne) odpowiadające siatce z pliku."""
    s = inst.siatka
    if inst.typ != "zaoczne":
        return {"LiczbaDni": max(1, min(7, s.D))}
    dni_tyg = [s.dzien_tygodnia(d) for d in range(s.D)]
    wariant = "cz-nd" if "Cz" in dni_tyg else "pt-nd" if "Pt" in dni_tyg else "so-nd"
    soboty = []
    for d, nazwa in enumerate(s.dni):
        if dni_tyg[d] == "So":
            data = nazwa.split()[-1]
            try:
                soboty.append(datetime.strptime(data, "%Y-%m-%d"))
            except ValueError:
                pass
    zjazdy = {"Liczba": len({s.zjazd(d) for d in range(s.D)} - {None}) or len(soboty) or 10,
              "Wariant": wariant, "OdstepTygodni": 1, "Pominiete": []}
    if soboty:
        zjazdy["PierwszaSobota"] = soboty[0].strftime("%Y-%m-%d")
        if len(soboty) > 1:
            odstepy = [(b - a).days // 7 for a, b in zip(soboty, soboty[1:])]
            krok = min(odstepy) or 1
            zjazdy["OdstepTygodni"] = krok
            # soboty pominięte w regularnym rytmie (święta)
            biez, koniec, zbior = soboty[0], soboty[-1], {x.date() for x in soboty}
            while biez < koniec:
                biez = biez.fromordinal(biez.toordinal() + 7 * krok)
                if biez.date() not in zbior and biez < koniec:
                    zjazdy["Pominiete"].append(biez.strftime("%Y-%m-%d"))
    return {"Zjazdy": zjazdy}


def eksportuj(sciezka: str, katalog: str, typ: str | None = None, kopia: bool = True) -> dict:
    """Zapisuje pliki aplikacji w katalogu. Zwraca podsumowanie (liczby i ostrzeżenia)."""
    dane = wczytaj_json(sciezka)
    typ = typ or wykryj_typ(dane)
    inst = z_schedule_request(dane, typ, os.path.splitext(os.path.basename(sciezka))[0])
    ostrz: list[str] = []
    os.makedirs(katalog, exist_ok=True)

    # kopia obecnych danych
    kopia_dir = None
    if kopia and any(os.path.exists(os.path.join(katalog, p)) for p in PLIKI_APLIKACJI):
        kopia_dir = os.path.join(katalog, "kopie_danych", datetime.now().strftime("%Y%m%d_%H%M%S"))
        os.makedirs(kopia_dir, exist_ok=True)
        for p in PLIKI_APLIKACJI:
            if os.path.exists(os.path.join(katalog, p)):
                shutil.copy2(os.path.join(katalog, p), kopia_dir)

    # ustawienia (zachowaj Algorytm i Profil, jeśli już były)
    konf = {}
    sciezka_konf = os.path.join(katalog, "school_config.json")
    if os.path.exists(sciezka_konf):
        try:
            konf = wczytaj_json(sciezka_konf)
        except (OSError, ValueError):
            konf = {}
    konf["TypSzkoly"] = inst.typ
    konf.pop("Zjazdy", None)
    konf.update(_konfiguracja_dni(inst))
    konf["ZrodloDanych"] = os.path.basename(sciezka)
    kolumny = kolumny_dni(konf, inst.typ)

    # plan godzinowy
    s = inst.siatka
    hourplan = [dict({"Hour": f"{a}-{b}"}, **{d: None for d in DNI_ANG[:5]}) for a, b in s.sloty]

    # oddziały -> "typy klas" (po jednej klasie)
    jedn = {j.id: j for j in inst.jednostki}
    klasy = [{"NazwaTypu": j.nazwa, "Ilosc_klas_typu": 1, "Sportowa": j.sportowa, "LiczbaUczniow": j.uczniow}
             for j in inst.jednostki]

    # przedmioty: klucz (nazwa wpisu, oddział)
    grupy = {g.id: g for g in inst.grupy}
    przedm = {p.id: p for p in inst.przedmioty}
    rodzaje_przedmiotu = defaultdict(set)
    for k in inst.kursy:
        rodzaje_przedmiotu[k.przedmiot_id].add(k.rodzaj)

    # grupy językowe (podział oddziału według języka): jeden wpis "Język A / Język B" z liczbą grup
    jezyki = defaultdict(set)
    for k in inst.kursy:
        g = grupy.get(k.grupa_id)
        if g is not None and g.podzial_jezykowy and k.przedmiot_id in przedm:
            jezyki[g.podzial_jezykowy].add(przedm[k.przedmiot_id].nazwa)

    def nazwa_wpisu(k) -> str:
        n = przedm[k.przedmiot_id].nazwa if k.przedmiot_id in przedm else f"P{k.przedmiot_id}"
        g = grupy.get(k.grupa_id)
        if g is not None and g.podzial_jezykowy and len(jezyki[g.podzial_jezykowy]) > 1:
            return " / ".join(sorted(jezyki[g.podzial_jezykowy]))
        if len(rodzaje_przedmiotu[k.przedmiot_id]) > 1 or inst.typ in ("uczelnia", "zaoczne"):
            skr = SKROT_RODZAJU.get((k.rodzaj or "").lower())
            if skr:
                n = f"{n} ({skr})"
        return n

    wpisy: dict[tuple[str, str], dict] = {}
    grupy_wpisu: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)  # (grupa, nauczyciel)
    rozbite = set()
    for k in sorted(inst.kursy, key=lambda k: (k.przedmiot_id, k.grupa_id, k.id)):
        g = grupy.get(k.grupa_id)
        if g is None:
            continue
        jednostki_grupy = [j for j in g.maska if j in jedn]
        if len(jednostki_grupy) > 1:
            rozbite.add(g.nazwa)
        for jid in jednostki_grupy:
            kt = jedn[jid].nazwa
            klucz = (nazwa_wpisu(k), kt)
            w = wpisy.get(klucz)
            tydz = NAZWA_TYGODNIA.get(BITY_TYGODNIA.get(k.tydzien, 3), "") or "every"
            if w is None:
                p = przedm.get(k.przedmiot_id)
                w = wpisy[klucz] = {
                    "Name": klucz[0], "Hours": k.godziny, "SubjectType": k.typ_sali or "ogolna",
                    "ClassTypes": [kt], "Kind": k.rodzaj if k.rodzaj != "lekcja" else "",
                    "BlockLength": max(1, k.dlugosc), "Week": tydz,
                    "DailyLimit": p.limit_dzienny if p and p.limit_dzienny < 99 else 0, "Groups": 1,
                }
            elif w["Hours"] != k.godziny:
                ostrz.append(f"{klucz[0]} w {kt}: różna liczba godzin w grupach ({w['Hours']} i {k.godziny}), przyjęto większą")
                w["Hours"] = max(w["Hours"], k.godziny)
            if (k.grupa_id, k.nauczyciel_id) not in grupy_wpisu[klucz]:
                grupy_wpisu[klucz].append((k.grupa_id, k.nauczyciel_id))
    for klucz, lista in grupy_wpisu.items():
        wpisy[klucz]["Groups"] = max(1, len({g for g, _ in lista}))
    if jezyki:
        ostrz.append(f"Grupy językowe połączono w {len(jezyki)} przedmiotów typu „Język A / Język B” "
                     f"z podziałem klasy na grupy (w oknach grupy mają równą liczebność).")
    if rozbite:
        ostrz.append(f"{len(rozbite)} grup obejmujących kilka oddziałów (np. {sorted(rozbite)[0]}) "
                     f"rozbito na oddziały – w oknach nie da się łączyć oddziałów w jedną grupę. "
                     f"Dokładnie taki plan jak w pliku ułożysz przyciskiem „Układaj prosto z pliku...”.")
    subjects = list(wpisy.values())

    # nauczyciele: jeden wpis na (nauczyciel, przedmiot) w kolejności grup (silnik przydziela je po kolei)
    naucz = {n.id: n for n in inst.nauczyciele}
    teachers = []
    def preferencje(n) -> list[list[int]]:
        wynik = [[5] * len(kolumny) for _ in range(s.S)]
        if not n.dostepnosc:
            return wynik
        for c, dzien in enumerate(kolumny):
            dni = [d for d in range(min(s.D, len(n.dostepnosc))) if s.dzien_tygodnia(d) == dzien]
            if not dni and inst.typ != "zaoczne" and c < len(n.dostepnosc):
                dni = [c]
            for h in range(s.S):
                wart = [n.dostepnosc[d][h] for d in dni if h < len(n.dostepnosc[d])]
                if wart:  # zjazdy: mediana z wszystkich zjazdów (minimum zerowałoby prawie wszystko)
                    wart.sort()
                    wynik[h][c] = max(0, min(5, wart[(len(wart) - 1) // 2]))
        return wynik
    pref_cache = {}
    for klucz, lista in grupy_wpisu.items():
        for tid in dict.fromkeys(t for _, t in lista):  # jeden wpis na nauczyciela i przedmiot
            n = naucz.get(tid)
            if n is None:
                continue
            if tid not in pref_cache:
                pref_cache[tid] = preferencje(n)
            pref = pref_cache[tid]
            teachers.append({
                "Nr_pracownika": n.id, "Nazwisko": n.nazwa,
                "Availability": [[v > 0 for v in w] for w in pref], "Preferences": pref,
                "GapMode": n.tryb_okienek or "default", "CompactDays": n.zwarte_dni,
                "Pensum": n.pensum, "Etat": n.etat or 1.0, "AnnualPensum": n.pensum_roczne,
                "SelectedSubject": wpisy[klucz],
            })
    bez_zajec = [n.nazwa for n in inst.nauczyciele if n.id not in pref_cache]
    if bez_zajec:
        ostrz.append(f"{len(bez_zajec)} nauczycieli bez zajęć w pliku pominięto (okno Nauczyciele pokazuje tylko uczących)")
    if inst.typ == "zaoczne":
        ostrz.append("Preferencje nauczycieli z poszczególnych zjazdów połączono według dni tygodnia (mediana ze zjazdów).")

    rooms = [{"RoomNumber": r.nazwa, "RoomType": r.typ,
              "Capacity": r.pojemnosc if r.pojemnosc < 10 ** 6 else 0, "MaxGroups": r.max_grup}
             for r in inst.sale]
    if any(r.dostepnosc for r in inst.sale):
        ostrz.append("Blokady sal z pliku pominięto (okno Sale nie ma dostępności sal).")

    _zapisz(katalog, "class.json", klasy)
    _zapisz(katalog, "subjects.json", subjects)
    _zapisz(katalog, "teachers.json", teachers)
    _zapisz(katalog, "rooms.json", rooms)
    _zapisz(katalog, "hourplan.json", hourplan)
    _zapisz(katalog, "school_config.json", konf)
    # stare wagi z okna "Wagi" dotyczyły poprzednich przedmiotów
    wagi_p = os.path.join(katalog, "weights_config.json")
    if os.path.exists(wagi_p):
        try:
            wagi = wczytaj_json(wagi_p)
            if isinstance(wagi, dict) and wagi.get("SubjectWeights"):
                wagi["SubjectWeights"] = []
                _zapisz(katalog, "weights_config.json", wagi)
        except (OSError, ValueError):
            pass

    return {
        "typ": inst.typ, "plik": os.path.basename(sciezka), "katalog": katalog, "kopia": kopia_dir,
        "klas": len(klasy), "przedmiotow": len(subjects), "nauczycieli": len(pref_cache),
        "sal": len(rooms), "godzin_lekcyjnych": s.S, "kolumny_dni": kolumny,
        "ostrzezenia": ostrz,
    }
