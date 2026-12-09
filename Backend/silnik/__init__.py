"""Silnik PlanMastera: jeden algorytm genetyczny, wymienne profile ograniczeń dla typów szkół
(szkoła podstawowa, liceum, technikum, studia stacjonarne, studia zaoczne)."""
from .algorytm import AlgorytmGenetyczny, Osobnik, Parametry
from .profile import PROFILE, Profil, pobierz_profil
from .wejscie import wczytaj, z_plikow_planmaster, z_schedule_request

__all__ = ["AlgorytmGenetyczny", "Osobnik", "Parametry", "PROFILE", "Profil", "pobierz_profil",
           "wczytaj", "z_plikow_planmaster", "z_schedule_request", "uloz", "parametry_z_konfiguracji"]


def parametry_z_konfiguracji(konf: dict, baza: Parametry | None = None) -> Parametry:
    """Sekcja "Algorytm" z school_config.json (okno "Ustawienia szkoły") -> Parametry."""
    import dataclasses
    par = dataclasses.replace(baza) if baza else Parametry()
    pola = {f.name: f.type for f in dataclasses.fields(Parametry)}
    for k, v in (konf.get("Algorytm") or {}).items():
        if k not in pola or v is None or v == "":
            continue
        akt = getattr(par, k)
        try:
            if isinstance(akt, bool):
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "tak")
            elif isinstance(akt, int) or k == "seed":
                v = int(float(str(v).replace(",", ".")))
            elif isinstance(akt, float) or k == "p_genu":
                v = float(str(v).replace(",", "."))
            else:
                v = str(v)
        except ValueError:
            continue
        setattr(par, k, v)
    return par


def uloz(sciezka: str, typ: str | None = None, katalog_wyjscia: str | None = None,
         parametry: Parametry | None = None, log=print, konfiguracja: dict | None = None):
    """Wczytuje dane, układa plan i (opcjonalnie) zapisuje wyniki. Zwraca (osobnik, raport).
    konfiguracja: zawartość school_config.json użyta także przy imporcie pliku (typ, Profil)."""
    from .wyjscie import raport, zapisz_wszystko

    inst, nadpisania = wczytaj(sciezka, typ or (konfiguracja or {}).get("TypSzkoly") or None)
    if konfiguracja:
        typ = typ or konfiguracja.get("TypSzkoly") or None
        nadpisania.update(konfiguracja.get("Profil") or {})
    profil = pobierz_profil(typ or inst.typ, nadpisania)
    inst.typ = profil.typ
    alg = AlgorytmGenetyczny(inst, profil, parametry, log=log)
    najl = alg.uruchom()
    if katalog_wyjscia:
        rap = zapisz_wszystko(katalog_wyjscia, inst, profil, alg.zd, alg.kg, alg.kn, najl.geny, alg)
    else:
        rap = raport(inst, profil, alg.zd, alg.kg, alg.kn, najl.geny, alg)
    return najl, rap
