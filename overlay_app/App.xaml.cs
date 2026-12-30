using System.Threading;
using System.Windows;

namespace QuestCodexOverlay;

public partial class App : Application
{
    private static Mutex? _singleMutex;
    public static bool IsUe4ssMode { get; private set; }

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        _singleMutex = new Mutex(true, "WanderingSword_QuestCodex_Overlay_v1", out bool isNew);
        if (!isNew)
        {
            Shutdown();
            return;
        }

        foreach (var arg in e.Args)
        {
            if (arg.Equals("--ue4ss-mode", StringComparison.OrdinalIgnoreCase) ||
                arg.Equals("--parent-game", StringComparison.OrdinalIgnoreCase))
            {
                IsUe4ssMode = true;
            }
        }

        var win = new MainWindow(IsUe4ssMode);
        MainWindow = win;
        if (IsUe4ssMode)
        {
            // Keep initialized for global F6 hotkey, start hidden until user presses F6 in-game
            win.Show();
            win.Hide();
        }
        else
        {
            win.Show();
        }
    }
}
