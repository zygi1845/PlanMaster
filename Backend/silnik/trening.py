"""Trening sieci NN-A i NN-B uczeniem ze wzmocnieniem (PlanMaster NN).

python -m silnik.trening --konfiguracja nn_config.json

- dane: instancje z generatora szkolny-kreator (w procesie, curriculum od łatwych do trudnych)
  albo pliki JSON z folderu (np. wygenerowane wcześniej przez szkolny-kreator); bez zewnętrznych
  zbiorów danych,
- NN-A: polityka budowy planu (kolejne zdarzenie -> wybór terminu spośród kandydatów),
  REINFORCE z bazą „self-critical” (zachłanny przebieg tej samej sieci), nagroda w kroku
  = −(WAGA_TWARDA·nowe naruszenia + kara startu) / liczba zdarzeń, na końcu poprawka do pełnej
  kary miękkiej, więc suma nagród = funkcja przystosowania AG / liczba zdarzeń,
- NN-B: polityka poprawiania gotowego planu (zdarzenie -> nowe miejsce), nagroda = zmiana
  funkcji przystosowania po ruchu (ruch gorszy jest cofany, jak w aplikacji),
- walidacja co epokę na osobnych instancjach: sieć (bez losowania) vs heurystyka zastępcza,
- wynik: nn_a.pt / nn_b.pt (najlepsze wg walidacji, TorchScript), *_ostatni.pt, nn_meta.json,
  nn_historia.csv. Postęp na stdout w liniach „POSTEP {json}” (czyta je okno aplikacji).
Zatrzymanie: plik STOP w katalogu modeli (przycisk „Zatrzymaj”) albo limit czasu.
"""
from __future__ import annotations

import argparse
import copy
import csv
import io
import json
import math
import os
import random
import sys
import time

from .algorytm import AlgorytmGenetyczny, Parametry
from .nn import CECHY, zbuduj_siec
from .ocena import Stan, zbuduj_stan
from .profile import PROFILE, WAGA_TWARDA, pobierz_profil

DOMYSLNE = {
    "siec": {"warstwy": [64, 64], "aktywacja": "relu", "dropout": 0.0, "kontekst": True, "prior": 8.0},
    "trening": {"sieci": "obie", "epoki": 30, "epizody": 8, "lr": 0.001, "gamma": 1.0,
                "entropia": 0.01, "temperatura": 1.0, "kroki_nn_b": 300, "polerowanie_s": 4.0, "kandydatow": 24,
                "urzadzenie": "auto", "seed": 0, "limit_minut": 60, "kontynuuj": False},
    "dane": {"zrodlo": "generator", "typy": ["lo"], "liczba_instancji": 24, "walidacja": 4,
             "trudnosc_od": 0.2, "trudnosc_do": 0.7, "oddzialy_od": 4, "oddzialy_do": 12,
             "kierunki": 1, "folder": ""},
    "katalog_modeli": "",
}


def scal(baza: dict, nowe: dict) -> dict:
    wyn = copy.deepcopy(baza)
    for k, v in (nowe or {}).items():
        if isinstance(v, dict) and isinstance(wyn.get(k), dict):
            wyn[k] = scal(wyn[k], v)
        elif v is not None and v != "":
            wyn[k] = v
    return wyn


def postep(**dane):
    print("POSTEP " + json.dumps(dane, ensure_ascii=False), flush=True)


# ---------------------------------------------------------------------------
# dane treningowe
# ---------------------------------------------------------------------------
class Zadanie:
    """Instancja z gotowym algorytmem (zdarzenia, konflikty) – do wielokrotnych epizodów."""

    def __init__(self, nazwa: str, inst, typ: str, nadpisania: dict, kandydatow: int, seed: int):
        self.nazwa = nazwa
        self.profil = pobierz_profil(typ, nadpisania)
        inst.typ = self.profil.typ
        self.alg = AlgorytmGenetyczny(inst, self.profil, Parametry(seed=seed, kandydatow=kandydatow), log=None)
        self.n = max(1, len(self.alg.zd))
        self.zachlanny_a: float | None = None     # ocena budowy heurystyką (walidacja)
        self.start_b: list | None = None          # plan startowy NN-B (walidacja, stały)

    def ocena(self, geny, st=None) -> tuple[float, int, float]:
        """Ta sama funkcja oceny co przy układaniu planu (ocena.py / profile.py)."""
        from .algorytm import Osobnik
        o = self.alg._ocen(Osobnik(list(geny)), st)
        return o.fitness, o.twarde, o.miekkie


