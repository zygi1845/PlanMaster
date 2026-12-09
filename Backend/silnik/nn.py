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
    "nauczyciel_dnia",        # zajęte sloty nauczyciela(-i) tego dnia / liczba slotów
    "klasa_dnia",             # zajęte sloty uczniów (klasy/grupy) tego dnia / liczba slotów
    "okienko_klasy",          # o ile wzrośnie luka w dniu uczniów (ujemne = zapełnia lukę) / liczba slotów
    "zapas_sali",             # wolne miejsca w sali względem pojemności (1 = brak ograniczenia)
]

AKTYWACJE = ["relu", "tanh", "gelu"]


def cechy_kandydatow(surowe: list[tuple[float, float, int, int, bool]], koszty: list[float],
                     D: int, S: int, dl: int, kursow: int, postep: float, startow: int,
                     dodatkowe: list[list[float]] | None = None) -> list[list[float]]:
    """surowe: (h, ks, d, s, czy_obecny) dla każdego kandydata; koszty: WAGA*h + ks;
    dodatkowe: dla każdego kandydata [nauczyciel_dnia, klasa_dnia, okienko_klasy, zapas_sali]."""
    if not surowe:
        return []
    kmin, kmax = min(koszty), max(koszty)
    rozp = kmax - kmin
    swob = startow / max(1, D * S)
    wyn = []
    for (h, ks, d, s, ob), k in zip(surowe, koszty):
        wyn.append([float(h), math.log1p(max(0.0, ks)), d / max(1, D), s / max(1, S), float(dl),
                    float(kursow), float(ob), postep, (k - kmin) / rozp if rozp > 1e-9 else 0.0, swob])
    reszta = len(CECHY) - len(wyn[0])
    for i, w in enumerate(wyn):
        dod = list(dodatkowe[i]) if dodatkowe else []
        w.extend((dod + [0.0] * reszta)[:reszta])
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
        self.wej = len(CECHY)
        self.np = None
        plik = f"{nazwa.lower().replace('-', '_')}.pt"
        self.opis = f"{nazwa}: polityka zastępcza (brak pliku {plik} – wytrenuj sieć w oknie „Sieć neuronowa”)"
        sciezka = os.path.join(katalog, plik) if katalog else None
        if sciezka and os.path.exists(sciezka):
            try:
                import torch
                self.model = torch.jit.load(sciezka, map_location="cpu")
                self.model.eval()
                self.opis = f"{nazwa}: sieć z {sciezka}"
                # model wytrenowany na starszej (krótszej) liście cech: podaj mu tylko jego cechy
                for k, w in self.model.named_parameters():
                    if k.endswith("osadz.0.weight"):
                        self.wej = int(w.shape[1])
                if self.wej < len(CECHY):
                    self.opis += f" (starszy model: {self.wej} z {len(CECHY)} cech)"
                self.np = _siec_numpy(self.model, katalog)
            except Exception as ex:  # brak PyTorcha albo zły plik
                self.opis = f"{nazwa}: nie udało się wczytać {sciezka} ({ex}); polityka zastępcza"

    @property
    def jest_siecia(self) -> bool:
        return self.model is not None

    def wybierz(self, cechy: list[list[float]], koszty: list[float]) -> int:
        """Indeks wybranego kandydata. koszty = ocena heurystyczna (mniej = lepiej).
        temperatura 0 = najlepszy wg sieci, > 0 = losowanie z softmax(ocena / temperatura)."""
        if self.np is not None and cechy:
            wyn = self.np(cechy)
            if self.temperatura > 0:
                import numpy as np
                z = wyn / self.temperatura
                p = np.exp(z - z.max())
                return self.rng.choices(range(len(p)), weights=p.tolist())[0]
            return int(wyn.argmax())
        if self.model is not None and cechy:
            import torch
            with torch.no_grad():
                x = torch.tensor(cechy, dtype=torch.float32)[:, :self.wej]
                wyn = self.model(x).flatten()
            if self.temperatura > 0:
                p = torch.softmax(wyn / self.temperatura, 0).tolist()
                return self.rng.choices(range(len(p)), weights=p)[0]
            return int(torch.argmax(wyn).item())
        return min(range(len(koszty)), key=koszty.__getitem__)


def _siec_numpy(model, katalog: str | None):
    """Te same wagi co w pliku .pt, ale liczone w numpy: dla kilkudziesięciu kandydatów
    to kilka razy szybciej niż wywołanie PyTorcha, więc NN-B robi więcej ruchów w limicie czasu.
    Zwraca funkcję cechy -> oceny albo None (wtedy liczy PyTorch)."""
    try:
        import json
        import numpy as np
        p = {k: v.detach().cpu().numpy().astype(np.float64) for k, v in model.named_parameters()}
        akt = "relu"
        meta = os.path.join(katalog or "", "nn_meta.json")
        if os.path.exists(meta):
            with open(meta, encoding="utf-8") as f:
                m = json.load(f)
            akt = (m.get("siec") or {}).get("aktywacja", "relu")
            kontekst = bool((m.get("siec") or {}).get("kontekst", True))
        else:
            kontekst = p["glowa.0.weight"].shape[1] == 2 * p["osadz.0.weight"].shape[0] if "glowa.0.weight" in p else False
        if akt == "tanh":
            f_akt = np.tanh
        elif akt == "gelu":
            from math import erf
            v_erf = np.vectorize(erf)
            f_akt = lambda x: 0.5 * x * (1 + v_erf(x / math.sqrt(2)))
        else:
            f_akt = lambda x: np.maximum(x, 0.0)
        glowa = sorted({int(k.split(".")[1]) for k in p if k.startswith("glowa.")})
        warstwy = [(p[f"glowa.{i}.weight"].T, p[f"glowa.{i}.bias"]) for i in glowa]
        W0, b0 = p["osadz.0.weight"].T, p["osadz.0.bias"]
        wej = W0.shape[0]
        prior, kara = float(p["prior"]), float(p["kara_obecnego"])
        i_k, i_o = CECHY.index("koszt_wzgl"), CECHY.index("czy_obecne_miejsce")

        def licz(cechy):
            x = np.asarray(cechy, dtype=np.float64)
            h = f_akt(x[:, :wej] @ W0 + b0)
            if kontekst:
                h = np.concatenate([h, np.repeat(h.mean(0, keepdims=True), len(h), 0)], 1)
            for j, (W, b) in enumerate(warstwy):
                h = h @ W + b
                if j < len(warstwy) - 1:
                    h = f_akt(h)
            return h[:, 0] - prior * x[:, i_k] - kara * x[:, i_o]

        # kontrola zgodności z PyTorchem na losowych danych
        import torch
        test = np.random.default_rng(0).random((7, len(CECHY)))
        with torch.no_grad():
            ref = model(torch.tensor(test[:, :wej], dtype=torch.float32)).flatten().numpy()
        if np.abs(ref - licz(test)).max() > 1e-3:
            return None
        return licz
    except Exception:
        return None


def wczytaj_polityki(katalog: str | None, temperatura: float = 0.0, seed: int | None = None) -> tuple[Polityka, Polityka]:
    a, b = Polityka("NN-A", katalog), Polityka("NN-B", katalog)
    a.temperatura = max(0.0, float(temperatura or 0.0))
    a.rng = random.Random(seed)
    return a, b
