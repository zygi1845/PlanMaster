using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;
using Frontend.Services;

namespace Frontend.Views
{
    /// <summary>
    /// Okno „Sieć neuronowa”: architektura NN-A/NN-B, parametry treningu RL, dane treningowe
    /// (generator szkolny-kreator albo folder z plikami) i uruchamianie treningu
    /// (python -m silnik.trening) z wykresem postępu. Ustawienia: nn_config.json obok danych aplikacji.
    /// </summary>
    public partial class NetworkWindow : Window
    {
        enum Rodzaj { Tekst, Liczba, Wybor, Tak }

        record Pole(string Sekcja, string Klucz, string Etykieta, string Domyslnie, string Opis, Rodzaj Rodzaj,
                    string[] Opcje = null, string[] Nazwy = null);

        static readonly Pole[] Pola =
        {
            new("siec", "warstwy", "Warstwy ukryte (neurony)", "64, 64", "Liczby neuronów kolejnych warstw, po przecinku, np. 128, 64, 32", Rodzaj.Tekst),
            new("siec", "aktywacja", "Funkcja aktywacji", "relu", "", Rodzaj.Wybor, new[] { "relu", "tanh", "gelu" }, new[] { "ReLU", "tanh", "GELU" }),
            new("siec", "dropout", "Dropout", "0", "0–0,5; losowe wyłączanie neuronów w treningu", Rodzaj.Liczba),
            new("siec", "kontekst", "Kontekst kandydatów", "true", "Sieć widzi też uśrednione cechy wszystkich kandydatów (warstwa jak w DeepSets / GNN)", Rodzaj.Tak),
            new("siec", "prior", "Start od heurystyki", "8", "Początkowa waga heurystyki zachłannej; 0 = sieć startuje od zera (uczy się dłużej)", Rodzaj.Liczba),

            new("trening", "sieci", "Trenowane sieci", "obie", "", Rodzaj.Wybor, new[] { "obie", "nn_a", "nn_b" }, new[] { "NN-A i NN-B", "tylko NN-A", "tylko NN-B" }),
            new("trening", "epoki", "Epoki", "30", "Po każdej epoce: aktualizacja sieci, walidacja, zapis najlepszego modelu", Rodzaj.Liczba),
            new("trening", "epizody", "Epizody na epokę", "8", "Ile planów (NN-A) / serii poprawek (NN-B) na jedną aktualizację", Rodzaj.Liczba),
            new("trening", "lr", "Współczynnik uczenia", "0,001", "Adam", Rodzaj.Liczba),
            new("trening", "gamma", "Dyskonto (gamma)", "1", "1 = cała przyszła kara się liczy (suma nagród = funkcja oceny)", Rodzaj.Liczba),
            new("trening", "entropia", "Premia za entropię", "0,01", "Większa = więcej eksploracji", Rodzaj.Liczba),
            new("trening", "temperatura", "Temperatura eksploracji", "1", "Losowanie ruchów w treningu: softmax(ocena / temperatura)", Rodzaj.Liczba),
            new("trening", "kroki_nn_b", "Kroki NN-B na epizod", "300", "Ile prób przesunięcia zajęć w jednym epizodzie NN-B", Rodzaj.Liczba),
            new("trening", "polerowanie_s", "Dopracowanie planów dla NN-B [s]", "4", "Ile sekund plany treningowe NN-B są wcześniej poprawiane, żeby sieć uczyła się też na dopracowanych planach (0 = tylko surowe)", Rodzaj.Liczba),
            new("trening", "kandydatow", "Kandydatów na miejsce", "24", "Ile terminów ocenia sieć przy jednym wyborze", Rodzaj.Liczba),
            new("trening", "urzadzenie", "Urządzenie", "auto", "", Rodzaj.Wybor, new[] { "auto", "cpu", "cuda" }, new[] { "automatycznie", "procesor (CPU)", "karta graficzna (CUDA)" }),
            new("trening", "seed", "Ziarno losowania", "0", "Ta sama liczba = powtarzalny trening", Rodzaj.Liczba),
            new("trening", "limit_minut", "Limit czasu [min]", "60", "Trening kończy się po epokach albo po tym czasie (jedna epoka z ustawieniami domyślnymi to ok. 1 min)", Rodzaj.Liczba),
            new("trening", "kontynuuj", "Kontynuuj poprzedni trening", "false", "Startuj od ostatnich wag (ta sama architektura)", Rodzaj.Tak),

            new("dane", "liczba_instancji", "Instancje treningowe", "24", "Ile szkół wygenerować do treningu", Rodzaj.Liczba),
            new("dane", "walidacja", "Instancje walidacyjne", "4", "Osobne szkoły do oceny postępu (nie biorą udziału w treningu)", Rodzaj.Liczba),
            new("dane", "trudnosc_od", "Trudność od", "0,2", "0–1; pierwsze instancje (curriculum)", Rodzaj.Liczba),
            new("dane", "trudnosc_do", "Trudność do", "0,7", "0–1; ostatnie instancje", Rodzaj.Liczba),
            new("dane", "oddzialy_od", "Oddziały od", "4", "Szkoły: liczba oddziałów (losowana z zakresu)", Rodzaj.Liczba),
            new("dane", "oddzialy_do", "Oddziały do", "12", "", Rodzaj.Liczba),
            new("dane", "kierunki", "Kierunki (studia)", "1", "Uczelnia / studia zaoczne: liczba kierunków", Rodzaj.Liczba),
        };

