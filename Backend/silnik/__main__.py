"""python -m silnik --wejscie <katalog z plikami PlanMastera | plik ScheduleRequest.json> [--typ lo] ..."""
import argparse
import io
import sys

from . import Parametry, uloz
from .profile import PROFILE


def main(argv=None):
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="silnik", description="Układanie planu zajęć (PlanMaster)")
    ap.add_argument("--wejscie", required=True,
                    help="katalog z plikami aplikacji (class.json, teachers.json...) albo plik z szkolny-kreator")
    ap.add_argument("--typ", choices=sorted(PROFILE), default=None,
                    help="typ szkoły (domyślnie: z school_config.json / meta pliku / lo)")
    ap.add_argument("--wyjscie", default="plany", help="katalog na wyniki")
    ap.add_argument("--czas", type=float, default=120.0, help="limit czasu w sekundach")
    ap.add_argument("--populacja", type=int, default=24)
    ap.add_argument("--pokolenia", type=int, default=400)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("-q", "--cicho", action="store_true")
    a = ap.parse_args(argv)

    par = Parametry(populacja=a.populacja, pokolenia=a.pokolenia, limit_czasu=a.czas, seed=a.seed)
    log = (lambda *x, **k: None) if a.cicho else (lambda *x, **k: print(*x, flush=True, **k))
    najl, rap = uloz(a.wejscie, a.typ, a.wyjscie, par, log=log)
    print(f"Naruszenia twarde: {rap['naruszenia_twarde']} {rap['naruszenia_twarde_rozbicie']}")
    print(f"Kara miękka: {rap['kara_miekka']} {rap['kara_miekka_rozbicie']}")
    for o in rap["ostrzezenia"][:10]:
        print("Ostrzeżenie:", o)
    print(f"Wyniki zapisane w: {a.wyjscie}")
    return 0 if rap["naruszenia_twarde"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
