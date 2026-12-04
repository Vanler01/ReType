using Retype.Windows;

// Retype for Windows. Tray-only; the History / My Words window takes focus
// while it is open.
//   Retype.exe                 run
//   Retype.exe --dump-layout   print every installed layout against US
//                              (check the tables before trusting a pair)
static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        if (args.Contains("--dump-layout"))
        {
            var path = Path.Combine(Path.GetTempPath(), "retype-layouts.txt");
            File.WriteAllText(path, Keys.DumpLayouts());
            Console.WriteLine(path);
            return;
        }
        // One daemon at a time, per user session: two hooks would rewrite
        // the same word twice.
        using var single = new Mutex(true, @"Local\Retype.Daemon", out bool first);
        if (!first) return;
        ApplicationConfiguration.Initialize();
        var dataDir = Environment.GetEnvironmentVariable("RETYPE_DATA_DIR") is { Length: > 0 } env
            ? env
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Retype");
        var daemon = new Daemon(dataDir);
        daemon.Start();
        Application.Run(daemon);
    }
}
