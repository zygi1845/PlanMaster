using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Linq;
using System;
using System.Collections.Generic;

namespace Frontend.Models
{
    public class SubjectModel : INotifyPropertyChanged
    {
        private string name;
        private int hours;
        private string subjectType;
        private List<string> classTypes = new List<string>();

        public string Name
        {
            get => name;
            set { name = value; OnPropertyChanged(); }
        }

        public int Hours
        {
            get => hours;
            set { hours = value; OnPropertyChanged(); }
        }

        public string SubjectType
        {
            get => subjectType;
            set { subjectType = value; OnPropertyChanged(); }
        }

        public List<string> ClassTypes
        {
            get => classTypes;
            set { classTypes = value; OnPropertyChanged(); }
        }

        // ---- ustawienia dla silnika (okno "Szczegóły przedmiotu") ----
        private string kind = "";
        private int blockLength = 1;
        private string week = "every";
        private int dailyLimit;
        private int groups = 1;

        /// <summary>Rodzaj zajęć: lekcja, wf, praktyczne, wyklad, cwiczenia, laboratorium, projekt (pusty = lekcja).</summary>
        public string Kind
        {
            get => kind;
            set { kind = value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Długość bloku w godzinach lekcyjnych (1 = pojedyncze lekcje).</summary>
        public int BlockLength
        {
            get => blockLength;
            set { blockLength = value < 1 ? 1 : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>every = co tydzień, A = tydzień nieparzysty, B = parzysty.</summary>
        public string Week
        {
            get => week;
            set { week = string.IsNullOrEmpty(value) ? "every" : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Maksymalnie godzin tego przedmiotu dziennie (0 = z wag/profilu).</summary>
        public int DailyLimit
        {
            get => dailyLimit;
            set { dailyLimit = value < 0 ? 0 : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        /// <summary>Na ile grup dzieli się klasę (np. języki, WF, informatyka: 2).</summary>
        public int Groups
        {
            get => groups;
            set { groups = value < 1 ? 1 : value; OnPropertyChanged(); OnPropertyChanged(nameof(DetailsSummary)); }
        }

        [System.Text.Json.Serialization.JsonIgnore]
        public string DetailsSummary
        {
            get
            {
                var parts = new List<string>();
                if (!string.IsNullOrEmpty(Kind)) parts.Add(Kind);
                if (BlockLength > 1) parts.Add($"bloki {BlockLength} h");
                if (Groups > 1) parts.Add($"{Groups} grupy");
                if (Week == "A" || Week == "B") parts.Add($"tydz. {Week}");
                if (DailyLimit > 0) parts.Add($"max {DailyLimit}/dzień");
                return parts.Count == 0 ? "standard" : string.Join(", ", parts);
            }
        }

        public event PropertyChangedEventHandler PropertyChanged;
        private void OnPropertyChanged([CallerMemberName] string name = null)
            => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));

        public override bool Equals(object obj)
        {
            if (obj is not SubjectModel other) return false;
            return Name == other.Name &&
                   Hours == other.Hours &&
                   SubjectType == other.SubjectType;
        }

        public override int GetHashCode()
        {
            return HashCode.Combine(Name, Hours, SubjectType);
        }
    }
}
// using System.ComponentModel;
// using System.Runtime.CompilerServices;
// using System.Linq;
// using System;

// namespace Frontend.Models
// {
//     public class SubjectModel : INotifyPropertyChanged
//     {
//         private string name;
//         private int hours;
//         private string subjectType;

//         public string Name
//         {
//             get => name;
//             set { name = value; OnPropertyChanged(); }
//         }

//         public int Hours
//         {
//             get => hours;
//             set { hours = value; OnPropertyChanged(); }
//         }

//         public string SubjectType
//         {
//             get => subjectType;
//             set { subjectType = value; OnPropertyChanged(); }
//         }

//         public event PropertyChangedEventHandler PropertyChanged;
//         private void OnPropertyChanged([CallerMemberName] string name = null)
//             => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));


//         public override bool Equals(object obj)
//         {
//             if (obj is not SubjectModel other) return false;
//             return Name == other.Name &&
//                    Hours == other.Hours &&
//                    SubjectType == other.SubjectType;
//         }

//         public override int GetHashCode()
//         {
//             return HashCode.Combine(Name, Hours, SubjectType);
//         }

//     }
// }
