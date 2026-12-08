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

## Wszystko do wyklikania w aplikacji

| Co | Gdzie w aplikacji |
|---|---|
| Typ szkoły, liczba dni, zjazdy (liczba, dni, pierwsza sobota, odstęp, święta) | **Ustawienia** → zakładka *Szkoła* (przycisk w panelu nawigacji każdego okna) |
| Parametry profilu ograniczeń (limity dzienne, kary, bloki, okna zjazdów) | **Ustawienia** → *Ograniczenia* (puste pole = wartość domyślna typu szkoły) |
| Metoda: AG / NN-A / hybryda NN-A→AG→NN-B / NN-A→AG→przeszukiwanie lokalne | **Ustawienia** → *Algorytm* albo lista *Metoda* w oknie Generowanie |
| Parametry AG (populacja, pokolenia, krzyżowanie, mutacja, turniej, elita, naprawa, ziarno, limit czasu) | **Ustawienia** → *Algorytm* |
| Katalog modeli `nn_a.pt` / `nn_b.pt` i ich status | **Ustawienia** → *Sieci NN-A / NN-B* |
| Preferencje nauczyciela 0–5 | **Nauczyciele** → *Dostępność 0–5* (pędzel, przeciąganie) |
| Okienka, zwarte dni, pensum, etat, pensum roczne | **Nauczyciele** → *Szczegóły* |
| Rodzaj zajęć (W/C/L/P, WF, praktyczne), bloki, podział na grupy, tydzień A/B, limit dzienny | **Przedmioty** → przycisk ⚙ przy przedmiocie |
| Liczba uczniów, klasa sportowa | **Klasy** |
| Liczba miejsc, ile grup naraz | **Sale** |
| Import pliku z szkolny-kreator, log silnika na żywo | **Generowanie** |

Ustawienia trafiają do `school_config.json` (sekcje `Profil` i `Algorytm`); silnik czyta je także przy imporcie pliku (`--konfiguracja`). Bez plików modeli silnik używa polityk zastępczych (konstrukcja zachłanna zamiast NN-A, przeszukiwanie lokalne zamiast NN-B), a raport podaje, co faktycznie zostało użyte.
