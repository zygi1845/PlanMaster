"""Sieci NN-A i NN-B hybrydy (NN-A → AG → NN-B).

NN-A wybiera termin dla kolejnego zdarzenia przy budowie planu (populacja startowa AG),
NN-B wybiera ruchy poprawiające najlepszy plan z AG. Obie sieci są wczytywane z plików
TorchScript (models/nn_a.pt, models/nn_b.pt) wytrenowanych offline (RL, nagroda = −kara
z funkcji oceny). Gdy pliku albo PyTorcha nie ma, używana jest polityka zastępcza:
NN-A – zachłanna (najmniejszy koszt), NN-B – przeszukiwanie lokalne; raport mówi, która
wersja zadziałała.

Kontrakt sieci: wejście tensor [K, len(CECHY)] (K kandydatów), wyjście [K] – im więcej,
tym lepszy kandydat.
"""
from __future__ import annotations

import os

CECHY = [
    "naruszenia_twarde",      # ile naruszeń twardych doda ruch
    "kara_startu",            # preferencje nauczycieli i okna czasowe
    "dzien_wzgl",             # dzień / liczba dni
    "slot_wzgl",              # slot / liczba slotów
    "dlugosc_bloku",
    "liczba_kursow",          # zajęcia synchronizowane: ile kursów naraz
    "czy_obecne_miejsce",     # 1 = kandydat to obecne położenie (NN-B)
]


class Polityka:
    def __init__(self, nazwa: str, katalog: str | None):
        self.nazwa = nazwa
        self.model = None
        self.opis = f"{nazwa}: polityka zastępcza (brak pliku {nazwa.lower().replace('-', '_')}.pt)"
        sciezka = os.path.join(katalog, f"{nazwa.lower().replace('-', '_')}.pt") if katalog else None
        if sciezka and os.path.exists(sciezka):
            try:
                import torch  # noqa: F401
                self.model = torch.jit.load(sciezka, map_location="cpu")
                self.model.eval()
                self.opis = f"{nazwa}: sieć z {sciezka}"
            except Exception as ex:  # brak PyTorcha albo zły plik
                self.opis = f"{nazwa}: nie udało się wczytać {sciezka} ({ex}); polityka zastępcza"

    @property
    def jest_siecia(self) -> bool:
        return self.model is not None

    def wybierz(self, cechy: list[list[float]], koszty: list[float]) -> int:
        """Indeks wybranego kandydata. koszty = ocena heurystyczna (mniej = lepiej)."""
        if self.model is not None and cechy:
            import torch
            with torch.no_grad():
                wyn = self.model(torch.tensor(cechy, dtype=torch.float32)).flatten()
            return int(torch.argmax(wyn).item())
        return min(range(len(koszty)), key=koszty.__getitem__)


def wczytaj_polityki(katalog: str | None) -> tuple[Polityka, Polityka]:
    return Polityka("NN-A", katalog), Polityka("NN-B", katalog)
