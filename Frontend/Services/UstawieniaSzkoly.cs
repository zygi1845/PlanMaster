using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;

namespace Frontend.Services
{
    /// <summary>
    /// Plik school_config.json: typ szkoły, dni, zjazdy, nadpisania profilu ograniczeń
    /// i parametry algorytmu genetycznego. Czytany przez silnik (Backend/silnik).
    /// </summary>
    public static class UstawieniaSzkoly
    {
        public static readonly string[] DniTygodnia = { "Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd" };
        public static readonly Dictionary<string, string> NazwyDni = new()
        {
            ["Pn"] = "Poniedziałek", ["Wt"] = "Wtorek", ["Śr"] = "Środa", ["Cz"] = "Czwartek",
            ["Pt"] = "Piątek", ["So"] = "Sobota", ["Nd"] = "Niedziela",
        };
        public static readonly Dictionary<string, string[]> WariantyZjazdu = new()
        {
            ["cz-nd"] = new[] { "Cz", "Pt", "So", "Nd" },
            ["pt-nd"] = new[] { "Pt", "So", "Nd" },
            ["so-nd"] = new[] { "So", "Nd" },
        };

        public static string Sciezka => Path.Combine(Sciezki.KatalogDanych(), "school_config.json");

        public static JsonObject Wczytaj()
        {
            try
            {
                if (File.Exists(Sciezka))
                    return JsonNode.Parse(File.ReadAllText(Sciezka)) as JsonObject ?? new JsonObject();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"Błąd school_config.json: {ex.Message}");
            }
            return new JsonObject();
        }

        public static void Zapisz(JsonObject konf)
        {
            var opcje = new JsonSerializerOptions
            {
                WriteIndented = true,
                Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
            };
            File.WriteAllText(Sciezka, konf.ToJsonString(opcje));
        }

        public static string Typ(JsonObject konf) => konf["TypSzkoly"]?.GetValue<string>() ?? "lo";

        /// <summary>Kolumny siatki dostępności nauczyciela (skróty dni), jak kolumny_dni() w silniku.</summary>
        public static List<string> KolumnyDni(JsonObject konf = null)
        {
            konf ??= Wczytaj();
            if (Typ(konf) == "zaoczne")
            {
                string w = konf["Zjazdy"]?["Wariant"]?.GetValue<string>() ?? "cz-nd";
                return (WariantyZjazdu.TryGetValue(w, out var dni) ? dni : WariantyZjazdu["cz-nd"]).ToList();
            }
            int n = 5;
            try { n = konf["LiczbaDni"]?.GetValue<int>() ?? 5; } catch { }
            return DniTygodnia.Take(Math.Clamp(n, 1, 7)).ToList();
        }

        public static string Algorytm(JsonObject konf, string klucz, string domyslnie = "")
        {
            var v = konf["Algorytm"]?[klucz];
            return v == null ? domyslnie : v.ToString();
        }

        /// <summary>
        /// Typy sal użyte w rooms.json i subjects.json (np. z przykładów generatora: ogolna, informatyczna...),
        /// dopisywane do list wyboru w oknach Sale i Przedmioty.
        /// </summary>
        public static void DopiszTypySal(List<string> lista)
        {
            void Dodaj(string plik, string pole)
            {
                try
                {
                    if (!File.Exists(plik)) return;
                    if (JsonNode.Parse(File.ReadAllText(plik)) is not JsonArray arr) return;
                    foreach (var el in arr)
                    {
                        string t = el?[pole]?.ToString();
                        if (!string.IsNullOrWhiteSpace(t) && !lista.Contains(t)) lista.Add(t);
                    }
                }
                catch (Exception ex)
                {
                    Debug.WriteLine($"DopiszTypySal({plik}): {ex.Message}");
                }
            }
            Dodaj("rooms.json", "RoomType");
            Dodaj("subjects.json", "SubjectType");
        }

        /// <summary>Katalog modeli sieci (nn_a.pt, nn_b.pt): z ustawień albo Backend/models.</summary>
        public static string KatalogModeli(JsonObject konf)
        {
            string k = Algorytm(konf, "katalog_modeli");
            if (!string.IsNullOrWhiteSpace(k)) return k;
            var root = Sciezki.KatalogGlowny();
            return root == null ? "" : Path.Combine(root.FullName, "Backend", "models");
        }

        public static string StatusSieci(string katalog, string plik, string nazwa)
        {
            string p = string.IsNullOrWhiteSpace(katalog) ? "" : Path.Combine(katalog, plik);
            if (p != "" && File.Exists(p))
                return $"{nazwa}: wytrenowana sieć ({plik})";
            return $"{nazwa}: brak {plik} – polityka zastępcza; wytrenuj sieć w oknie „Sieć neuronowa”";
        }

        /// <summary>Otwiera okno "Ustawienia szkoły i algorytmu" (modalnie).</summary>
        public static bool? Otworz(Window wlasciciel)
        {
            var okno = new Frontend.Views.SettingsWindow { Owner = wlasciciel };
            return okno.ShowDialog();
        }

    }
}
