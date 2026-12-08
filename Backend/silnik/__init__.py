"""Silnik PlanMastera: jeden algorytm genetyczny, wymienne profile ograniczeń dla typów szkół
(szkoła podstawowa, liceum, technikum, studia stacjonarne, studia zaoczne)."""
from .algorytm import AlgorytmGenetyczny, Osobnik, Parametry
from .profile import PROFILE, Profil, pobierz_profil
from .wejscie import wczytaj, z_plikow_planmaster, z_schedule_request

__all__ = ["AlgorytmGenetyczny", "Osobnik", "Parametry", "PROFILE", "Profil", "pobierz_profil",
           "wczytaj", "z_plikow_planmaster", "z_schedule_request", "uloz"]


def uloz(sciezka: str, typ: str | None = None, katalog_wyjscia: str | None = None,
         parametry: Parametry | None = None, log=print):
    """Wczytuje dane, układa plan i (opcjonalnie) zapisuje wyniki. Zwraca (osobnik, raport)."""
    from .wyjscie import raport, zapisz_wszystko

    inst, nadpisania = wczytaj(sciezka, typ)
    profil = pobierz_profil(typ or inst.typ, nadpisania)
    inst.typ = profil.typ
    alg = AlgorytmGenetyczny(inst, profil, parametry, log=log)
    najl = alg.uruchom()
    if katalog_wyjscia:
        rap = zapisz_wszystko(katalog_wyjscia, inst, profil, alg.zd, alg.kg, alg.kn, najl.geny, alg)
    else:
        rap = raport(inst, profil, alg.zd, alg.kg, alg.kn, najl.geny, alg)
    return najl, rap
