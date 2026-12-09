"""Sieci NN-A i NN-B (PlanMaster NN).

NN-A buduje plan (wybiera termin dla kolejnych zajęć), NN-B wybiera ruchy poprawiające
najlepszy zbudowany plan. Algorytmu genetycznego w tym programie nie ma. Obie sieci są
trenowane w aplikacji (okno „Sieć neuronowa”, moduł silnik.trening) uczeniem ze wzmocnieniem:
nagroda = −kara ze wspólnej funkcji oceny (ta sama co w programie AG), dane treningowe z generatora szkolny-kreator.

Modele zapisywane są jako TorchScript (nn_a.pt, nn_b.pt) z opisem w nn_meta.json.
Gdy pliku albo PyTorcha nie ma, używana jest polityka zastępcza (NN-A: zachłanna,
NN-B: przeszukiwanie lokalne); log mówi, która wersja zadziałała.

Kontrakt sieci: wejście tensor [K, len(CECHY)] (K kandydatów), wyjście [K] – im więcej,
tym lepszy kandydat.
"""
from __future__ import annotations

import math
import os
import random

CECHY = [
    "naruszenia_twarde",      # ile naruszeń twardych doda ruch
    "kara_startu",            # preferencje nauczycieli i okna czasowe (skala log)
    "dzien_wzgl",             # dzień / liczba dni
    "slot_wzgl",              # slot / liczba slotów
    "dlugosc_bloku",
    "liczba_kursow",          # zajęcia synchronizowane: ile kursów naraz
    "czy_obecne_miejsce",     # 1 = kandydat to obecne położenie (NN-B)
    "postep",                 # część zdarzeń już ułożonych (NN-A) / 1 (NN-B)
    "koszt_wzgl",             # koszt heurystyczny kandydata względem pozostałych (0 = najtańszy)
    "swoboda",                # liczba możliwych startów zdarzenia / (dni × sloty)
]

AKTYWACJE = ["relu", "tanh", "gelu"]


def cechy_kandydatow(surowe: list[tuple[float, float, int, int, bool]], koszty: list[float],
                     D: int, S: int, dl: int, kursow: int, postep: float, startow: int) -> list[list[float]]:
    """surowe: (h, ks, d, s, czy_obecny) dla każdego kandydata; koszty: WAGA*h + ks."""
    if not surowe:
        return []
    kmin, kmax = min(koszty), max(koszty)
    rozp = kmax - kmin
    swob = startow / max(1, D * S)
    wyn = []
    for (h, ks, d, s, ob), k in zip(surowe, koszty):
        wyn.append([float(h), math.log1p(max(0.0, ks)), d / max(1, D), s / max(1, S), float(dl),
                    float(kursow), float(ob), postep, (k - kmin) / rozp if rozp > 1e-9 else 0.0, swob])
    return wyn


