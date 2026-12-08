using System.ComponentModel;
using System.Runtime.CompilerServices;

namespace Frontend.Models
{
    public class RoomModel : INotifyPropertyChanged
    {
        private string roomNumber;
        private string roomType;

        public string RoomNumber
        {
            get => roomNumber;
            set { roomNumber = value; OnPropertyChanged(); }
        }

        public string RoomType
        {
            get => roomType;
            set { roomType = value; OnPropertyChanged(); }
        }

        private int capacity;
        private int maxGroups = 1;

        /// <summary>Liczba miejsc (0 = bez limitu).</summary>
        public int Capacity
        {
            get => capacity;
            set { capacity = value; OnPropertyChanged(); }
        }

        /// <summary>Ile grup może mieć zajęcia jednocześnie (np. sala gimnastyczna: 3).</summary>
        public int MaxGroups
        {
            get => maxGroups;
            set { maxGroups = value < 1 ? 1 : value; OnPropertyChanged(); }
        }

        public event PropertyChangedEventHandler PropertyChanged;
        private void OnPropertyChanged([CallerMemberName] string propertyName = null) =>
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));
    }

}