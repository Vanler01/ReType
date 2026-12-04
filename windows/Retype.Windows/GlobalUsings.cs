// UseWindowsForms and UseWPF (for UI Automation) are both on, so names like
// Application, Color and Point exist in two namespaces. These aliases pin
// them to WinForms / System.Drawing everywhere in this project (CS0104).
global using Application = System.Windows.Forms.Application;
global using Clipboard = System.Windows.Forms.Clipboard;
global using Color = System.Drawing.Color;
global using Font = System.Drawing.Font;
global using Point = System.Drawing.Point;
global using Size = System.Drawing.Size;
