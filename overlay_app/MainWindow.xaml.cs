using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace QuestCodexOverlay;

public partial class MainWindow : Window
{
    private const int HOTKEY_ID_F6 = 0x5106;
    private const int WM_HOTKEY = 0x0312;
    private const uint VK_F6 = 0x75;

    [DllImport("user32.dll")] private static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);
    [DllImport("user32.dll")] private static extern bool UnregisterHotKey(IntPtr hWnd, int id);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hWnd);

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT { public int Left, Top, Right, Bottom; }

    private readonly bool _ue4ssMode;
    private readonly StateEngine _engine;
    private readonly DispatcherTimer _timer;
    private string _selectedLocationKey = "__ALL__";
    private string _statusFilter = "ALL";
    private int _selectedQuestId = 0;
    private int _lastRenderedQuestId = 0;
    private bool _suppressSelection = false;
    private bool _hasAlignedOnce = false;
    private bool _hotkeyRegistered = false;
    private int _gameMissingTicks = 0;
    private double _baseFont = 15.0; // Comfortable crisp default for laptop screens (range 12..22)
    private readonly Dictionary<string, int> _selectedRouteTabs = new();
    private readonly Dictionary<string, bool> _expandedSubBranches = new();
    private bool _expandAllRoutes = false;

    public MainWindow(bool ue4ssMode)
    {
        InitializeComponent();
        _ue4ssMode = ue4ssMode;
        _engine = new StateEngine();

        if (!_ue4ssMode)
        {
            ShowInTaskbar = true;
            BtnClose.Content = "退出";
        }

        _engine.PollState(force: true);
        UpdateStatusFilterButtonStyles();
        RebuildAllViews();

        _timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(900) };
        _timer.Tick += Timer_Tick;
        _timer.Start();

        PreviewKeyDown += (s, e) =>
        {
            if (e.Key == Key.Escape)
            {
                if (_ue4ssMode) HideAndReturnToGame();
                else Close();
            }
        };
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        var helper = new WindowInteropHelper(this);
        var src = HwndSource.FromHwnd(helper.Handle);
        src?.AddHook(WndProc);
        _hotkeyRegistered = RegisterHotKey(helper.Handle, HOTKEY_ID_F6, 0, VK_F6);
        if (!_hotkeyRegistered && !_ue4ssMode)
        {
            TxtSource.ToolTip = "提示：全局热键 F6 已被其他软件占用，可直接在窗口中浏览任务。";
        }
    }

    protected override void OnClosed(EventArgs e)
    {
        _timer.Stop();
        var helper = new WindowInteropHelper(this);
        if (_hotkeyRegistered) UnregisterHotKey(helper.Handle, HOTKEY_ID_F6);
        base.OnClosed(e);
    }

    private IntPtr WndProc(IntPtr hwnd, int msg, IntPtr wParam, IntPtr lParam, ref bool handled)
    {
        if (msg == WM_HOTKEY && wParam.ToInt32() == HOTKEY_ID_F6)
        {
            ToggleOverlay();
            handled = true;
        }
        return IntPtr.Zero;
    }

    private Process? FindGameProcess()
    {
        var procs = Process.GetProcessesByName("JH-Win64-Shipping");
        return procs.Length > 0 ? procs[0] : null;
    }

    private void ToggleOverlay()
    {
        if (IsVisible)
        {
            HideAndReturnToGame();
        }
        else
        {
            _engine.PollState(force: true);
            RebuildAllViews();
            AlignToGameWindow();
            Show();
            Activate();
        }
    }

    private void HideAndReturnToGame()
    {
        Hide();
        var gp = FindGameProcess();
        if (gp != null && gp.MainWindowHandle != IntPtr.Zero)
        {
            SetForegroundWindow(gp.MainWindowHandle);
        }
    }

    private void AlignToGameWindow()
    {
        // Preserve user's manually dragged position/size after initial alignment, unless off-screen
        double vsLeft = SystemParameters.VirtualScreenLeft;
        double vsTop = SystemParameters.VirtualScreenTop;
        double vsRight = vsLeft + SystemParameters.VirtualScreenWidth;
        double vsBottom = vsTop + SystemParameters.VirtualScreenHeight;

        bool offScreen = Left + Width < vsLeft + 80 || Left > vsRight - 80 ||
                         Top + Height < vsTop + 60 || Top > vsBottom - 60;
        if (_hasAlignedOnce && !offScreen) return;

        var gp = FindGameProcess();
        if (gp != null && gp.MainWindowHandle != IntPtr.Zero &&
            IsWindowVisible(gp.MainWindowHandle) && !IsIconic(gp.MainWindowHandle))
        {
            if (GetWindowRect(gp.MainWindowHandle, out RECT rc))
            {
                var dpi = VisualTreeHelper.GetDpi(this);
                double gx = rc.Left / dpi.DpiScaleX;
                double gy = rc.Top / dpi.DpiScaleY;
                double gw = (rc.Right - rc.Left) / dpi.DpiScaleX;
                double gh = (rc.Bottom - rc.Top) / dpi.DpiScaleY;
                if (gw > 600 && gh > 400)
                {
                    Width = Math.Min(1280, Math.Max(960, gw * 0.84));
                    Height = Math.Min(800, Math.Max(600, gh * 0.82));
                    Left = Math.Max(vsLeft + 10, Math.Min(vsRight - Width - 10, gx + (gw - Width) / 2.0));
                    Top = Math.Max(vsTop + 10, Math.Min(vsBottom - Height - 10, gy + (gh - Height) / 2.0));
                    _hasAlignedOnce = true;
                }
            }
        }
    }

    private void Timer_Tick(object? sender, EventArgs e)
    {
        if (_ue4ssMode)
        {
            var gp = FindGameProcess();
            if (gp == null)
            {
                _gameMissingTicks++;
                if (_gameMissingTicks >= 6) // Game closed -> clean auto-exit
                {
                    Application.Current.Shutdown();
                    return;
                }
            }
            else
            {
                _gameMissingTicks = 0;
            }
        }

        if (_engine.PollState(force: false))
        {
            RebuildAllViews();
        }
    }

    private void TitleBar_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.LeftButton == MouseButtonState.Pressed) DragMove();
    }

    private void SliderOpacity_ValueChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        Opacity = e.NewValue;
    }

    private void BtnFontMinus_Click(object sender, RoutedEventArgs e)
    {
        _baseFont = Math.Max(12.0, _baseFont - 1.0);
        TxtFontScale.Text = $"{(int)_baseFont}px";
        RebuildAllViews();
    }

    private void BtnFontPlus_Click(object sender, RoutedEventArgs e)
    {
        _baseFont = Math.Min(22.0, _baseFont + 1.0);
        TxtFontScale.Text = $"{(int)_baseFont}px";
        RebuildAllViews();
    }

    private void BtnRefresh_Click(object sender, RoutedEventArgs e)
    {
        _engine.PollState(force: true);
        RebuildAllViews();
    }

    private void BtnClose_Click(object sender, RoutedEventArgs e)
    {
        if (_ue4ssMode) HideAndReturnToGame();
        else Close();
    }

    private void BtnCurrentMap_Click(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrEmpty(_engine.CurrentMapDisplay))
        {
            _selectedLocationKey = _engine.CurrentMapDisplay;
            RebuildAllViews();
        }
    }

    private void TxtSearch_TextChanged(object sender, TextChangedEventArgs e)
    {
        TxtSearchHint.Visibility = string.IsNullOrEmpty(TxtSearch.Text) ? Visibility.Visible : Visibility.Collapsed;
        RebuildQuestList();
    }

    private void Filter_Changed(object sender, RoutedEventArgs e)
    {
        if (!IsLoaded) return;
        RebuildAllViews();
    }

    private void BtnStatus_Click(object sender, RoutedEventArgs e)
    {
        if (sender is Button btn && btn.Tag is string tag)
        {
            _statusFilter = tag;
            UpdateStatusFilterButtonStyles();
            RebuildQuestList();
        }
    }

    private void UpdateStatusFilterButtonStyles()
    {
        var btns = new[] { BtnStAll, BtnStActive, BtnStAvail, BtnStDone, BtnStLock, BtnStFail };
        foreach (var b in btns)
        {
            bool sel = (b.Tag as string) == _statusFilter;
            b.Background = BrushFromHex(sel ? "#44D9B66B" : "#222735");
            b.BorderBrush = BrushFromHex(sel ? "#D9B66B" : "#33FFFFFF");
            b.BorderThickness = new Thickness(1);
            b.Foreground = (b.Tag as string) switch
            {
                "ACTIVE" => BrushFromHex("#60A5FA"),
                "AVAIL" => BrushFromHex("#FBBF24"),
                "DONE" => BrushFromHex("#4ADE80"),
                "LOCK" => BrushFromHex("#9CA3AF"),
                "FAIL" => BrushFromHex("#F87171"),
                _ => BrushFromHex("#F0E9DC"),
            };
        }
    }

    private IEnumerable<QuestEntry> GetCategoryFilteredQuests()
    {
        var qs = _engine.Db.Quests.AsEnumerable();
        if (RbCatMain?.IsChecked == true) qs = qs.Where(q => q.Cat == "主线");
        else if (RbCatSide?.IsChecked == true) qs = qs.Where(q => q.Cat == "支线");
        return qs;
    }

    private void RebuildAllViews()
    {
        // Update top badges
        TxtSource.Text = _engine.SourceLabel;
        BadgeSource.Background = BrushFromHex(_engine.IsLiveUe4ss ? "#254ADE80" : "#25FBBF24");
        BadgeSource.BorderBrush = BrushFromHex(_engine.IsLiveUe4ss ? "#664ADE80" : "#66FBBF24");
        TxtSource.Foreground = BrushFromHex(_engine.IsLiveUe4ss ? "#86EFAC" : "#FDE68A");

        if (!string.IsNullOrEmpty(_engine.CurrentMapDisplay))
        {
            BtnCurrentMap.Content = $"📍 当前：{_engine.CurrentMapDisplay}";
            BtnCurrentMap.Visibility = Visibility.Visible;
        }
        else
        {
            BtnCurrentMap.Visibility = Visibility.Collapsed;
        }

        var catQuests = GetCategoryFilteredQuests().ToList();

        // Update status pill counts
        int cDone = catQuests.Count(q => q.LiveStatus == QuestLiveStatus.Completed);
        int cAct = catQuests.Count(q => q.LiveStatus == QuestLiveStatus.Active);
        int cAvl = catQuests.Count(q => q.LiveStatus == QuestLiveStatus.Available);
        int cLck = catQuests.Count(q => q.LiveStatus == QuestLiveStatus.Locked);
        int cFail = catQuests.Count(q => q.LiveStatus == QuestLiveStatus.Failed);

        BtnStAll.Content = $"全部 ({catQuests.Count})";
        BtnStActive.Content = $"● 进行中 ({cAct})";
        BtnStAvail.Content = $"● 可接 ({cAvl})";
        BtnStDone.Content = $"● 已完成 ({cDone})";
        BtnStLock.Content = $"● 未解锁 ({cLck})";
        BtnStFail.Content = $"● 已失败 ({cFail})";
        TxtFooterStats.Text = $"任务总计 {catQuests.Count} 个  |  已完成 {cDone}  |  进行中 {cAct}  |  当前可接 {cAvl}  |  未解锁 {cLck}  |  已失败 {cFail}";

        // Build left locations list grouped by region
        _suppressSelection = true;
        ListLocations.Items.Clear();

        void AddLocItem(LocationGroupItem item)
        {
            if (item.IsHeader)
            {
                var hdr = new TextBlock
                {
                    Text = $"── {item.DisplayName} ──",
                    Foreground = BrushFromHex("#B89854"),
                    FontSize = _baseFont - 2,
                    FontWeight = FontWeights.Bold,
                    Margin = new Thickness(4, 10, 4, 3),
                    Tag = item,
                };
                var lbi = new ListBoxItem { Content = hdr, IsEnabled = false, Tag = item };
                ListLocations.Items.Add(lbi);
                return;
            }

            var row = new Grid();
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(16) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var dot = new TextBlock
            {
                Text = "●",
                Foreground = BrushFromHex(item.DotColor),
                FontSize = Math.Max(10, _baseFont - 4),
                VerticalAlignment = VerticalAlignment.Center
            };
            var name = new TextBlock
            {
                Text = item.DisplayName,
                Foreground = BrushFromHex(item.Key == _engine.CurrentMapDisplay ? "#FDE68A" : "#F2ECE0"),
                FontSize = _baseFont,
                TextTrimming = TextTrimming.CharacterEllipsis,
                VerticalAlignment = VerticalAlignment.Center
            };
            var cnt = new TextBlock
            {
                Text = item.CountText,
                Foreground = BrushFromHex("#A59E91"),
                FontSize = _baseFont - 2,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(6, 0, 2, 0)
            };

            Grid.SetColumn(dot, 0);
            Grid.SetColumn(name, 1);
            Grid.SetColumn(cnt, 2);
            row.Children.Add(dot);
            row.Children.Add(name);
            row.Children.Add(cnt);

            var lbItem = new ListBoxItem { Content = row, Tag = item };
            ListLocations.Items.Add(lbItem);
            if (item.Key == _selectedLocationKey)
                ListLocations.SelectedItem = lbItem;
        }

        AddLocItem(new LocationGroupItem
        {
            Key = "__ALL__",
            DisplayName = "全部地点",
            TotalCount = catQuests.Count,
            CompletedCount = cDone,
            ActiveCount = cAct,
            AvailableCount = cAvl,
        });

        string[] regionOrder = { "中原", "江南", "蜀中", "西域/大漠", "南疆", "东海", "天山", "关外", "大地图", "其他地区" };
        var byRegion = catQuests.GroupBy(q => q.Region).ToDictionary(g => g.Key, g => g.ToList());
        var orderedRegions = regionOrder.Where(byRegion.ContainsKey)
            .Concat(byRegion.Keys.Where(k => !regionOrder.Contains(k)));

        foreach (var reg in orderedRegions)
        {
            AddLocItem(new LocationGroupItem { IsHeader = true, DisplayName = reg });
            var locs = byRegion[reg]
                .GroupBy(q => q.Loc)
                .OrderByDescending(g => g.Key == _engine.CurrentMapDisplay)
                .ThenByDescending(g => g.Count())
                .ThenBy(g => g.Key);

            foreach (var lg in locs)
            {
                var list = lg.ToList();
                AddLocItem(new LocationGroupItem
                {
                    Key = lg.Key,
                    Region = reg,
                    DisplayName = lg.Key == _engine.CurrentMapDisplay ? $"📍 {lg.Key}" : lg.Key,
                    TotalCount = list.Count,
                    CompletedCount = list.Count(q => q.LiveStatus == QuestLiveStatus.Completed),
                    ActiveCount = list.Count(q => q.LiveStatus == QuestLiveStatus.Active),
                    AvailableCount = list.Count(q => q.LiveStatus == QuestLiveStatus.Available),
                });
            }
        }

        if (ListLocations.SelectedItem == null && ListLocations.Items.Count > 0)
        {
            _selectedLocationKey = "__ALL__";
            ListLocations.SelectedIndex = 0;
        }
        _suppressSelection = false;

        RebuildQuestList();
    }

    private void ListLocations_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_suppressSelection) return;
        if (ListLocations.SelectedItem is ListBoxItem lbi && lbi.Tag is LocationGroupItem item && !item.IsHeader)
        {
            _selectedLocationKey = item.Key;
            RebuildQuestList();
        }
    }

    private void RebuildQuestList()
    {
        var qs = GetCategoryFilteredQuests();

        if (_selectedLocationKey != "__ALL__")
            qs = qs.Where(q => q.Loc == _selectedLocationKey);

        qs = _statusFilter switch
        {
            "ACTIVE" => qs.Where(q => q.LiveStatus == QuestLiveStatus.Active),
            "AVAIL" => qs.Where(q => q.LiveStatus == QuestLiveStatus.Available),
            "DONE" => qs.Where(q => q.LiveStatus == QuestLiveStatus.Completed),
            "LOCK" => qs.Where(q => q.LiveStatus == QuestLiveStatus.Locked),
            "FAIL" => qs.Where(q => q.LiveStatus == QuestLiveStatus.Failed),
            _ => qs
        };

        var kw = (TxtSearch?.Text ?? "").Trim();
        if (!string.IsNullOrEmpty(kw))
        {
            qs = qs.Where(q =>
                q.Name.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                q.Loc.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                q.AllLocs.Any(l => l.Contains(kw, StringComparison.OrdinalIgnoreCase)) ||
                q.AcceptNpc.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                q.AcceptReqs.Any(r => r.Contains(kw, StringComparison.OrdinalIgnoreCase)) ||
                q.BranchHints.Any(g => g.Contains(kw, StringComparison.OrdinalIgnoreCase)) ||
                q.FailWarnings.Any(w => w.Contains(kw, StringComparison.OrdinalIgnoreCase)) ||
                q.Desc.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                q.Rewards.Any(r => r.Contains(kw, StringComparison.OrdinalIgnoreCase)) ||
                q.Steps.Any(s =>
                    s.Name.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                    s.Npc.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                    s.BranchTag.Contains(kw, StringComparison.OrdinalIgnoreCase) ||
                    s.Options.Any(o => o.Text.Contains(kw, StringComparison.OrdinalIgnoreCase) || o.Target.Contains(kw, StringComparison.OrdinalIgnoreCase))));
        }

        // Order: Active -> Available -> Locked -> Failed -> Completed
        int StatusRank(QuestLiveStatus st) => st switch
        {
            QuestLiveStatus.Active => 0,
            QuestLiveStatus.Available => 1,
            QuestLiveStatus.Locked => 2,
            QuestLiveStatus.Failed => 3,
            QuestLiveStatus.Completed => 4,
            _ => 5
        };

        var filtered = qs.OrderBy(q => StatusRank(q.LiveStatus))
                         .ThenBy(q => q.Cat == "主线" ? 0 : 1)
                         .ThenBy(q => q.Id)
                         .ToList();

        string locTitle = _selectedLocationKey == "__ALL__" ? "全部地点" : _selectedLocationKey;
        TxtQuestListHeader.Text = $"{locTitle}  ·  共 {filtered.Count} 项任务";

        _suppressSelection = true;
        ListQuests.Items.Clear();
        ListBoxItem? toSelect = null;

        foreach (var q in filtered)
        {
            var stack = new StackPanel();
            var top = new Grid();
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            top.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var catTag = new Border
            {
                Background = BrushFromHex(q.Cat == "主线" ? "#33F59E0B" : "#3338BDF8"),
                CornerRadius = new CornerRadius(3),
                Padding = new Thickness(5, 2, 5, 2),
                Margin = new Thickness(0, 0, 7, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock { Text = q.Cat, Foreground = BrushFromHex(q.CatColorHex), FontSize = Math.Max(11, _baseFont - 3), FontWeight = FontWeights.Bold }
            };
            var title = new TextBlock
            {
                Text = StripPrefix(q.Name),
                Foreground = BrushFromHex(q.LiveStatus == QuestLiveStatus.Completed ? "#B5C0B8" : "#F8F3EA"),
                FontSize = _baseFont + 0.5,
                FontWeight = FontWeights.SemiBold,
                VerticalAlignment = VerticalAlignment.Center,
                TextTrimming = TextTrimming.CharacterEllipsis
            };
            var stBadge = new TextBlock
            {
                Text = q.StatusLabel,
                Foreground = BrushFromHex(q.StatusColorHex),
                FontSize = Math.Max(12, _baseFont - 2),
                FontWeight = FontWeights.SemiBold,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(6, 0, 0, 0)
            };

            Grid.SetColumn(catTag, 0);
            Grid.SetColumn(title, 1);
            Grid.SetColumn(stBadge, 2);
            top.Children.Add(catTag);
            top.Children.Add(title);
            top.Children.Add(stBadge);
            stack.Children.Add(top);

            string subLine = $"地点：{q.Loc}  |  接取：{q.AcceptNpc}";
            if (q.LiveStatus == QuestLiveStatus.Active && !string.IsNullOrEmpty(q.ActiveStepName))
                subLine = $"▶ 当前步骤：{q.ActiveStepName}";

            stack.Children.Add(new TextBlock
            {
                Text = subLine,
                Foreground = BrushFromHex(q.LiveStatus == QuestLiveStatus.Active ? "#93C5FD" : "#B5AEA0"),
                FontSize = Math.Max(12, _baseFont - 2),
                Margin = new Thickness(0, 5, 0, 0),
                TextTrimming = TextTrimming.CharacterEllipsis
            });

            var item = new ListBoxItem { Content = stack, Tag = q };
            ListQuests.Items.Add(item);
            if (q.Id == _selectedQuestId) toSelect = item;
        }

        if (toSelect != null)
            ListQuests.SelectedItem = toSelect;
        else if (ListQuests.Items.Count > 0)
            ListQuests.SelectedIndex = 0;
        else
            RenderQuestDetail(null);

        _suppressSelection = false;

        if (ListQuests.SelectedItem is ListBoxItem sel && sel.Tag is QuestEntry sq)
            RenderQuestDetail(sq);
    }

    private void ListQuests_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_suppressSelection) return;
        if (ListQuests.SelectedItem is ListBoxItem lbi && lbi.Tag is QuestEntry q)
        {
            _selectedQuestId = q.Id;
            RenderQuestDetail(q);
        }
    }

    private void RenderQuestDetail(QuestEntry? q)
    {
        if (q != null && q.Id != _lastRenderedQuestId)
        {
            _lastRenderedQuestId = q.Id;
            ScrollDetail?.ScrollToTop();
        }
        PanelDetail.Children.Clear();
        if (q == null)
        {
            PanelDetail.Children.Add(new TextBlock
            {
                Text = "没有符合筛选条件的任务。",
                Foreground = BrushFromHex("#8F897D"),
                FontSize = 14,
                Margin = new Thickness(0, 40, 0, 0),
                HorizontalAlignment = HorizontalAlignment.Center
            });
            return;
        }

        // Header row: Name + Live Status Badge
        var hdr = new WrapPanel { Margin = new Thickness(0, 0, 0, 14) };
        hdr.Children.Add(new TextBlock
        {
            Text = q.Name,
            Foreground = BrushFromHex("#F5D896"),
            FontSize = _baseFont + 7,
            FontWeight = FontWeights.Bold,
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(0, 0, 12, 0)
        });
        hdr.Children.Add(new Border
        {
            Background = BrushFromHex("#28" + q.StatusColorHex.TrimStart('#')),
            BorderBrush = BrushFromHex(q.StatusColorHex),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(10),
            Padding = new Thickness(11, 3, 11, 3),
            VerticalAlignment = VerticalAlignment.Center,
            Child = new TextBlock { Text = q.StatusLabel, Foreground = BrushFromHex(q.StatusColorHex), FontSize = _baseFont - 1, FontWeight = FontWeights.Bold }
        });
        hdr.Children.Add(new TextBlock
        {
            Text = $"  [ID: {q.Id}]",
            Foreground = BrushFromHex("#8F897D"),
            FontSize = _baseFont - 2,
            VerticalAlignment = VerticalAlignment.Center
        });
        PanelDetail.Children.Add(hdr);

        // Info Grid Card: 接取NPC / 接取地点 / 涉及地点 / 类型
        var infoCard = CreateSectionCard();
        var infoGrid = new Grid();
        infoGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(Math.Max(94, _baseFont * 6.5)) });
        infoGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        void AddInfoRow(string label, string val, string valColor = "#F4EEE2")
        {
            int r = infoGrid.RowDefinitions.Count;
            infoGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var lb = new TextBlock { Text = label, Foreground = BrushFromHex("#D9B66B"), FontSize = _baseFont, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 4, 0, 4) };
            var tb = new TextBlock { Text = val, Foreground = BrushFromHex(valColor), FontSize = _baseFont, TextWrapping = TextWrapping.Wrap, LineHeight = _baseFont * 1.45, Margin = new Thickness(0, 4, 0, 4) };
            Grid.SetRow(lb, r); Grid.SetColumn(lb, 0);
            Grid.SetRow(tb, r); Grid.SetColumn(tb, 1);
            infoGrid.Children.Add(lb);
            infoGrid.Children.Add(tb);
        }

        AddInfoRow("接取 NPC：", string.IsNullOrEmpty(q.AcceptNpc) ? "场景/剧情自动触发" : q.AcceptNpc, "#FDE68A");
        AddInfoRow("接取地点：", $"{q.Region} · {q.Loc}");
        if (q.AllLocs.Count > 1)
            AddInfoRow("涉及地点：", string.Join(" → ", q.AllLocs), "#C8C0B2");
        AddInfoRow("任务分类：", q.Cat, q.CatColorHex);
        if (!string.IsNullOrEmpty(q.Desc))
            AddInfoRow("任务简介：", q.Desc, "#E8E0D2");

        infoCard.Child = infoGrid;
        PanelDetail.Children.Add(infoCard);

        // Section: 接取要求
        AddSectionTitle("接取要求");
        var reqCard = CreateSectionCard();
        var reqStack = new StackPanel();
        if (q.AcceptReqs.Count == 0)
        {
            reqStack.Children.Add(new TextBlock { Text = "• 无特殊前置条件（到达地点对话/触发即可）", Foreground = BrushFromHex("#B0A899"), FontSize = _baseFont });
        }
        else
        {
            foreach (var rtxt in q.AcceptReqs)
            {
                string prefix = "• ";
                string color = "#F2ECE0";
                var m = System.Text.RegularExpressions.Regex.Match(rtxt, @"\((\d+)\)");
                if (m.Success && int.TryParse(m.Groups[1].Value, out int refId))
                {
                    int refSt = _engine.GetRawStep(refId);
                    if (rtxt.StartsWith("前置任务"))
                    {
                        bool met = (refSt == 4);
                        prefix = met ? "✅ " : "❌ ";
                        color = met ? "#86EFAC" : "#FCA5A5";
                    }
                    else if (rtxt.StartsWith("未触发"))
                    {
                        bool conflict = (refSt == 1 || refSt == 4);
                        prefix = conflict ? "⚠️ " : "✅ ";
                        color = conflict ? "#FCA5A5" : "#86EFAC";
                    }
                }
                else if (rtxt.Contains("在队伍中"))
                {
                    prefix = "👥 ";
                    color = "#67E8F9";
                }
                else if (rtxt.Contains("好感度"))
                {
                    prefix = "💖 ";
                    color = "#F9A8D4";
                }
                else if (rtxt.Contains("DLC") || rtxt.Contains("拥有「") || rtxt.Contains("铜钱") || rtxt.Contains("武学"))
                {
                    prefix = "🎒 ";
                    color = "#FDE68A";
                }
                reqStack.Children.Add(new TextBlock { Text = prefix + rtxt, Foreground = BrushFromHex(color), FontSize = _baseFont, TextWrapping = TextWrapping.Wrap, LineHeight = _baseFont * 1.45, Margin = new Thickness(0, 3, 0, 3) });
            }
        }
        reqCard.Child = reqStack;
        PanelDetail.Children.Add(reqCard);

        // Section: 失败 / 永久错失警告 (Cross-quest FailQuest + NoQuest cutoffs + irreversible choices/battles)
        if (q.FailWarnings.Count > 0)
        {
            AddSectionTitle("失败 / 永久错失警告");
            var fwCard = CreateSectionCard();
            fwCard.Background = BrushFromHex("#FF23161A");
            fwCard.BorderBrush = BrushFromHex("#88F87171");
            var fwStack = new StackPanel();
            foreach (var fw in q.FailWarnings)
            {
                string prefix = "⚠️ ";
                string color = "#FCA5A5";
                string display = fw;
                var m = System.Text.RegularExpressions.Regex.Match(fw, @"\((\d+)\)");
                if (m.Success && int.TryParse(m.Groups[1].Value, out int refId))
                {
                    int refSt = _engine.GetRawStep(refId);
                    if (refSt == 1 || refSt == 4)
                    {
                        prefix = "🔴 ";
                        color = "#F87171";
                        display = fw + "【已触发！】";
                    }
                    else
                    {
                        prefix = "⚠️ ";
                        color = "#FDBA74";
                        display = fw + "（当前未触发，仍可正常进行）";
                    }
                }
                fwStack.Children.Add(new TextBlock
                {
                    Text = prefix + display,
                    Foreground = BrushFromHex(color),
                    FontSize = _baseFont,
                    TextWrapping = TextWrapping.Wrap,
                    LineHeight = _baseFont * 1.45,
                    Margin = new Thickness(0, 3, 0, 3)
                });
            }
            fwCard.Child = fwStack;
            PanelDetail.Children.Add(fwCard);
        }

        // Section: 队友 / 好感 / 隐藏分支提示 (TeamMember + Goodwill + Item branch hints)
        if (q.BranchHints.Count > 0)
        {
            AddSectionTitle("队友 / 好感 / 隐藏分支提示");
            var brCard = CreateSectionCard();
            brCard.BorderBrush = BrushFromHex("#66F472B6");
            var brStack = new StackPanel();
            foreach (var bh in q.BranchHints)
            {
                string icon = bh.Contains("队伍") ? "👥 " : (bh.Contains("好感度") ? "💖 " : "🎒 ");
                string col = bh.Contains("队伍") ? "#A5F3FC" : (bh.Contains("好感度") ? "#FBCFE8" : "#FDE68A");
                brStack.Children.Add(new TextBlock
                {
                    Text = icon + bh,
                    Foreground = BrushFromHex(col),
                    FontSize = _baseFont,
                    TextWrapping = TextWrapping.Wrap,
                    LineHeight = _baseFont * 1.45,
                    Margin = new Thickness(0, 3, 0, 3)
                });
            }
            brCard.Child = brStack;
            PanelDetail.Children.Add(brCard);
        }

        // Section: 任务奖励
        AddSectionTitle("任务奖励");
        var rewCard = CreateSectionCard();
        if (q.Rewards.Count == 0)
        {
            rewCard.Child = new TextBlock { Text = "• 剧情推进 / 无固定物品奖励（或由特殊脚本发放）", Foreground = BrushFromHex("#B0A899"), FontSize = _baseFont };
        }
        else
        {
            var wrap = new WrapPanel();
            foreach (var rw in q.Rewards)
            {
                wrap.Children.Add(new Border
                {
                    Background = BrushFromHex("#2AD9B66B"),
                    BorderBrush = BrushFromHex("#77D9B66B"),
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(5),
                    Padding = new Thickness(10, 4, 10, 4),
                    Margin = new Thickness(0, 0, 7, 7),
                    Child = new TextBlock { Text = rw, Foreground = BrushFromHex("#FDE68A"), FontSize = _baseFont - 0.5 }
                });
            }
            rewCard.Child = wrap;
        }
        PanelDetail.Children.Add(rewCard);

        // Section: 任务流程 (with Route Tab Tree support + one-click Expand-All toggle!)
        bool hasBranches = HasAnyBranchGroup(q.Flow);
        if (hasBranches)
        {
            var flowHdrGrid = new Grid { Margin = new Thickness(0, 14, 0, 7) };
            flowHdrGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            flowHdrGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var flowTitle = new TextBlock
            {
                Text = $"◈ 任务流程（共 {q.Steps.Count} 步 · 含分支路线）",
                Foreground = BrushFromHex("#E2C078"),
                FontSize = _baseFont + 1.5,
                FontWeight = FontWeights.Bold,
                VerticalAlignment = VerticalAlignment.Center
            };
            string tBg = _expandAllRoutes ? "#33A78BFA" : "#3338BDF8";
            string tBgHover = _expandAllRoutes ? "#55A78BFA" : "#5538BDF8";
            var toggleBtn = new Border
            {
                Background = BrushFromHex(tBg),
                BorderBrush = BrushFromHex(_expandAllRoutes ? "#99A78BFA" : "#9938BDF8"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(5),
                Padding = new Thickness(10, 4, 10, 4),
                Cursor = Cursors.Hand,
                VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock
                {
                    Text = _expandAllRoutes ? "📋 当前：全部展开对比  (切回标签+折叠树)" : "🔀 当前：主线标签 + 折叠树  (全部展开对比)",
                    Foreground = BrushFromHex(_expandAllRoutes ? "#DDD6FE" : "#BAE6FD"),
                    FontSize = Math.Max(12, _baseFont - 2),
                    FontWeight = FontWeights.SemiBold
                }
            };
            toggleBtn.MouseEnter += (s, e) => toggleBtn.Background = BrushFromHex(tBgHover);
            toggleBtn.MouseLeave += (s, e) => toggleBtn.Background = BrushFromHex(tBg);
            toggleBtn.MouseLeftButtonUp += (s, e) =>
            {
                double scrollPos = ScrollDetail?.VerticalOffset ?? 0;
                _expandAllRoutes = !_expandAllRoutes;
                RenderQuestDetail(q);
                ScrollDetail?.ScrollToVerticalOffset(scrollPos);
            };
            Grid.SetColumn(flowTitle, 0);
            Grid.SetColumn(toggleBtn, 1);
            flowHdrGrid.Children.Add(flowTitle);
            flowHdrGrid.Children.Add(toggleBtn);
            PanelDetail.Children.Add(flowHdrGrid);
        }
        else
        {
            AddSectionTitle($"任务流程（共 {q.Steps.Count} 步）");
        }

        if (q.Steps.Count == 0)
        {
            var emptyCard = CreateSectionCard();
            emptyCard.Child = new TextBlock { Text = "单步对话/触发即可完成。", Foreground = BrushFromHex("#B0A899"), FontSize = _baseFont };
            PanelDetail.Children.Add(emptyCard);
        }
        else if (q.Flow != null && q.Flow.Count > 0)
        {
            RenderFlowNodes(PanelDetail, q, q.Flow, depth: 0, routeAccentHex: "#D9B66B");
        }
        else
        {
            // Fallback for any legacy db without flow tree
            int idx = 1;
            foreach (var st in q.Steps)
            {
                RenderStepCard(PanelDetail, st, idx, isSubRoute: false, isMerge: false, routeAccentHex: "#D9B66B");
                idx++;
            }
        }
    }

    private static readonly string[] RoutePalette = { "#38BDF8", "#A78BFA", "#F59E0B", "#34D399", "#F472B6", "#FB923C" };

    private static bool HasAnyBranchGroup(List<FlowNodeEntry>? nodes)
    {
        if (nodes == null) return false;
        foreach (var n in nodes)
        {
            if (n.Type == "branch_group" && n.Routes.Count > 0) return true;
        }
        return false;
    }

    private int GetRouteLiveState(BranchRouteEntry rt)
    {
        int best = 0;
        if (rt.WatchIds == null) return 0;
        foreach (var wid in rt.WatchIds)
        {
            int st = _engine.GetRawStep(wid);
            if (st == 1) return 1;
            if (st == 4) best = 4;
            else if (st == 2 && best == 0) best = 2;
        }
        return best;
    }

    private int GetSelectedRouteIndex(FlowNodeEntry group)
    {
        if (!string.IsNullOrEmpty(group.GroupId) &&
            _selectedRouteTabs.TryGetValue(group.GroupId, out int saved) &&
            saved >= 0 && saved < group.Routes.Count)
        {
            return saved;
        }
        // Auto-select player's active route first, then completed route, then first route with downstream steps
        for (int i = 0; i < group.Routes.Count; i++)
            if (GetRouteLiveState(group.Routes[i]) == 1) return i;
        for (int i = 0; i < group.Routes.Count; i++)
            if (GetRouteLiveState(group.Routes[i]) == 4) return i;
        for (int i = 0; i < group.Routes.Count; i++)
            if (group.Routes[i].Nodes.Count > 0) return i;
        return 0;
    }

    private void RenderFlowNodes(Panel container, QuestEntry q, List<FlowNodeEntry> nodes, int depth, string routeAccentHex)
    {
        int seq = 1;
        foreach (var node in nodes)
        {
            if (node.Type == "step")
            {
                if (node.StepIdx >= 0 && node.StepIdx < q.Steps.Count)
                {
                    RenderStepCard(container, q.Steps[node.StepIdx], seq, isSubRoute: depth > 0, isMerge: node.IsMerge, routeAccentHex: routeAccentHex);
                    seq++;
                }
            }
            else if (node.Type == "branch_group" && node.Routes.Count > 0)
            {
                RenderBranchGroup(container, q, node, depth);
            }
        }
    }

    private bool GetSubBranchExpanded(FlowNodeEntry group, int routeIdx)
    {
        string key = $"{group.GroupId}_r{routeIdx}";
        if (_expandedSubBranches.TryGetValue(key, out bool saved))
            return saved;
        // Auto-expand if player is actively on or completed this sub-branch
        int mySt = GetRouteLiveState(group.Routes[routeIdx]);
        if (mySt == 1 || mySt == 4) return true;
        // If another sibling sub-branch is active/completed, keep this inactive one collapsed cleanly
        for (int i = 0; i < group.Routes.Count; i++)
        {
            if (i != routeIdx)
            {
                int ost = GetRouteLiveState(group.Routes[i]);
                if (ost == 1 || ost == 4) return false;
            }
        }
        // Default: expand the first sub-branch that has actual downstream steps; collapse pure instant-end siblings as 1-line summaries
        for (int i = 0; i < group.Routes.Count; i++)
        {
            if (group.Routes[i].Nodes.Count > 0) return i == routeIdx;
        }
        return routeIdx == 0;
    }

    private void RenderBranchGroup(Panel container, QuestEntry q, FlowNodeEntry group, int depth)
    {
        // HYBRID MODE (方案一 + 二结合):
        // - depth == 0 (第一层主分叉): Interactive Route Tab Bar (方案一)
        // - depth >= 1 (路线内部小分支): Collapsible Nested Indented Tree (方案二)
        // - _expandAllRoutes == true: Everything expanded for full comparison
        if (depth >= 1)
        {
            RenderNestedSubTree(container, q, group, depth);
            return;
        }

        string boxAccent = "#A78BFA";
        var outer = new Border
        {
            Background = BrushFromHex("#FF131723"),
            BorderBrush = BrushFromHex("#77" + boxAccent.TrimStart('#')),
            BorderThickness = new Thickness(3, 1, 1, 1),
            CornerRadius = new CornerRadius(8),
            Padding = new Thickness(12, 10, 12, 10),
            Margin = new Thickness(6, 0, 0, 10)
        };
        var rootStack = new StackPanel();

        // Branch group header bar
        var hdrPanel = new WrapPanel { Margin = new Thickness(0, 0, 0, 8) };
        hdrPanel.Children.Add(new TextBlock
        {
            Text = $"🔀 主分叉路线选择（共 {group.Routes.Count} 条路线 · 点击下方标签切换）",
            Foreground = BrushFromHex("#DDD6FE"),
            FontSize = Math.Max(12.5, _baseFont - 1),
            FontWeight = FontWeights.Bold,
            VerticalAlignment = VerticalAlignment.Center
        });
        if (!string.IsNullOrEmpty(group.ExitHint))
        {
            hdrPanel.Children.Add(new TextBlock
            {
                Text = $"   [另可选择「{group.ExitHint}」暂不推进]",
                Foreground = BrushFromHex("#9CA3AF"),
                FontSize = Math.Max(11.5, _baseFont - 2),
                VerticalAlignment = VerticalAlignment.Center
            });
        }
        rootStack.Children.Add(hdrPanel);

        if (!_expandAllRoutes)
        {
            // === LEVEL 0 TAB MODE (方案一) ===
            int selIdx = GetSelectedRouteIndex(group);
            var tabWrap = new WrapPanel { Margin = new Thickness(0, 0, 0, 10) };

            for (int i = 0; i < group.Routes.Count; i++)
            {
                int routeIdx = i;
                var rt = group.Routes[i];
                bool isSelected = (i == selIdx);
                int liveSt = GetRouteLiveState(rt);
                string accent = rt.IsFail ? "#F87171" : RoutePalette[i % RoutePalette.Length];

                string liveTag = liveSt == 1 ? " ▶进行中" : (liveSt == 4 ? " ✅已走" : (liveSt == 2 ? " ❌失败" : ""));
                string prefixLetter = i < 6 ? ((char)('A' + i)).ToString() : (i + 1).ToString();

                var tabContent = new StackPanel();
                var line1 = new WrapPanel();
                line1.Children.Add(new TextBlock
                {
                    Text = $"路线 {prefixLetter}：{rt.Label}",
                    Foreground = BrushFromHex(isSelected ? "#FFFFFF" : "#D6D0C4"),
                    FontSize = _baseFont - 0.5,
                    FontWeight = isSelected ? FontWeights.Bold : FontWeights.SemiBold,
                    TextWrapping = TextWrapping.Wrap
                });
                if (!string.IsNullOrEmpty(liveTag))
                {
                    line1.Children.Add(new TextBlock
                    {
                        Text = liveTag,
                        Foreground = BrushFromHex(liveSt == 1 ? "#60A5FA" : (liveSt == 4 ? "#4ADE80" : "#F87171")),
                        FontSize = Math.Max(11.5, _baseFont - 2),
                        FontWeight = FontWeights.Bold,
                        VerticalAlignment = VerticalAlignment.Center
                    });
                }
                tabContent.Children.Add(line1);

                string subInfo = rt.OutcomeTag;
                if (rt.SummaryRewards.Count > 0)
                {
                    string rwBrief = string.Join("、", rt.SummaryRewards.Take(2));
                    if (rt.SummaryRewards.Count > 2) rwBrief += "…";
                    subInfo += $"  ·  🎁 {rwBrief}";
                }
                tabContent.Children.Add(new TextBlock
                {
                    Text = subInfo,
                    Foreground = BrushFromHex(isSelected ? "#FDE68A" : "#9CA3AF"),
                    FontSize = Math.Max(11.5, _baseFont - 2.5),
                    Margin = new Thickness(0, 3, 0, 0),
                    TextWrapping = TextWrapping.Wrap
                });

                string normBg = isSelected ? ("#38" + accent.TrimStart('#')) : "#FF1C2232";
                string hoverBg = isSelected ? ("#48" + accent.TrimStart('#')) : "#FF262E44";
                var tabBtn = new Border
                {
                    Child = tabContent,
                    Background = BrushFromHex(normBg),
                    BorderBrush = BrushFromHex(isSelected ? accent : "#3AFFFFFF"),
                    BorderThickness = new Thickness(isSelected ? 2 : 1),
                    CornerRadius = new CornerRadius(6),
                    Padding = new Thickness(11, 7, 11, 7),
                    Margin = new Thickness(0, 0, 8, 6),
                    Cursor = Cursors.Hand
                };
                tabBtn.MouseEnter += (s, e) => tabBtn.Background = BrushFromHex(hoverBg);
                tabBtn.MouseLeave += (s, e) => tabBtn.Background = BrushFromHex(normBg);
                tabBtn.MouseLeftButtonUp += (s, e) =>
                {
                    double scrollPos = ScrollDetail?.VerticalOffset ?? 0;
                    _selectedRouteTabs[group.GroupId] = routeIdx;
                    RenderQuestDetail(q);
                    ScrollDetail?.ScrollToVerticalOffset(scrollPos);
                };
                tabWrap.Children.Add(tabBtn);
            }
            rootStack.Children.Add(tabWrap);

            var selRoute = group.Routes[selIdx];
            string selAccent = selRoute.IsFail ? "#F87171" : RoutePalette[selIdx % RoutePalette.Length];
            RenderSingleRouteBody(rootStack, q, selRoute, selAccent, depth, showBanner: false, bannerTitle: "");
        }
        else
        {
            // === EXPAND ALL COMPARISON MODE ===
            for (int i = 0; i < group.Routes.Count; i++)
            {
                var rt = group.Routes[i];
                string accent = rt.IsFail ? "#F87171" : RoutePalette[i % RoutePalette.Length];
                string prefixLetter = i < 6 ? ((char)('A' + i)).ToString() : (i + 1).ToString();
                int liveSt = GetRouteLiveState(rt);
                string liveTag = liveSt == 1 ? " 【▶ 当前进行中】" : (liveSt == 4 ? " 【✅ 已走此线】" : "");
                string banner = $"路线 {prefixLetter}：选择「{rt.Label}」  ·  {rt.OutcomeTag}{liveTag}";
                RenderSingleRouteBody(rootStack, q, rt, accent, depth, showBanner: true, bannerTitle: banner);
            }
        }

        outer.Child = rootStack;
        container.Children.Add(outer);
    }

    private void RenderNestedSubTree(Panel container, QuestEntry q, FlowNodeEntry group, int depth)
    {
        // LEVEL 1+ COLLAPSIBLE INDENTED TREE (方案二): each sub-choice folds/expands cleanly right inside its parent route!
        var treePanel = new StackPanel { Margin = new Thickness(12, 2, 0, 8) };

        if (!string.IsNullOrEmpty(group.ExitHint))
        {
            treePanel.Children.Add(new TextBlock
            {
                Text = $"↳ 子分支选择（另可选「{group.ExitHint}」暂不推进）",
                Foreground = BrushFromHex("#9CA3AF"),
                FontSize = Math.Max(11.5, _baseFont - 2),
                Margin = new Thickness(0, 0, 0, 5)
            });
        }

        for (int i = 0; i < group.Routes.Count; i++)
        {
            int routeIdx = i;
            var rt = group.Routes[i];
            bool isLast = (i == group.Routes.Count - 1);
            bool isExpanded = _expandAllRoutes || GetSubBranchExpanded(group, i);
            int liveSt = GetRouteLiveState(rt);
            string accent = rt.IsFail ? "#F87171" : RoutePalette[(i + 2) % RoutePalette.Length];
            string treeGlyph = isLast ? "┗━" : "┣━";
            string foldGlyph = isExpanded ? "▼" : "▶";
            string liveTag = liveSt == 1 ? " ▶进行中" : (liveSt == 4 ? " ✅已走" : (liveSt == 2 ? " ❌失败" : ""));

            var branchBox = new Border
            {
                Background = BrushFromHex(isExpanded ? "#FF151C2B" : "#FF131824"),
                BorderBrush = BrushFromHex((isExpanded ? "#99" : "#44") + accent.TrimStart('#')),
                BorderThickness = new Thickness(3, 1, 1, 1),
                CornerRadius = new CornerRadius(6),
                Margin = new Thickness(0, 0, 0, isLast ? 2 : 6)
            };
            var boxStack = new StackPanel();

            // Clickable accordion header bar
            string hdrNormBg = isExpanded ? ("#22" + accent.TrimStart('#')) : "Transparent";
            string hdrHoverBg = "#33" + accent.TrimStart('#');
            var hdrBar = new Border
            {
                Background = BrushFromHex(hdrNormBg),
                CornerRadius = isExpanded ? new CornerRadius(4, 4, 0, 0) : new CornerRadius(4),
                Padding = new Thickness(10, 7, 10, 7),
                Cursor = Cursors.Hand
            };
            var hdrGrid = new Grid();
            hdrGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            hdrGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var leftWrap = new WrapPanel { VerticalAlignment = VerticalAlignment.Center };
            leftWrap.Children.Add(new TextBlock
            {
                Text = $"{treeGlyph} {foldGlyph} 选择「{rt.Label}」",
                Foreground = BrushFromHex(isExpanded ? "#FFFFFF" : "#E5DFD2"),
                FontSize = _baseFont - 0.5,
                FontWeight = FontWeights.Bold,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 8, 0)
            });
            leftWrap.Children.Add(new Border
            {
                Background = BrushFromHex("#28" + accent.TrimStart('#')),
                CornerRadius = new CornerRadius(4),
                Padding = new Thickness(6, 1, 6, 1),
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 6, 0),
                Child = new TextBlock
                {
                    Text = rt.OutcomeTag,
                    Foreground = BrushFromHex(accent),
                    FontSize = Math.Max(11.5, _baseFont - 2),
                    FontWeight = FontWeights.SemiBold
                }
            });
            if (!string.IsNullOrEmpty(liveTag))
            {
                leftWrap.Children.Add(new TextBlock
                {
                    Text = liveTag,
                    Foreground = BrushFromHex(liveSt == 1 ? "#60A5FA" : (liveSt == 4 ? "#4ADE80" : "#F87171")),
                    FontSize = Math.Max(11.5, _baseFont - 2),
                    FontWeight = FontWeights.Bold,
                    VerticalAlignment = VerticalAlignment.Center,
                    Margin = new Thickness(0, 0, 6, 0)
                });
            }
            if (!isExpanded && rt.SummaryRewards.Count > 0)
            {
                string rwBrief = string.Join("、", rt.SummaryRewards.Take(2));
                if (rt.SummaryRewards.Count > 2) rwBrief += "…";
                leftWrap.Children.Add(new TextBlock
                {
                    Text = $"🎁 {rwBrief}",
                    Foreground = BrushFromHex("#FDE68A"),
                    FontSize = Math.Max(11.5, _baseFont - 2),
                    VerticalAlignment = VerticalAlignment.Center
                });
            }

            var rightHint = new TextBlock
            {
                Text = isExpanded ? "收起" : "展开",
                Foreground = BrushFromHex("#9CA3AF"),
                FontSize = Math.Max(11.5, _baseFont - 2.5),
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(8, 0, 0, 0)
            };
            Grid.SetColumn(leftWrap, 0);
            Grid.SetColumn(rightHint, 1);
            hdrGrid.Children.Add(leftWrap);
            hdrGrid.Children.Add(rightHint);
            hdrBar.Child = hdrGrid;

            if (!_expandAllRoutes)
            {
                hdrBar.MouseEnter += (s, e) => hdrBar.Background = BrushFromHex(hdrHoverBg);
                hdrBar.MouseLeave += (s, e) => hdrBar.Background = BrushFromHex(hdrNormBg);
                hdrBar.MouseLeftButtonUp += (s, e) =>
                {
                    double scrollPos = ScrollDetail?.VerticalOffset ?? 0;
                    string key = $"{group.GroupId}_r{routeIdx}";
                    _expandedSubBranches[key] = !isExpanded;
                    RenderQuestDetail(q);
                    ScrollDetail?.ScrollToVerticalOffset(scrollPos);
                };
            }
            boxStack.Children.Add(hdrBar);

            if (isExpanded)
            {
                var innerPad = new StackPanel { Margin = new Thickness(12, 6, 10, 8) };
                if (!string.IsNullOrEmpty(rt.Reqs))
                {
                    innerPad.Children.Add(new TextBlock
                    {
                        Text = $"⚠️ 选择条件：{rt.Reqs}",
                        Foreground = BrushFromHex("#FBBF24"),
                        FontSize = _baseFont - 1,
                        TextWrapping = TextWrapping.Wrap,
                        Margin = new Thickness(0, 0, 0, 5)
                    });
                }
                if (!string.IsNullOrEmpty(rt.Effects))
                {
                    innerPad.Children.Add(new TextBlock
                    {
                        Text = $"✨ 选项即时效果：{rt.Effects}",
                        Foreground = BrushFromHex("#FDE68A"),
                        FontSize = _baseFont - 1,
                        TextWrapping = TextWrapping.Wrap,
                        Margin = new Thickness(0, 0, 0, 5)
                    });
                }
                if (rt.SummaryRewards.Count > 0)
                {
                    var rwWrap = new WrapPanel { Margin = new Thickness(0, 0, 0, 6) };
                    rwWrap.Children.Add(new TextBlock
                    {
                        Text = "🎁 本分支奖励：",
                        Foreground = BrushFromHex("#E2C078"),
                        FontSize = Math.Max(12, _baseFont - 1.5),
                        FontWeight = FontWeights.SemiBold,
                        VerticalAlignment = VerticalAlignment.Center,
                        Margin = new Thickness(0, 0, 4, 3)
                    });
                    foreach (var rw in rt.SummaryRewards)
                    {
                        rwWrap.Children.Add(new Border
                        {
                            Background = BrushFromHex("#24D9B66B"),
                            BorderBrush = BrushFromHex("#66D9B66B"),
                            BorderThickness = new Thickness(1),
                            CornerRadius = new CornerRadius(4),
                            Padding = new Thickness(7, 2, 7, 2),
                            Margin = new Thickness(0, 0, 5, 3),
                            Child = new TextBlock { Text = rw, Foreground = BrushFromHex("#FDE68A"), FontSize = Math.Max(11.5, _baseFont - 2) }
                        });
                    }
                    innerPad.Children.Add(rwWrap);
                }
                if (rt.Nodes != null && rt.Nodes.Count > 0)
                {
                    RenderFlowNodes(innerPad, q, rt.Nodes, depth + 1, accent);
                }
                if (!string.IsNullOrEmpty(rt.TargetNote))
                {
                    string noteCol = rt.IsFail ? "#FCA5A5" : (rt.IsEnd ? "#86EFAC" : "#C7D2FE");
                    string noteBg = rt.IsFail ? "#28F87171" : (rt.IsEnd ? "#224ADE80" : "#2238BDF8");
                    string noteIcon = rt.IsFail ? "⚠️ " : (rt.IsEnd ? "🏁 " : "↪ ");
                    innerPad.Children.Add(new Border
                    {
                        Background = BrushFromHex(noteBg),
                        CornerRadius = new CornerRadius(5),
                        Padding = new Thickness(10, 6, 10, 6),
                        Margin = new Thickness(0, rt.Nodes != null && rt.Nodes.Count > 0 ? 2 : 0, 0, 2),
                        Child = new TextBlock
                        {
                            Text = noteIcon + rt.TargetNote,
                            Foreground = BrushFromHex(noteCol),
                            FontSize = _baseFont - 0.5,
                            FontWeight = FontWeights.Medium,
                            TextWrapping = TextWrapping.Wrap
                        }
                    });
                }
                boxStack.Children.Add(innerPad);
            }

            branchBox.Child = boxStack;
            treePanel.Children.Add(branchBox);
        }

        container.Children.Add(treePanel);
    }

    private void RenderSingleRouteBody(Panel container, QuestEntry q, BranchRouteEntry rt, string accentHex, int depth, bool showBanner, string bannerTitle)
    {
        var bodyBox = new Border
        {
            Background = BrushFromHex("#FF181D2B"),
            BorderBrush = BrushFromHex("#66" + accentHex.TrimStart('#')),
            BorderThickness = new Thickness(3, 1, 1, 1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(11, 9, 11, 8),
            Margin = new Thickness(0, 0, 0, showBanner ? 8 : 0)
        };
        var bodyStack = new StackPanel();

        if (showBanner)
        {
            bodyStack.Children.Add(new TextBlock
            {
                Text = bannerTitle,
                Foreground = BrushFromHex(accentHex),
                FontSize = _baseFont,
                FontWeight = FontWeights.Bold,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 6)
            });
        }

        if (!string.IsNullOrEmpty(rt.Reqs))
        {
            bodyStack.Children.Add(new TextBlock
            {
                Text = $"⚠️ 选择条件：{rt.Reqs}",
                Foreground = BrushFromHex("#FBBF24"),
                FontSize = _baseFont - 1,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 5)
            });
        }
        if (!string.IsNullOrEmpty(rt.Effects))
        {
            bodyStack.Children.Add(new TextBlock
            {
                Text = $"✨ 选项即时效果：{rt.Effects}",
                Foreground = BrushFromHex("#FDE68A"),
                FontSize = _baseFont - 1,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 5)
            });
        }
        if (rt.SummaryRewards.Count > 0)
        {
            var rwWrap = new WrapPanel { Margin = new Thickness(0, 0, 0, 7) };
            rwWrap.Children.Add(new TextBlock
            {
                Text = "🎁 本路线奖励：",
                Foreground = BrushFromHex("#E2C078"),
                FontSize = Math.Max(12, _baseFont - 1.5),
                FontWeight = FontWeights.SemiBold,
                VerticalAlignment = VerticalAlignment.Center,
                Margin = new Thickness(0, 0, 4, 3)
            });
            foreach (var rw in rt.SummaryRewards)
            {
                rwWrap.Children.Add(new Border
                {
                    Background = BrushFromHex("#24D9B66B"),
                    BorderBrush = BrushFromHex("#66D9B66B"),
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(4),
                    Padding = new Thickness(7, 2, 7, 2),
                    Margin = new Thickness(0, 0, 5, 3),
                    Child = new TextBlock { Text = rw, Foreground = BrushFromHex("#FDE68A"), FontSize = Math.Max(11.5, _baseFont - 2) }
                });
            }
            bodyStack.Children.Add(rwWrap);
        }

        if (rt.Nodes != null && rt.Nodes.Count > 0)
        {
            RenderFlowNodes(bodyStack, q, rt.Nodes, depth + 1, accentHex);
        }

        if (!string.IsNullOrEmpty(rt.TargetNote))
        {
            string noteCol = rt.IsFail ? "#FCA5A5" : (rt.IsEnd ? "#86EFAC" : "#C7D2FE");
            string noteBg = rt.IsFail ? "#28F87171" : (rt.IsEnd ? "#224ADE80" : "#2238BDF8");
            string noteIcon = rt.IsFail ? "⚠️ " : (rt.IsEnd ? "🏁 " : "↪ ");
            bodyStack.Children.Add(new Border
            {
                Background = BrushFromHex(noteBg),
                CornerRadius = new CornerRadius(5),
                Padding = new Thickness(10, 6, 10, 6),
                Margin = new Thickness(0, rt.Nodes != null && rt.Nodes.Count > 0 ? 2 : 0, 0, 2),
                Child = new TextBlock
                {
                    Text = noteIcon + rt.TargetNote,
                    Foreground = BrushFromHex(noteCol),
                    FontSize = _baseFont - 0.5,
                    FontWeight = FontWeights.Medium,
                    TextWrapping = TextWrapping.Wrap
                }
            });
        }

        bodyBox.Child = bodyStack;
        container.Children.Add(bodyBox);
    }

    private void RenderStepCard(Panel container, QuestStepEntry st, int seqNum, bool isSubRoute, bool isMerge, string routeAccentHex)
    {
        if (isMerge)
        {
            var mergeBar = new Border
            {
                Background = BrushFromHex("#22D9B66B"),
                BorderBrush = BrushFromHex("#77D9B66B"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(4),
                Padding = new Thickness(10, 4, 10, 4),
                Margin = new Thickness(0, 2, 0, 8),
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Child = new TextBlock
                {
                    Text = "⬇  以上分支路线在此汇合，继续下方主线流程  ⬇",
                    Foreground = BrushFromHex("#F5D896"),
                    FontSize = Math.Max(12, _baseFont - 1.5),
                    FontWeight = FontWeights.Bold,
                    HorizontalAlignment = HorizontalAlignment.Center
                }
            };
            container.Children.Add(mergeBar);
        }

        int cst = _engine.GetMergedStepStatus(st);
        string icon = cst == 4 ? "✅" : (cst == 1 ? "▶" : (cst == 2 ? "❌" : "○"));
        string titleCol = cst == 4 ? "#86EFAC" : (cst == 1 ? "#60A5FA" : (cst == 2 ? "#F87171" : "#F8F3EA"));
        string bgCol = cst == 1 ? "#FF1B2E4A" : (isSubRoute ? "#FF1E2436" : "#FF1B202C");
        string borderCol = cst == 1 ? "#CC60A5FA" : (st.HasBranchGroup ? "#AA38BDF8" : (isSubRoute ? "#55" + routeAccentHex.TrimStart('#') : "#44D9B66B"));

        var stepCard = new Border
        {
            Background = BrushFromHex(bgCol),
            BorderBrush = BrushFromHex(borderCol),
            BorderThickness = new Thickness(cst == 1 || st.HasBranchGroup ? 1.5 : 1),
            CornerRadius = new CornerRadius(6),
            Padding = new Thickness(13, 9, 13, 9),
            Margin = new Thickness(0, 0, 0, 7)
        };

        var sp = new StackPanel();

        var metaParts = new List<string>();
        if (!string.IsNullOrEmpty(st.Loc)) metaParts.Add($"地点：{st.Loc}");
        if (!string.IsNullOrEmpty(st.Npc)) metaParts.Add($"NPC：{st.Npc}");
        string metaStr = metaParts.Count > 0 ? $"  （{string.Join(" / ", metaParts)}）" : "";
        string stepPrefix = isSubRoute ? $"分支第 {seqNum} 步：" : $"第 {seqNum} 步：";

        var titleWrap = new WrapPanel();
        titleWrap.Children.Add(new TextBlock
        {
            Text = $"{icon} {stepPrefix}{st.Name}{metaStr}",
            Foreground = BrushFromHex(titleCol),
            FontSize = _baseFont + (isSubRoute ? 0.5 : 1),
            FontWeight = FontWeights.SemiBold,
            TextWrapping = TextWrapping.Wrap,
            LineHeight = (_baseFont + 1) * 1.4,
            VerticalAlignment = VerticalAlignment.Center
        });
        if (st.HasBranchGroup)
        {
            titleWrap.Children.Add(new Border
            {
                Background = BrushFromHex("#33A78BFA"),
                BorderBrush = BrushFromHex("#99A78BFA"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(4),
                Padding = new Thickness(7, 1, 7, 1),
                Margin = new Thickness(8, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Center,
                Child = new TextBlock
                {
                    Text = "🔀 关键分叉点",
                    Foreground = BrushFromHex("#DDD6FE"),
                    FontSize = Math.Max(11.5, _baseFont - 2),
                    FontWeight = FontWeights.Bold
                }
            });
        }
        sp.Children.Add(titleWrap);

        if (!string.IsNullOrEmpty(st.Desc))
        {
            sp.Children.Add(new TextBlock
            {
                Text = st.Desc,
                Foreground = BrushFromHex("#DDD5C7"),
                FontSize = _baseFont - (isSubRoute ? 0.5 : 0),
                TextWrapping = TextWrapping.Wrap,
                LineHeight = _baseFont * 1.46,
                Margin = new Thickness(20, 4, 0, 0)
            });
        }
        foreach (var rq in st.Reqs)
        {
            sp.Children.Add(new TextBlock
            {
                Text = $"要求：{rq}",
                Foreground = BrushFromHex("#FBBF24"),
                FontSize = _baseFont - 1,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(20, 3, 0, 0)
            });
        }

        // Only render inline option boxes when this step does NOT already have an interactive Route Tab Group right below it!
        if (!st.HasBranchGroup && st.Options != null && st.Options.Count > 0)
        {
            var optListPanel = new StackPanel { Margin = new Thickness(18, 7, 0, 2) };
            foreach (var opt in st.Options)
            {
                bool isExit = opt.Target.Contains("暂不推进");
                string optBorderHex = opt.IsFail ? "#88F87171" : (opt.IsEnd ? "#664ADE80" : (isExit ? "#33FFFFFF" : "#5538BDF8"));
                string badgeBg = opt.IsFail ? "#33F87171" : (opt.IsEnd ? "#284ADE80" : (isExit ? "#1FFFFFFF" : "#28FBBF24"));
                string badgeFg = opt.IsFail ? "#FCA5A5" : (opt.IsEnd ? "#86EFAC" : (isExit ? "#B0B8C8" : "#FDE68A"));

                var optCard = new Border
                {
                    Background = BrushFromHex("#FF141925"),
                    BorderBrush = BrushFromHex(optBorderHex),
                    BorderThickness = new Thickness(2.5, 1, 1, 1),
                    CornerRadius = new CornerRadius(5),
                    Padding = new Thickness(10, 6, 10, 6),
                    Margin = new Thickness(0, 0, 0, 5)
                };
                var optInner = new StackPanel();
                var topWrap = new WrapPanel { Orientation = Orientation.Horizontal };
                topWrap.Children.Add(new TextBlock
                {
                    Text = $"▸ 选择「{opt.Text}」",
                    Foreground = BrushFromHex("#7DD3FC"),
                    FontSize = _baseFont - 0.5,
                    FontWeight = FontWeights.SemiBold,
                    VerticalAlignment = VerticalAlignment.Center,
                    Margin = new Thickness(0, 0, 8, 2)
                });
                if (!string.IsNullOrEmpty(opt.Target))
                {
                    topWrap.Children.Add(new Border
                    {
                        Background = BrushFromHex(badgeBg),
                        CornerRadius = new CornerRadius(4),
                        Padding = new Thickness(7, 2, 7, 2),
                        VerticalAlignment = VerticalAlignment.Center,
                        Margin = new Thickness(0, 0, 0, 2),
                        Child = new TextBlock
                        {
                            Text = $"→ {opt.Target}",
                            Foreground = BrushFromHex(badgeFg),
                            FontSize = _baseFont - 1,
                            FontWeight = FontWeights.Medium,
                            TextWrapping = TextWrapping.Wrap
                        }
                    });
                }
                optInner.Children.Add(topWrap);

                if (!string.IsNullOrEmpty(opt.Reqs))
                {
                    optInner.Children.Add(new TextBlock
                    {
                        Text = $"   条件：{opt.Reqs}",
                        Foreground = BrushFromHex("#FBBF24"),
                        FontSize = _baseFont - 1.5,
                        TextWrapping = TextWrapping.Wrap,
                        Margin = new Thickness(0, 3, 0, 0)
                    });
                }
                if (!string.IsNullOrEmpty(opt.Effects))
                {
                    optInner.Children.Add(new TextBlock
                    {
                        Text = $"   效果：{opt.Effects}",
                        Foreground = BrushFromHex("#FDE68A"),
                        FontSize = _baseFont - 1.5,
                        TextWrapping = TextWrapping.Wrap,
                        Margin = new Thickness(0, 3, 0, 0)
                    });
                }

                optCard.Child = optInner;
                optListPanel.Children.Add(optCard);
            }
            sp.Children.Add(optListPanel);
        }

        if (st.Rewards.Count > 0 && !st.HasBranchGroup)
        {
            sp.Children.Add(new TextBlock
            {
                Text = $"本步奖励：{string.Join("、", st.Rewards)}",
                Foreground = BrushFromHex("#FDE68A"),
                FontSize = _baseFont - 1,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(20, 4, 0, 0)
            });
        }

        stepCard.Child = sp;
        container.Children.Add(stepCard);
    }

    private void AddSectionTitle(string text)
    {
        PanelDetail.Children.Add(new TextBlock
        {
            Text = $"◈ {text}",
            Foreground = BrushFromHex("#E2C078"),
            FontSize = _baseFont + 1.5,
            FontWeight = FontWeights.Bold,
            Margin = new Thickness(0, 14, 0, 7)
        });
    }

    private Border CreateSectionCard()
    {
        return new Border
        {
            Background = BrushFromHex("#FF1B202C"),
            BorderBrush = BrushFromHex("#44D9B66B"),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(7),
            Padding = new Thickness(14, 10, 14, 10),
            Margin = new Thickness(0, 0, 0, 5)
        };
    }

    private static string StripPrefix(string s)
    {
        if (s.StartsWith("【主线】") || s.StartsWith("【支线】")) return s.Substring(4);
        return s;
    }

    private static SolidColorBrush BrushFromHex(string hex)
    {
        return (SolidColorBrush)new BrushConverter().ConvertFromString(hex)!;
    }
}
