"""Profile ograniczeń dla typów szkół – punktacja z katalogu ograniczeń (ustalona 10–12.11).

Algorytm jest jeden; typ szkoły wybiera tylko zestaw ograniczeń. Ocena planu:

    kara = 1000 × kolizje + 10 × punkty średnie + punkty lekkie      (fitness = −kara)

- poziom 1 (blokowane z automatu): domeny genów – dostępność 0, typ sali, okna zjazdów,
  sale przepełnione o ponad 20%, bloki od nieparzystej godziny,
- poziom 2 (kolizje, sztuki): H1 nauczyciel, H2 grupa, H3 za dużo grup w sali,
- poziom 3 (średnie, punkty × 10): M1, M3, M10, M11 oraz H13 – okienka uczniów w SP/LO
  (przeniesione z kolizji 9.12: na realnych danych plan bez okienek zwykle nie istnieje),
- poziom 4 (lekkie, punkty × 1): S1–S23.

Tryby katalogu: SP, LO (także technikum), U (studia stacjonarne), Z (zjazdy).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

MNOZNIK_KOLIZJI = 1000
MNOZNIK_SREDNICH = 10
WAGA_TWARDA = MNOZNIK_KOLIZJI   # zgodność wsteczna


@dataclass
class Profil:
    typ: str
    opis: str
    tryb: str = "LO"                     # SP / LO / U / Z
    # S18: max godzin grupy w dniu i dopuszczalna różnica max − min (None = bez limitu różnicy)
    max_dziennie: int = 8
    max_dziennie_sportowe: int = 10
    max_roznica_dni: int | None = None
    # --- poziom 3: średnie (punkty, mnożone przez MNOZNIK_SREDNICH) ---
    m1_osoba: float = 8                  # M1 za mało miejsc w sali (poza wykładami), za osobę
    m3_godzina: float = 10               # M3 (U) okienko nauczyciela ponad 1 h w dniu, za godzinę
    m3_dzien: float = 15                 # M3 (U) dzień z okienkiem ponad 3 w tygodniu
    m10_godzina: float = 10              # M10 termin z dostępnością 1, za godzinę
    m11_godzina: float = 15              # M11 (SP, LO) przedmiot ponad limit dzienny, za godzinę
    h13_godzina: float = 20              # H13 (SP, LO) okienko uczniów, za godzinę (poziom średni)
    limit_przedmiotu_domyslny: int = 2   # M11, gdy przy przedmiocie nie wpisano limitu
    # --- poziom 4: lekkie (punkty) ---
    s1_osoba: float = 2                  # S1 (U) za mało miejsc na wykładzie
    s2_dost2: float = 5                  # S2 dostępność 2 / 3 / 4, za godzinę
    s2_dost3: float = 3
    s2_dost4: float = 1
    s3_godzina: float = 3                # S3 (SP, LO, Z) okienka nauczyciela ponad limit
    s3_dzien: float = 3
    s4_godzina: float = 2                # S4 (U, Z) okienko studentów, za godzinę
    s5_godzina: float = 5                # S5 (SP, LO) przedmiot nierówno w tygodniu
    s6_lekcja: float = 1                 # S6 (SP, LO) WF / wychowawcza / religia w środku dnia
    s9_odstepstwo: float = 4             # S9 lekcja poza stałą salą przedmiotu
    s11_godzina: float = 0.5             # S11 nierówne obciążenie dni nauczyciela
    s13_godzina: float = 2               # S13 (SP, LO) godzina poza pasmem dnia
    pasmo_dnia: tuple[str, str] | None = None
    s15_czw: float = 5                   # S15 (Z) wykład w czwartek / piątek, za godzinę
    s15_pt: float = 1
    s16_wyklad: float = 3                # S16 (Z) wykład w czw/pt przed 17:00
    s17_wyklad: float = 3                # S17 (Z) wykład w sob/nd w środku dnia
    s18_godzina: float = 8               # S18 godzina ponad max w dniu
    s18_roznica: float = 2               # S18 godzina różnicy max − min ponad próg
    s19_godzina: float = 3               # S19 (SP) nauczyciel ponad 8 h w dniu
    s21_zajecia: float = 5               # S21 (U) ćwiczenia przed pierwszym wykładem
    s22_rozbicie: float = 5              # S22 rozbite godziny przedmiotu w dniu
    s23_dzien: float = 5                 # S23 (U) dzień z 1–2 zajęciami
    # bloki 2-godzinne tylko od nieparzystej godziny dnia (H8, liczone od 1)
    bloki_od_parzystych: bool = False
    # zajęcia praktyczne (technikum): dzielenie godzin na bloki 2–3 h, grupy do 16 osób
    bloki_praktyczne: tuple[int, ...] = ()
    max_grupa_praktyczna: int | None = None
    # okna czasowe zjazdów: dzień tygodnia -> (od, do) w HH:MM; poza oknem zabronione (H11)
    okna_twarde: dict[str, tuple[str, str]] = field(default_factory=dict)
    # okna miękkie: poza oknem kara lekka za każdy slot
    okna_miekkie: dict[str, tuple[str, str]] = field(default_factory=dict)
    waga_okna_miekkiego: float = 5
    # tygodnie w roku akademickim (do przeliczenia pensum rocznego)
    tygodni_w_roku: int = 30
    pensum_semestralne: bool = False

    def limit_dzienny(self, sportowa: bool) -> int:
        return self.max_dziennie_sportowe if sportowa else self.max_dziennie


PASMO_SZKOLY = ("08:00", "16:00")

PROFILE: dict[str, Profil] = {
    "sp": Profil(
        typ="sp", tryb="SP",
        opis="Szkoła podstawowa: max 7 lekcji dziennie (różnica między dniami do 2), bez okienek dla uczniów",
        max_dziennie=7, max_dziennie_sportowe=9, max_roznica_dni=2, pasmo_dnia=PASMO_SZKOLY,
    ),
    "lo": Profil(
        typ="lo", tryb="LO",
        opis="Liceum: max 8 lekcji dziennie (różnica między dniami do 4), bez okienek dla uczniów",
        max_dziennie=8, max_dziennie_sportowe=10, max_roznica_dni=4, pasmo_dnia=PASMO_SZKOLY,
    ),
    "technikum": Profil(
        typ="technikum", tryb="LO",
        opis="Technikum: do 10 lekcji dziennie, zajęcia praktyczne w blokach 2–3 h, grupy do 16 osób, bez okienek",
        max_dziennie=10, max_dziennie_sportowe=10, max_roznica_dni=4, pasmo_dnia=("08:00", "17:00"),
        bloki_praktyczne=(3, 2), max_grupa_praktyczna=16,
    ),
    "uczelnia": Profil(
        typ="uczelnia", tryb="U",
        opis="Studia stacjonarne: zajęcia W/C/L/P w blokach 2×45 min, tydzień A/B, max 9 h dziennie",
        max_dziennie=9, max_dziennie_sportowe=9, bloki_od_parzystych=True,
    ),
    "zaoczne": Profil(
        typ="zaoczne", tryb="Z",
        opis="Studia niestacjonarne: zjazdy, czw/pt 16:00–20:50 tylko wykłady, niedziela do 13:15, max 10 h dziennie",
        max_dziennie=10, max_dziennie_sportowe=10, bloki_od_parzystych=True,
        okna_twarde={"Cz": ("16:00", "20:50"), "Pt": ("16:00", "20:50")},
        okna_miekkie={"Nd": ("08:00", "13:15")},
        pensum_semestralne=True,
    ),
}

ALIASY = {
    "podstawowa": "sp", "szkola_podstawowa": "sp",
    "liceum": "lo",
    "tech": "technikum",
    "stacjonarne": "uczelnia", "studia": "uczelnia", "uni_fulltime": "uczelnia",
    "niestacjonarne": "zaoczne", "uni_parttime": "zaoczne",
}


def pobierz_profil(typ: str, nadpisania: dict | None = None) -> Profil:
    klucz = ALIASY.get(typ.lower(), typ.lower())
    if klucz not in PROFILE:
        raise ValueError(f"Nieznany typ szkoły: {typ}. Dostępne: {', '.join(PROFILE)}")
    profil = replace(PROFILE[klucz])
    if nadpisania:
        nadpisania = nadpisania_z_ui(nadpisania, profil)
        pola = {k: v for k, v in nadpisania.items() if hasattr(profil, k)
                and (v is not None or k in ("max_roznica_dni", "max_grupa_praktyczna", "pasmo_dnia"))}
        if "bloki_praktyczne" in pola:
            pola["bloki_praktyczne"] = tuple(pola["bloki_praktyczne"] or ())
        profil = replace(profil, **pola)
    return profil


# ----------------------------------------------------------------------
# parametry edytowalne w aplikacji (okno "Ustawienia szkoły")
# ----------------------------------------------------------------------
PARAMETRY_UI = [
    # klucz, etykieta, typ, opis
    ("max_dziennie", "Max godzin grupy dziennie (S18)", "int", "8 pkt za każdą godzinę ponad limit"),
    ("max_dziennie_sportowe", "Max godzin dziennie – klasy sportowe", "int", "Dla klas oznaczonych jako sportowe"),
    ("max_roznica_dni", "Max różnica godzin między dniami (S18)", "int?", "Puste = bez limitu; 2 pkt za godzinę ponad"),
    ("limit_przedmiotu_domyslny", "Domyślny limit godzin przedmiotu w dniu (M11)", "int", "Gdy przy przedmiocie nie wpisano limitu"),
    ("m1_osoba", "M1: za mało miejsc w sali [pkt/os.]", "float", "Poziom średni (× 10)"),
    ("m3_godzina", "M3: okienko nauczyciela na uczelni [pkt/h]", "float", "Poziom średni (× 10), ponad 1 h w dniu"),
    ("m3_dzien", "M3: dzień z okienkiem ponad 3 w tygodniu [pkt]", "float", "Poziom średni (× 10)"),
    ("m10_godzina", "M10: termin z dostępnością 1 [pkt/h]", "float", "Poziom średni (× 10)"),
    ("m11_godzina", "M11: przedmiot ponad limit dzienny [pkt/h]", "float", "Poziom średni (× 10)"),
    ("h13_godzina", "H13: okienko uczniów w szkole [pkt/h]", "float", "Poziom średni (× 10)"),
    ("s1_osoba", "S1: za mało miejsc na wykładzie [pkt/os.]", "float", "Uczelnia"),
    ("s2_dost2", "S2: termin z dostępnością 2 [pkt/h]", "float", ""),
    ("s2_dost3", "S2: termin z dostępnością 3 [pkt/h]", "float", ""),
    ("s2_dost4", "S2: termin z dostępnością 4 [pkt/h]", "float", ""),
    ("s3_godzina", "S3: okienko nauczyciela w szkole [pkt/h]", "float", "Ponad 1 h w dniu"),
    ("s3_dzien", "S3: dzień z okienkiem ponad 3 [pkt]", "float", ""),
    ("s4_godzina", "S4: okienko studentów [pkt/h]", "float", "Uczelnia i zjazdy"),
    ("s5_godzina", "S5: przedmiot nierówno w tygodniu [pkt/h]", "float", "SP, LO"),
    ("s6_lekcja", "S6: WF / wychowawcza / religia w środku dnia [pkt]", "float", "SP, LO"),
    ("s9_odstepstwo", "S9: lekcja poza stałą salą [pkt]", "float", ""),
    ("s11_godzina", "S11: nierówne dni nauczyciela [pkt/h]", "float", "Wyłączone dla „zwartych dni”"),
    ("s13_godzina", "S13: godzina poza pasmem dnia [pkt]", "float", "SP, LO"),
    ("pasmo_dnia", "Pasmo dnia (np. 08:00-16:00)", "okno", "Puste = bez kary S13"),
    ("s15_czw", "S15: wykład w czwartek [pkt/h]", "float", "Zjazdy"),
    ("s15_pt", "S15: wykład w piątek [pkt/h]", "float", "Zjazdy"),
    ("s16_wyklad", "S16: wykład w czw/pt przed 17:00 [pkt]", "float", "Zjazdy"),
    ("s17_wyklad", "S17: wykład w sob/nd w środku dnia [pkt]", "float", "Zjazdy"),
    ("s18_godzina", "S18: godzina ponad max w dniu [pkt]", "float", ""),
    ("s18_roznica", "S18: godzina różnicy między dniami [pkt]", "float", ""),
    ("s19_godzina", "S19: nauczyciel ponad 8 h w dniu [pkt/h]", "float", "SP"),
    ("s21_zajecia", "S21: ćwiczenia przed wykładem [pkt]", "float", "Uczelnia"),
    ("s22_rozbicie", "S22: rozbite godziny przedmiotu w dniu [pkt]", "float", ""),
    ("s23_dzien", "S23: dzień z 1–2 zajęciami [pkt]", "float", "Uczelnia"),
    ("bloki_od_parzystych", "Bloki 2 h tylko od nieparzystej godziny", "bool", "Uczelnia: siatka 2×45 min"),
    ("bloki_praktyczne", "Bloki zajęć praktycznych (np. 3,2)", "ints", "Puste = bez dzielenia na bloki"),
    ("max_grupa_praktyczna", "Max osób w grupie praktycznej", "int?", "Ostrzeżenie, gdy grupa większa"),
    ("okno_czw_pt", "Okno czwartek/piątek (np. 16:00-20:50)", "okno", "Poza oknem zajęcia zabronione"),
    ("okno_niedzieli", "Okno niedzieli (np. 08:00-13:15)", "okno", "Puste = cała niedziela"),
    ("niedziela_twardo", "Okno niedzieli jako zakaz (nie tylko kara)", "bool", ""),
    ("waga_okna_miekkiego", "Kara za godzinę poza oknem niedzieli [pkt]", "float", ""),
    ("tygodni_w_roku", "Tygodni zajęć w roku (pensum roczne)", "int", "Uczelnia"),
]


def _okno_tekst(o) -> str:
    return f"{o[0]}-{o[1]}" if o else ""


def _okno_z_tekstu(t: str):
    t = (t or "").strip()
    if not t:
        return None
    a, b = [x.strip() for x in t.split("-", 1)]
    norm = lambda x: f"{int(x.split(':')[0]):02d}:{x.split(':')[1]}"
    return (norm(a), norm(b))


def wartosci_ui(p: Profil) -> dict:
    w = {k: getattr(p, k) for k, *_ in PARAMETRY_UI if hasattr(p, k)}
    w["bloki_praktyczne"] = ",".join(str(x) for x in p.bloki_praktyczne)
    w["pasmo_dnia"] = _okno_tekst(p.pasmo_dnia)
    w["okno_czw_pt"] = _okno_tekst(p.okna_twarde.get("Cz") or p.okna_twarde.get("Pt"))
    nd = p.okna_twarde.get("Nd") or p.okna_miekkie.get("Nd")
    w["okno_niedzieli"] = _okno_tekst(nd)
    w["niedziela_twardo"] = "Nd" in p.okna_twarde
    return w


def nadpisania_z_ui(d: dict, baza: Profil) -> dict:
    """Zamienia wartości z okna ustawień (teksty okien, listy bloków) na pola Profilu."""
    typy = {k: t for k, _, t, _ in PARAMETRY_UI}
    wynik = {}
    for k, v in d.items():
        if k in ("okno_czw_pt", "okno_niedzieli", "niedziela_twardo"):
            continue
        if k == "pasmo_dnia":
            wynik[k] = _okno_z_tekstu(v) if isinstance(v, str) else (tuple(v) if v else None)
            continue
        t = typy.get(k)
        if isinstance(v, str) and t in ("int", "int?", "float"):
            v = v.strip().replace(",", ".")
            v = None if v == "" else (int(float(v)) if t != "float" else float(v))
        elif isinstance(v, str) and t == "bool":
            v = v.strip().lower() in ("1", "true", "tak", "yes")
        if k == "bloki_praktyczne" and isinstance(v, str):
            v = tuple(int(x) for x in v.replace(";", ",").split(",") if x.strip())
        if k in ("max_roznica_dni", "max_grupa_praktyczna") and v in ("", None):
            v = None
            wynik[k] = v
            continue
        wynik[k] = v
    if any(k in d for k in ("okno_czw_pt", "okno_niedzieli", "niedziela_twardo")):
        twarde = {k: v for k, v in baza.okna_twarde.items() if k not in ("Cz", "Pt", "Nd")}
        miekkie = {k: v for k, v in baza.okna_miekkie.items() if k != "Nd"}
        cp = _okno_z_tekstu(d["okno_czw_pt"]) if "okno_czw_pt" in d else (baza.okna_twarde.get("Cz"))
        if cp:
            twarde["Cz"] = twarde["Pt"] = cp
        nd_txt = d.get("okno_niedzieli", _okno_tekst(baza.okna_twarde.get("Nd") or baza.okna_miekkie.get("Nd")))
        nd = _okno_z_tekstu(nd_txt)
        if nd:
            nt = d.get("niedziela_twardo", "Nd" in baza.okna_twarde)
            if isinstance(nt, str):
                nt = nt.strip().lower() in ("1", "true", "tak", "yes")
            (twarde if nt else miekkie)["Nd"] = nd
        wynik["okna_twarde"] = twarde
        wynik["okna_miekkie"] = miekkie
    return wynik


def eksport_ui() -> dict:
    return {
        "parametry": [{"klucz": k, "etykieta": e, "typ": t, "opis": o} for k, e, t, o in PARAMETRY_UI],
        "typy": {k: {"opis": p.opis, "wartosci": wartosci_ui(p)} for k, p in PROFILE.items()},
    }
