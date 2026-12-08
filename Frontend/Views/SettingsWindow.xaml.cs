using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Frontend.Services;

namespace Frontend.Views
{
    /// <summary>
    /// Ustawienia zapisywane w school_config.json: typ szkoły, dni, zjazdy, nadpisania profilu
    /// ograniczeń (lista parametrów z Backend/silnik/profile_ui.json) i parametry algorytmu
    /// (metoda AG / NN-A / hybryda, parametry AG, katalog modeli NN-A/NN-B).
    /// </summary>
    public partial class SettingsWindow : Window
    {
        public static readonly List<KeyValuePair<string, string>> Typy = new()
        {
            new("sp", "Szkoła podstawowa"),
            new("lo", "Liceum"),
            new("technikum", "Technikum"),
            new("uczelnia", "Studia stacjonarne"),
            new("zaoczne", "Studia zaoczne"),
        };

        public static readonly List<KeyValuePair<string, string>> Metody = new()
        {
            // PlanMaster NN: metoda ustalona na stałe (inne aplikacje porównania mają własne metody)
            new("hybryda", "Sieci neuronowe: NN-A → AG → NN-B"),
        };

        static readonly Dictionary<string, string> OpisyMetod = new()
        {
            ["hybryda"] = "Populację startową budują wielokrotne przebiegi NN-A, potem algorytm genetyczny (selekcja turniejowa, krzyżowanie, mutacja, naprawa), na końcu NN-B poprawia najlepszy plan. Metoda ustalona na stałe w PlanMaster NN; sieci trenujesz w oknie „Sieć neuronowa”.",
            ["hybryda_ls"] = "Jak hybryda, ale końcowe poprawianie robi klasyczne przeszukiwanie lokalne zamiast NN-B (do porównania NN-B z przeszukiwaniem lokalnym).",
            ["ag"] = "Sam algorytm genetyczny, bez sieci: losowa populacja startowa, selekcja turniejowa, krzyżowanie, mutacja i naprawa konfliktów. Te same ograniczenia i ta sama funkcja oceny – wariant do porównania z sieciami.",
            ["nn_a"] = "Bez algorytmu genetycznego: NN-A buduje plan wiele razy w limicie czasu, wynikiem jest najlepszy.",
        };

        /// <summary>(klucz w Parametry silnika, etykieta, wartość domyślna, opis)</summary>
        static readonly (string Klucz, string Etykieta, string Domyslnie, string Opis)[] ParametryAlgorytmu =
        {
            ("limit_czasu", "Limit czasu [s]", "120", "Czas na całe układanie planu"),
            ("populacja", "Wielkość populacji", "24", "Liczba planów w populacji AG (dla dużych instancji zmniejszana automatycznie)"),
            ("pokolenia", "Maks. liczba pokoleń", "400", "AG kończy się też po limicie czasu"),
            ("p_krzyzowania", "Prawdopodobieństwo krzyżowania", "0,8", "0–1"),
            ("p_mutacji", "Prawdopodobieństwo mutacji", "0,4", "0–1"),
            ("turniej", "Rozmiar turnieju", "3", "Selekcja turniejowa"),
            ("elita", "Elita", "2", "Najlepsze plany przechodzące bez zmian do następnego pokolenia"),
            ("kroki_naprawy", "Kroki naprawy (min-conflict)", "40", "Ile przesunięć naprawczych na potomka"),
            ("kandydatow", "Kandydatów na miejsce", "24", "Ile miejsc ocenia konstrukcja / NN-A przy wstawianiu zajęć"),
            ("temperatura_nn", "Temperatura NN-A", "0", "0 = NN-A zawsze wybiera najlepszy termin wg sieci; > 0 (np. 0,5) = losuje, populacja startowa bardziej zróżnicowana"),
            ("udzial_szlifu", "Udział czasu na NN-B / przesz. lokalne", "0,25", "Część limitu czasu na końcowe poprawianie"),
            ("bez_poprawy_stop", "Stop po pokoleniach bez poprawy", "80", "Gdy nie ma naruszeń twardych"),
            ("seed", "Ziarno losowania", "", "Puste = losowe; ta sama liczba = powtarzalny wynik"),
        };

        private readonly JsonObject _konf;
        private JsonObject _profileUi;
        private readonly Dictionary<string, FrameworkElement> _polaProfilu = new();
        private readonly Dictionary<string, TextBlock> _domyslneProfilu = new();
        private readonly Dictionary<string, string> _typyProfilu = new();
        private readonly Dictionary<string, TextBox> _polaAlgorytmu = new();
        private bool _laduje = true;

