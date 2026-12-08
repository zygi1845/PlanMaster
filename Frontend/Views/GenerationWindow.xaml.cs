using System.Windows;
using System.Windows.Input;
using System;
using System.Diagnostics;

namespace Frontend.Views
{
    public partial class GenerationWindow : Window
    {
        public static readonly RoutedUICommand GenerateAndNavigateCommand =
            new RoutedUICommand("Generate and navigate", "GenerateAndNavigate", typeof(GenerationWindow));

        public GenerationWindow()
        {
            try
            {
                Debug.WriteLine("GenerationWindow: Konstruktor START");
                InitializeComponent();
                Debug.WriteLine("GenerationWindow: InitializeComponent OK");
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w konstruktorze: {ex.Message}");
                MessageBox.Show($"Błąd inicjalizacji okna:\n{ex.Message}\n\nStack:\n{ex.StackTrace}", 
                    "KRYTYCZNY BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
                throw;
            }
        }

        private void ImportExample_Click(object sender, RoutedEventArgs e)
        {
            if (DataContext is not ViewModels.GenerationViewModel vm) return;
            var dialog = new Microsoft.Win32.OpenFileDialog
            {
                Title = "Przykład z generatora (szkolny-kreator) – wczytaj do okien aplikacji",
                Filter = "Dane z generatora (*.json)|*.json",
                InitialDirectory = ViewModels.GenerationViewModel.ExamplesFolder()
            };
            if (dialog.ShowDialog(this) != true) return;
            if (dialog.FileName.EndsWith(".plan.json", StringComparison.OrdinalIgnoreCase))
            {
                MessageBox.Show("To jest plik z gotowym planem (.plan.json). Wybierz plik z danymi (bez .plan).",
                    "Wczytaj przykład", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            if (MessageBox.Show("Dane w oknach Klasy, Przedmioty, Nauczyciele, Sale i Plan godzinowy zostaną zastąpione danymi z pliku:\n\n" +
                                System.IO.Path.GetFileName(dialog.FileName) +
                                "\n\nObecne dane zostaną najpierw skopiowane do folderu kopie_danych. Kontynuować?",
                                "Wczytaj przykład z generatora", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
                return;
            try
            {
                Mouse.OverrideCursor = Cursors.Wait;
                string summary = vm.ImportExampleToWindows(dialog.FileName);
                Mouse.OverrideCursor = null;
                MessageBox.Show(summary + "\n\nDane możesz teraz przejrzeć i zmienić w oknach, a potem kliknąć „Generuj plan”.",
                    "Przykład wczytany", MessageBoxButton.OK, MessageBoxImage.Information);
            }
            catch (Exception ex)
            {
                Mouse.OverrideCursor = null;
                MessageBox.Show($"Nie udało się wczytać przykładu:\n{ex.Message}\n\nSprawdź, czy Python 3.10+ jest zainstalowany.",
                    "Wczytaj przykład", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void ImportFile_Click(object sender, RoutedEventArgs e)
        {
            if (DataContext is not ViewModels.GenerationViewModel vm) return;
            var dialog = new Microsoft.Win32.OpenFileDialog
            {
                Title = "Układaj prosto z pliku (szkolny-kreator / ScheduleRequest), bez zmiany danych w oknach",
                Filter = "Pliki JSON (*.json)|*.json",
                InitialDirectory = ViewModels.GenerationViewModel.ExamplesFolder()
            };
            if (dialog.ShowDialog() != true) return;
            if (dialog.FileName.EndsWith(".plan.json", StringComparison.OrdinalIgnoreCase))
            {
                MessageBox.Show("To jest plik z gotowym planem (.plan.json). Wybierz plik z danymi wejściowymi.",
                    "Import", MessageBoxButton.OK, MessageBoxImage.Warning);
                return;
            }
            vm.ImportFile = dialog.FileName;
            try
            {
                using var doc = System.Text.Json.JsonDocument.Parse(System.IO.File.ReadAllText(dialog.FileName));
                var root = doc.RootElement;
                string typ = null;
                if (root.TryGetProperty("meta", out var meta) && meta.ValueKind == System.Text.Json.JsonValueKind.Object
                    && meta.TryGetProperty("typ", out var t))
                    typ = t.GetString();
                else if (root.TryGetProperty("mode", out var mode))
                    typ = mode.GetString() switch { "uni_fulltime" => "uczelnia", "uni_parttime" => "zaoczne", _ => null };
                if (typ != null && vm.SchoolTypes.Exists(x => x.Key == typ))
                    vm.SelectedSchoolType = typ;
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Nie udało się odczytać pliku:\n{ex.Message}", "Import", MessageBoxButton.OK, MessageBoxImage.Error);
                vm.ImportFile = null;
            }
        }

        private void ClearImport_Click(object sender, RoutedEventArgs e)
        {
            if (DataContext is ViewModels.GenerationViewModel vm)
                vm.ImportFile = null;
        }

        private void GenerateAndNavigateCommand_Executed(object sender, ExecutedRoutedEventArgs e)
        {
            Debug.WriteLine("GenerateAndNavigateCommand_Executed: START");
            
            try
            {
                if (DataContext is ViewModels.GenerationViewModel vm)
                {
                    Debug.WriteLine("ViewModel found");
                    vm.GenerateTimetable((success, message) =>
                    {
                        Dispatcher.Invoke(() =>
                        {
                            MessageBox.Show(message, success ? "Sukces" : "Błąd",
                                MessageBoxButton.OK, success ? MessageBoxImage.Information : MessageBoxImage.Error);
                            
                            if (success)
                            {
                                var plansWindow = new PlansWindow();
                                plansWindow.Show();
                                this.Close();
                            }
                        });
                    });
                }
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w GenerateAndNavigateCommand: {ex.Message}");
                MessageBox.Show($"Błąd generowania:\n{ex.Message}\n\nStack:\n{ex.StackTrace}", 
                    "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void GenerateCommand_Executed(object sender, ExecutedRoutedEventArgs e)
        {
            Debug.WriteLine("GenerateCommand_Executed: START");
            
            try
            {
                if (DataContext is ViewModels.GenerationViewModel vm)
                {
                    vm.GenerateTimetable((success, message) =>
                    {
                        Dispatcher.Invoke(() =>
                        {
                            MessageBox.Show(message, success ? "Sukces" : "Błąd",
                                MessageBoxButton.OK, success ? MessageBoxImage.Information : MessageBoxImage.Error);
                        });
                    });
                }
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w GenerateCommand: {ex.Message}");
                MessageBox.Show($"Błąd:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void NavigateCommand_Executed(object sender, ExecutedRoutedEventArgs e)
        {
            try
            {
                if (DataContext is ViewModels.GenerationViewModel vm)
                {
                    vm.Navigate(e.Parameter?.ToString());
                }
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w NavigateCommand: {ex.Message}");
                MessageBox.Show($"Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        // ========================================
        // NAWIGACJA Z DEBUGOWANIEM
        // ========================================
        
        private void HourPlanWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("HourPlanWindow_Click: START");
            try
            {
                Debug.WriteLine("Tworzę HourPlanWindow...");
                var window = new HourPlanWindow();
                Debug.WriteLine("HourPlanWindow utworzone");
                
                window.Show();
                Debug.WriteLine("HourPlanWindow.Show() OK");
                
                this.Close();
                Debug.WriteLine("GenerationWindow.Close() OK");
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w HourPlanWindow_Click: {ex.Message}");
                Debug.WriteLine($"Stack: {ex.StackTrace}");
                MessageBox.Show(
                    $"❌ BŁĄD NAWIGACJI do HourPlanWindow\n\n" +
                    $"Wiadomość: {ex.Message}\n\n" +
                    $"Typ: {ex.GetType().Name}\n\n" +
                    $"Stack:\n{ex.StackTrace}",
                    "BŁĄD KRYTYCZNY",
                    MessageBoxButton.OK,
                    MessageBoxImage.Error);
            }
        }

        private void ClasesWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("ClasesWindow_Click: START");
            try
            {
                var window = new ClasesWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w ClasesWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void SubjectsWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("SubjectsWindow_Click: START");
            try
            {
                var window = new SubjectsWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w SubjectsWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void RoomsWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("RoomsWindow_Click: START");
            try
            {
                var window = new RoomsWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w RoomsWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void TeachersWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("TeachersWindow_Click: START");
            try
            {
                var window = new TeachersWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w TeachersWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void WeightsWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("WeightsWindow_Click: START");
            try
            {
                var window = new WeightsWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w WeightsWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void GenerationWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("GenerationWindow_Click: Już na tym oknie");
            // Już jesteśmy tutaj - nic nie rób
        }
        
        private void PlansWindow_Click(object sender, RoutedEventArgs e)
        {
            Debug.WriteLine("PlansWindow_Click: START");
            try
            {
                var window = new PlansWindow();
                window.Show();
                this.Close();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"BŁĄD w PlansWindow_Click: {ex.Message}");
                MessageBox.Show($"❌ Błąd nawigacji:\n{ex.Message}", "BŁĄD", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }

        private void LogBox_TextChanged(object sender, System.Windows.Controls.TextChangedEventArgs e)
        {
            LogBox.ScrollToEnd();
        }

        private void NetworkWindow_Click(object sender, RoutedEventArgs e)
        {
            new NetworkWindow { Owner = this }.ShowDialog();
            if (DataContext is Frontend.ViewModels.GenerationViewModel vm)
                vm.ReloadSchoolConfig();
        }

        private void SettingsWindow_Click(object sender, RoutedEventArgs e)
        {
            if (Frontend.Services.UstawieniaSzkoly.Otworz(this) == true && DataContext is Frontend.ViewModels.GenerationViewModel vm)
                vm.ReloadSchoolConfig();
        }
    }
}
