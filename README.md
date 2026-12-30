# Wandering Sword — Quest Codex (《逸剑风云决》全江湖任务图鉴 Mod)

An open-source, read-only in-game Quest Codex & live progress tracker overlay for **Wandering Sword (《逸剑风云决》)** powered by **UE4SS** and a **WPF (.NET 8)** floating panel (`F6`).

---

## English Overview (For Nexus Mods Security Review & Players)

### What This Mod Does
- **100% Read-Only & Offline**: Makes **zero network requests**, **zero telemetry**, and **zero modifications** to game saves, game executables, or `.pak` assets.
- **UE4SS Lua Bridge (`ue4ss_mod/QuestCodex/Scripts/main.lua`)**:
  - Hooks read-only quest state events on `UQuestManager` (`JumpStep`, `FailQuest`, `ClearAllQuest`, `ClearChildQuest`) and reads `PlayerController -> GetWorld() -> GetFName()`.
  - Atomically writes the player's current quest step IDs and current map name to a local JSON file (`overlay/live_state.json`).
  - Launches the companion WPF overlay (`overlay/QuestCodexOverlay.exe --ue4ss-mode`).
- **WPF Floating Overlay (`overlay_app/`)**:
  - Standard C# / WPF application targeting `net8.0-windows` with **zero third-party NuGet dependencies**.
  - Displays all **307** main & side quests grouped by region and location, with real-time status (`Active`, `Available`, `Completed`, `Locked`, `Failed`), prerequisites, NPC relocation/spawn prerequisites, party/goodwill/item branch hints, missable warnings, rewards, and an interactive **Route Tab + Collapsible Sub-Tree** flow viewer.
  - Registers global hotkey `F6` via Win32 `RegisterHotKey` to toggle visibility and automatically shuts down when `JH-Win64-Shipping.exe` exits.
  - Falls back to read-only parsing of the newest local `.sav` file (`%LOCALAPPDATA%\Wandering_Sword\Saved\*\SaveGames\*.sav`) when opened standalone outside the game.
- **Data Extraction Tools (`tools/`)**:
  - Python scripts that read vanilla game DataTables (`Quests`, `NPCs`, `Maps`, `Items`, `Skills`, `Guilds`, `GlobalTrigger`), `.locres` strings, `.umap` NPC placements/triggers, and Blueprint Kismet bytecode from the user's own local `Wandering_Sword-WindowsNoEditor.pak` to generate `data/quests_db.json` and `data/quest_ids.lua`.

---

## Repository Structure

```text
Mission-Codex/
├── overlay_app/                 # Full C# / WPF source code for QuestCodexOverlay.exe
│   ├── QuestCodexOverlay.csproj # .NET 8 Windows WPF project (no external NuGet packages)
│   ├── App.xaml / App.xaml.cs   # Application entry point & theme resources
│   ├── MainWindow.xaml / .cs    # Main overlay UI, F6 hotkey, Route Tabs & Collapsible Sub-Trees
│   ├── Models.cs                # JSON models for quests_db.json & live_state.json
│   └── StateEngine.cs           # Live UE4SS JSON polling + offline .sav read-only parser
├── ue4ss_mod/
│   └── QuestCodex/
│       ├── enabled.txt          # UE4SS mod enable marker
│       └── Scripts/main.lua     # UE4SS Lua bridge reading UQuestManager in memory
├── data/
│   ├── quests_db.json           # Generated 307-quest database (plain UTF-8 JSON)
│   └── quest_ids.lua            # Quest ID watch list used by main.lua
├── tools/
│   ├── build_quest_db.py        # Reproducible database generator from vanilla game .pak
│   ├── ue4_datatable.py         # Minimal UE4.26 DataTable / UExp reader
│   └── pak_v11.py               # Minimal UE4 v11 .pak archive reader
└── .github/workflows/build.yml  # Automated GitHub Actions build & release workflow
```

---

## How to Build from Source

