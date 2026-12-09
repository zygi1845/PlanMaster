"""Model wewnętrzny silnika: wspólny dla wszystkich typów szkół.

Słownictwo:
- jednostka  – oddział (SP/LO/technikum) albo rocznik kierunku (uczelnia); ma uczniów
               podzielonych na "atomy" (najmniejsze zbiory uczniów o tym samym planie),
- grupa      – podzbiór uczniów jednej lub kilku jednostek (cały oddział, grupa językowa,
               grupa WF łącząca dwa oddziały, grupa laboratoryjna...), opisany maską atomów,
- kurs       – przedmiot + nauczyciel + grupa + liczba godzin (+ długość bloku, tydzień A/B),
- zdarzenie  – jedno wystąpienie kursu w planie (lub kilku kursów synchronizowanych,
               które muszą odbyć się w tym samym terminie, np. grupy językowe).
"""
from __future__ import annotations

from dataclasses import dataclass, field

# tydzień: A = nieparzysty, B = parzysty; zajęcia co tydzień zajmują oba
BITY_TYGODNIA = {"every": 3, "odd": 1, "even": 2}
NAZWA_TYGODNIA = {3: "", 1: "A", 2: "B"}

DNI_TYGODNIA = ["Pn", "Wt", "Sr", "Cz", "Pt", "So", "Nd"]


@dataclass
class Siatka:
    dni: list[str]                      # nazwy dni ("Pn"... albo "Z3 So 2026-10-31" dla zjazdów)
    sloty: list[tuple[str, str]]        # (początek, koniec) w formacie HH:MM

    @property
    def D(self) -> int:
        return len(self.dni)

    @property
    def S(self) -> int:
        return len(self.sloty)

    def dzien_tygodnia(self, d: int) -> str:
        """Skrót dnia tygodnia ("Pn".."Nd") dla dnia siatki."""
        nazwa = self.dni[d]
        for czesc in nazwa.replace("-", " ").split():
            if czesc in DNI_TYGODNIA:
                return czesc
        return DNI_TYGODNIA[d % 7]

    def zjazd(self, d: int) -> str | None:
        """Dla siatki zjazdów zwraca oznaczenie zjazdu ("Z3"), w przeciwnym razie None."""
        czesci = self.dni[d].split()
        if czesci and czesci[0].startswith("Z") and czesci[0][1:].isdigit():
            return czesci[0]
        return None


@dataclass
class Nauczyciel:
    id: int
    nazwa: str
    dostepnosc: list[list[int]]         # [dzień][slot] 0–5 (0 = niedostępny, 5 = najchętniej)
    tryb_okienek: str = "default"       # "avoid" = okienka karane mocniej
    zwarte_dni: bool = False            # woli mniej dni pracy
    pensum: float | None = None         # tygodniowe (zaoczne: semestralne)
    etat: float = 1.0
    pensum_roczne: float | None = None  # uczelnia
    stopien: str | None = None


@dataclass
class Sala:
    id: int
    nazwa: str
    typ: str
    pojemnosc: int = 10 ** 6
    max_grup: int = 1                   # np. sala gimnastyczna: 2–3 grupy naraz
    dostepnosc: list[list[bool]] | None = None


@dataclass
class Jednostka:
    id: int
    nazwa: str
    uczniow: int = 0
    atomow: int = 1
    sportowa: bool = False
    poziom: int | None = None


@dataclass
class Grupa:
    id: int
    nazwa: str
    rozmiar: int
    maska: dict[int, int]               # id jednostki -> bity atomów
    rodzaj: str = "whole"
    podzial_jezykowy: str | None = None

    def koliduje(self, inna: "Grupa") -> bool:
        if self.id == inna.id:
            return True
        if self.podzial_jezykowy and self.podzial_jezykowy == inna.podzial_jezykowy:
            return False  # grupy tego samego podziału językowego idą równolegle
        return any(m & inna.maska.get(j, 0) for j, m in self.maska.items())


@dataclass
class Przedmiot:
    id: int
    nazwa: str
    limit_dzienny: int = 99             # max godzin dziennie dla jednej grupy
    waga_limitu: float | None = None    # kara za każdą godzinę ponad limit (None = z profilu)


@dataclass
class Kurs:
    id: int
    przedmiot_id: int
    nauczyciel_id: int
    grupa_id: int
    godziny: int                        # godzin w tygodniu, w którym zajęcia się odbywają
    rodzaj: str = "lekcja"              # lekcja / wf / wyklad / cwiczenia / laboratorium / projekt / ...
    dlugosc: int = 1                    # długość bloku w slotach
    tydzien: str = "every"              # every / odd (A) / even (B)
    typ_sali: str | None = None
    sync: str | None = None             # kursy z tym samym kluczem odbywają się razem


@dataclass(eq=False)
class Zdarzenie:
    """Jedno wystąpienie kursu (lub paczki kursów synchronizowanych)."""
    idx: int
    kursy: list[Kurs]
    nr: int
    dl: int
    bity: int
    nauczyciele: list[int]
    maska: dict[int, int]
    grupy: list[Grupa]
    sale_kandydaci: list[list[int]] = field(default_factory=list)  # dla każdego kursu: indeksy sal
    starty: list[tuple[int, int]] = field(default_factory=list)    # dozwolone (dzień, slot)
    koszt_startu: dict[tuple[int, int], float] = field(default_factory=dict)  # 10 × średnie + lekkie za sam termin
    koszt_sredni_startu: dict[tuple[int, int], float] = field(default_factory=dict)  # M10
    koszt_lekki_startu: dict[tuple[int, int], float] = field(default_factory=dict)   # S2, S13, S15, S16
    twarde_startu: dict[tuple[int, int], int] = field(default_factory=dict)   # tylko gdy brak legalnych terminów
    priorytet: float = 0.0
    rodzina: int = 0                    # zdarzenia jednego kursu/paczki (dla krzyżowania)


@dataclass
class Instancja:
    typ: str                            # sp / lo / technikum / uczelnia / zaoczne
    siatka: Siatka
    jednostki: list[Jednostka]
    grupy: list[Grupa]
    przedmioty: list[Przedmiot]
    kursy: list[Kurs]
    nauczyciele: list[Nauczyciel]
    sale: list[Sala]
    nazwa: str = "plan"
    meta: dict = field(default_factory=dict)
    ostrzezenia: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.indeksuj()

    def indeksuj(self) -> None:
        self.grupa_po_id = {g.id: g for g in self.grupy}
        self.naucz_po_id = {n.id: n for n in self.nauczyciele}
        self.przedm_po_id = {p.id: p for p in self.przedmioty}
        self.jedn_po_id = {j.id: j for j in self.jednostki}
        self.sala_idx = {s.id: i for i, s in enumerate(self.sale)}
