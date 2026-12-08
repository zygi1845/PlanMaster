"""Układa plany dla przykładów z szkolny-kreator i sprawdza je walidatorem generatora (sprawdz_plan).

Użycie (z katalogu Backend):
    python -m silnik.testy.sprawdz_z_kreatorem [katalog_z_przykladami] [--czas 60]
Wymaga zainstalowanego pakietu szkolny-kreator (pip install -e ../szkolny-kreator).
"""
import argparse
import glob
import json
import os
import sys
import tempfile

from silnik import Parametry, uloz

DOMYSLNY = os.path.join(os.path.dirname(__file__), "..", "przyklady")


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("katalog", nargs="?", default=DOMYSLNY)
    ap.add_argument("--czas", type=float, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    try:
        from szkolny_kreator.format_planmaster import PlantedSolution, ScheduleRequest
        from szkolny_kreator.walidacja import sprawdz_plan
    except ImportError:
        sprawdz_plan = None
        print("Brak pakietu szkolny-kreator – pomijam niezależną walidację")

    pliki = sorted(p for p in glob.glob(os.path.join(a.katalog, "*.json"))
                   if not p.endswith(".plan.json"))
    wyniki = []
    for p in pliki:
        wyj = tempfile.mkdtemp(prefix="pm_")
        najl, rap = uloz(p, None, wyj, Parametry(limit_czasu=a.czas, seed=a.seed), log=None)
        wiersz = {"plik": os.path.basename(p), "typ": rap["typ_szkoly"], "twarde": rap["naruszenia_twarde"],
                  "miekkie": rap["kara_miekka"], "czas": rap.get("czas_s")}
        wiersz.update({k: v for k, v in rap["kara_miekka_rozbicie"].items()})
        if sprawdz_plan:
            with open(p, encoding="utf-8") as f:
                req = ScheduleRequest.model_validate(json.load(f))
            with open(os.path.join(wyj, "plan.json"), encoding="utf-8") as f:
                sol = PlantedSolution.model_validate(json.load(f))
            bledy = sprawdz_plan(req, sol)
            wiersz["walidator_kreatora"] = len(bledy)
            for b in bledy[:5]:
                print("   ", b.jako_slownik() if hasattr(b, "jako_slownik") else b)
        wyniki.append(wiersz)
        print(json.dumps(wiersz, ensure_ascii=False), flush=True)
    return 0 if all(w["twarde"] == 0 and w.get("walidator_kreatora", 0) == 0 for w in wyniki) else 1


if __name__ == "__main__":
    sys.exit(main())