### Prerequisites
- **Windows 10 / 11 (x64)**
- **[.NET 8.0 SDK](https://dotnet.microsoft.com/en-us/download/dotnet/8.0)** (for compiling `QuestCodexOverlay.exe`)
- *(Optional)* **Python 3.10+** (only needed if you want to regenerate `data/quests_db.json` from a local Steam installation of *Wandering Sword*)

### Option A: Build Self-Contained Single-File Overlay (No .NET Runtime Required for Players)
Run from the repository root:

```powershell
dotnet publish overlay_app/QuestCodexOverlay.csproj `
  -c Release `
  -r win-x64 `
  --self-contained true `
  -p:PublishSingleFile=true `
  -p:IncludeNativeLibrariesForSelfExtract=true `
  -p:EnableCompressionInSingleFile=true `
  -p:DebugType=none `
  -o build/overlay_standalone
```

The compiled executable is output to `build/overlay_standalone/QuestCodexOverlay.exe`.

### Option B: Build Lightweight Framework-Dependent Overlay (~200 KB)
Requires [.NET 8 Desktop Runtime (x64)](https://dotnet.microsoft.com/en-us/download/dotnet/8.0) on the user's machine:

```powershell
dotnet publish overlay_app/QuestCodexOverlay.csproj `
  -c Release `
  -r win-x64 `
  --self-contained false `
  -p:PublishSingleFile=true `
  -p:DebugType=none `
  -o build/overlay_light
```

### Assemble the UE4SS Mod Folder
Copy the compiled `QuestCodexOverlay.exe` together with `data/quests_db.json` and `data/quest_ids.lua` into `ue4ss_mod/QuestCodex/overlay/`:

```text
<GameDir>/Wandering_Sword/Binaries/Win64/ue4ss/Mods/QuestCodex/
├── enabled.txt
├── Scripts/
│   └── main.lua
└── overlay/
    ├── QuestCodexOverlay.exe
    ├── quests_db.json
    └── quest_ids.lua
```

Install [RE-UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) (UE4.26) into `<GameDir>/Wandering_Sword/Binaries/Win64/`, and add `QuestCodex : 1` to `ue4ss/Mods/mods.txt`.

### (Optional) Regenerate `data/quests_db.json` & `data/quest_ids.lua`
If you have *Wandering Sword* installed via Steam:

```powershell
python tools/build_quest_db.py --pak "D:\SteamLibrary\steamapps\common\Wandering Sword\Wandering_Sword\Content\Paks\Wandering_Sword-WindowsNoEditor.pak" --out data
```

---

## 中文简介与使用说明

### 模组功能
- 收录《逸剑风云决》全游戏 **307 个主线与支线任务**（全部 307/307 精准地点归属），通过 **UE4SS** 实时读取内存中的任务状态与当前所在地图，零修改游戏本体与存档。
- 游戏内按 **`F6`** 一键呼出/隐藏悬浮任务图鉴，**`F7`** 强制刷新，**`ESC`** 隐藏并返回游戏，支持 **`A- / A+`** 自由调节字号（12px–22px）与透明度调节。
- 完整展示：接取 NPC、接取地点与涉及地点、前置任务与 NPC 跨图迁移/现身前置、队友/好感度/道具隐藏分支提示、失败与永久错失警告、奖励汇总，以及 **「第一层主分叉路线标签页 + 路线内可折叠树状大纲」** 流程视图（支持一键切换全部展开对比）。
- 不开游戏时双击 `QuestCodexOverlay.exe` 也可自动读取本地最新存档离线查攻略。

### 安装方式
1. 前往 [RE-UE4SS 官方发布页](https://github.com/UE4SS-RE/RE-UE4SS/releases) 安装适配 UE4.26 的 UE4SS 至游戏 `Wandering_Sword\Binaries\Win64\` 目录（若下载的是 Releases 里的完整整合包则已内置）。
2. 将 `QuestCodex` 文件夹放入 `Wandering_Sword\Binaries\Win64\ue4ss\Mods\`，在 `mods.txt` 中启用 `QuestCodex : 1`。
3. 游戏画面设置请选择 **无边框全屏** 或 **窗口化**（独占全屏可能遮挡悬浮窗），进游戏后按 **`F6`** 即可使用。

---

## License
Released under the [MIT License](LICENSE).