def _z_generatora(d: dict, ile: int, seed0: int, kandydatow: int, log) -> list[Zadanie]:
    try:
        from szkolny_kreator import Ustawienia, do_planmaster, generuj
    except ImportError as ex:
        raise SystemExit("Brak pakietu szkolny-kreator (pip install -e <folder szkolny-kreator>) – "
                         f"albo wybierz w oknie dane z folderu. ({ex})")
    from .wejscie import z_schedule_request
    typy = [t for t in (d.get("typy") or ["lo"]) if t in PROFILE] or ["lo"]
    rng = random.Random(seed0)
    t_od, t_do = float(d["trudnosc_od"]), float(d["trudnosc_do"])
    o_od, o_do = int(d["oddzialy_od"]), max(int(d["oddzialy_od"]), int(d["oddzialy_do"]))
    wyn = []
    for i in range(ile):
        typ = typy[i % len(typy)]
        trud = t_od + (t_do - t_od) * (i / max(1, ile - 1))     # curriculum: od łatwych do trudnych
        kw = dict(typ=typ, trudnosc=round(trud, 3), seed=seed0 + i)
        if typ in ("uczelnia", "zaoczne"):
            kw["kierunki"] = max(1, int(d.get("kierunki", 1)))
        else:
            kw["oddzialy"] = rng.randint(o_od, o_do)
        try:
            req, _ = do_planmaster(generuj(Ustawienia(**kw)), f"{typ}_{seed0 + i}")
        except Exception:
            kw.pop("oddzialy", None)                         # poza zakresem generatora: losowa liczba
            req, _ = do_planmaster(generuj(Ustawienia(**kw)), f"{typ}_{seed0 + i}")
        dane = json.loads(req.model_dump_json(by_alias=True))
        inst = z_schedule_request(dane, typ, f"{typ}_{seed0 + i}")
        z = Zadanie(f"{typ}_{seed0 + i} (trudność {kw['trudnosc']}, oddz. {kw.get('oddzialy', '-')})",
                    inst, typ, {}, kandydatow, seed0 + i)
        log(f"  {z.nazwa}: {z.n} zdarzeń")
        wyn.append(z)
    return wyn


def _z_folderu(folder: str, kandydatow: int, seed: int, log) -> list[Zadanie]:
    from .wejscie import wczytaj
    pliki = sorted(f for f in os.listdir(folder)
                   if f.endswith(".json") and not f.endswith(".plan.json") and not f.startswith("indeks"))
    wyn = []
    for i, f in enumerate(pliki):
        try:
            inst, nadp = wczytaj(os.path.join(folder, f))
            z = Zadanie(f, inst, inst.typ, nadp, kandydatow, seed + i)
            log(f"  {f}: {z.n} zdarzeń")
            wyn.append(z)
        except Exception as ex:
            log(f"  pominięto {f}: {ex}")
    return wyn


