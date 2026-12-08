using System.IO;
using System.Text.Json;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Windows;

namespace Frontend.Models
{
    public class PlansModel : INotifyPropertyChanged
    {
        public string godzina { get; set; }
        public string przedmiot { get; set; }
        public string dzien { get; set; }
        public string nauczyciel { get; set; }
        public string sala { get; set; }
        public string klasa { get; set; }
        public string grupa { get; set; }    // grupa (np. "1A gr.1/2"), pusta = cały oddział
        public string tydzien { get; set; }  // "A" / "B" (co dwa tygodnie), pusty = co tydzień

        /// <summary>Czy dwie lekcje w tej samej komórce mogą się odbywać równolegle (różne grupy albo tygodnie A/B).</summary>
        public bool MozeRownolegleZ(PlansModel inna)
        {
            if (inna == null) return true;
            if (!string.IsNullOrEmpty(tydzien) && !string.IsNullOrEmpty(inna.tydzien) && tydzien != inna.tydzien)
                return true;
            return !string.IsNullOrEmpty(grupa) && !string.IsNullOrEmpty(inna.grupa) && grupa != inna.grupa;
        }

        private bool _hasConflict;
        public bool HasConflict
        {
            get => _hasConflict;
            set
            {
                _hasConflict = value;
                OnPropertyChanged(nameof(HasConflict));
            }
        }

        public event PropertyChangedEventHandler PropertyChanged;
        protected void OnPropertyChanged(string propertyName)
        {
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));
        }
    }
}