        public SettingsWindow()
        {
            InitializeComponent();
            _konf = UstawieniaSzkoly.Wczytaj();
            _profileUi = WczytajProfileUi();

            TypCombo.ItemsSource = Typy;
            MetodaCombo.ItemsSource = Metody;
            ZbudujProfil();
            ZbudujAlgorytm();
            Wypelnij();
            _laduje = false;
            OdswiezTyp();
        }

        // ------------------------------------------------------------ dane wejściowe

        private static JsonObject WczytajProfileUi()
        {
            var root = Sciezki.KatalogGlowny();
            if (root == null) return null;
            string silnik = Path.Combine(root.FullName, "Backend", "silnik");
            string plik = Path.Combine(silnik, "profile_ui.json");
            if (!File.Exists(plik))
            {
                try
                {
                    var p = Process.Start(new ProcessStartInfo
                    {
                        FileName = "python",
                        Arguments = $"-m silnik --eksport-ui \"{plik}\"",
                        WorkingDirectory = Path.Combine(root.FullName, "Backend"),
                        UseShellExecute = false,
                        CreateNoWindow = true
                    });
                    p?.WaitForExit(20000);
                }
                catch (Exception ex)
                {
                    Debug.WriteLine($"Nie udało się wygenerować profile_ui.json: {ex.Message}");
                }
            }
            try
            {
                return File.Exists(plik) ? JsonNode.Parse(File.ReadAllText(plik)) as JsonObject : null;
            }
            catch
            {
                return null;
            }
        }

        private void ZbudujProfil()
        {
            var parametry = _profileUi?["parametry"] as JsonArray;
            if (parametry == null)
            {
                var info = new TextBlock
                {
                    Text = "Brak pliku Backend/silnik/profile_ui.json (sprawdź instalację Pythona).",
                    Foreground = Brushes.DarkRed, TextWrapping = TextWrapping.Wrap
                };
                ProfilGrid.RowDefinitions.Add(new RowDefinition());
                Grid.SetColumnSpan(info, 3);
                ProfilGrid.Children.Add(info);
                return;
            }
            int r = 0;
            foreach (var p in parametry)
            {
                string klucz = p["klucz"]!.GetValue<string>();
                string typ = p["typ"]!.GetValue<string>();
                string opis = p["opis"]?.GetValue<string>() ?? "";
                _typyProfilu[klucz] = typ;
                ProfilGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

                var etykieta = new TextBlock
                {
                    Text = p["etykieta"]!.GetValue<string>() + ":", ToolTip = opis,
                    VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 4, 10, 4),
                    TextWrapping = TextWrapping.Wrap
                };
                Grid.SetRow(etykieta, r);
                ProfilGrid.Children.Add(etykieta);

                FrameworkElement pole;
                if (typ == "bool")
                {
                    var cb = new ComboBox { Height = 26, Margin = new Thickness(0, 3, 0, 3) };
                    cb.Items.Add(new ComboBoxItem { Content = "domyślnie", Tag = "" });
                    cb.Items.Add(new ComboBoxItem { Content = "tak", Tag = "true" });
                    cb.Items.Add(new ComboBoxItem { Content = "nie", Tag = "false" });
                    cb.SelectedIndex = 0;
                    pole = cb;
                }
                else
                {
                    pole = new TextBox { Height = 26, VerticalContentAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 3, 0, 3) };
                }
                pole.ToolTip = opis + (typ == "okno" ? " (format GG:MM-GG:MM)" : typ == "ints" ? " (np. 3,2)" : "");
                System.Windows.Automation.AutomationProperties.SetName(pole, p["etykieta"]!.GetValue<string>());
                Grid.SetRow(pole, r);
                Grid.SetColumn(pole, 1);
                ProfilGrid.Children.Add(pole);
                _polaProfilu[klucz] = pole;

