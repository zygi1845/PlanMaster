using Frontend.Models;
using System.Windows;
using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Windows.Input;
using System.Diagnostics;
using System.IO;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using Frontend.Services;

namespace Frontend.ViewModels
{
    public class GenerationViewModel : INotifyPropertyChanged
    {
        private readonly GenerationModel _model = new GenerationModel();
        private bool _isGenerating = false;

        public int TeacherCount => _model.TeacherCount;
        public int RoomCount => _model.RoomCount;
        public int ClassCount => _model.ClassCount;
        public int ClassTypeCount => _model.ClassTypeCount;

        public bool IsNotGenerating => !_isGenerating;

        public bool IsGenerating
        {
            get => _isGenerating;
            set
            {
                _isGenerating = value;
                OnPropertyChanged();
                OnPropertyChanged(nameof(IsNotGenerating));
            }
        }

        // Statyczne komendy RoutedUICommand
        public static RoutedUICommand GenerateCommand { get; } = 
            new RoutedUICommand("Generuj plan", "GenerateCommand", typeof(GenerationViewModel));
        
        public static RoutedUICommand NavigateCommand { get; } = 
            new RoutedUICommand("Nawiguj", "NavigateCommand", typeof(GenerationViewModel));

        public GenerationViewModel()
        {
            try
            {
                Debug.WriteLine("GenerationViewModel: Konstruktor START");
                _model.LoadData();
                LoadSchoolConfig();
                Debug.WriteLine($"GenerationViewModel: LoadData OK - Teachers={TeacherCount}, Rooms={RoomCount}");
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w GenerationViewModel konstruktor: {ex.Message}");
                Debug.WriteLine($"Stack: {ex.StackTrace}");
                
                // NIE crashuj - pokaż komunikat i ustaw domyślne wartości
                MessageBox.Show(
                    $"⚠️ Błąd wczytywania danych:\n\n{ex.Message}\n\n" +
                    $"Upewnij się że pliki JSON istnieją:\n" +
                    $"- teachers.json\n" +
                    $"- rooms.json\n" +
                    $"- class.json",
                    "Ostrzeżenie - Brak danych",
                    MessageBoxButton.OK,
                    MessageBoxImage.Warning);
            }
        }

        // ---------------- typ szkoły i źródło danych ----------------

        public class SchoolTypeOption
        {
            public string Key { get; set; }
            public string Name { get; set; }
            public string Description { get; set; }
        }

        public List<SchoolTypeOption> SchoolTypes { get; } = new List<SchoolTypeOption>
        {
            new SchoolTypeOption { Key = "sp", Name = "Szkoła podstawowa", Description = "max 8 lekcji dziennie (klasy sportowe 10), bez okienek dla uczniów" },
            new SchoolTypeOption { Key = "lo", Name = "Liceum", Description = "max 8 lekcji dziennie (klasy sportowe 10), grupy językowe, WF, informatyka" },
            new SchoolTypeOption { Key = "technikum", Name = "Technikum", Description = "do 10 lekcji dziennie, zajęcia praktyczne w blokach 2–3 h, grupy do 16 osób" },
            new SchoolTypeOption { Key = "uczelnia", Name = "Studia stacjonarne", Description = "zajęcia W/C/L/P w blokach 2×45 min, tydzień A/B, pensum roczne" },
            new SchoolTypeOption { Key = "zaoczne", Name = "Studia zaoczne", Description = "zjazdy czw–nd, czw/pt 16:00–20:50, niedziela do 13:15" },
        };

        private string _selectedSchoolType = "lo";
        public string SelectedSchoolType
        {
            get => _selectedSchoolType;
            set
            {
                _selectedSchoolType = value ?? "lo";
                OnPropertyChanged();
                OnPropertyChanged(nameof(SchoolTypeDescription));
                SaveSchoolConfig();
            }
        }

        public string SchoolTypeDescription =>
            SchoolTypes.Find(t => t.Key == _selectedSchoolType)?.Description ?? "";

        private int _timeLimit = 120;
        public int TimeLimit
        {
            get => _timeLimit;
            set { _timeLimit = Math.Max(10, value); OnPropertyChanged(); SaveSchoolConfig(); }
        }

