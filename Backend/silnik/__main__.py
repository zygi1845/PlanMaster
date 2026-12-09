"""python -m silnik --wejscie <katalog z plikami PlanMastera | plik ScheduleRequest.json> [--typ lo] ..."""
import argparse
import io
import json
import os
import sys

from . import Parametry, parametry_z_konfiguracji, uloz
from .algorytm import METODY
from .profile import PROFILE, eksport_ui


def main(argv=None):
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="silnik", description="Układanie planu zajęć (PlanMaster)")
    ap.add_argument("--wejscie", default=None,
                    help="katalog z plikami aplikacji (class.json, teachers.json...) albo plik z szkolny-kreator")
    ap.add_argument("--typ", choices=sorted(PROFILE), default=None,
                    help="typ szkoły (domyślnie: z school_config.json / meta pliku / lo)")
    ap.add_argument("--wyjscie", default="plany", help="katalog na wyniki")
    ap.add_argument("--czas", type=float, default=None, help="limit czasu w sekundach")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--metoda", choices=sorted(METODY), default=None,
                    help="PlanMaster NN ma jedną metodę: siec (NN-A buduje plan, NN-B go poprawia, bez AG)")
    ap.add_argument("--modele", default=None, help="katalog z nn_a.pt / nn_b.pt")
    ap.add_argument("--konfiguracja", default=None,
                    help="school_config.json z okna Ustawienia (typ, profil, parametry algorytmu)")
    ap.add_argument("--eksport-ui", default=None, metavar="PLIK",
                    help="zapisz opis parametrów profili dla okna Ustawienia i zakończ")
    ap.add_argument("--do-aplikacji", default=None, metavar="PLIK",
                    help="wczytaj przykład z generatora (szkolny-kreator) do okien aplikacji i zakończ")
    ap.add_argument("--katalog", default=None, help="katalog danych aplikacji dla --do-aplikacji")
    ap.add_argument("-q", "--cicho", action="store_true")
    a = ap.parse_args(argv)

    if a.eksport_ui:
        with open(a.eksport_ui, "w", encoding="utf-8") as f:
            json.dump(eksport_ui(), f, ensure_ascii=False, indent=2)
        print(f"Zapisano {a.eksport_ui}")
        return 0
    if a.do_aplikacji:
        from .do_aplikacji import eksportuj
        wynik = eksportuj(a.do_aplikacji, a.katalog or ".", a.typ)
        print(json.dumps(wynik, ensure_ascii=False))
        return 0
    if not a.wejscie:
        ap.error("wymagane --wejscie")

    konf = None
    sciezka_konf = a.konfiguracja
    if not sciezka_konf and os.path.isdir(a.wejscie):
        kand = os.path.join(a.wejscie, "school_config.json")
        sciezka_konf = kand if os.path.exists(kand) else None
    if sciezka_konf:
        with open(sciezka_konf, encoding="utf-8-sig") as f:
            konf = json.load(f)
    par = parametry_z_konfiguracji(konf or {})
    par.limit_czasu = a.czas if a.czas is not None else par.limit_czasu
    for k in ("seed", "metoda"):
        if getattr(a, k) is not None:
            setattr(par, k, getattr(a, k))
    if a.modele:
        par.katalog_modeli = a.modele
    log = (lambda *x, **k: None) if a.cicho else (lambda *x, **k: print(*x, flush=True, **k))
    najl, rap = uloz(a.wejscie, a.typ, a.wyjscie, par, log=log,
                     konfiguracja=konf if a.konfiguracja else None)
    print(f"Naruszenia twarde: {rap['naruszenia_twarde']} {rap['naruszenia_twarde_rozbicie']}")
    oc = rap["ocena"]
    print(f"Ocena: kara {oc['kara']} = {oc['wzor']} (kolizje {oc['kolizje']}, średnie {oc['srednie_pkt']}, "
          f"lekkie {oc['lekkie_pkt']})")
    print(f"Kary średnie i lekkie [pkt]: { {k: v for k, v in rap['kara_miekka_rozbicie'].items() if v} }")
    for o in rap["ostrzezenia"][:10]:
        print("Ostrzeżenie:", o)
    print(f"Wyniki zapisane w: {a.wyjscie}")
    return 0 if rap["naruszenia_twarde"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
