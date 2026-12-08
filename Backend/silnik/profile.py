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
        pola = {k: v for k, v in nadpisania.items() if hasattr(profil, k) and v is not None}
        profil = replace(profil, **pola)
    return profil
