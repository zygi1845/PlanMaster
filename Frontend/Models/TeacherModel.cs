using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Text.Json.Serialization;
using System.Linq;

namespace Frontend.Models
{
    public class TeacherModel : INotifyPropertyChanged
    {
        private int nr_pracownika;
        private string nazwisko;
        private List<SubjectModel> _taughtSubjects = new List<SubjectModel>();
        private List<List<bool>> availability = new List<List<bool>>();

        public int Nr_pracownika
        {
            get => nr_pracownika;
            set { nr_pracownika = value; OnPropertyChanged(); }
        }

        public string Nazwisko
        {
            get => nazwisko;
            set { nazwisko = value; OnPropertyChanged(); }
        }

        [JsonInclude]
        public List<List<bool>> Availability
        {
            get => availability;
            set
            {
                availability = value;
                OnPropertyChanged();
            }
        }

        // ---- preferencje 0–5 i ustawienia dla silnika ----
        private List<List<int>> preferences = new List<List<int>>();
        private string gapMode = "default";
        private bool compactDays;
        private double? pensum;
        private double etat = 1.0;
        private double? annualPensum;

        /// <summary>Preferencje [godzina][dzień]: 0 = niedostępny, 1 = bardzo niechętnie … 5 = chętnie.</summary>
        [JsonInclude]
        public List<List<int>> Preferences
        {
            get => preferences;
            set { preferences = value ?? new List<List<int>>(); OnPropertyChanged(); }
        }

        /// <summary>Okienka: default / avoid (unikaj) / allowed (nie przeszkadzają).</summary>
        public string GapMode
        {
            get => gapMode;
            set { gapMode = string.IsNullOrEmpty(value) ? "default" : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Woli mieć zajęcia w jak najmniejszej liczbie dni.</summary>
        public bool CompactDays
        {
            get => compactDays;
            set { compactDays = value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Pensum tygodniowe (godziny przy pełnym etacie).</summary>
        public double? Pensum
        {
            get => pensum;
            set { pensum = value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        public double Etat
        {
            get => etat;
            set { etat = value <= 0 ? 1.0 : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Pensum roczne (uczelnie).</summary>
        public double? AnnualPensum
        {
            get => annualPensum;
            set { annualPensum = value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        [JsonIgnore]
        public string DetailsSummary
        {
            get
            {
                var p = new List<string>();
                if (GapMode == "avoid") p.Add("bez okienek");
                if (GapMode == "allowed") p.Add("okienka OK");
                if (CompactDays) p.Add("zwarte dni");
                if (Pensum.HasValue) p.Add($"pensum {Pensum}" + (Etat != 1.0 ? $" × {Etat}" : ""));
                if (AnnualPensum.HasValue) p.Add($"rocznie {AnnualPensum}");
                return p.Count == 0 ? "" : string.Join(", ", p);
            }
        }

        // NOWE: Lista wszystkich przedmiotów które uczy ten nauczyciel
        [JsonInclude]
        public List<SubjectModel> TaughtSubjects
        {
            get => _taughtSubjects;
            set
            {
                _taughtSubjects = value ?? new List<SubjectModel>();
                OnPropertyChanged();
                OnPropertyChanged(nameof(SubjectsDisplay));
            }
        }

        // Dla wyświetlania w UI
        [JsonIgnore]
        public string SubjectsDisplay => TaughtSubjects.Any() 
            ? string.Join(", ", TaughtSubjects.Select(s => s.Name)) 
            : "Brak przedmiotów";

        public bool[,] GetAvailability()
        {
            if (Availability.Count == 0)
                return new bool[0, 0];

            var result = new bool[Availability.Count, Availability[0].Count];
            for (int i = 0; i < Availability.Count; i++)
            {
                for (int j = 0; j < Availability[i].Count; j++)
                {
                    result[i, j] = Availability[i][j];
                }
            }
            return result;
        }

        public void SetAvailability(bool[,] data)
        {
            var newAvailability = new List<List<bool>>();
            for (int i = 0; i < data.GetLength(0); i++)
            {
                var row = new List<bool>();
                for (int j = 0; j < data.GetLength(1); j++)
                {
                    row.Add(data[i, j]);
                }
                newAvailability.Add(row);
            }
            Availability = newAvailability;
        }

        public event PropertyChangedEventHandler PropertyChanged;
        private void OnPropertyChanged([CallerMemberName] string propertyName = null)
            => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));
    }
}