        private string _importFile;
        /// <summary>Plik z danymi w formacie szkolny-kreator (ScheduleRequest). Pusty = dane z okienek aplikacji.</summary>
        public string ImportFile
        {
            get => _importFile;
            set
            {
                _importFile = value;
                OnPropertyChanged();
                OnPropertyChanged(nameof(DataSourceDescription));
            }
        }

        public string DataSourceDescription => string.IsNullOrEmpty(_importFile)
            ? "Źródło danych: dane wprowadzone w aplikacji"
            : $"Źródło danych: {Path.GetFileName(_importFile)}";

        // ---------------- metoda (AG / NN-A / hybryda) i log ----------------

        public List<KeyValuePair<string, string>> Methods { get; } = Frontend.Views.SettingsWindow.Metody;

        private string _selectedMethod = "hybryda";
        public string SelectedMethod
        {
            get => _selectedMethod;
            set
            {
                _selectedMethod = value ?? "hybryda";
                OnPropertyChanged();
                SaveSchoolConfig();
            }
        }

        private string _networkStatus = "";
        public string NetworkStatus
        {
            get => _networkStatus;
            set { _networkStatus = value; OnPropertyChanged(); }
        }

        private readonly StringBuilder _log = new StringBuilder();
        public string EngineLog
        {
            get { lock (_log) return _log.ToString(); }
        }

        private void AppendLog(string line)
        {
            lock (_log)
            {
                _log.AppendLine(line);
                if (_log.Length > 200_000) _log.Remove(0, _log.Length - 150_000);
            }
            OnPropertyChanged(nameof(EngineLog));
        }

        /// <summary>Wczytuje school_config.json ponownie (np. po zamknięciu okna Ustawienia).</summary>
        public void ReloadSchoolConfig()
        {
            _loading = true;
            LoadSchoolConfig();
            _loading = false;
            OnPropertyChanged(nameof(SelectedSchoolType));
            OnPropertyChanged(nameof(SchoolTypeDescription));
            OnPropertyChanged(nameof(TimeLimit));
            OnPropertyChanged(nameof(SelectedMethod));
        }

        private bool _loading;

        private void LoadSchoolConfig()
        {
            try
            {
                var konf = UstawieniaSzkoly.Wczytaj();
                string t = UstawieniaSzkoly.Typ(konf);
                if (SchoolTypes.Exists(x => x.Key == t))
                    _selectedSchoolType = t;
                if (int.TryParse(konf["LimitCzasu"]?.ToString(), out int l))
                    _timeLimit = Math.Max(10, l);
                string m = UstawieniaSzkoly.Algorytm(konf, "metoda", "hybryda");
                if (Methods.Exists(x => x.Key == m))
                    _selectedMethod = m;
                string katalog = UstawieniaSzkoly.KatalogModeli(konf);
                NetworkStatus = UstawieniaSzkoly.StatusSieci(katalog, "nn_a.pt", "NN-A") + Environment.NewLine +
                                UstawieniaSzkoly.StatusSieci(katalog, "nn_b.pt", "NN-B");
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"Błąd school_config.json: {ex.Message}");
            }
        }

