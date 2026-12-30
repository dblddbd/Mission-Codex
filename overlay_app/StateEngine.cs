using System.IO;
using System.IO.Compression;
using System.Text;
using System.Text.Json;

namespace QuestCodexOverlay;

public class StateEngine
{
    public QuestDbRoot Db { get; private set; } = new();
    public Dictionary<int, int> RawStates { get; private set; } = new(); // QuestId -> EQuestStep (1=Active, 2=Failed, 4=Done)
    public string SourceLabel { get; private set; } = "未检测到进度";
    public bool IsLiveUe4ss { get; private set; }
    public string CurrentMapRaw { get; private set; } = "";
    public string CurrentMapDisplay { get; private set; } = "";

    private readonly string _baseDir;
    private readonly string _liveStatePath;
    private DateTime _lastLiveWrite = DateTime.MinValue;
    private DateTime _lastSavWrite = DateTime.MinValue;
    private string _lastSavPath = "";
    private int _liveMissTicks = 0;

    public StateEngine()
    {
        _baseDir = AppContext.BaseDirectory;
        _liveStatePath = Path.Combine(_baseDir, "live_state.json");
        LoadDatabase();
    }

    private void LoadDatabase()
    {
        string[] candidates =
        {
            Path.Combine(_baseDir, "quests_db.json"),
            Path.Combine(_baseDir, "..", "data", "quests_db.json"),
            Path.Combine(_baseDir, "..", "..", "..", "..", "data", "quests_db.json"),
        };
        foreach (var path in candidates)
        {
            if (File.Exists(path))
            {
                var json = File.ReadAllText(path, Encoding.UTF8);
                Db = JsonSerializer.Deserialize<QuestDbRoot>(json) ?? new QuestDbRoot();
                return;
            }
        }
    }

    public bool PollState(bool force = false)
    {
        // Priority 1: Live UE4SS in-memory state pushed by main.lua
        if (TryLoadUe4ssLiveState(force, out bool changedLive))
        {
            if (changedLive || force) RecomputeQuestStatuses();
            return changedLive || force;
        }

        // Priority 2: Fallback to newest local .sav file (also works offline / before entering save)
        if (TryLoadNewestSaveGame(force, out bool changedSav))
        {
            if (changedSav || force) RecomputeQuestStatuses();
            return changedSav || force;
        }

        if (force) RecomputeQuestStatuses();
        return force;
    }

