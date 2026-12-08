# Typy szkół w PlanMasterze (silnik `Backend/silnik`)

Jeden algorytm genetyczny z naprawą lokalną (algorytm memetyczny) dla wszystkich trybów.
Typ szkoły wybiera tylko **profil ograniczeń** (`Backend/silnik/profile.py`).

| typ | profil |
|---|---|
| `sp` | max 8 lekcji dziennie na ucznia (klasy sportowe 10), okienka uczniów mocno karane |
| `lo` | jak SP; grupy językowe, WF łączony, informatyka w grupach |
| `technikum` | do 10 lekcji dziennie, zajęcia praktyczne w blokach 2–3 h (godziny dzielone automatycznie), ostrzeżenie dla grup > 16 os. |
| `uczelnia` | zajęcia W/C/L/P w blokach 2×45 min od parzystych pozycji, tydzień A/B, raport pensum rocznego |
| `zaoczne` | siatka = dni zjazdów; czw/pt tylko 16:00–20:50 (twardo), niedziela do 13:15 (miękko), pensum semestralne |

## Ograniczenia
- **twarde** (waga 1000): kolizje nauczycieli, kolizje grup (maski uczniów, więc grupy
  różnych podziałów i oddziałów liczone są dokładnie; tydzień A nie koliduje z B), sale
  (liczba grup, pojemność, dostępność), dostępność nauczyciela 0, okna czasowe zjazdów;
- **miękkie**: preferencje dostępności 1–4 (kara 5 − pref), okienka uczniów i nauczycieli,
  limit lekcji dziennie, limit godzin przedmiotu dziennie, mniej dni pracy, późne godziny.

## Uruchamianie
```
cd Backend
python -m silnik --wejscie ..                        # dane z okienek aplikacji (typ z school_config.json)
python -m silnik --wejscie silnik/przyklady/lo_0000_s2.json --typ lo --czas 60
python -m silnik.testy.sprawdz_z_kreatorem          # 5 przykładów + walidator szkolny-kreator
```
Wyniki (`--wyjscie`, domyślnie `plany/`): `class_/teacher_/room_schedules.json` (okno Plany),
`siatka.json` (kolumny i godziny widoku), `plan.json` (przydziały w formacie szkolny-kreator),
`raport.json` (naruszenia, kary, pensum).

W aplikacji: okno **Generowanie** → typ szkoły, limit czasu, opcjonalnie *Importuj plik...*
(plik `*.json` z szkolny-kreator). Okno **Klasy** ma pole *Sportowa*.
Studia zaoczne w oknie Plany: osobny plan dla każdego zjazdu (np. `INF1 · Z3`).