        private void SaveSchoolConfig()
        {
            if (_loading) return;
            try
            {
                var konf = UstawieniaSzkoly.Wczytaj();
                konf["TypSzkoly"] = _selectedSchoolType;
                konf["LimitCzasu"] = _timeLimit;
                if (konf["Algorytm"] is not System.Text.Json.Nodes.JsonObject alg)
                {
                    alg = new System.Text.Json.Nodes.JsonObject();
                    konf["Algorytm"] = alg;
                }
                alg["metoda"] = _selectedMethod;
                alg["limit_czasu"] = _timeLimit;
                UstawieniaSzkoly.Zapisz(konf);
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"Nie udało się zapisać school_config.json: {ex.Message}");
            }
        }

        // ---------------- generowanie ----------------

        /// <summary>Uruchamia silnik (Backend/silnik) w tle; callback dostaje wynik w wątku roboczym.</summary>
        public void GenerateTimetable(Action<bool, string> callback)
        {
            if (IsGenerating) return;
            IsGenerating = true;
            SaveSchoolConfig();
            lock (_log) _log.Clear();
            OnPropertyChanged(nameof(EngineLog));
            string typ = _selectedSchoolType;
            string import = _importFile;
            int limit = _timeLimit;
            Task.Run(() =>
            {
                try
                {
                    RunEngine(typ, import, limit, callback);
                }
                catch (Exception ex)
                {
                    callback(false, $"Błąd uruchamiania algorytmu:\n{ex.Message}\n\nUpewnij się, że Python 3.10+ jest zainstalowany.");
                }
                finally
                {
                    IsGenerating = false;
                }
            });
        }

        private void RunEngine(string typ, string import, int limit, Action<bool, string> callback)
        {
            var root = Sciezki.KatalogGlowny();
            if (root == null)
            {
                callback(false, "Nie znaleziono katalogu projektu (z plikiem Inzynierka.sln).");
                return;
            }
            string backend = Path.Combine(root.FullName, "Backend");
            string plansPath = Sciezki.KatalogPlanow();
            string input = string.IsNullOrEmpty(import) ? Sciezki.KatalogDanych() : import;

            var output = new StringBuilder();
            var startInfo = new ProcessStartInfo
            {
                FileName = "python",
                Arguments = $"-m silnik --wejscie \"{input}\" --typ {typ} --wyjscie \"{plansPath}\" --czas {limit}" +
                            $" --metoda {_selectedMethod} --konfiguracja \"{UstawieniaSzkoly.Sciezka}\"",
                WorkingDirectory = backend,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            startInfo.Environment["PYTHONIOENCODING"] = "utf-8";
            startInfo.StandardOutputEncoding = Encoding.UTF8;
            startInfo.StandardErrorEncoding = Encoding.UTF8;
            Debug.WriteLine($"python {startInfo.Arguments} (w {backend})");

            using var process = new Process { StartInfo = startInfo };
            process.OutputDataReceived += (s, e) => { if (e.Data != null) { lock (output) output.AppendLine(e.Data); AppendLog(e.Data); } };
            process.ErrorDataReceived += (s, e) => { if (e.Data != null) { lock (output) output.AppendLine(e.Data); AppendLog(e.Data); } };
            AppendLog($"Start: {UkladPlanu.NazwaTypu(typ)}, metoda: {Methods.Find(x => x.Key == _selectedMethod).Value}, limit {limit} s");
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();

            if (!process.WaitForExit((limit + 120) * 1000))
            {
                process.Kill(true);
                callback(false, $"Generowanie przekroczyło limit czasu ({limit + 120} s).");
                return;
            }
            process.WaitForExit();

            string log;
            lock (output) log = output.ToString();
            string tail = string.Join("\n", log.Split('\n').Where(l => l.StartsWith("Naruszenia") || l.StartsWith("Kara") || l.StartsWith("Ostrzeżenie")).Take(8));
            bool filesOk = File.Exists(Path.Combine(plansPath, "class_schedules.json"));

            if (process.ExitCode == 0 && filesOk)
                callback(true, $"Plan wygenerowany pomyślnie ({UkladPlanu.NazwaTypu(typ)}).\n\n{tail}");
            else if (process.ExitCode == 2 && filesOk)
                callback(true, $"Plan wygenerowany, ale zostały naruszenia ograniczeń twardych – zobacz zakładkę Błędy.\n\n{tail}");
            else
            {
                var lines = log.Split('\n');
                string last = string.Join("\n", lines.Skip(Math.Max(0, lines.Length - 15)));
                callback(false, $"Algorytm zakończył się błędem (kod {process.ExitCode}).\n\n{last}");
            }
        }

        public void Navigate(string destination)
        {
            MessageBox.Show($"Nawigacja do: {destination}");
        }

        public event PropertyChangedEventHandler PropertyChanged;
        protected void OnPropertyChanged([CallerMemberName] string propertyName = null)
        {
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));
        }
    }
}