        static readonly (string Klucz, string Nazwa)[] Typy =
        {
            ("sp", "Szkoła podstawowa"), ("lo", "Liceum"), ("technikum", "Technikum"),
            ("uczelnia", "Studia stacjonarne"), ("zaoczne", "Studia zaoczne"),
        };

        static string SciezkaKonfiguracji => System.IO.Path.Combine(Sciezki.KatalogDanych(), "nn_config.json");

        private readonly Dictionary<string, FrameworkElement> _pola = new();
        private readonly Dictionary<string, CheckBox> _typy = new();
        private readonly List<JsonObject> _historia = new();
        private Process _proces;
        private bool _trwa;

        public NetworkWindow()
        {
            InitializeComponent();
            ZbudujPola(GridSiec, "siec");
            ZbudujPola(GridTrening, "trening");
            ZbudujPola(GridDane, "dane");
            foreach (var (k, n) in Typy)
            {
                var cb = new CheckBox { Content = n, Margin = new Thickness(0, 2, 14, 2) };
                _typy[k] = cb;
                TypyPanel.Children.Add(cb);
            }
            Wczytaj();
            WczytajHistorie();
        }

        // ------------------------------------------------------------------ pola
        private void ZbudujPola(Grid grid, string sekcja)
        {
            foreach (var p in Pola.Where(x => x.Sekcja == sekcja))
            {
                int r = grid.RowDefinitions.Count;
                grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
                var et = new TextBlock { Text = p.Etykieta + ":", VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0) };
                Grid.SetRow(et, r);
                grid.Children.Add(et);
                FrameworkElement pole;
                switch (p.Rodzaj)
                {
                    case Rodzaj.Wybor:
                        var cb = new ComboBox();
                        for (int i = 0; i < p.Opcje.Length; i++)
                            cb.Items.Add(new ComboBoxItem { Content = p.Nazwy[i], Tag = p.Opcje[i] });
                        pole = cb;
                        break;
                    case Rodzaj.Tak:
                        pole = new CheckBox { VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 6, 0, 6) };
                        break;
                    default:
                        pole = new TextBox();
                        break;
                }
                System.Windows.Automation.AutomationProperties.SetName(pole, p.Etykieta);
                Grid.SetRow(pole, r);
                Grid.SetColumn(pole, 1);
                if (p.Rodzaj == Rodzaj.Wybor) Grid.SetColumnSpan(pole, 2);
                grid.Children.Add(pole);
                if (!string.IsNullOrEmpty(p.Opis))
                {
                    pole.ToolTip = p.Opis;
                    if (p.Rodzaj != Rodzaj.Wybor)
                    {
                        var op = new TextBlock { Text = p.Opis, FontSize = 11, Foreground = new SolidColorBrush(Color.FromRgb(0x2C, 0x3E, 0x50)),
                                                 TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(8, 0, 0, 0) };
                        Grid.SetRow(op, r);
                        Grid.SetColumn(op, 2);
                        grid.Children.Add(op);
                    }
                }
                _pola[$"{p.Sekcja}.{p.Klucz}"] = pole;
            }
        }

        private void UstawPole(Pole p, string wartosc)
        {
            var pole = _pola[$"{p.Sekcja}.{p.Klucz}"];
            switch (pole)
            {
                case ComboBox cb:
                    cb.SelectedItem = cb.Items.Cast<ComboBoxItem>().FirstOrDefault(i => (string)i.Tag == wartosc)
                                      ?? cb.Items.Cast<ComboBoxItem>().First(i => (string)i.Tag == p.Domyslnie);
                    break;
                case CheckBox ch:
                    ch.IsChecked = wartosc?.ToLowerInvariant() == "true";
                    break;
                case TextBox tb:
                    tb.Text = p.Rodzaj == Rodzaj.Liczba ? (wartosc ?? "").Replace(".", ",") : wartosc;
                    break;
            }
        }

        private static string Tekst(JsonNode n)
        {
            if (n == null) return null;
            if (n is JsonArray a) return string.Join(", ", a.Select(x => x?.ToString()));
            return n.ToString();
        }

        // ------------------------------------------------------------------ wczytywanie / zapis
        private void Wczytaj()
        {
            JsonObject konf = new();
            try
            {
                if (File.Exists(SciezkaKonfiguracji))
                    konf = JsonNode.Parse(File.ReadAllText(SciezkaKonfiguracji)) as JsonObject ?? new JsonObject();
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Nie udało się odczytać nn_config.json:\n{ex.Message}\nUżyto ustawień domyślnych.",
                    "Sieć neuronowa", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
            foreach (var p in Pola)
                UstawPole(p, Tekst(konf[p.Sekcja]?[p.Klucz]) ?? p.Domyslnie);
            var typy = (konf["dane"]?["typy"] as JsonArray)?.Select(x => x?.ToString()).ToHashSet()
                       ?? new HashSet<string> { UstawieniaSzkoly.Typ(UstawieniaSzkoly.Wczytaj()) };
            foreach (var (k, cb) in _typy) cb.IsChecked = typy.Contains(k);
            bool folder = konf["dane"]?["zrodlo"]?.ToString() == "folder";
            ZrodloFolder.IsChecked = folder;
            ZrodloGenerator.IsChecked = !folder;
            FolderDanych.Text = konf["dane"]?["folder"]?.ToString() ?? "";
            string katalog = konf["katalog_modeli"]?.ToString();
            KatalogModeli.Text = string.IsNullOrWhiteSpace(katalog) ? UstawieniaSzkoly.KatalogModeli(UstawieniaSzkoly.Wczytaj()) : katalog;
            Zrodlo_Changed(null, null);
        }

        /// <summary>Zbiera ustawienia z pól; null i komunikat, gdy coś jest niepoprawne.</summary>
        private JsonObject Zbierz(out string bledy)
        {
            var konf = new JsonObject { ["siec"] = new JsonObject(), ["trening"] = new JsonObject(), ["dane"] = new JsonObject() };
            var lista = new List<string>();
            foreach (var p in Pola)
            {
                var pole = _pola[$"{p.Sekcja}.{p.Klucz}"];
                var sek = (JsonObject)konf[p.Sekcja];
                switch (pole)
                {
                    case ComboBox cb:
                        sek[p.Klucz] = (string)((ComboBoxItem)cb.SelectedItem)?.Tag ?? p.Domyslnie;
                        break;
                    case CheckBox ch:
                        sek[p.Klucz] = ch.IsChecked == true;
                        break;
                    case TextBox tb when p.Klucz == "warstwy":
                        var warstwy = new JsonArray();
                        foreach (var cz in tb.Text.Split(new[] { ',', ';', ' ' }, StringSplitOptions.RemoveEmptyEntries))
                        {
                            if (int.TryParse(cz, out int n) && n > 0 && n <= 4096) warstwy.Add(n);
                            else lista.Add($"{p.Etykieta}: „{cz}” nie jest liczbą neuronów (1–4096)");
                        }
                        if (warstwy.Count == 0) lista.Add($"{p.Etykieta}: podaj co najmniej jedną warstwę");
                        sek[p.Klucz] = warstwy;
                        break;
                    case TextBox tb:
                        string w = tb.Text.Trim().Replace(",", ".");
                        if (w == "") w = p.Domyslnie.Replace(",", ".");
                        if (!double.TryParse(w, NumberStyles.Float, CultureInfo.InvariantCulture, out double v) || v < 0)
                        {
                            lista.Add($"{p.Etykieta}: niepoprawna wartość „{tb.Text}”");
                            break;
                        }
                        if (w.Contains('.')) sek[p.Klucz] = v;
                        else sek[p.Klucz] = (long)v;
                        break;
                }
            }
            var typy = new JsonArray();
            foreach (var (k, cb) in _typy) if (cb.IsChecked == true) typy.Add(k);
            var dane = (JsonObject)konf["dane"];
            dane["typy"] = typy;
            dane["zrodlo"] = ZrodloFolder.IsChecked == true ? "folder" : "generator";
            dane["folder"] = FolderDanych.Text.Trim();
            if (ZrodloFolder.IsChecked != true && typy.Count == 0) lista.Add("Zaznacz co najmniej jeden typ szkoły do treningu.");
            if (ZrodloFolder.IsChecked == true && !Directory.Exists(FolderDanych.Text.Trim())) lista.Add("Wybierz istniejący folder z danymi.");
            if (string.IsNullOrWhiteSpace(KatalogModeli.Text)) lista.Add("Podaj katalog modeli.");
            konf["katalog_modeli"] = KatalogModeli.Text.Trim();
            bledy = string.Join("\n", lista);
            return lista.Count == 0 ? konf : null;
        }

        private bool Zapisz(bool pokazBledy, out JsonObject konf)
        {
            konf = Zbierz(out string bledy);
            if (konf == null)
            {
                if (pokazBledy) MessageBox.Show(bledy, "Popraw ustawienia", MessageBoxButton.OK, MessageBoxImage.Warning);
                return false;
            }
            var opcje = new JsonSerializerOptions { WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
            File.WriteAllText(SciezkaKonfiguracji, konf.ToJsonString(opcje));
            // generowanie planu korzysta z tego samego katalogu modeli
            var szkola = UstawieniaSzkoly.Wczytaj();
            if (szkola["Algorytm"] is not JsonObject alg) { alg = new JsonObject(); szkola["Algorytm"] = alg; }
            alg["katalog_modeli"] = KatalogModeli.Text.Trim();
            UstawieniaSzkoly.Zapisz(szkola);
            return true;
        }

        // ------------------------------------------------------------------ status modeli i wykres
        private void OdswiezStatus()
        {
            string k = KatalogModeli.Text.Trim();
            var sb = new StringBuilder();
            sb.AppendLine(UstawieniaSzkoly.StatusSieci(k, "nn_a.pt", "NN-A"));
            sb.Append(UstawieniaSzkoly.StatusSieci(k, "nn_b.pt", "NN-B"));
            try
            {
                string meta = System.IO.Path.Combine(k, "nn_meta.json");
                if (File.Exists(meta) && JsonNode.Parse(File.ReadAllText(meta)) is JsonObject m)
                {
                    sb.AppendLine();
                    sb.Append($"Ostatni trening: {m["zakonczono"]}, epok {m["epok_wykonanych"]}, {m["czas_s"]} s, " +
                              $"sieć {Tekst(m["siec"]?["warstwy"])} ({m["siec"]?["aktywacja"]}), parametrów {m["parametrow"]}");
                    if (m["najlepsza_walidacja"] is JsonObject w && w.Count > 0)
                        sb.Append("; najlepsza walidacja: " + string.Join(", ", w.Select(x => $"{x.Key.ToUpper().Replace('_', '-')} {x.Value}%")));
                }
            }
            catch { }
            StatusModeli.Text = sb.ToString();
        }

        private void WczytajHistorie()
        {
            _historia.Clear();
            try
            {
                string plik = System.IO.Path.Combine(KatalogModeli.Text.Trim(), "nn_historia.csv");
                if (File.Exists(plik))
                {
                    var linie = File.ReadAllLines(plik);
                    var nag = linie[0].Split(',');
                    foreach (var l in linie.Skip(1))
                    {
                        var w = l.Split(',');
                        var o = new JsonObject();
                        for (int i = 0; i < nag.Length && i < w.Length; i++)
                            if (double.TryParse(w[i], NumberStyles.Float, CultureInfo.InvariantCulture, out double v))
                                o[nag[i]] = v;
                        _historia.Add(o);
                    }
                }
            }
            catch { }
            RysujWykres();
        }

        private void RysujWykres()
        {
            Wykres.Children.Clear();
            double W = Wykres.ActualWidth, H = Wykres.ActualHeight;
            if (W < 20 || H < 20) return;
            var serie = new[] { ("nn_a_walidacja", Color.FromRgb(0x2E, 0x86, 0xC1)), ("nn_b_walidacja", Color.FromRgb(0xE6, 0x7E, 0x22)) };
            var wartosci = _historia.SelectMany(h => serie.Select(s => h[s.Item1]).Where(v => v != null).Select(v => v.GetValue<double>())).ToList();
            if (wartosci.Count == 0)
            {
                var t = new TextBlock { Text = "Brak danych – uruchom trening.", Foreground = Brushes.Gray };
                Canvas.SetLeft(t, 10); Canvas.SetTop(t, H / 2 - 10);
                Wykres.Children.Add(t);
                return;
            }
            double lewy = 44, dol = 18;
            double min = Math.Min(0, wartosci.Min()), max = Math.Max(0, wartosci.Max());
            if (max - min < 1e-6) { max += 1; min -= 1; }
            double zap = (max - min) * 0.08; min -= zap; max += zap;
            int n = Math.Max(2, _historia.Count);
            double X(int i) => lewy + (W - lewy - 8) * i / (n - 1.0);
            double Y(double v) => (H - dol) * (1 - (v - min) / (max - min));

            foreach (double v in new[] { min + zap, 0.0, max - zap }.Distinct())
            {
                var l = new Line { X1 = lewy, X2 = W - 4, Y1 = Y(v), Y2 = Y(v), Stroke = v == 0 ? Brushes.Gray : Brushes.LightGray,
                                   StrokeThickness = 1, StrokeDashArray = v == 0 ? null : new DoubleCollection { 3, 3 } };
                Wykres.Children.Add(l);
                var t = new TextBlock { Text = v.ToString("0.#", CultureInfo.CurrentCulture), FontSize = 10, Foreground = Brushes.DimGray };
                Canvas.SetLeft(t, 2); Canvas.SetTop(t, Y(v) - 7);
                Wykres.Children.Add(t);
            }
            var os = new TextBlock { Text = $"epoka 1–{_historia.Count}", FontSize = 10, Foreground = Brushes.DimGray };
            Canvas.SetLeft(os, W - 90); Canvas.SetTop(os, H - dol + 2);
            Wykres.Children.Add(os);

            foreach (var (klucz, kolor) in serie)
            {
                var pl = new Polyline { Stroke = new SolidColorBrush(kolor), StrokeThickness = 2 };
                for (int i = 0; i < _historia.Count; i++)
                    if (_historia[i][klucz] is JsonNode v)
                        pl.Points.Add(new Point(X(i), Y(v.GetValue<double>())));
                if (pl.Points.Count == 1)
                {
                    var p = pl.Points[0];
                    var e = new Ellipse { Width = 6, Height = 6, Fill = pl.Stroke };
                    Canvas.SetLeft(e, p.X - 3); Canvas.SetTop(e, p.Y - 3);
                    Wykres.Children.Add(e);
                }
                Wykres.Children.Add(pl);
            }
        }

        private void Wykres_SizeChanged(object sender, SizeChangedEventArgs e) => RysujWykres();

        // ------------------------------------------------------------------ trening
        private void Loguj(string linia)
        {
            LogBox.AppendText(linia + Environment.NewLine);
            if (LogBox.LineCount > 3000) LogBox.Text = LogBox.Text[^150_000..];
            LogBox.ScrollToEnd();
        }

        private void UstawTrwa(bool trwa)
        {
            _trwa = trwa;
            TrenujBtn.IsEnabled = !trwa;
            StopBtn.IsEnabled = trwa;
            DomyslneBtn.IsEnabled = !trwa;
            ZapiszBtn.IsEnabled = !trwa;
            PanelUstawien.IsEnabled = !trwa;
        }

        private void Trenuj_Click(object sender, RoutedEventArgs e)
        {
            if (_trwa || !Zapisz(true, out var konf)) return;
            var root = Sciezki.KatalogGlowny();
            if (root == null)
            {
                MessageBox.Show("Nie znaleziono katalogu projektu (z plikiem Inzynierka.sln).", "Sieć neuronowa", MessageBoxButton.OK, MessageBoxImage.Error);
                return;
            }
            Directory.CreateDirectory(KatalogModeli.Text.Trim());
            if (konf["trening"]?["kontynuuj"]?.GetValue<bool>() != true)
                _historia.Clear();
            RysujWykres();
            LogBox.Clear();
            Postep.Value = 0;
            Postep.IsIndeterminate = true;
            StatusTreningu.Text = "Przygotowanie danych treningowych...";
            UstawTrwa(true);

            var si = new ProcessStartInfo
            {
                FileName = "python",
                Arguments = $"-m silnik.trening --konfiguracja \"{SciezkaKonfiguracji}\"",
                WorkingDirectory = System.IO.Path.Combine(root.FullName, "Backend"),
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            si.Environment["PYTHONIOENCODING"] = "utf-8";
            var bledy = new StringBuilder();
            try
            {
                _proces = new Process { StartInfo = si, EnableRaisingEvents = true };
                _proces.OutputDataReceived += (s, a) => { if (a.Data != null) Dispatcher.BeginInvoke(() => Linia(a.Data)); };
                _proces.ErrorDataReceived += (s, a) =>
                {
                    if (a.Data == null) return;
                    lock (bledy) bledy.AppendLine(a.Data);
                    Dispatcher.BeginInvoke(() => Loguj(a.Data));
                };
                _proces.Exited += (s, a) => Dispatcher.BeginInvoke(() => Zakonczono(_proces?.ExitCode ?? -1, bledy.ToString()));
                _proces.Start();
                _proces.BeginOutputReadLine();
                _proces.BeginErrorReadLine();
            }
            catch (Exception ex)
            {
                UstawTrwa(false);
                Postep.IsIndeterminate = false;
                StatusTreningu.Text = "Nie udało się uruchomić treningu.";
                MessageBox.Show($"Nie udało się uruchomić Pythona:\n{ex.Message}\n\nPotrzebny Python 3.10+ z PyTorch i pakietem szkolny-kreator.",
                    "Sieć neuronowa", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void Linia(string linia)
        {
            if (!linia.StartsWith("POSTEP "))
            {
                Loguj(linia);
                return;
            }
            try
            {
                if (JsonNode.Parse(linia[7..]) is not JsonObject o) return;
                string etap = o["etap"]?.ToString();
                if (etap == "dane" || etap == "walidacja")
                    StatusTreningu.Text = o["opis"]?.ToString() + "...";
                else if (etap == "epoka")
                {
                    int ep = o["epoka"].GetValue<int>(), epok = o["epok"].GetValue<int>();
                    Postep.IsIndeterminate = false;
                    Postep.Value = (double)ep / Math.Max(1, epok);
                    var w = new JsonObject { ["epoka"] = ep };
                    foreach (var k in new[] { "nn_a_walidacja", "nn_b_walidacja" })
                        if (o[k] != null) w[k] = o[k].GetValue<double>();
                    _historia.Add(w);
                    RysujWykres();
                    string opis = string.Join(", ", new[] { ("nn_a_walidacja", "NN-A"), ("nn_b_walidacja", "NN-B") }
                        .Where(x => o[x.Item1] != null).Select(x => $"{x.Item2} {o[x.Item1].GetValue<double>():+0.00;-0.00}%"));
                    StatusTreningu.Text = $"Epoka {ep} z {epok} ({o["czas"]} s): {opis} względem metody bez sieci";
                }
            }
            catch { Loguj(linia); }
        }

        private void Zakonczono(int kod, string bledy)
        {
            if (_proces == null) return;
            _proces.Dispose();
            _proces = null;
            UstawTrwa(false);
            Postep.IsIndeterminate = false;
            OdswiezStatus();
            if (kod == 0)
            {
                Postep.Value = 1;
                StatusTreningu.Text = "Trening zakończony. Modele zapisane – generowanie planu użyje ich automatycznie.";
            }
            else
            {
                StatusTreningu.Text = $"Trening przerwany błędem (kod {kod}).";
                var linie = bledy.Split('\n').Where(l => l.Trim() != "").ToList();
                MessageBox.Show("Trening zakończył się błędem:\n\n" + string.Join("\n", linie.Skip(Math.Max(0, linie.Count - 8))),
                    "Sieć neuronowa", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void Stop_Click(object sender, RoutedEventArgs e)
        {
            if (!_trwa) return;
            try
            {
                File.WriteAllText(System.IO.Path.Combine(KatalogModeli.Text.Trim(), "STOP"), "stop");
                StatusTreningu.Text = "Zatrzymywanie po bieżącym epizodzie (modele zostaną zapisane)...";
                StopBtn.IsEnabled = false;
            }
            catch (Exception ex)
            {
                MessageBox.Show(ex.Message, "Sieć neuronowa", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        // ------------------------------------------------------------------ pozostałe przyciski
        private void Zrodlo_Changed(object sender, RoutedEventArgs e)
        {
            if (PanelGenerator == null || PanelFolder == null) return;
            bool folder = ZrodloFolder.IsChecked == true;
            PanelGenerator.Visibility = folder ? Visibility.Collapsed : Visibility.Visible;
            PanelFolder.Visibility = folder ? Visibility.Visible : Visibility.Collapsed;
        }

        private void KatalogModeli_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (!IsLoaded) { Loaded += (s, a) => { OdswiezStatus(); WczytajHistorie(); }; return; }
            OdswiezStatus();
            if (!_trwa) WczytajHistorie();
        }

        private void WybierzKatalog_Click(object sender, RoutedEventArgs e)
        {
            var dlg = new Microsoft.Win32.OpenFolderDialog { Title = "Katalog na modele nn_a.pt / nn_b.pt" };
            if (Directory.Exists(KatalogModeli.Text)) dlg.InitialDirectory = KatalogModeli.Text;
            if (dlg.ShowDialog(this) == true) KatalogModeli.Text = dlg.FolderName;
        }

        private void WybierzFolder_Click(object sender, RoutedEventArgs e)
        {
            var dlg = new Microsoft.Win32.OpenFolderDialog { Title = "Folder z plikami JSON (szkolny-kreator)" };
            if (Directory.Exists(FolderDanych.Text)) dlg.InitialDirectory = FolderDanych.Text;
            if (dlg.ShowDialog(this) == true) FolderDanych.Text = dlg.FolderName;
        }

        private void Domyslne_Click(object sender, RoutedEventArgs e)
        {
            foreach (var p in Pola) UstawPole(p, p.Domyslnie);
            string typ = UstawieniaSzkoly.Typ(UstawieniaSzkoly.Wczytaj());
            foreach (var (k, cb) in _typy) cb.IsChecked = k == typ;
            ZrodloGenerator.IsChecked = true;
        }

        private void Zapisz_Click(object sender, RoutedEventArgs e)
        {
            if (Zapisz(true, out _))
                StatusTreningu.Text = "Ustawienia zapisane (nn_config.json).";
        }

        private void Zamknij_Click(object sender, RoutedEventArgs e) => Close();

        private void Window_Closing(object sender, CancelEventArgs e)
        {
            if (!_trwa) return;
            var odp = MessageBox.Show("Trening trwa. Przerwać go teraz? (Najlepszy dotąd model jest już zapisany.)",
                "Sieć neuronowa", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (odp != MessageBoxResult.Yes) { e.Cancel = true; return; }
            try { _proces?.Kill(true); } catch { }
            _proces = null;
        }
    }
}
