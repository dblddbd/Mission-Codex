using System.Text.Json.Serialization;

namespace QuestCodexOverlay;

public enum QuestLiveStatus
{
    Available,   // 未接取但已满足前置条件（当前可接）
    Locked,      // 未解锁（缺前置条件）
    Active,      // 进行中
    Completed,   // 已完成
    Failed,      // 已失败/已错失
}

public class QuestDbRoot
{
    [JsonPropertyName("version")] public int Version { get; set; }
    [JsonPropertyName("quest_count")] public int QuestCount { get; set; }
    [JsonPropertyName("maps")] public Dictionary<string, MapInfo> Maps { get; set; } = new();
    [JsonPropertyName("child_to_parent")] public Dictionary<string, int> ChildToParent { get; set; } = new();
    [JsonPropertyName("quests")] public List<QuestEntry> Quests { get; set; } = new();
}

public class MapInfo
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("region")] public string Region { get; set; } = "";
}

public class StepOptionEntry
{
    [JsonPropertyName("text")] public string Text { get; set; } = "";
    [JsonPropertyName("reqs")] public string Reqs { get; set; } = "";
    [JsonPropertyName("target")] public string Target { get; set; } = "";
    [JsonPropertyName("effects")] public string Effects { get; set; } = "";
    [JsonPropertyName("is_fail")] public bool IsFail { get; set; }
    [JsonPropertyName("is_end")] public bool IsEnd { get; set; }
}

public class QuestStepEntry
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("ids")] public List<int> Ids { get; set; } = new();
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("desc")] public string Desc { get; set; } = "";
    [JsonPropertyName("npc")] public string Npc { get; set; } = "";
    [JsonPropertyName("loc")] public string Loc { get; set; } = "";
    [JsonPropertyName("branch_tag")] public string BranchTag { get; set; } = "";
    [JsonPropertyName("has_branch_group")] public bool HasBranchGroup { get; set; }
    [JsonPropertyName("reqs")] public List<string> Reqs { get; set; } = new();
    [JsonPropertyName("opts")] public List<string> Opts { get; set; } = new();
    [JsonPropertyName("options")] public List<StepOptionEntry> Options { get; set; } = new();
    [JsonPropertyName("rewards")] public List<string> Rewards { get; set; } = new();
}

public class BranchRouteEntry
{
    [JsonPropertyName("label")] public string Label { get; set; } = "";
    [JsonPropertyName("reqs")] public string Reqs { get; set; } = "";
    [JsonPropertyName("effects")] public string Effects { get; set; } = "";
    [JsonPropertyName("summary_rewards")] public List<string> SummaryRewards { get; set; } = new();
    [JsonPropertyName("outcome_tag")] public string OutcomeTag { get; set; } = "";
    [JsonPropertyName("target_note")] public string TargetNote { get; set; } = "";
    [JsonPropertyName("is_fail")] public bool IsFail { get; set; }
    [JsonPropertyName("is_end")] public bool IsEnd { get; set; }
    [JsonPropertyName("step_count")] public int StepCount { get; set; }
    [JsonPropertyName("watch_ids")] public List<int> WatchIds { get; set; } = new();
    [JsonPropertyName("nodes")] public List<FlowNodeEntry> Nodes { get; set; } = new();
}

public class FlowNodeEntry
{
    [JsonPropertyName("type")] public string Type { get; set; } = "step";
    [JsonPropertyName("step_idx")] public int StepIdx { get; set; }
    [JsonPropertyName("is_merge")] public bool IsMerge { get; set; }
    [JsonPropertyName("group_id")] public string GroupId { get; set; } = "";
    [JsonPropertyName("prompt_step_idx")] public int PromptStepIdx { get; set; }
    [JsonPropertyName("exit_hint")] public string ExitHint { get; set; } = "";
    [JsonPropertyName("routes")] public List<BranchRouteEntry> Routes { get; set; } = new();
}

public class QuestEntry
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("cat")] public string Cat { get; set; } = "";
    [JsonPropertyName("region")] public string Region { get; set; } = "";
    [JsonPropertyName("loc")] public string Loc { get; set; } = "";
    [JsonPropertyName("all_locs")] public List<string> AllLocs { get; set; } = new();
    [JsonPropertyName("desc")] public string Desc { get; set; } = "";
    [JsonPropertyName("accept_npc")] public string AcceptNpc { get; set; } = "";
    [JsonPropertyName("accept_reqs")] public List<string> AcceptReqs { get; set; } = new();
    [JsonPropertyName("branch_hints")] public List<string> BranchHints { get; set; } = new();
    [JsonPropertyName("fail_warnings")] public List<string> FailWarnings { get; set; } = new();
    [JsonPropertyName("pre_ids")] public List<int> PreIds { get; set; } = new();
    [JsonPropertyName("no_ids")] public List<int> NoIds { get; set; } = new();
    [JsonPropertyName("rewards")] public List<string> Rewards { get; set; } = new();
    [JsonPropertyName("steps")] public List<QuestStepEntry> Steps { get; set; } = new();
    [JsonPropertyName("flow")] public List<FlowNodeEntry> Flow { get; set; } = new();
    [JsonPropertyName("child_ids")] public List<int> ChildIds { get; set; } = new();

    // Runtime computed properties
    [JsonIgnore] public QuestLiveStatus LiveStatus { get; set; } = QuestLiveStatus.Available;
    [JsonIgnore] public int ActiveStepId { get; set; } = 0;
    [JsonIgnore] public string ActiveStepName { get; set; } = "";
    [JsonIgnore] public string StatusLabel => LiveStatus switch
    {
        QuestLiveStatus.Completed => "已完成",
        QuestLiveStatus.Active => "进行中",
        QuestLiveStatus.Failed => "已失败",
        QuestLiveStatus.Available => "当前可接",
        QuestLiveStatus.Locked => "未解锁",
        _ => "未接取"
    };
    [JsonIgnore] public string StatusColorHex => LiveStatus switch
    {
        QuestLiveStatus.Completed => "#4ADE80",
        QuestLiveStatus.Active => "#60A5FA",
        QuestLiveStatus.Failed => "#F87171",
        QuestLiveStatus.Available => "#FBBF24",
        QuestLiveStatus.Locked => "#9CA3AF",
        _ => "#9CA3AF"
    };
    [JsonIgnore] public string CatColorHex => Cat == "主线" ? "#F59E0B" : "#38BDF8";
}

public class LiveStatePacket
{
    [JsonPropertyName("source")] public string Source { get; set; } = "";
    [JsonPropertyName("in_game")] public bool InGame { get; set; }
    [JsonPropertyName("map")] public string Map { get; set; } = "";
    [JsonPropertyName("count")] public int Count { get; set; }
    [JsonPropertyName("ts")] public long Ts { get; set; }
    [JsonPropertyName("states")] public Dictionary<string, int> States { get; set; } = new();
}

public class LocationGroupItem
{
    public string Key { get; set; } = "";        // "__ALL__", "__CURRENT__", or exact Location name
    public string DisplayName { get; set; } = "";
    public string Region { get; set; } = "";
    public bool IsHeader { get; set; }
    public int TotalCount { get; set; }
    public int CompletedCount { get; set; }
    public int ActiveCount { get; set; }
    public int AvailableCount { get; set; }
    public string CountText => IsHeader ? "" : $"{CompletedCount}/{TotalCount}";
    public string DotColor => ActiveCount > 0 ? "#60A5FA" : (AvailableCount > 0 ? "#FBBF24" : (CompletedCount == TotalCount && TotalCount > 0 ? "#4ADE80" : "#555B6E"));
}
