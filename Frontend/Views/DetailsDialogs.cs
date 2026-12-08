using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Frontend.Models;

namespace Frontend.Views
{
    /// <summary>Wspólny szkielet prostego formularza: etykieta – pole – podpowiedź.</summary>
    public abstract class FormularzWindow : Window
    {
        protected readonly Grid Siatka = new() { Margin = new Thickness(14) };
        private int _wiersz;

        protected FormularzWindow(string tytul, double szerokosc = 700)
        {
            Title = tytul;
            Width = szerokosc;
            SizeToContent = SizeToContent.Height;
            ResizeMode = ResizeMode.NoResize;
            WindowStartupLocation = WindowStartupLocation.CenterOwner;
            Background = new SolidColorBrush(Color.FromRgb(0xD6, 0xEA, 0xF8));
            // wygląd jak w reszcie aplikacji (style z App.xaml)
            foreach (var (typ, klucz) in new[] { (typeof(Button), "PmButton"), (typeof(TextBox), "PmTextBox"), (typeof(ComboBox), "PmComboBox") })
                if (Application.Current?.TryFindResource(klucz) is Style st)
                    Resources[typ] = st;
            Siatka.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(190) });
            Siatka.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(160) });
            Siatka.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            Content = new Border
            {
                Background = new SolidColorBrush(Color.FromRgb(0x85, 0xC1, 0xE9)),
                CornerRadius = new CornerRadius(10), Margin = new Thickness(10), Child = Siatka
            };
        }

        protected T Dodaj<T>(string etykieta, T pole, string podpowiedz = "") where T : FrameworkElement
        {
            Siatka.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var e = new TextBlock { Text = etykieta, FontWeight = FontWeights.Bold, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 5, 8, 5), TextWrapping = TextWrapping.Wrap };
            Grid.SetRow(e, _wiersz);
            Siatka.Children.Add(e);
            pole.Margin = new Thickness(0, 4, 0, 4);
            if (pole is Control c) c.MinHeight = 26;
            System.Windows.Automation.AutomationProperties.SetName(pole, etykieta.TrimEnd(':'));
            Grid.SetRow(pole, _wiersz);
            Grid.SetColumn(pole, 1);
            Siatka.Children.Add(pole);
            if (!string.IsNullOrEmpty(podpowiedz))
            {
                var p = new TextBlock { Text = podpowiedz, Foreground = new SolidColorBrush(Color.FromRgb(0x1B, 0x4F, 0x72)), TextWrapping = TextWrapping.Wrap, FontSize = 11.5, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(12, 4, 0, 4) };
                Grid.SetRow(p, _wiersz);
                Grid.SetColumn(p, 2);
                Siatka.Children.Add(p);
            }
            _wiersz++;
            return pole;
        }

        protected static ComboBox Lista(IEnumerable<(string tag, string opis)> pozycje, string wybrany)
        {
            var cb = new ComboBox();
            foreach (var (tag, opis) in pozycje)
                cb.Items.Add(new ComboBoxItem { Content = opis, Tag = tag });
            cb.SelectedItem = cb.Items.Cast<ComboBoxItem>().FirstOrDefault(i => string.Equals((string)i.Tag, wybrany ?? "", StringComparison.OrdinalIgnoreCase))
                              ?? cb.Items[0];
            return cb;
        }

        protected static string Wybrany(ComboBox cb) => (cb.SelectedItem as ComboBoxItem)?.Tag as string ?? "";

        protected static TextBox Pole(string tekst) => new TextBox { Text = tekst, VerticalContentAlignment = VerticalAlignment.Center };

        protected static bool Liczba(string s, out double v, bool pustaOk = true)
        {
            s = (s ?? "").Trim().Replace(",", ".");
            v = 0;
            if (s == "") return pustaOk;
            return double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out v) && v >= 0;
        }

        protected void Przyciski(Func<bool> zapisz)
        {
            Siatka.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var panel = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
            var ok = new Button { Content = "OK", Width = 90, Height = 30, Margin = new Thickness(0, 0, 8, 0), IsDefault = true };
            ok.Click += (_, _) => { if (zapisz()) { DialogResult = true; Close(); } };
            var anuluj = new Button { Content = "Anuluj", Width = 90, Height = 30, IsCancel = true,
                                      Background = new SolidColorBrush(Color.FromRgb(0x7F, 0x8C, 0x8D)) };
            panel.Children.Add(ok);
            panel.Children.Add(anuluj);
            Grid.SetRow(panel, _wiersz);
            Grid.SetColumnSpan(panel, 3);
            Siatka.Children.Add(panel);
        }
    }

    /// <summary>Okienka, zwarte dni, pensum i etat nauczyciela.</summary>
    public class TeacherDetailsWindow : FormularzWindow
    {
        public TeacherDetailsWindow(TeacherModel t) : base($"Szczegóły nauczyciela: {t.Nazwisko}")
        {
            var okienka = Dodaj("Okienka w planie:", Lista(new[]
            {
                ("default", "zwykła kara"),
                ("avoid", "unikaj okienek"),
                ("allowed", "okienka nie przeszkadzają"),
            }, t.GapMode), "Kara za przerwy między zajęciami tego nauczyciela");
            var zwarte = Dodaj("Zwarte dni:", new CheckBox { Content = "jak najmniej dni w szkole", VerticalAlignment = VerticalAlignment.Center }, "Kara za każdy dzień z zajęciami");
            zwarte.IsChecked = t.CompactDays;
            var pensum = Dodaj("Pensum tygodniowe [h]:", Pole(t.Pensum?.ToString(CultureInfo.CurrentCulture) ?? ""), "np. 18 (nauczyciel), puste = nie sprawdzaj");
            var etat = Dodaj("Etat:", Pole(t.Etat.ToString(CultureInfo.CurrentCulture)), "1 = pełny, 0,5 = pół etatu");
            var roczne = Dodaj("Pensum roczne [h]:", Pole(t.AnnualPensum?.ToString(CultureInfo.CurrentCulture) ?? ""), "Uczelnie, np. 240 (raport porównuje z planem)");

            Przyciski(() =>
            {
                if (!Liczba(pensum.Text, out var p) || !Liczba(etat.Text, out var e, false) || e <= 0 || !Liczba(roczne.Text, out var r))
                {
                    MessageBox.Show("Pensum, etat i pensum roczne muszą być liczbami (etat większy od 0).", "Popraw dane", MessageBoxButton.OK, MessageBoxImage.Warning);
                    return false;
                }
                t.GapMode = Wybrany(okienka);
                t.CompactDays = zwarte.IsChecked == true;
                t.Pensum = pensum.Text.Trim() == "" ? null : p;
                t.Etat = e;
                t.AnnualPensum = roczne.Text.Trim() == "" ? null : r;
                return true;
            });
        }
    }

    /// <summary>Rodzaj zajęć, bloki, tydzień A/B, limit dzienny i podział na grupy przedmiotu.</summary>
    public class SubjectDetailsWindow : FormularzWindow
    {
        public static readonly (string, string)[] Rodzaje =
        {
            ("", "lekcja (domyślnie)"),
            ("wf", "wychowanie fizyczne"),
            ("praktyczne", "zajęcia praktyczne"),
            ("wyklad", "wykład (W)"),
            ("cwiczenia", "ćwiczenia (C)"),
            ("laboratorium", "laboratorium (L)"),
            ("projekt", "projekt (P)"),
        };

        public SubjectDetailsWindow(SubjectModel s) : base($"Szczegóły przedmiotu: {s.Name} ({string.Join(", ", s.ClassTypes ?? new List<string>())})", 720)
        {
            var rodzaj = Dodaj("Rodzaj zajęć:", Lista(Rodzaje, s.Kind), "Na uczelni: W/C/L/P");
            var blok = Dodaj("Długość bloku [h]:", Pole(s.BlockLength.ToString()), "1 = pojedyncze lekcje, 2 = 2×45 min, 3 = zajęcia praktyczne w technikum");
            var grupy = Dodaj("Podział klasy na grupy:", Pole(s.Groups.ToString()), "np. 2 dla języków, WF, informatyki; każdą grupę może uczyć inny nauczyciel");
            var tydzien = Dodaj("Tydzień:", Lista(new[]
            {
                ("every", "co tydzień"),
                ("A", "tydzień A (nieparzysty)"),
                ("B", "tydzień B (parzysty)"),
            }, s.Week), "Zajęcia co dwa tygodnie (uczelnie)");
            var limit = Dodaj("Maks. godzin dziennie:", Pole(s.DailyLimit == 0 ? "" : s.DailyLimit.ToString()), "Puste = z okna Wagi / profilu szkoły");

            Przyciski(() =>
            {
                if (!int.TryParse(blok.Text.Trim(), out int b) || b < 1 || b > 6 ||
                    !int.TryParse(grupy.Text.Trim(), out int g) || g < 1 || g > 8)
                {
                    MessageBox.Show("Długość bloku: 1–6, liczba grup: 1–8.", "Popraw dane", MessageBoxButton.OK, MessageBoxImage.Warning);
                    return false;
                }
                int l = 0;
                if (limit.Text.Trim() != "" && (!int.TryParse(limit.Text.Trim(), out l) || l < 1))
                {
                    MessageBox.Show("Maks. godzin dziennie musi być liczbą całkowitą ≥ 1 albo puste.", "Popraw dane", MessageBoxButton.OK, MessageBoxImage.Warning);
                    return false;
                }
                s.Kind = Wybrany(rodzaj);
                s.BlockLength = b;
                s.Groups = g;
                s.Week = Wybrany(tydzien);
                s.DailyLimit = l;
                return true;
            });
        }
    }
}