                var dom = new TextBlock { Foreground = Brushes.Gray, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(10, 0, 0, 0), TextWrapping = TextWrapping.Wrap };
                Grid.SetRow(dom, r);
                Grid.SetColumn(dom, 2);
                ProfilGrid.Children.Add(dom);
                _domyslneProfilu[klucz] = dom;
                r++;
            }
        }

        private void ZbudujAlgorytm()
        {
            int r = 0;
            foreach (var (klucz, etykieta, domyslnie, opis) in ParametryAlgorytmu)
            {
                AlgorytmGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
                var e = new TextBlock { Text = etykieta + ":", ToolTip = opis, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 4, 10, 4) };
                Grid.SetRow(e, r);
                AlgorytmGrid.Children.Add(e);
                var tb = new TextBox { ToolTip = opis };
                System.Windows.Automation.AutomationProperties.SetName(tb, etykieta);
                Grid.SetRow(tb, r);
                Grid.SetColumn(tb, 1);
                AlgorytmGrid.Children.Add(tb);
                var d = new TextBlock { Text = (domyslnie == "" ? "domyślnie: losowe" : $"domyślnie: {domyslnie}") + "  · " + opis, Foreground = Brushes.Gray, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(10, 0, 0, 0), TextWrapping = TextWrapping.Wrap };
                Grid.SetRow(d, r);
                Grid.SetColumn(d, 2);
                AlgorytmGrid.Children.Add(d);
                _polaAlgorytmu[klucz] = tb;
                r++;
            }
        }

        private static string Tekst(JsonNode n)
        {
            if (n == null) return "";
            if (n is JsonValue v)
            {
                if (v.TryGetValue<bool>(out var b)) return b ? "true" : "false";
                if (v.TryGetValue<double>(out var d)) return d.ToString(CultureInfo.CurrentCulture);
                return v.ToString();
            }
            return n.ToJsonString();
        }

        private void Wypelnij()
        {
            TypCombo.SelectedValue = UstawieniaSzkoly.Typ(_konf);
            if (TypCombo.SelectedIndex < 0) TypCombo.SelectedValue = "lo";

            string dni = Tekst(_konf["LiczbaDni"]);
            LiczbaDniCombo.SelectedIndex = dni == "6" ? 1 : dni == "7" ? 2 : 0;

            var zj = _konf["Zjazdy"] as JsonObject ?? new JsonObject();
            ZjLiczba.Text = zj["Liczba"] != null ? Tekst(zj["Liczba"]) : "10";
            string wariant = zj["Wariant"]?.ToString() ?? "cz-nd";
            ZjWariant.SelectedItem = ZjWariant.Items.Cast<ComboBoxItem>().FirstOrDefault(i => (string)i.Tag == wariant) ?? ZjWariant.Items[0];
            ZjPierwsza.SelectedDate = DateTime.TryParse(zj["PierwszaSobota"]?.ToString(), CultureInfo.InvariantCulture, DateTimeStyles.None, out var data)
                ? data : new DateTime(2026, 10, 10);
            ZjOdstep.Text = zj["OdstepTygodni"] != null ? Tekst(zj["OdstepTygodni"]) : "1";
            ZjPominiete.Text = zj["Pominiete"] is JsonArray pom ? string.Join(", ", pom.Select(x => x?.ToString())) : "";

            var profil = _konf["Profil"] as JsonObject ?? new JsonObject();
            foreach (var (klucz, pole) in _polaProfilu)
            {
                string w = Tekst(profil[klucz]);
                if (pole is ComboBox cb)
                    cb.SelectedIndex = w == "true" ? 1 : w == "false" ? 2 : 0;
                else if (pole is TextBox tb)
                    tb.Text = w;
            }

            var alg = _konf["Algorytm"] as JsonObject ?? new JsonObject();
            MetodaCombo.SelectedValue = alg["metoda"]?.ToString() ?? "hybryda";
            if (MetodaCombo.SelectedIndex < 0) MetodaCombo.SelectedValue = "hybryda";
            foreach (var (klucz, tb) in _polaAlgorytmu)
                tb.Text = Tekst(alg[klucz]);
            if (string.IsNullOrEmpty(_polaAlgorytmu["limit_czasu"].Text) && _konf["LimitCzasu"] != null)
                _polaAlgorytmu["limit_czasu"].Text = Tekst(_konf["LimitCzasu"]);

            KatalogModeli.Text = UstawieniaSzkoly.KatalogModeli(_konf);
            OdswiezSieci();
        }

        // ------------------------------------------------------------ reakcje

        private string WybranyTyp => TypCombo.SelectedValue as string ?? "lo";

        private void OdswiezTyp()
        {
            if (_laduje) return;
            string typ = WybranyTyp;
            var wart = _profileUi?["typy"]?[typ]?["wartosci"] as JsonObject;
            TypOpis.Text = _profileUi?["typy"]?[typ]?["opis"]?.ToString() ?? "";
            foreach (var (klucz, dom) in _domyslneProfilu)
            {
                string w = Tekst(wart?[klucz]);
                if (_typyProfilu[klucz] == "bool") w = w == "true" ? "tak" : "nie";
                dom.Text = "domyślnie: " + (w == "" ? "brak" : w);
            }
            bool zaoczne = typ == "zaoczne";
            ZjazdyBox.Visibility = zaoczne ? Visibility.Visible : Visibility.Collapsed;
            LiczbaDniCombo.IsEnabled = !zaoczne;
            // okna godzinowe zjazdów dotyczą tylko studiów zaocznych
            foreach (var k in new[] { "okno_czw_pt", "okno_niedzieli", "niedziela_twardo" })
                if (_polaProfilu.TryGetValue(k, out var pole)) pole.IsEnabled = zaoczne;
        }

        private void TypCombo_SelectionChanged(object sender, SelectionChangedEventArgs e) => OdswiezTyp();

        private void MetodaCombo_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            string m = MetodaCombo.SelectedValue as string ?? "hybryda";
            MetodaOpis.Text = OpisyMetod.TryGetValue(m, out var o) ? o : "";
        }

        private void OdswiezSieci()
        {
            string k = KatalogModeli.Text.Trim();
            StatusNnA.Text = UstawieniaSzkoly.StatusSieci(k, "nn_a.pt", "NN-A");
            StatusNnB.Text = UstawieniaSzkoly.StatusSieci(k, "nn_b.pt", "NN-B");
        }

        private void KatalogModeli_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (StatusNnA != null) OdswiezSieci();
        }

        private void WybierzKatalog_Click(object sender, RoutedEventArgs e)
        {
            var dlg = new Microsoft.Win32.OpenFolderDialog { Title = "Katalog z modelami nn_a.pt / nn_b.pt" };
            if (Directory.Exists(KatalogModeli.Text)) dlg.InitialDirectory = KatalogModeli.Text;
            if (dlg.ShowDialog(this) == true)
                KatalogModeli.Text = dlg.FolderName;
        }

        private void ProfilDomyslne_Click(object sender, RoutedEventArgs e)
        {
            foreach (var pole in _polaProfilu.Values)
            {
                if (pole is ComboBox cb) cb.SelectedIndex = 0;
                else if (pole is TextBox tb) tb.Text = "";
            }
        }

        private void AlgorytmDomyslne_Click(object sender, RoutedEventArgs e)
        {
            foreach (var tb in _polaAlgorytmu.Values) tb.Text = "";
            MetodaCombo.SelectedValue = "hybryda";
        }

        // ------------------------------------------------------------ zapis

        private static bool CzyLiczba(string s, bool calkowita)
        {
            s = s.Trim().Replace(",", ".");
            return calkowita ? int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out _)
                             : double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out _);
        }

        private static JsonNode Liczba(string s)
        {
            s = s.Trim().Replace(",", ".");
            if (int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out int i)) return JsonValue.Create(i);
            return JsonValue.Create(double.Parse(s, CultureInfo.InvariantCulture));
        }

        private void Zapisz_Click(object sender, RoutedEventArgs e)
        {
            var bledy = new List<string>();

            // profil
            var profil = new JsonObject();
            foreach (var (klucz, pole) in _polaProfilu)
            {
                string typ = _typyProfilu[klucz];
                if (pole is ComboBox cb)
                {
                    string tag = (cb.SelectedItem as ComboBoxItem)?.Tag as string ?? "";
                    if (tag != "") profil[klucz] = tag == "true";
                    continue;
                }
                var tb = (TextBox)pole;
                string w = tb.Text.Trim();
                tb.ClearValue(Control.BorderBrushProperty);
                if (w == "") continue;
                bool ok = typ switch
                {
                    "int" or "int?" => CzyLiczba(w, true),
                    "float" => CzyLiczba(w, false),
                    "ints" => w.Replace(";", ",").Split(',').All(x => x.Trim() == "" || CzyLiczba(x, true)),
                    "okno" => System.Text.RegularExpressions.Regex.IsMatch(w, @"^\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}$"),
                    _ => true
                };
                if (!ok)
                {
                    tb.BorderBrush = Brushes.Red;
                    bledy.Add($"Ograniczenia: niepoprawna wartość „{w}” ({klucz})");
                    continue;
                }
                profil[klucz] = typ is "int" or "int?" or "float" ? Liczba(w) : JsonValue.Create(w);
            }

            // algorytm
            var alg = new JsonObject { ["metoda"] = MetodaCombo.SelectedValue as string ?? "hybryda" };
            foreach (var (klucz, tb) in _polaAlgorytmu)
            {
                string w = tb.Text.Trim();
                tb.ClearValue(Control.BorderBrushProperty);
                if (w == "") continue;
                bool calk = klucz is "populacja" or "pokolenia" or "turniej" or "elita" or "kroki_naprawy" or "kandydatow" or "bez_poprawy_stop" or "seed";
                if (!CzyLiczba(w, calk))
                {
                    tb.BorderBrush = Brushes.Red;
                    bledy.Add($"Algorytm: niepoprawna wartość „{w}” ({klucz})");
                    continue;
                }
                alg[klucz] = Liczba(w);
            }
            string katalog = KatalogModeli.Text.Trim();
            var root = Sciezki.KatalogGlowny();
            string domyslnyKatalog = root == null ? "" : Path.Combine(root.FullName, "Backend", "models");
            if (katalog != "" && !string.Equals(katalog, domyslnyKatalog, StringComparison.OrdinalIgnoreCase))
                alg["katalog_modeli"] = katalog;
            else if (domyslnyKatalog != "")
                alg["katalog_modeli"] = domyslnyKatalog;

            // zjazdy
            var zj = new JsonObject();
            if (!CzyLiczba(ZjLiczba.Text, true)) bledy.Add("Zjazdy: liczba zjazdów musi być liczbą całkowitą");
            else zj["Liczba"] = Liczba(ZjLiczba.Text);
            zj["Wariant"] = (ZjWariant.SelectedItem as ComboBoxItem)?.Tag as string ?? "cz-nd";
            zj["PierwszaSobota"] = (ZjPierwsza.SelectedDate ?? new DateTime(2026, 10, 10)).ToString("yyyy-MM-dd");
            if (!CzyLiczba(ZjOdstep.Text, true)) bledy.Add("Zjazdy: odstęp musi być liczbą całkowitą");
            else zj["OdstepTygodni"] = Liczba(ZjOdstep.Text);
            var pominiete = new JsonArray();
            foreach (var d in ZjPominiete.Text.Split(new[] { ',', ';', ' ' }, StringSplitOptions.RemoveEmptyEntries))
            {
                if (DateTime.TryParse(d.Trim(), CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt))
                    pominiete.Add(dt.ToString("yyyy-MM-dd"));
                else
                    bledy.Add($"Zjazdy: niepoprawna data „{d}”");
            }
            zj["Pominiete"] = pominiete;
            if (ZjPierwsza.SelectedDate is DateTime sob && sob.DayOfWeek != DayOfWeek.Saturday)
                bledy.Add("Zjazdy: data pierwszego zjazdu musi być sobotą");

            if (bledy.Count > 0)
            {
                MessageBox.Show(string.Join("\n", bledy), "Popraw ustawienia", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }

            string staryTyp = UstawieniaSzkoly.Typ(_konf);
            var staraKolumny = UstawieniaSzkoly.KolumnyDni(_konf);
            _konf["TypSzkoly"] = WybranyTyp;
            _konf["LiczbaDni"] = int.Parse((string)((ComboBoxItem)LiczbaDniCombo.SelectedItem).Tag);
            _konf["Zjazdy"] = zj;
            _konf["Profil"] = profil;
            _konf["Algorytm"] = alg;
            if (alg["limit_czasu"] != null) _konf["LimitCzasu"] = (int)Math.Round(double.Parse(alg["limit_czasu"]!.ToJsonString(), CultureInfo.InvariantCulture));
            try
            {
                UstawieniaSzkoly.Zapisz(_konf);
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Nie udało się zapisać ustawień:\n{ex.Message}", "Błąd", MessageBoxButton.OK, MessageBoxImage.Error);
                return;
            }
            if (!UstawieniaSzkoly.KolumnyDni(_konf).SequenceEqual(staraKolumny))
                MessageBox.Show("Zmieniły się dni zajęć – sprawdź dostępność nauczycieli w oknie „Nauczyciele”.",
                    "Ustawienia zapisane", MessageBoxButton.OK, MessageBoxImage.Information);
            DialogResult = true;
            Close();
        }

        private void Anuluj_Click(object sender, RoutedEventArgs e)
        {
            DialogResult = false;
            Close();
        }
    }
}