def zbuduj_siec(konf: dict | None = None):
    """Sieć oceniająca kandydatów: MLP na cechach kandydata, opcjonalnie z kontekstem zbioru
    kandydatów (średnia z osadzeń, jak w DeepSets / jednej warstwie przekazywania wiadomości)."""
    import torch
    from torch import nn

    konf = konf or {}
    warstwy = [int(x) for x in (konf.get("warstwy") or [64, 64]) if int(x) > 0] or [64]
    akt = konf.get("aktywacja", "relu")
    dropout = float(konf.get("dropout", 0.0) or 0.0)
    kontekst = bool(konf.get("kontekst", True))
    prior = float(konf.get("prior", 8.0) or 0.0)     # start od heurystyki: −prior·koszt_wzgl
    wej = len(CECHY)
    i_koszt = CECHY.index("koszt_wzgl")
    i_obecne = CECHY.index("czy_obecne_miejsce")

    def aktywacja():
        return {"tanh": nn.Tanh(), "gelu": nn.GELU()}.get(akt, nn.ReLU())

    class SiecOceny(nn.Module):
        def __init__(self):
            super().__init__()
            self.kontekst = kontekst
            self.osadz = nn.Sequential(nn.Linear(wej, warstwy[0]), aktywacja())
            dalej = []
            szer = warstwy[0] * (2 if kontekst else 1)
            for w in warstwy[1:]:
                dalej += [nn.Linear(szer, w), aktywacja()]
                if dropout > 0:
                    dalej.append(nn.Dropout(dropout))
                szer = w
            dalej.append(nn.Linear(szer, 1))
            self.glowa = nn.Sequential(*dalej)
            self.i_koszt = i_koszt
            # wyuczalna waga heurystyki: na starcie sieć zachowuje się jak zachłanna,
            # trening uczy, kiedy od niej odejść
            self.prior = nn.Parameter(torch.tensor(prior))
            # NN-B: na starcie nie wybiera „zostań w miejscu” (inaczej nic by nie przesuwała)
            self.i_obecne = i_obecne
            self.kara_obecnego = nn.Parameter(torch.tensor(prior))
            nn.init.zeros_(self.glowa[-1].weight)
            nn.init.zeros_(self.glowa[-1].bias)

        @torch.jit.export
        def wsadowo(self, x: torch.Tensor, maska: torch.Tensor) -> torch.Tensor:
            """x [B, K, F], maska [B, K] (1 = kandydat istnieje) -> oceny [B, K]."""
            h = self.osadz(x)
            if self.kontekst:
                m = maska.unsqueeze(-1)
                sr = (h * m).sum(1, keepdim=True) / m.sum(1, keepdim=True).clamp(min=1.0)
                h = torch.cat([h, sr.expand_as(h)], dim=-1)
            return self.glowa(h).squeeze(-1) - self.prior * x[:, :, self.i_koszt]                 - self.kara_obecnego * x[:, :, self.i_obecne]

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return self.wsadowo(x.unsqueeze(0), torch.ones(1, x.shape[0], dtype=x.dtype, device=x.device))[0]

    return SiecOceny()


class Polityka:
    def __init__(self, nazwa: str, katalog: str | None):
        self.nazwa = nazwa
        self.model = None
        self.temperatura = 0.0
        self.rng = random.Random()
        plik = f"{nazwa.lower().replace('-', '_')}.pt"
        self.opis = f"{nazwa}: polityka zastępcza (brak pliku {plik} – wytrenuj sieć w oknie „Sieć neuronowa”)"
        sciezka = os.path.join(katalog, plik) if katalog else None
        if sciezka and os.path.exists(sciezka):
            try:
                import torch
                self.model = torch.jit.load(sciezka, map_location="cpu")
                self.model.eval()
                self.opis = f"{nazwa}: sieć z {sciezka}"
            except Exception as ex:  # brak PyTorcha albo zły plik
                self.opis = f"{nazwa}: nie udało się wczytać {sciezka} ({ex}); polityka zastępcza"

    @property
    def jest_siecia(self) -> bool:
        return self.model is not None

    def wybierz(self, cechy: list[list[float]], koszty: list[float]) -> int:
        """Indeks wybranego kandydata. koszty = ocena heurystyczna (mniej = lepiej).
        temperatura 0 = najlepszy wg sieci, > 0 = losowanie z softmax(ocena / temperatura)."""
        if self.model is not None and cechy:
            import torch
            with torch.no_grad():
                wyn = self.model(torch.tensor(cechy, dtype=torch.float32)).flatten()
            if self.temperatura > 0:
                p = torch.softmax(wyn / self.temperatura, 0).tolist()
                return self.rng.choices(range(len(p)), weights=p)[0]
            return int(torch.argmax(wyn).item())
        return min(range(len(koszty)), key=koszty.__getitem__)


def wczytaj_polityki(katalog: str | None, temperatura: float = 0.0, seed: int | None = None) -> tuple[Polityka, Polityka]:
    a, b = Polityka("NN-A", katalog), Polityka("NN-B", katalog)
    a.temperatura = max(0.0, float(temperatura or 0.0))
    a.rng = random.Random(seed)
    return a, b
