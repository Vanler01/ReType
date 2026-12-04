namespace Retype.Windows;

/// <summary>logutil.py: %LOCALAPPDATA%\Retype\retype.log, 512 KB × 3. Counts,
/// modes and outcomes only — never a word or character the user typed.</summary>
static class Log
{
    const long MaxBytes = 512 * 1024;
    const int Backups = 3;
    static readonly object gate = new();
    public static readonly string File = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Retype", "retype.log");

    public static void Info(string message) => Write("INFO", message);
    public static void Warning(string message) => Write("WARNING", message);

    static void Write(string level, string message)
    {
        var line = $"{DateTime.Now:yyyy-MM-dd HH:mm:ss,fff} {level} retype-win: {message}{Environment.NewLine}";
        lock (gate)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(File)!);
                var info = new FileInfo(File);
                if (info.Exists && info.Length >= MaxBytes)
                {
                    System.IO.File.Delete($"{File}.{Backups}");
                    for (int i = Backups - 1; i >= 1; i--)
                        if (System.IO.File.Exists($"{File}.{i}")) System.IO.File.Move($"{File}.{i}", $"{File}.{i + 1}", true);
                    System.IO.File.Move(File, $"{File}.1", true);
                }
                System.IO.File.AppendAllText(File, line);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
