namespace Retype.Windows;

/// <summary>overlay.py: the suggestion popup — never activates, clicks pass through.</summary>
sealed class Overlay : Form
{
    readonly Label label = new() { AutoSize = false, ForeColor = Color.White, Dock = DockStyle.Fill,
                                   TextAlign = ContentAlignment.MiddleLeft, Padding = new Padding(12, 0, 12, 0),
                                   Font = new Font("Segoe UI", 10f) };

    public Overlay()
    {
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        TopMost = true;
        StartPosition = FormStartPosition.Manual;
        BackColor = Color.FromArgb(20, 20, 20);
        Opacity = 0.93;
        Size = new Size(440, 44);
        Controls.Add(label);
    }

    protected override bool ShowWithoutActivation => true;

    protected override CreateParams CreateParams
    {
        get
        {
            var cp = base.CreateParams;
            cp.ExStyle |= Native.WS_EX_NOACTIVATE | Native.WS_EX_TOOLWINDOW | Native.WS_EX_TRANSPARENT
                          | Native.WS_EX_TOPMOST;
            return cp;
        }
    }

    public void ShowSuggestion(string suggestion, string hint)
    {
        label.Text = $"⌨  {suggestion}    {hint}";
        Location = Origin();
        if (!Visible) Show();
    }

    /// <summary>Below the caret when the app reports it (GetGUIThreadInfo), else low on the mouse's screen.</summary>
    Point Origin()
    {
        var hwnd = Native.GetForegroundWindow();
        uint thread = Native.GetWindowThreadProcessId(hwnd, out _);
        var info = new Native.GUITHREADINFO { cbSize = System.Runtime.InteropServices.Marshal.SizeOf<Native.GUITHREADINFO>() };
        if (Native.GetGUIThreadInfo(thread, ref info) && info.hwndCaret != IntPtr.Zero)
        {
            var pt = new Native.POINT { X = info.rcCaret.Left, Y = info.rcCaret.Bottom };
            Native.ClientToScreen(info.hwndCaret, ref pt);
            var screen = Screen.FromPoint(new Point(pt.X, pt.Y)).WorkingArea;
            int y = pt.Y + 6;
            if (y + Height > screen.Bottom) y = pt.Y - (info.rcCaret.Bottom - info.rcCaret.Top) - 6 - Height;
            return new Point(Math.Clamp(pt.X, screen.Left, screen.Right - Width),
                             Math.Clamp(y, screen.Top, screen.Bottom - Height));
        }
        var area = Screen.FromPoint(Cursor.Position).WorkingArea;
        return new Point(area.Left + (area.Width - Width) / 2, area.Bottom - Height - 60);
    }
}
