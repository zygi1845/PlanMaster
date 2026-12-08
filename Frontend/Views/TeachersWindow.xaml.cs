using System.Windows;
using System.Windows.Controls;
using Frontend.ViewModels;
using Frontend.Models;
using System.Collections.ObjectModel;
using System.IO;
using System.Text.Json;
using System.Collections.Generic;
using System.Linq;

namespace Frontend.Views
{
    public partial class TeachersWindow : Window
    {
        public TeachersWindow()
        {
            InitializeComponent();
            DataContext = new TeachersViewModel();
        }

        private void SetAvailability_Click(object sender, RoutedEventArgs e)
        {
            if ((sender as Button)?.Tag is not TeacherModel teacher) return;

            var hourPlan = new HourPlanViewModel();
            var hours = hourPlan.Rows.Select(r => r.Hour).ToList();
            if (hours.Count == 0)
            {
                MessageBox.Show("Najpierw ustaw godziny lekcji w oknie „Plan godzinowy”.", "Brak godzin", MessageBoxButton.OK, MessageBoxImage.Information);
                return;
            }
            var kolumny = Frontend.Services.UstawieniaSzkoly.KolumnyDni();
            var days = kolumny.Select(k => Frontend.Services.UstawieniaSzkoly.NazwyDni[k]).ToList();

            // preferencje 0–5; stare dane (tak/nie) zamieniane na 5/0; brak danych = wszędzie 5
            var pref = new int[hours.Count, days.Count];
            bool mamPref = teacher.Preferences != null && teacher.Preferences.Count > 0;
            bool mamDost = teacher.Availability != null && teacher.Availability.Count > 0 && teacher.Availability.Any(w => w.Any(x => x));
            for (int h = 0; h < hours.Count; h++)
                for (int d = 0; d < days.Count; d++)
                {
                    int v = 5;
                    if (mamPref)
                        v = h < teacher.Preferences.Count && d < teacher.Preferences[h].Count ? teacher.Preferences[h][d] : 5;
                    else if (mamDost)
                        v = h < teacher.Availability.Count && d < teacher.Availability[h].Count && teacher.Availability[h][d] ? 5 : 0;
                    pref[h, d] = System.Math.Clamp(v, 0, 5);
                }

            var window = new AvailabilityWindow(pref, hours, days, teacher.Nazwisko) { Owner = this };
            if (window.ShowDialog() == true)
            {
                var p = window.PreferenceData;
                var listaPref = new List<List<int>>();
                var listaDost = new List<List<bool>>();
                for (int h = 0; h < hours.Count; h++)
                {
                    listaPref.Add(Enumerable.Range(0, days.Count).Select(d => p[h, d]).ToList());
                    listaDost.Add(Enumerable.Range(0, days.Count).Select(d => p[h, d] > 0).ToList());
                }
                teacher.Preferences = listaPref;
                teacher.Availability = listaDost;
            }
        }

        private void TeacherDetails_Click(object sender, RoutedEventArgs e)
        {
            if ((sender as Button)?.Tag is TeacherModel teacher)
                new TeacherDetailsWindow(teacher) { Owner = this }.ShowDialog();
        }

        private void HourPlanWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new HourPlanWindow();
            window.Show();
            this.Close();
        }

        private void ClasesWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new ClasesWindow();
            window.Show();
            this.Close();
        }

        private void SubjectsWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new SubjectsWindow();
            window.Show();
            this.Close();
        }

        private void RoomsWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new RoomsWindow();
            window.Show();
            this.Close();
        }

        private void TeachersWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new TeachersWindow();
            window.Show();
            this.Close();
        }

        private void WeightsWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new WeightsWindow();
            window.Show();
            this.Close();
        }

        private void GenerationWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new GenerationWindow();
            window.Show();
            this.Close();
        }

        private void PlansWindow_Click(object sender, RoutedEventArgs e)
        {
            var window = new PlansWindow();
            window.Show();
            this.Close();
        }

        private void SettingsWindow_Click(object sender, RoutedEventArgs e)
        {
            Frontend.Services.UstawieniaSzkoly.Otworz(this);
        }
    }
}
