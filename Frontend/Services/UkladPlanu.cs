using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace Frontend.Services
{
    /// <summary>
    /// Kolumny (dni) i wiersze (godziny) widoku planu. Nowy silnik zapisuje je w plany/siatka.json
    /// (np. zjazdy: Czwartek–Niedziela, uczelnia: sloty 45-minutowe); bez tego pliku obowiązuje
    /// dotychczasowy układ Pn–Pt i hourplan.json.
    /// </summary>
    public static class UkladPlanu
    {
        public const int MaksKolumn = 5;
        public static readonly string[] DniDomyslne = { "Poniedziałek", "Wtorek", "Środa", "Czwartek", "Piątek" };

        public static string TypSzkoly { get; private set; } = "";
        public static List<string> Dni { get; private set; } = DniDomyslne.ToList();
        public static List<string> Godziny { get; private set; }
        public static List<string> Zjazdy { get; private set; } = new List<string>();

        public static bool Wczytaj()
        {
            TypSzkoly = "";
            Dni = DniDomyslne.ToList();
            Godziny = null;
            Zjazdy = new List<string>();
            try
            {
                var katalog = Sciezki.KatalogPlanow();
                if (katalog == null) return false;
                var plik = Path.Combine(katalog, "siatka.json");
                if (!File.Exists(plik)) return false;
                using var doc = JsonDocument.Parse(File.ReadAllText(plik));
                var root = doc.RootElement;
                if (root.TryGetProperty("typ", out var typ)) TypSzkoly = typ.GetString() ?? "";
                if (root.TryGetProperty("kolumny", out var kol))
                    Dni = kol.EnumerateArray().Select(x => x.GetString()).Take(MaksKolumn).ToList();
                if (root.TryGetProperty("godziny", out var godz))
                    Godziny = godz.EnumerateArray().Select(x => x.GetString()).ToList();
                if (root.TryGetProperty("zjazdy", out var zj))
                    Zjazdy = zj.EnumerateArray().Select(x => x.GetString()).ToList();
                return true;
            }
            catch
            {
                return false;
            }
        }

        public static string NazwaTypu(string typ) => typ switch
        {
            "sp" => "Szkoła podstawowa",
            "lo" => "Liceum",
            "technikum" => "Technikum",
            "uczelnia" => "Studia stacjonarne",
            "zaoczne" => "Studia zaoczne",
            _ => typ
        };
    }
}