    private bool TryLoadUe4ssLiveState(bool force, out bool changed)
    {
        changed = false;
        if (!File.Exists(_liveStatePath))
        {
            // Tolerate a 1-2 tick gap during Lua's atomic rename so UI never flickers back to save-file mode
            if (IsLiveUe4ss && !force && _liveMissTicks < 2)
            {
                _liveMissTicks++;
                return true;
            }
            return false;
        }

        try
        {
            var mtime = File.GetLastWriteTimeUtc(_liveStatePath);
            // Consider UE4SS live state active if updated within the last 18 seconds (heartbeat is every 5s)
            if ((DateTime.UtcNow - mtime).TotalSeconds > 18) return false;

            _liveMissTicks = 0;
            if (!force && mtime == _lastLiveWrite && IsLiveUe4ss) return true;

            string text;
            using (var fs = new FileStream(_liveStatePath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var sr = new StreamReader(fs, Encoding.UTF8))
                text = sr.ReadToEnd();

            var pkt = JsonSerializer.Deserialize<LiveStatePacket>(text);
            if (pkt == null || !pkt.InGame) return false;

            var next = new Dictionary<int, int>();
            foreach (var kv in pkt.States)
            {
                if (int.TryParse(kv.Key, out int qid))
                    next[qid] = kv.Value;
            }

            string nextMapRaw = pkt.Map ?? "";
            bool dataChanged = !IsLiveUe4ss ||
                               !string.Equals(CurrentMapRaw, nextMapRaw, StringComparison.Ordinal) ||
                               !DictionariesEqual(RawStates, next);

            _lastLiveWrite = mtime;
            if (dataChanged || force)
            {
                RawStates = next;
                CurrentMapRaw = nextMapRaw;
                CurrentMapDisplay = ResolveMapDisplay(CurrentMapRaw);
                IsLiveUe4ss = true;
                SourceLabel = $"UE4SS 实时内存 ({next.Count} 条记录)";
                changed = true;
            }
            return true;
        }
        catch
        {
            if (IsLiveUe4ss && !force && _liveMissTicks < 2)
            {
                _liveMissTicks++;
                return true;
            }
            return false;
        }
    }

    private static bool DictionariesEqual(Dictionary<int, int> a, Dictionary<int, int> b)
    {
        if (a.Count != b.Count) return false;
        foreach (var kv in a)
        {
            if (!b.TryGetValue(kv.Key, out int v) || v != kv.Value) return false;
        }
        return true;
    }

    private string ResolveMapDisplay(string raw)
    {
        if (string.IsNullOrWhiteSpace(raw)) return "";
        var clean = raw.Trim();
        if (clean.StartsWith("UEDPIE_0_", StringComparison.OrdinalIgnoreCase))
            clean = clean.Substring(9);
        var key = clean.ToLowerInvariant();
        if (Db.Maps.TryGetValue(key, out var mi) && !string.IsNullOrEmpty(mi.Name))
            return mi.Name;
        // Try matching without trailing _P or with _P
        if (Db.Maps.TryGetValue(key + "_p", out var mi2) && !string.IsNullOrEmpty(mi2.Name))
            return mi2.Name;
        return clean;
    }

    private bool TryLoadNewestSaveGame(bool force, out bool changed)
    {
        changed = false;
        var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Wandering_Sword", "Saved");
        if (!Directory.Exists(root)) return false;

        var candidates = new List<FileInfo>();
        try
        {
            foreach (var dir in Directory.GetDirectories(root))
            {
                var sg = Path.Combine(dir, "SaveGames");
                if (!Directory.Exists(sg)) continue;
                foreach (var f in new DirectoryInfo(sg).GetFiles("*.sav"))
                {
                    // Skip global config/settings saves (e.g. JHSaveConfig.sav) that contain no Quests data!
                    if (f.Name.Contains("Config", StringComparison.OrdinalIgnoreCase) ||
                        f.Name.Contains("Setting", StringComparison.OrdinalIgnoreCase) ||
                        f.Name.Contains("System", StringComparison.OrdinalIgnoreCase))
                        continue;
                    candidates.Add(f);
                }
            }
        }
        catch { return false; }

        if (candidates.Count == 0) return false;
        candidates.Sort((a, b) => b.LastWriteTimeUtc.CompareTo(a.LastWriteTimeUtc));

        foreach (var cand in candidates)
        {
            if (!force && cand.FullName == _lastSavPath && cand.LastWriteTimeUtc == _lastSavWrite && !IsLiveUe4ss)
                return true;

            try
            {
                var states = ParseWanderingSwordSav(cand.FullName);
                // If this save had no Quests block and there are other saves, keep checking
                if (states.Count == 0 && candidates.Count > 1) continue;

                bool dataChanged = IsLiveUe4ss ||
                                   cand.FullName != _lastSavPath ||
                                   !DictionariesEqual(RawStates, states);

                _lastSavPath = cand.FullName;
                _lastSavWrite = cand.LastWriteTimeUtc;
                if (dataChanged || force)
                {
                    RawStates = states;
                    IsLiveUe4ss = false;
                    CurrentMapRaw = "";
                    CurrentMapDisplay = "";
                    SourceLabel = $"存档同步：{cand.Name} ({states.Count} 条记录)";
                    changed = true;
                }
                return true;
            }
            catch
            {
                continue;
            }
        }
        return false;
    }

    public static Dictionary<int, int> ParseWanderingSwordSav(string savPath)
    {
        var result = new Dictionary<int, int>();
        byte[] fileBytes;
        using (var fs = new FileStream(savPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
        {
            fileBytes = new byte[fs.Length];
            fs.ReadExactly(fileBytes);
        }
        if (fileBytes.Length < 16) return result;

        // 12-byte header + standard zlib stream (78 9c ...)
        byte[] raw;
        using (var ms = new MemoryStream(fileBytes, 12, fileBytes.Length - 12))
        using (var zs = new ZLibStream(ms, CompressionMode.Decompress))
        using (var outMs = new MemoryStream())
        {
            zs.CopyTo(outMs);
            raw = outMs.ToArray();
        }

        int pQuests = FindBytes(raw, Encoding.ASCII.GetBytes("Quests\0"), 0);
        if (pQuests < 0) return result;
        int pStruct = FindBytes(raw, Encoding.ASCII.GetBytes("StructProperty\0"), pQuests);
        if (pStruct < 0) return result;
        int count = BitConverter.ToInt32(raw, pStruct + 16);

        int pSpec = FindBytes(raw, Encoding.ASCII.GetBytes("QuestSpec\0"), pQuests);
        if (pSpec < 0) return result;
        int cur = pSpec + 27;

        for (int i = 0; i < count && cur + 17 <= raw.Length; i++)
        {
            int qid = BitConverter.ToInt32(raw, cur);
            byte st = raw[cur + 4];
            uint pcnt = BitConverter.ToUInt32(raw, cur + 5);
            if (pcnt > 64) break;
            cur += 9 + (int)pcnt * 9 + 8;
            result[qid] = st;
        }
        return result;
    }

    private static int FindBytes(byte[] haystack, byte[] needle, int start)
    {
        for (int i = start; i <= haystack.Length - needle.Length; i++)
        {
            bool ok = true;
            for (int j = 0; j < needle.Length; j++)
            {
                if (haystack[i + j] != needle[j]) { ok = false; break; }
            }
            if (ok) return i;
        }
        return -1;
    }

    public int GetRawStep(int questId) => RawStates.TryGetValue(questId, out int st) ? st : 0;

    public int GetMergedStepStatus(QuestStepEntry step)
    {
        if (step.Ids == null || step.Ids.Count == 0)
            return GetRawStep(step.Id);
        int best = 0;
        foreach (var id in step.Ids)
        {
            int st = GetRawStep(id);
            if (st == 1) return 1; // Active wins
            if (st == 4) best = 4; // Completed overrides Failed/None
            else if (st == 2 && best == 0) best = 2;
        }
        return best;
    }

    private void RecomputeQuestStatuses()
    {
        foreach (var q in Db.Quests)
        {
            int st = GetRawStep(q.Id);
            q.ActiveStepId = 0;
            q.ActiveStepName = "";

            // Find active or failed child step if any
            int activeChildId = 0;
            string activeChildName = "";
            bool anyChildActive = false;
            bool anyChildDone = false;
            bool anyChildFailed = false;

            foreach (var step in q.Steps)
            {
                int cst = GetMergedStepStatus(step);
                if (cst == 1)
                {
                    anyChildActive = true;
                    activeChildId = step.Id;
                    activeChildName = step.Name;
                }
                else if (cst == 4) anyChildDone = true;
                else if (cst == 2) anyChildFailed = true;
            }
            // Also inspect hidden children
            foreach (var cid in q.ChildIds)
            {
                int cst = GetRawStep(cid);
                if (cst == 1) anyChildActive = true;
                else if (cst == 2) anyChildFailed = true;
            }

            if (st == 4)
            {
                q.LiveStatus = QuestLiveStatus.Completed;
            }
            else if (st == 2)
            {
                q.LiveStatus = QuestLiveStatus.Failed;
            }
            else if (st == 1 || anyChildActive)
            {
                q.LiveStatus = QuestLiveStatus.Active;
                q.ActiveStepId = activeChildId;
                q.ActiveStepName = activeChildName;
            }
            else if (anyChildFailed && !anyChildDone)
            {
                q.LiveStatus = QuestLiveStatus.Failed;
            }
            else
            {
                // Not yet accepted: check PreIds & NoIds!
                bool blockedByConflict = false;
                foreach (var nid in q.NoIds)
                {
                    int nst = GetRawStep(nid);
                    if (nst == 1 || nst == 4) { blockedByConflict = true; break; }
                }

                if (blockedByConflict)
                {
                    q.LiveStatus = QuestLiveStatus.Failed; // Missed / mutually exclusive
                }
                else
                {
                    bool allPreMet = true;
                    foreach (var pid in q.PreIds)
                    {
                        if (GetRawStep(pid) != 4) { allPreMet = false; break; }
                    }
                    q.LiveStatus = allPreMet ? QuestLiveStatus.Available : QuestLiveStatus.Locked;
                }
            }
        }
    }
}
