using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace Frontend.Views
{
    /// <summary>
    /// Siatka preferencji nauczyciela [godzina][dzień] w skali 0–5
    /// (0 = niedostępny, 5 = chętnie). Kolumny dni zależą od ustawień szkoły (np. zjazd Cz–Nd).
    /// </summary>
    public partial class AvailabilityWindow : Window
    {
        public static readonly Brush[] Kolory =
        {
            new SolidColorBrush(Color.FromRgb(0xC0, 0x39, 0x2B)),  // 0
            new SolidColorBrush(Color.FromRgb(0xE6, 0x7E, 0x22)),  // 1
            new SolidColorBrush(Color.FromRgb(0xF3, 0x9C, 0x12)),  // 2
            new SolidColorBrush(Color.FromRgb(0xF1, 0xC4, 0x0F)),  // 3
            new SolidColorBrush(Color.FromRgb(0xA9, 0xDF, 0xBF)),  // 4
            new SolidColorBrush(Color.FromRgb(0x27, 0xAE, 0x60)),  // 5
        };
        static readonly string[] Opisy = { "0 – niedostępny", "1", "2", "3", "4", "5 – chętnie" };

        public int[,] PreferenceData { get; }
        public List<string> Hours { get; }
        public List<string> Days { get; }

        private int _pedzel = 0;
        private bool _maluje;
        private readonly List<Button> _przyciskiPedzla = new();

        public AvailabilityWindow(int[,] preferences, List<string> hours, List<string> days, string nazwa = "")
        {
            InitializeComponent();
            Hours = hours;
            Days = days;
            PreferenceData = preferences ?? new int[hours.Count, days.Count];
            Tytul.Text = string.IsNullOrEmpty(nazwa) ? "Preferencje nauczyciela" : $"Preferencje: {nazwa}";
            ZbudujPedzle();
            GenerateGrid();
            MouseLeftButtonUp += (_, _) => _maluje = false;
        }

        private void ZbudujPedzle()
        {
            for (int v = 0; v <= 5; v++)
            {
                int w = v;
                var b = new Button
                {
                    Content = Opisy[v], Background = Kolory[v], Margin = new Thickness(2, 0, 2, 0),
                    Padding = new Thickness(8, 2, 8, 2), BorderThickness = new Thickness(1),
                    Foreground = v == 0 ? Brushes.White : Brushes.Black,
                };
                b.Click += (_, _) => UstawPedzel(w);
                _przyciskiPedzla.Add(b);
                Pedzle.Children.Add(b);
            }
            UstawPedzel(0);
        }

        private void UstawPedzel(int v)
        {
            _pedzel = v;
            for (int i = 0; i < _przyciskiPedzla.Count; i++)
            {
                _przyciskiPedzla[i].BorderThickness = new Thickness(i == v ? 3 : 1);
                _przyciskiPedzla[i].BorderBrush = i == v ? Brushes.Black : Brushes.Gray;
                _przyciskiPedzla[i].FontWeight = i == v ? FontWeights.Bold : FontWeights.Normal;
            }
        }

        private void GenerateGrid()
        {
            AvailabilityGrid.Children.Clear();
            AvailabilityGrid.RowDefinitions.Clear();
            AvailabilityGrid.ColumnDefinitions.Clear();
            AvailabilityGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(110) });
            foreach (var _ in Days)
                AvailabilityGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(95) });

            AvailabilityGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(28) });
            var naroznik = new TextBlock { Text = "Godzina", FontWeight = FontWeights.Bold, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
            AvailabilityGrid.Children.Add(naroznik);
            for (int c = 0; c < Days.Count; c++)
            {
                var t = new TextBlock { Text = Days[c], FontWeight = FontWeights.Bold, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
                Grid.SetColumn(t, c + 1);
                AvailabilityGrid.Children.Add(t);
            }

            for (int row = 0; row < Hours.Count; row++)
            {
                AvailabilityGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(32) });
                var hourText = new TextBlock { Text = Hours[row], HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
                Grid.SetRow(hourText, row + 1);
                AvailabilityGrid.Children.Add(hourText);

                for (int col = 0; col < Days.Count; col++)
                {
                    int r = row, c = col;
                    var napis = new TextBlock { HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center, FontWeight = FontWeights.Bold };
                    var cell = new Border
                    {
                        BorderBrush = Brushes.Gray, BorderThickness = new Thickness(1),
                        Child = napis, Cursor = Cursors.Hand,
                        ToolTip = $"{Days[c]}, {Hours[r]}"
                    };
                    Odswiez(cell, napis, PreferenceData[r, c]);
                    cell.MouseLeftButtonDown += (_, e) => { _maluje = true; Maluj(cell, napis, r, c); e.Handled = true; };
                    cell.MouseEnter += (_, e) => { if (_maluje && e.LeftButton == MouseButtonState.Pressed) Maluj(cell, napis, r, c); };
                    Grid.SetColumn(cell, col + 1);
                    Grid.SetRow(cell, row + 1);
                    AvailabilityGrid.Children.Add(cell);
                }
            }
        }

        private void Maluj(Border cell, TextBlock napis, int r, int c)
        {
            PreferenceData[r, c] = _pedzel;
            Odswiez(cell, napis, _pedzel);
        }

        private static void Odswiez(Border cell, TextBlock napis, int v)
        {
            v = System.Math.Clamp(v, 0, 5);
            cell.Background = Kolory[v];
            napis.Text = v.ToString();
            napis.Foreground = v == 0 ? Brushes.White : Brushes.Black;
        }

        private void WypelnijWszystko_Click(object sender, RoutedEventArgs e)
        {
            for (int r = 0; r < Hours.Count; r++)
                for (int c = 0; c < Days.Count; c++)
                    PreferenceData[r, c] = _pedzel;
            GenerateGrid();
        }

        private void Save_Click(object sender, RoutedEventArgs e)
        {
            DialogResult = true;
            Close();
        }
    }
}
