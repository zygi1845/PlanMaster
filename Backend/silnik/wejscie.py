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


def z_plikow_planmaster(katalog: str, typ: str | None = None) -> tuple[Instancja, dict]:
    """Wczytuje dane wprowadzone w aplikacji. Zwraca instancję i nadpisania profilu z wag."""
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
    liczba_dni = int(konf.get("LiczbaDni") or 5)
    siatka = Siatka(DNI_TYGODNIA[:liczba_dni], sloty)
    S = len(sloty)

    # oddziały: typ klasy × liczba klas (jak w dotychczasowym algorytmie)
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
            jednostki.append(Jednostka(id=jid, nazwa=nazwa, uczniow=uczn, atomow=1, sportowa=sport))
            grupy.append(Grupa(id=jid, nazwa=nazwa, rozmiar=uczn, maska={jid: 1}))
            jedn_typu.setdefault(typ_kl, []).append(jid)

    # przedmioty
    przedmioty: dict[str, Przedmiot] = {}
    def przedmiot(nazwa: str) -> Przedmiot:
        if nazwa not in przedmioty:
            przedmioty[nazwa] = Przedmiot(id=len(przedmioty) + 1, nazwa=nazwa)
        return przedmioty[nazwa]
    for s in subjects:
        przedmiot(s["Name"])
    for sw in wagi.get("SubjectWeights") or []:
        p = przedmiot(sw["Name"])
        p.limit_dzienny = int(sw.get("MaxPerDay") or 99)
        p.waga_limitu = float(sw.get("Weight") or 5)

    # nauczyciele: w teachers.json jeden wpis na (nauczyciel, przedmiot); dostępność [godzina][dzień]
    nauczyciele: dict[int, Nauczyciel] = {}
    kursy: list[Kurs] = []
    for t in teachers:
        tid = int(t["Nr_pracownika"])
        if tid not in nauczyciele:
            dost = t.get("Availability") or []
            tab = [[5] * S for _ in range(liczba_dni)]
            if dost:
                for h, wiersz in enumerate(dost[:S]):
                    for d, ok in enumerate(wiersz[:liczba_dni]):
                        tab[d][h] = 5 if ok else 0
            nauczyciele[tid] = Nauczyciel(id=tid, nazwa=t.get("Nazwisko") or f"N{tid}", dostepnosc=tab)
        subj = t.get("SelectedSubject")
        if not subj:
            continue
        p = przedmiot(subj["Name"])
        for typ_kl in subj.get("ClassTypes") or []:
            for jid in jedn_typu.get(typ_kl, []):
                kursy.append(Kurs(
                    id=len(kursy) + 1, przedmiot_id=p.id, nauczyciel_id=tid, grupa_id=jid,
                    godziny=int(subj.get("Hours") or 0), rodzaj=subj.get("Kind") or "lekcja",
                    dlugosc=int(subj.get("BlockLength") or 1),
                    tydzien=TYDZIEN_Z_UI.get(str(subj.get("Week") or "").lower(), "every"),
                    typ_sali=subj.get("SubjectType") or None,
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