def przygotuj_dane(konf: dict, log) -> tuple[list[Zadanie], list[Zadanie]]:
    d, tr = konf["dane"], konf["trening"]
    k = int(tr["kandydatow"])
    seed = int(tr["seed"])
    n_wal = max(1, int(d["walidacja"]))
    if d.get("zrodlo") == "folder":
        folder = d.get("folder") or ""
        if not os.path.isdir(folder):
            raise SystemExit(f"Nie ma folderu z danymi: {folder}")
        log(f"Dane z folderu {folder}:")
        wszystkie = _z_folderu(folder, k, seed, log)
        if len(wszystkie) < 2:
            raise SystemExit("W folderze potrzebne są co najmniej 2 pliki (trening + walidacja).")
        random.Random(seed).shuffle(wszystkie)
        n_wal = min(n_wal, max(1, len(wszystkie) // 4))
        return wszystkie[n_wal:], wszystkie[:n_wal]
    ile = max(1, int(d["liczba_instancji"]))
    log(f"Generator szkolny-kreator: {ile} instancji treningowych + {n_wal} walidacyjnych, typy {d['typy']}")
    trening = _z_generatora(d, ile, 1000 + seed * 10007, k, log)
    log("Walidacja:")
    walidacja = _z_generatora(d, n_wal, 900000 + seed * 10007, k, log)
    return trening, walidacja


# ---------------------------------------------------------------------------
# polityki używane w epizodach
# ---------------------------------------------------------------------------
class PolitykaTreningowa:
    """Wpina sieć w AlgorytmGenetyczny._najlepsze_miejsce i zapisuje (cechy, wybór)."""
    jest_siecia = True

    def __init__(self, model, temperatura: float, rng: random.Random, losuj: bool = True):
        self.model = model
        self.temperatura = max(1e-3, temperatura)
        self.rng = rng
        self.losuj = losuj
        self.kroki: list[tuple[list[list[float]], int]] = []

    def wybierz(self, cechy, koszty) -> int:
        import torch
        if not cechy:
            return min(range(len(koszty)), key=koszty.__getitem__)
        with torch.no_grad():
            wyn = self.model(torch.tensor(cechy, dtype=torch.float32))
        if self.losuj:
            p = torch.softmax(wyn / self.temperatura, 0).tolist()
            i = self.rng.choices(range(len(p)), weights=p)[0]
        else:
            i = int(torch.argmax(wyn).item())
        self.kroki.append((cechy, i))
        return i


def epizod_a(z: Zadanie, polityka, seed: int) -> tuple[list[float], float, int, float]:
    """Budowa planu (bez naprawy). Zwraca (nagrody w krokach polityki, fitness, twarde, miękkie)."""
    a = z.alg
    a.rng.seed(seed)
    st = Stan(a.inst, a.zd, a.kg, a.kn, a.okienka)
    kolejnosc = sorted(a.zd, key=lambda e: -(e.priorytet + 3 * a.rng.random()))
    nagrody: list[float] = []
    suma_ks = 0.0
    kroki = getattr(polityka, "kroki", None)
    for i, e in enumerate(kolejnosc):
        a.postep = i / len(kolejnosc)
        przed = len(kroki) if kroki is not None else 0
        g = a._najlepsze_miejsce(st, e, polityka=polityka)
        h = st.wstaw(e, g)
        ks = e.koszt_startu.get((g[0], g[1]), 0.0)
        suma_ks += ks
        if kroki is not None and len(kroki) > przed:
            nagrody.append(-(WAGA_TWARDA * h + ks) / z.n)
    a.postep = 1.0
    geny = [st.poz[e.idx] for e in a.zd]
    fit, tw, m = z.ocena(geny, st)
    if nagrody:
        # nagrody w krokach to tylko przybliżenie (nowe kolizje i kara startu); poprawka na końcu
        # sprawia, że suma nagród = funkcja oceny planu / liczba zdarzeń
        nagrody[-1] += fit / z.n - sum(nagrody)
    return nagrody, fit, tw, m


def plan_startowy_b(z: Zadanie, seed: int) -> list:
    """Plan do poprawiania przez NN-B: budowa jak NN-A, tu polityką zastępczą (zachłanną) bez naprawy,
    więc w planie mogą zostać kolizje – NN-B uczy się je usuwać."""
    a = z.alg
    a.rng.seed(seed)
    st = Stan(a.inst, a.zd, a.kg, a.kn, a.okienka)
    kolejnosc = sorted(a.zd, key=lambda e: -(e.priorytet + 3 * a.rng.random()))
    for e in kolejnosc:
        st.wstaw(e, a._najlepsze_miejsce(st, e))
    return [st.poz[e.idx] for e in a.zd]


def plan_wypolerowany(z: Zadanie, seed: int, sekundy: float) -> list:
    """Plan podobny do tych, które NN-B dostaje w programie: zbudowany i już poprawiany przez
    kilka sekund (tu losowymi przesunięciami). Na takich planach łatwe ruchy są już wykorzystane,
    więc sieć uczy się ruchów, które pomagają dopiero na dopracowanym planie."""
    from .algorytm import Osobnik
    a = z.alg
    geny = plan_startowy_b(z, seed)
    if sekundy <= 0:
        return geny
    a.t0 = time.time()
    siec_b, a.nn_b = a.nn_b, type(a.nn_b)("NN-B", None)   # polityka zastępcza
    try:
        o = a._popraw(Osobnik(geny), time.time() + sekundy)
    finally:
        a.nn_b = siec_b
    return o.geny


def epizod_b(z: Zadanie, geny: list, polityka, kroki: int, seed: int) -> tuple[list[float], float, float]:
    """Poprawianie planu tak jak w programie: zdarzenie (przy kolizjach częściej kolidujące) ->
    polityka wybiera miejsce; ruch gorszy jest cofany. polityka None = losowe przesunięcia
    (polityka zastępcza bez NN-B). Zwraca (nagrody, fitness na starcie, fitness na końcu)."""
    a = z.alg
    a.rng.seed(seed)
    st = zbuduj_stan(a.inst, a.zd, a.kg, a.kn, geny, a.okienka)
    fit0, _, _ = z.ocena(geny, st)
    fit = fit0
    nagrody: list[float] = []
    lista = getattr(polityka, "kroki", None)
    konfl = a.kolidujace(st)
    for k in range(kroki):
        if k % 50 == 49:
            konfl = a.kolidujace(st)
        e = a.wybierz_zdarzenie(st, konfl)
        stare = st.poz[e.idx]
        st.usun(e)
        przed = len(lista) if lista is not None else 0
        if polityka is not None:
            d, s, sale = a._najlepsze_miejsce(st, e, stare, polityka=polityka)
        else:
            d, s = a.rng.choice(e.starty)
            sale = st.dobierz_sale(e, d, s, a.rng)
        nowy = (d, s, sale)
        zapisany = lista is not None and len(lista) > przed
        if nowy == stare:
            st.wstaw(e, stare)
            if zapisany:
                nagrody.append(0.0)
            continue
        st.wstaw(e, nowy)
        f2, _, _ = z.ocena([st.poz[x.idx] for x in a.zd], st)
        if zapisany:
            nagrody.append((f2 - fit) / z.n)
        if f2 >= fit:
            fit = f2
        else:
            st.usun(e)
            st.wstaw(e, stare)
    return nagrody, fit0, fit


# ---------------------------------------------------------------------------
# aktualizacja sieci (REINFORCE)
# ---------------------------------------------------------------------------
def aktualizuj(model, opt, kroki: list[tuple[list[list[float]], int]], przewagi: list[float],
               entropia: float, temperatura: float, urz) -> tuple[float, float]:
    import torch
    if not kroki:
        return 0.0, 0.0
    K = max(len(c) for c, _ in kroki)
    F = len(CECHY)
    x = torch.zeros(len(kroki), K, F)
    maska = torch.zeros(len(kroki), K)
    for i, (c, _) in enumerate(kroki):
        x[i, :len(c)] = torch.tensor(c, dtype=torch.float32)
        maska[i, :len(c)] = 1.0
    wybor = torch.tensor([w for _, w in kroki], dtype=torch.long)
    adv = torch.tensor(przewagi, dtype=torch.float32)
    x, maska, wybor, adv = x.to(urz), maska.to(urz), wybor.to(urz), adv.to(urz)
    model.train()
    oceny = model.wsadowo(x, maska) / max(1e-3, temperatura)
    oceny = oceny.masked_fill(maska == 0, -1e9)
    logp = torch.log_softmax(oceny, dim=1)
    logp_w = logp.gather(1, wybor.unsqueeze(1)).squeeze(1)
    ent = -(logp.exp() * logp * maska).sum(1).mean()
    strata = -(logp_w * adv).mean() - entropia * ent
    opt.zero_grad()
    strata.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step()
    model.eval()
    return float(strata.item()), float(ent.item())


def zwroty(nagrody: list[float], gamma: float) -> list[float]:
    g, wyn = 0.0, [0.0] * len(nagrody)
    for i in range(len(nagrody) - 1, -1, -1):
        g = nagrody[i] + gamma * g
        wyn[i] = g
    return wyn


def standaryzuj(x: list[float]) -> list[float]:
    if len(x) < 2:
        return x
    sr = sum(x) / len(x)
    od = math.sqrt(sum((v - sr) ** 2 for v in x) / len(x))
    return [(v - sr) / (od + 1e-8) for v in x]


# ---------------------------------------------------------------------------
def zapisz_model(model, sciezka: str):
    import torch
    kopia = copy.deepcopy(model).cpu().eval()
    tmp = sciezka + ".tmp"
    torch.jit.script(kopia).save(tmp)
    os.replace(tmp, sciezka)


def trenuj(konf: dict, log=print) -> dict:
    import torch

    konf = scal(DOMYSLNE, konf)
    tr, siec_k = konf["trening"], konf["siec"]
    katalog = konf.get("katalog_modeli") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
    os.makedirs(katalog, exist_ok=True)
    stop = os.path.join(katalog, "STOP")
    if os.path.exists(stop):
        os.remove(stop)
    seed = int(tr["seed"])
    random.seed(seed)
    torch.manual_seed(seed)
    rng = random.Random(seed)
    if tr["urzadzenie"] == "cuda" or (tr["urzadzenie"] == "auto" and torch.cuda.is_available()):
        urz = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    else:
        urz = torch.device("cpu")
    sieci = {"obie": ["nn_a", "nn_b"], "nn_a": ["nn_a"], "nn_b": ["nn_b"]}.get(tr["sieci"], ["nn_a", "nn_b"])
    t0 = time.time()
    koniec = t0 + float(tr["limit_minut"]) * 60
    torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))

    log(f"Trening: {', '.join(s.upper().replace('_', '-') for s in sieci)}, urządzenie: {urz}, "
        f"sieć {siec_k['warstwy']} {siec_k['aktywacja']}, kontekst kandydatów: {'tak' if siec_k['kontekst'] else 'nie'}")
    postep(etap="dane", opis="Przygotowanie danych treningowych")
    trening, walid = przygotuj_dane(konf, log)
    polerowanie = float(tr.get("polerowanie_s", 4.0) or 0.0)
    if not trening:
        raise SystemExit("Brak instancji treningowych.")

    modele, opt, cpu_kopie, najlepsze = {}, {}, {}, {}
    meta_stare = {}
    sciezka_meta = os.path.join(katalog, "nn_meta.json")
    if tr.get("kontynuuj") and os.path.exists(sciezka_meta):
        with open(sciezka_meta, encoding="utf-8") as f:
            meta_stare = json.load(f)
    for s in sieci:
        m = zbuduj_siec(siec_k)
        if tr.get("kontynuuj"):
            stary = os.path.join(katalog, f"{s}_ostatni.pt")
            if os.path.exists(stary) and meta_stare.get("siec") == siec_k:
                try:
                    m.load_state_dict(torch.jit.load(stary, map_location="cpu").state_dict())
                    log(f"{s.upper()}: kontynuacja od {stary}")
                except Exception as ex:
                    log(f"{s.upper()}: nie udało się wczytać {stary} ({ex}) – nowa sieć")
            else:
                log(f"{s.upper()}: brak zgodnego modelu do kontynuacji – nowa sieć")
        modele[s] = m.to(urz).eval()
        opt[s] = torch.optim.Adam(m.parameters(), lr=float(tr["lr"]))
        najlepsze[s] = float("-inf")
    liczba_par = sum(p.numel() for p in next(iter(modele.values())).parameters())
    log(f"Parametrów sieci: {liczba_par}")

    # odniesienie na walidacji: heurystyka zastępcza
    postep(etap="walidacja", opis="Ocena heurystyki odniesienia")
    for i, z in enumerate(walid):
        _, z.zachlanny_a, _, _ = epizod_a(z, None, 777 + i)
        if "nn_b" in sieci:
            z.start_b = plan_wypolerowany(z, 555 + i, polerowanie)
    kroki_b = int(tr["kroki_nn_b"])
    ls_wal = {}
    if "nn_b" in sieci and polerowanie > 0:
        postep(etap="dane", opis="Plany dopracowane dla NN-B")
        for i, z in enumerate(trening):
            z.polerowany = plan_wypolerowany(z, 999 + i, polerowanie)
    if "nn_b" in sieci:
        for i, z in enumerate(walid):
            _, f0, f1 = epizod_b(z, z.start_b, None, kroki_b, 333 + i)
            ls_wal[z.nazwa] = (f0, f1)

    historia = []
    epoki = int(tr["epoki"])
    E = max(1, int(tr["epizody"]))
    temp = float(tr["temperatura"])
    przerwano = None
    for ep in range(1, epoki + 1):
        if os.path.exists(stop):
            przerwano = "zatrzymano przyciskiem"
            break
        if time.time() > koniec:
            przerwano = "limit czasu"
            break
        wiersz = {"epoka": ep}
        for s in sieci:
            m = modele[s]
            cpu = m if urz.type == "cpu" else copy.deepcopy(m).cpu().eval()
            kroki_all, adv_all, fity = [], [], []
            for k in range(E):
                z = rng.choice(trening)
                sd = rng.randrange(10 ** 9)
                if s == "nn_a":
                    pol = PolitykaTreningowa(cpu, temp, random.Random(sd))
                    nag, fit, tw, mk = epizod_a(z, pol, sd)
                    baza = PolitykaTreningowa(cpu, temp, random.Random(sd), losuj=False)
                    nag_b, _, _, _ = epizod_a(z, baza, sd)
                    G, Gb = zwroty(nag, float(tr["gamma"])), zwroty(nag_b, float(tr["gamma"]))
                    for t in range(len(G)):
                        adv_all.append(G[t] - (Gb[t] if t < len(Gb) else 0.0))
                    kroki_all += pol.kroki
                    fity.append(fit / z.n)
                else:
                    polerowany = getattr(z, "polerowany", None)
                    geny = polerowany if polerowany is not None and k % 2 == 1 else plan_startowy_b(z, sd)
                    pol = PolitykaTreningowa(cpu, temp, random.Random(sd))
                    nag, f0, f1 = epizod_b(z, geny, pol, kroki_b, sd)
                    adv_all += nag
                    kroki_all += pol.kroki
                    fity.append((f1 - f0) / z.n)
                if os.path.exists(stop):
                    break
            adv = standaryzuj(adv_all)
            strata, ent = aktualizuj(m, opt[s], kroki_all, adv, float(tr["entropia"]), temp, urz)
            # walidacja: sieć bez losowania vs heurystyka
            cpu = m if urz.type == "cpu" else copy.deepcopy(m).cpu().eval()
            przew = []
            for i, z in enumerate(walid):
                pol = PolitykaTreningowa(cpu, temp, random.Random(0), losuj=False)
                if s == "nn_a":
                    _, fit, _, _ = epizod_a(z, pol, 777 + i)
                    ref = z.zachlanny_a
                    przew.append((fit - ref) / max(1.0, abs(ref)) * 100)
                else:
                    # NN-B w programie losuje z rozkładu sieci, więc tak samo na walidacji
                    pol = PolitykaTreningowa(cpu, 1.0, random.Random(i), losuj=True)
                    _, f0, f1 = epizod_b(z, z.start_b, pol, kroki_b, 333 + i)
                    lf0, lf1 = ls_wal[z.nazwa]
                    # o ile procent kary startowej poprawiła sieć względem przeszukiwania lokalnego
                    przew.append(((f1 - f0) - (lf1 - lf0)) / max(1.0, abs(f0)) * 100)
            sr_przew = sum(przew) / len(przew)
            sr_fit = sum(fity) / len(fity)
            nowy_rekord = sr_przew > najlepsze[s]
            if nowy_rekord:
                najlepsze[s] = sr_przew
                zapisz_model(m, os.path.join(katalog, f"{s}.pt"))
            zapisz_model(m, os.path.join(katalog, f"{s}_ostatni.pt"))
            nazwa = s.upper().replace("_", "-")
            log(f"Epoka {ep}/{epoki} {nazwa}: nagroda {sr_fit:.3f}, walidacja {sr_przew:+.2f}% vs "
                f"{'heurystyka zachłanna' if s == 'nn_a' else 'przeszukiwanie lokalne'}"
                f"{' – zapisano model' if nowy_rekord else ''}")
            wiersz.update({f"{s}_nagroda": round(sr_fit, 4), f"{s}_walidacja": round(sr_przew, 3),
                           f"{s}_strata": round(strata, 4), f"{s}_entropia": round(ent, 4)})
        wiersz["czas"] = round(time.time() - t0, 1)
        historia.append(wiersz)
        postep(etap="epoka", epoka=ep, epok=epoki, **{k: v for k, v in wiersz.items() if k != "epoka"})

    meta = {"cechy": CECHY, "siec": siec_k, "trening": tr, "dane": konf["dane"],
            "najlepsza_walidacja": {s: round(v, 3) for s, v in najlepsze.items() if v > float("-inf")},
            "epok_wykonanych": len(historia), "czas_s": round(time.time() - t0, 1),
            "zakonczono": time.strftime("%Y-%m-%d %H:%M"), "przerwano": przerwano,
            "urzadzenie": str(urz), "parametrow": liczba_par}
    if meta_stare and tr.get("kontynuuj"):
        meta["najlepsza_walidacja"] = {**meta_stare.get("najlepsza_walidacja", {}), **meta["najlepsza_walidacja"]}
    with open(sciezka_meta, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    if historia:
        with open(os.path.join(katalog, "nn_historia.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(historia[-1].keys()))
            w.writeheader()
            w.writerows(historia)
    if os.path.exists(stop):
        os.remove(stop)
    log(f"Koniec treningu po {meta['czas_s']:.0f} s ({len(historia)} epok"
        f"{', ' + przerwano if przerwano else ''}). Modele w {katalog}")
    postep(etap="koniec", katalog=katalog, przerwano=przerwano or "")
    return meta


def main(argv=None):
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="silnik.trening", description="Trening NN-A / NN-B (PlanMaster NN)")
    ap.add_argument("--konfiguracja", default=None, help="nn_config.json z okna „Sieć neuronowa”")
    ap.add_argument("--modele", default=None, help="katalog na nn_a.pt / nn_b.pt")
    ap.add_argument("--epoki", type=int, default=None)
    ap.add_argument("--domyslne", default=None, metavar="PLIK", help="zapisz domyślną konfigurację i zakończ")
    a = ap.parse_args(argv)
    if a.domyslne:
        with open(a.domyslne, "w", encoding="utf-8") as f:
            json.dump(DOMYSLNE, f, ensure_ascii=False, indent=2)
        return 0
    konf = {}
    if a.konfiguracja:
        with open(a.konfiguracja, encoding="utf-8-sig") as f:
            konf = json.load(f)
    if a.modele:
        konf["katalog_modeli"] = a.modele
    if a.epoki:
        konf.setdefault("trening", {})["epoki"] = a.epoki
    trenuj(konf, log=lambda *x: print(*x, flush=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
