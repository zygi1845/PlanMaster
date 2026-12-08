using System;
using System.IO;

namespace Frontend.Services
{
    /// <summary>
    /// Wyszukiwanie katalogu głównego projektu (tam, gdzie leży Inzynierka.sln),
    /// niezależnie od nazwy folderu, do którego sklonowano repozytorium.
    /// </summary>
    public static class Sciezki
    {
        public static bool JestKatalogiemGlownym(DirectoryInfo dir)
        {
            if (dir == null) return false;
            if (dir.Name == "Inzynierka") return true;
            return File.Exists(Path.Combine(dir.FullName, "Inzynierka.sln"))
                && Directory.Exists(Path.Combine(dir.FullName, "Backend"));
        }

        public static DirectoryInfo KatalogGlowny()
        {
            foreach (var start in new[] { AppDomain.CurrentDomain.BaseDirectory, Directory.GetCurrentDirectory() })
            {
                var dir = new DirectoryInfo(start);
                while (dir != null && !JestKatalogiemGlownym(dir))
                    dir = dir.Parent;
                if (dir != null) return dir;
            }
            return null;
        }

        /// <summary>Katalog z danymi wprowadzonymi w okienkach (class.json, teachers.json...).</summary>
        public static string KatalogDanych()
        {
            string cwd = Directory.GetCurrentDirectory();
            if (File.Exists(Path.Combine(cwd, "teachers.json")) || File.Exists(Path.Combine(cwd, "class.json")))
                return cwd;
            return KatalogGlowny()?.FullName ?? cwd;
        }

        public static string KatalogPlanow()
        {
            var root = KatalogGlowny();
            return root == null ? null : Path.Combine(root.FullName, "Backend", "algotithm", "plany");
        }
    }
}
