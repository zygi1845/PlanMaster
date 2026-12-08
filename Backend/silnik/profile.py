"""Profile ograniczeń dla typów szkół.

Algorytm jest jeden; typ szkoły wybiera tylko zestaw ograniczeń i wag. Ograniczenia twarde
(kolizje nauczycieli, grup i sal, niedostępność, okna czasowe zjazdów) są zawsze liczone
z wagą WAGA_TWARDA, a profil decyduje o tym, które reguły obowiązują i ile kosztują
naruszenia miękkie.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

WAGA_TWARDA = 1000


@dataclass
class Profil:
    typ: str
    opis: str
    # dzienny limit lekcji ucznia (liczony na atom uczniów, czyli na konkretnego ucznia)
    max_dziennie: int = 8
    max_dziennie_sportowe: int = 10
    waga_max_dziennie: float = 300       # za każdą godzinę ponad limit
    # okienka
    waga_okienek_uczniow: float = 40     # za każdy pusty slot między zajęciami ucznia
    waga_okienek_nauczycieli: float = 1
    waga_okienek_naucz_avoid: float = 4  # nauczyciel z gapMode "avoid"
    waga_zwartych_dni: float = 3         # nauczyciel woli mniej dni: kara za każdy dzień pracy
    # preferencje dostępności 1–4 (5 = najlepiej): kara (5 - pref) * waga za każdy slot
    waga_preferencji: float = 1
    # limit godzin przedmiotu dziennie dla grupy (Przedmiot.limit_dzienny)
    waga_limitu_przedmiotu: float = 20
    # bloki 2-godzinne tylko od parzystych pozycji (uczelnia: siatka 2×45 min)
    bloki_od_parzystych: bool = False
    # zajęcia praktyczne (technikum): dzielenie godzin na bloki 2–3 h, grupy do 16 osób
    bloki_praktyczne: tuple[int, ...] = ()
    max_grupa_praktyczna: int | None = None
    # okna czasowe zjazdów: dzień tygodnia -> (od, do) w HH:MM; poza oknem twardo zabronione
    okna_twarde: dict[str, tuple[str, str]] = field(default_factory=dict)
    # okna miękkie: poza oknem kara za każdy slot
    okna_miekkie: dict[str, tuple[str, str]] = field(default_factory=dict)
    waga_okna_miekkiego: float = 30
    # kara za późne godziny (slot >= prog) – szkoły: unikać 9. i dalszych lekcji
    prog_poznych: int | None = None
    waga_poznych: float = 2
    # tygodnie w roku akademickim (do przeliczenia pensum rocznego)
    tygodni_w_roku: int = 30
    pensum_semestralne: bool = False

    def limit_dzienny(self, sportowa: bool) -> int:
        return self.max_dziennie_sportowe if sportowa else self.max_dziennie


PROFILE: dict[str, Profil] = {
    "sp": Profil(
        typ="sp",
        opis="Szkoła podstawowa: max 8 lekcji dziennie (klasy sportowe 10), bez okienek dla uczniów",
        max_dziennie=8, max_dziennie_sportowe=10, prog_poznych=8,
    ),
    "lo": Profil(
        typ="lo",
        opis="Liceum: max 8 lekcji dziennie (klasy sportowe 10), bez okienek dla uczniów",
        max_dziennie=8, max_dziennie_sportowe=10, prog_poznych=9,
    ),
    "technikum": Profil(
        typ="technikum",
        opis="Technikum: do 10 lekcji dziennie, zajęcia praktyczne w blokach 2–3 h, grupy do 16 osób",
        max_dziennie=10, max_dziennie_sportowe=10, prog_poznych=10,
        bloki_praktyczne=(3, 2), max_grupa_praktyczna=16,
    ),
    "uczelnia": Profil(
        typ="uczelnia",
        opis="Studia stacjonarne: zajęcia W/C/L/P w blokach 2×45 min, tydzień A/B, pensum roczne",
        max_dziennie=10, max_dziennie_sportowe=10, waga_max_dziennie=20,
        waga_okienek_uczniow=3, waga_okienek_nauczycieli=0.5, waga_okienek_naucz_avoid=2,
        waga_zwartych_dni=2, waga_limitu_przedmiotu=10, bloki_od_parzystych=True,
    ),
    "zaoczne": Profil(
        typ="zaoczne",
        opis="Studia niestacjonarne: zjazdy czw–nd, czw/pt 16:00–20:50, niedziela do 13:15",
        max_dziennie=12, max_dziennie_sportowe=12, waga_max_dziennie=20,
        waga_okienek_uczniow=3, waga_okienek_nauczycieli=0.5, waga_okienek_naucz_avoid=2,
        waga_zwartych_dni=1, waga_limitu_przedmiotu=5, bloki_od_parzystych=True,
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
                and (v is not None or k in ("prog_poznych", "max_grupa_praktyczna"))}
        if "bloki_praktyczne" in pola:
            pola["bloki_praktyczne"] = tuple(pola["bloki_praktyczne"] or ())
        profil = replace(profil, **pola)
    return profil


# ----------------------------------------------------------------------
# parametry edytowalne w aplikacji (okno "Ustawienia szkoły")
# ----------------------------------------------------------------------
PARAMETRY_UI = [
    # klucz, etykieta, typ, opis
    ("max_dziennie", "Max lekcji dziennie (ucznia)", "int", "Limit godzin dziennie dla jednego ucznia"),
    ("max_dziennie_sportowe", "Max lekcji dziennie – klasy sportowe", "int", "Dla klas oznaczonych jako sportowe"),
    ("waga_max_dziennie", "Kara za godzinę ponad limit", "float", "Za każdą lekcję ponad limit dzienny"),
    ("waga_okienek_uczniow", "Kara za okienko ucznia", "float", "Za każdą pustą godzinę między zajęciami ucznia"),
    ("waga_okienek_nauczycieli", "Kara za okienko nauczyciela", "float", "Tryb okienek: zwykły"),
    ("waga_okienek_naucz_avoid", "Kara za okienko (nauczyciel unika okienek)", "float", "Tryb okienek: unika"),
    ("waga_zwartych_dni", "Kara za dzień pracy (zwarte dni)", "float", "Dla nauczycieli, którzy wolą mniej dni"),
    ("waga_preferencji", "Kara za niską preferencję (×(5−pref))", "float", "Dostępność 1–4 zamiast 5"),
    ("waga_limitu_przedmiotu", "Kara za przekroczenie limitu przedmiotu", "float", "Gdy przedmiot nie ma własnej wagi"),
    ("prog_poznych", "Późne lekcje od godziny nr (puste = brak)", "int?", "Numer lekcji liczony od 0"),
    ("waga_poznych", "Kara za późną lekcję", "float", ""),
    ("bloki_od_parzystych", "Bloki 2 h tylko od parzystych godzin", "bool", "Uczelnia: siatka 2×45 min"),
    ("bloki_praktyczne", "Bloki zajęć praktycznych (np. 3,2)", "ints", "Puste = bez dzielenia na bloki"),
    ("max_grupa_praktyczna", "Max osób w grupie praktycznej", "int?", "Ostrzeżenie, gdy grupa większa"),
    ("okno_czw_pt", "Okno czwartek/piątek (np. 16:00-20:50)", "okno", "Poza oknem zajęcia zabronione"),
    ("okno_niedzieli", "Okno niedzieli (np. 08:00-13:15)", "okno", "Puste = cała niedziela"),
    ("niedziela_twardo", "Okno niedzieli jako zakaz (nie tylko kara)", "bool", ""),
    ("waga_okna_miekkiego", "Kara za godzinę poza oknem niedzieli", "float", ""),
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
        t = typy.get(k)
        if isinstance(v, str) and t in ("int", "int?", "float"):
            v = v.strip().replace(",", ".")
            v = None if v == "" else (int(float(v)) if t != "float" else float(v))
        elif isinstance(v, str) and t == "bool":
            v = v.strip().lower() in ("1", "true", "tak", "yes")
        if k == "bloki_praktyczne" and isinstance(v, str):
            v = tuple(int(x) for x in v.replace(";", ",").split(",") if x.strip())
        if k in ("prog_poznych", "max_grupa_praktyczna") and v in ("", None):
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
