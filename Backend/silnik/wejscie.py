"""Wczytywanie danych: (1) pliki z okienek PlanMastera, (2) format ScheduleRequest (szkolny-kreator)."""
from __future__ import annotations

import json
import os
import re

from .model import (DNI_TYGODNIA, Grupa, Instancja, Jednostka, Kurs, Nauczyciel, Przedmiot, Sala,
                    Siatka)

TYPY_Z_MODE = {"uni_fulltime": "uczelnia", "uni_parttime": "zaoczne"}
TYDZIEN_Z_UI = {"a": "odd", "b": "even", "odd": "odd", "even": "even", "every": "every",
                "": "every", "co tydzień": "every", "nieparzysty": "odd", "parzysty": "even"}


def wczytaj_json(sciezka: str):
    with open(sciezka, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def czysc_csharp(obj):
    """Usuwa $id, $values i $ref z JSON-a zapisanego przez System.Text.Json z referencjami."""
    if isinstance(obj, dict):
        if "$values" in obj:
            return czysc_csharp(obj["$values"])
        return {k: czysc_csharp(v) for k, v in obj.items() if k not in ("$id", "$ref")}
    if isinstance(obj, list):
        return [czysc_csharp(x) for x in obj]
    return obj


def wykryj_typ(dane: dict, domyslny: str = "lo") -> str:
    meta = dane.get("meta") or {}
    if meta.get("typ"):
        return meta["typ"]
    return TYPY_Z_MODE.get(dane.get("mode", ""), domyslny)


# ----------------------------------------------------------------------
# (2) ScheduleRequest
# ----------------------------------------------------------------------
def z_schedule_request(dane: dict, typ: str | None = None, nazwa: str | None = None) -> Instancja:
    typ = typ or wykryj_typ(dane)
    meta = dane.get("meta") or {}
    tg = dane["timeGrid"]
    siatka = Siatka(list(tg["days"]), [(s["start"], s["end"]) for s in tg["slots"]])

    nauczyciele = []
    for t in dane["teachers"]:
        imie = " ".join(x for x in (t.get("firstName"), t.get("lastName")) if x)
        nauczyciele.append(Nauczyciel(
            id=t["id"], nazwa=imie or f"N{t['id']}",
            dostepnosc=[[int(v) for v in dzien] for dzien in (t.get("availability") or [])],
            tryb_okienek=t.get("gapMode") or "default", zwarte_dni=bool(t.get("compactDays")),
            pensum=t.get("pensum"), etat=t.get("employment") or 1.0,
            pensum_roczne=t.get("annualPensum"), stopien=t.get("academicTitle"),
        ))
    sale = [Sala(id=r["id"], nazwa=r.get("name") or str(r["id"]), typ=r.get("type") or "ogolna",
                 pojemnosc=r.get("capacity") or 10 ** 6, max_grup=r.get("maxGroups") or 1,
                 dostepnosc=r.get("availability")) for r in dane["rooms"]]
    przedmioty = [Przedmiot(id=p["id"], nazwa=p["name"], limit_dzienny=p.get("dailyLimit") or 99)
                  for p in dane["subjects"]]

    sportowe_litery = set(meta.get("klasySportowe") or [])
    jednostki = []
    for u in dane.get("units") or []:
        granice = u.get("atomBoundaries") or [0, u.get("students", 0)]
        program = (u.get("program") or "").lower()
        sportowa = "sport" in program or (bool(sportowe_litery) and u["name"][-1:] in sportowe_litery)
        jednostki.append(Jednostka(id=u["id"], nazwa=u["name"], uczniow=u.get("students", 0),
                                   atomow=max(1, len(granice) - 1), sportowa=sportowa, poziom=u.get("level")))
    grupy = []
    for g in dane["groups"]:
        maska = {int(j): int(m) for j, m in (g.get("mask") or {}).items()}
        if not maska:
            maska = {int(j): 1 for j in g.get("unitIds", [])}
        grupy.append(Grupa(id=g["id"], nazwa=g["name"], rozmiar=g.get("size") or 0, maska=maska,
                           rodzaj=g.get("kind") or "whole", podzial_jezykowy=g.get("languageDivision")))
    if not jednostki:  # dane bez jednostek: każda grupa jako osobny oddział
        for g in grupy:
            for j in g.maska:
                if j not in {x.id for x in jednostki}:
                    jednostki.append(Jednostka(id=j, nazwa=g.nazwa, atomow=max(1, max(g.maska.values()).bit_length())))
    kursy = []
    for c in dane["courses"]:
        kursy.append(Kurs(
            id=c["id"], przedmiot_id=c["subjectId"], nauczyciel_id=c.get("teacherId"), grupa_id=c["groupId"],
            godziny=int(c.get("hoursPerWeek") or 1), rodzaj=c.get("kind") or "lekcja",
            dlugosc=int(c.get("blockLength") or 1), tydzien=c.get("week") or "every",
            typ_sali=c.get("roomType"), sync=c.get("syncId"),
        ))
    return Instancja(typ=typ, siatka=siatka, jednostki=jednostki, grupy=grupy, przedmioty=przedmioty,
                     kursy=kursy, nauczyciele=nauczyciele, sale=sale,
                     nazwa=nazwa or meta.get("nazwa") or "plan", meta=meta)


# ----------------------------------------------------------------------
# (1) pliki PlanMastera (okienka WPF)
# ----------------------------------------------------------------------
def _parsuj_godzine(tekst: str, i: int) -> tuple[str, str]:
    m = re.match(r"\s*(\d{1,2})[:.](\d{2})\s*-\s*(\d{1,2})[:.](\d{2})", tekst or "")
    if not m:
        return (f"{8 + i:02d}:00", f"{8 + i:02d}:45")
    h1, m1, h2, m2 = m.groups()
    return (f"{int(h1):02d}:{m1}", f"{int(h2):02d}:{m2}")


def wczytaj_konfiguracje(katalog: str) -> dict:
    sciezka = os.path.join(katalog, "school_config.json")
    if os.path.exists(sciezka):
        return czysc_csharp(wczytaj_json(sciezka))
    return {}


WARIANTY_ZJAZDU = {"cz-nd": ["Cz", "Pt", "So", "Nd"], "pt-nd": ["Pt", "So", "Nd"], "so-nd": ["So", "Nd"]}
_PRZESUNIECIE = {"Cz": -2, "Pt": -1, "So": 0, "Nd": 1}


def kolumny_dni(konf: dict, typ: str) -> list[str]:
    """Dni tygodnia, dla których w aplikacji podaje się dostępność (kolumny siatki dostępności)."""
    if typ == "zaoczne":
        return WARIANTY_ZJAZDU.get((konf.get("Zjazdy") or {}).get("Wariant") or "cz-nd", WARIANTY_ZJAZDU["cz-nd"])
    return DNI_TYGODNIA[:int(konf.get("LiczbaDni") or 5)]


def dni_zjazdow(zj: dict) -> list[str]:
    """Siatka studiów zaocznych z ustawień: liczba zjazdów, wariant, sobota 1. zjazdu, odstęp w tygodniach."""
    from datetime import datetime, timedelta
    liczba = int(zj.get("Liczba") or 10)
    wariant = WARIANTY_ZJAZDU.get(zj.get("Wariant") or "cz-nd", WARIANTY_ZJAZDU["cz-nd"])
    try:
        sob = datetime.strptime(str(zj.get("PierwszaSobota") or "2026-10-10")[:10], "%Y-%m-%d")
    except ValueError:
        sob = datetime(2026, 10, 10)
    odstep = max(1, int(zj.get("OdstepTygodni") or 1))
    pominiete = {str(x)[:10] for x in (zj.get("Pominiete") or [])}  # soboty bez zjazdu (święta)
    dni, z = [], 0
    while z < liczba:
        if sob.strftime("%Y-%m-%d") not in pominiete:
            z += 1
            for d in wariant:
                dni.append(f"Z{z} {d} {(sob + timedelta(days=_PRZESUNIECIE[d])).strftime('%Y-%m-%d')}")
        sob += timedelta(weeks=odstep)
    return dni


def _lcm(a: int, b: int) -> int:
    from math import gcd
    return a * b // gcd(a, b)


def z_plikow_planmaster(katalog: str, typ: str | None = None) -> tuple[Instancja, dict]:
    """Wczytuje dane wprowadzone w aplikacji. Zwraca instancję i nadpisania profilu."""
    def czytaj(nazwa, domyslnie):
        p = os.path.join(katalog, nazwa)
        return czysc_csharp(wczytaj_json(p)) if os.path.exists(p) else domyslnie

    konf = wczytaj_konfiguracje(katalog)
    typ = typ or konf.get("TypSzkoly") or "lo"
    klasy = czytaj("class.json", [])
    teachers = czytaj("teachers.json", [])
    rooms = czytaj("rooms.json", [])
    subjects = czytaj("subjects.json", [])
    hourplan = czytaj("hourplan.json", [])
    wagi = czytaj("weights_config.json", {})

    sloty = [_parsuj_godzine(h.get("Hour", ""), i) for i, h in enumerate(hourplan)] or \
        [(f"{8 + i:02d}:00", f"{8 + i:02d}:45") for i in range(8)]
    S = len(sloty)
    kolumny = kolumny_dni(konf, typ)
    if typ == "zaoczne":
        dni = dni_zjazdow(konf.get("Zjazdy") or {})
    else:
        dni = list(kolumny)
    siatka = Siatka(dni, sloty)
    kol_dnia = [kolumny.index(siatka.dzien_tygodnia(d)) if siatka.dzien_tygodnia(d) in kolumny else 0
                for d in range(siatka.D)]

    # przedmioty z okna "Przedmioty" (aktualne ustawienia, nie kopia zapisana przy nauczycielu)
    def klucz_przedm(sd: dict) -> tuple[str, str]:
        kt = (sd.get("ClassTypes") or [""])
        return (sd.get("Name", ""), kt[0] if kt else "")
    ustawienia_przedm = {klucz_przedm(sd): sd for sd in subjects}

    # liczba grup, na które dzieli się każdy typ klasy (atomy = NWW podziałów)
    podzialy_typu: dict[str, int] = {}
    for sd in subjects:
        n = max(1, int(sd.get("Groups") or 1))
        for kt in sd.get("ClassTypes") or []:
            podzialy_typu[kt] = _lcm(podzialy_typu.get(kt, 1), n)

    # oddziały: typ klasy × liczba klas
    sportowe_typy = set(konf.get("KlasySportowe") or [])
    jednostki, grupy = [], []
    jedn_typu: dict[str, list[int]] = {}
    for k in klasy:
        typ_kl, ile = k["NazwaTypu"], int(k.get("Ilosc_klas_typu") or 1)
        for i in range(ile):
            nazwa = f"{typ_kl} {i + 1}" if ile > 1 else typ_kl
            jid = len(jednostki) + 1
            sport = bool(k.get("Sportowa")) or typ_kl in sportowe_typy or "sport" in typ_kl.lower()
            uczn = int(k.get("LiczbaUczniow") or 0)
            atomow = podzialy_typu.get(typ_kl, 1)
            jednostki.append(Jednostka(id=jid, nazwa=nazwa, uczniow=uczn, atomow=atomow, sportowa=sport))
            grupy.append(Grupa(id=jid, nazwa=nazwa, rozmiar=uczn, maska={jid: (1 << atomow) - 1}))
            jedn_typu.setdefault(typ_kl, []).append(jid)

    grupa_podzialu: dict[tuple[int, int, int], int] = {}
    def grupa_dla(jid: int, n: int, k: int) -> int:
        """Grupa k z n (np. 2. z 2 grup językowych) w oddziale jid."""
        if n <= 1:
            return jid
        klucz = (jid, n, k)
        if klucz not in grupa_podzialu:
            j = next(x for x in jednostki if x.id == jid)
            na = j.atomow // n
            maska = ((1 << na) - 1) << (k * na)
            gid = 1000 + len(grupa_podzialu) + 1
            grupy.append(Grupa(id=gid, nazwa=f"{j.nazwa} gr.{k + 1}/{n}", rozmiar=-(-j.uczniow // n),
                               maska={jid: maska}, rodzaj="independent"))
            grupa_podzialu[klucz] = gid
        return grupa_podzialu[klucz]

    przedmioty: dict[str, Przedmiot] = {}
    def przedmiot(nazwa: str) -> Przedmiot:
        if nazwa not in przedmioty:
            przedmioty[nazwa] = Przedmiot(id=len(przedmioty) + 1, nazwa=nazwa)
        return przedmioty[nazwa]
    for sd in subjects:
        p = przedmiot(sd["Name"])
        if sd.get("DailyLimit"):
            p.limit_dzienny = int(sd["DailyLimit"])
    for sw in wagi.get("SubjectWeights") or []:
        p = przedmiot(sw["Name"])
        if not any(sd.get("DailyLimit") for sd in subjects if sd.get("Name") == sw["Name"]):
            p.limit_dzienny = int(sw.get("MaxPerDay") or 99)
        p.waga_limitu = float(sw.get("Weight") or 5)

    # nauczyciele: w teachers.json jeden wpis na (nauczyciel, przedmiot); dostępność [godzina][kolumna dnia]
    nauczyciele: dict[int, Nauczyciel] = {}
    prowadzacy: dict[tuple[str, str], list[int]] = {}
    for t in teachers:
        tid = int(t["Nr_pracownika"])
        if tid not in nauczyciele:
            pref = t.get("Preferences")  # 0–5
            dost = t.get("Availability") or []
            wzor = [[5] * len(kolumny) for _ in range(S)]
            if pref:
                for h, wiersz in enumerate(pref[:S]):
                    for c, v in enumerate(wiersz[:len(kolumny)]):
                        wzor[h][c] = max(0, min(5, int(v)))
            elif dost and any(any(w) for w in dost):  # nic nie zaznaczone = brak danych (dostępny)
                for h, wiersz in enumerate(dost[:S]):
                    for c, ok in enumerate(wiersz[:len(kolumny)]):
                        wzor[h][c] = 5 if ok else 0
            tab = [[wzor[h][kol_dnia[d]] for h in range(S)] for d in range(siatka.D)]
            nauczyciele[tid] = Nauczyciel(
                id=tid, nazwa=t.get("Nazwisko") or f"N{tid}", dostepnosc=tab,
                tryb_okienek=t.get("GapMode") or "default", zwarte_dni=bool(t.get("CompactDays")),
                pensum=float(t["Pensum"]) if t.get("Pensum") else None,
                etat=float(t.get("Etat") or 1.0),
                pensum_roczne=float(t["AnnualPensum"]) if t.get("AnnualPensum") else None)
        subj = t.get("SelectedSubject")
        if subj:
            for kt in subj.get("ClassTypes") or []:
                prowadzacy.setdefault((subj["Name"], kt), []).append(tid)

    kursy: list[Kurs] = []
    for (nazwa, kt), tids in prowadzacy.items():
        sd = ustawienia_przedm.get((nazwa, kt))
        if sd is None:  # przedmiot usunięty z okna "Przedmioty": użyj kopii przy nauczycielu
            sd = next((t["SelectedSubject"] for t in teachers if t.get("SelectedSubject")
                       and klucz_przedm(t["SelectedSubject"]) == (nazwa, kt)), {"Name": nazwa})
        p = przedmiot(nazwa)
        n = max(1, int(sd.get("Groups") or 1))
        tids = list(dict.fromkeys(tids))
        for jid in jedn_typu.get(kt, []):
            for k in range(n):
                kursy.append(Kurs(
                    id=len(kursy) + 1, przedmiot_id=p.id, nauczyciel_id=tids[k % len(tids)],
                    grupa_id=grupa_dla(jid, n, k),
                    godziny=int(sd.get("Hours") or 0), rodzaj=sd.get("Kind") or "lekcja",
                    dlugosc=int(sd.get("BlockLength") or 1),
                    tydzien=TYDZIEN_Z_UI.get(str(sd.get("Week") or "").lower(), "every"),
                    typ_sali=sd.get("SubjectType") or None,
                ))
    kursy = [k for k in kursy if k.godziny > 0]

    sale = [Sala(id=i + 1, nazwa=str(r["RoomNumber"]), typ=r.get("RoomType") or "ogolna",
                 pojemnosc=int(r.get("Capacity") or 10 ** 6), max_grup=int(r.get("MaxGroups") or 1))
            for i, r in enumerate(rooms)]

    inst = Instancja(typ=typ, siatka=siatka, jednostki=jednostki, grupy=grupy,
                     przedmioty=list(przedmioty.values()), kursy=kursy,
                     nauczyciele=list(nauczyciele.values()), sale=sale, nazwa="planmaster",
                     meta={"zrodlo": "planmaster", "konfiguracja": konf,
                           "etykiety_godzin": [h.get("Hour") for h in hourplan] if hourplan else None})

    # wagi z okna "Wagi": tylko gdy użytkownik nie wybrał typu szkoły, limit dzienny bierzemy z wag
    nadpisania = {}
    if wagi:
        if not konf.get("TypSzkoly") and wagi.get("MaxHoursPerDay"):
            nadpisania["max_dziennie"] = int(wagi["MaxHoursPerDay"])
        if wagi.get("MaxHoursWeight"):
            nadpisania["waga_max_dziennie"] = max(float(wagi["MaxHoursWeight"]), 1.0) * 20
        if wagi.get("BreaksWeight"):
            nadpisania["waga_okienek_uczniow"] = float(wagi["BreaksWeight"]) * 8
    for k, v in (konf.get("Profil") or {}).items():
        nadpisania[k] = v
    return inst, nadpisania


def wczytaj(sciezka: str, typ: str | None = None) -> tuple[Instancja, dict]:
    """Katalog -> pliki PlanMastera; plik .json -> ScheduleRequest."""
    if os.path.isdir(sciezka):
        return z_plikow_planmaster(sciezka, typ)
    dane = wczytaj_json(sciezka)
    nazwa = os.path.splitext(os.path.basename(sciezka))[0]
    return z_schedule_request(dane, typ, nazwa), {}
