import os, sys, re, json, struct, zlib, argparse
from collections import Counter, defaultdict, deque
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from pak_v11 import Pak
from ue4_datatable import UExpReader, read_fstring

DEFAULT_PAK = os.environ.get(
    "WANDERING_SWORD_PAK",
    r"C:\Program Files (x86)\Steam\steamapps\common\Wandering Sword\Wandering_Sword\Content\Paks\Wandering_Sword-WindowsNoEditor.pak"
)
MAIN_PAK = DEFAULT_PAK
OUT_DIR = os.path.join(os.path.dirname(_HERE), "data")


def parse_locres(raw):
    ver = raw[16]
    p = struct.unpack_from("<q", raw, 17)[0]
    cnt = struct.unpack_from("<i", raw, p)[0]; p += 4
    ss = []
    for _ in range(cnt):
        n = struct.unpack_from("<i", raw, p)[0]; p += 4
        if n > 0:
            s = raw[p:p+n].decode("latin-1", "replace").rstrip("\x00"); p += n
        elif n < 0:
            s = raw[p:p-2*n].decode("utf-16le", "replace").rstrip("\x00"); p += -2*n
        else:
            s = ""
        if ver >= 2: p += 4
        ss.append(s)
    p = 25 + (4 if ver >= 2 else 0)
    ns_cnt = struct.unpack_from("<I", raw, p)[0]; p += 4
    res = {}
    for _ in range(ns_cnt):
        if ver >= 3: p += 4
        n = struct.unpack_from("<i", raw, p)[0]; p += 4
        ns = raw[p:p+n].decode("latin-1", "replace").rstrip("\x00") if n > 0 else (raw[p:p-2*n].decode("utf-16le", "replace").rstrip("\x00") if n < 0 else "")
        p += n if n > 0 else -2*n
        kc = struct.unpack_from("<I", raw, p)[0]; p += 4
        d = {}
        for _ in range(kc):
            if ver >= 3: p += 4
            n = struct.unpack_from("<i", raw, p)[0]; p += 4
            k = raw[p:p+n].decode("latin-1", "replace").rstrip("\x00") if n > 0 else (raw[p:p-2*n].decode("utf-16le", "replace").rstrip("\x00") if n < 0 else "")
            p += n if n > 0 else -2*n
            p += 4
            idx = struct.unpack_from("<i", raw, p)[0]; p += 4
            d[k] = ss[idx] if 0 <= idx < len(ss) else ""
        res[ns] = d
    return res


def clean_rich(s):
    if not s: return ""
    s = re.sub(r"</?[A-Za-z0-9_]*>", "", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n").strip()
    return s


REGION_MAP = {
    "ZhongYuan": "中原",
    "JiangNan": "江南",
    "GuanWai": "关外",
    "DaMo": "西域/大漠",
    "XiYu": "西域/大漠",
    "NangJiang": "南疆",
    "NanJiang": "南疆",
    "DongHai": "东海",
    "DongHaiXianZong": "东海",
    "ShuZhong": "蜀中",
    "TianShan": "天山",
    "WorldMap": "大地图",
    "World": "大地图",
    "StartMap": "序章",
    "MinJianShanZhuang": "江南",
    "ShaoLinSi": "中原",
    "WuDang": "中原",
    "WuDangPai": "中原",
    "GaiBang": "中原",
    "LiuShanMen": "中原",
    "PingKang": "中原",
    "GuSu": "江南",
    "XuanHuoJiao": "西域/大漠",
    "TianJianZong": "中原",
    "WuXianJiao": "南疆",
    "PiLiMen": "南疆",
    "ChangShengDian": "南疆",
}

VIEW_REGION_OVERRIDE = {
    "武当派": "中原",
    "武当药谷": "中原",
    "武当禁地": "中原",
    "少林寺": "中原",
    "少林寺后殿": "中原",
    "少林寺后山": "中原",
    "少林后殿": "中原",
    "少林山脚": "中原",
    "少林小路": "中原",
    "平康城": "中原",
    "平康城包间": "中原",
    "洛村": "中原",
    "程家村": "江南",
    "名剑山庄": "江南",
    "梧桐村": "江南",
    "谭城": "江南",
    "仙人渡": "江南",
    "阎浮镇": "江南",
    "丐帮分舵": "江南",
    "黎城": "西域/大漠",
    "葬龙谷": "西域/大漠",
    "天龙帮暗道": "西域/大漠",
    "天山": "天山",
    "豫村": "天山",
    "石屏村": "南疆",
}

MAP_DISPLAY_CLEAN = {
    "开场cg场景": ("葬龙谷", "西域/大漠"),
    "峋谷关外1": ("峋谷关外", "西域/大漠"),
}

WORLD_OR_GENERIC_NAMES = {"大地图/江湖奇遇", "世界地图", "客房", "客栈", "民居", "山洞", "密室", "帐篷", "大殿", "内室", "后殿", "厢房", "测试地图"}
DLC2_MAP_NAMES = {"游仙村", "灵龟岛", "蜃楼海域", "仙猿山"}

NPC_HOME_FALLBACK = {
    "张樵夫": ("梧桐村", "江南"),
    "裁缝-薛氏": ("梧桐村", "江南"),
    "郎中-孙老": ("梧桐村", "江南"),
    "卫霍": ("梧桐村", "江南"),
    "道玄": ("武当派", "中原"),
    "道妙": ("武当派", "中原"),
    "道通": ("武当派", "中原"),
    "道微": ("武当派", "中原"),
    "清虚道长": ("武当派", "中原"),
    "清霄道长": ("武当派", "中原"),
    "元启": ("武当派", "中原"),
    "莫问": ("武当派", "中原"),
    "慧达": ("少林寺", "中原"),
    "洪掌柜": ("谭城", "江南"),
    "成老": ("黎城", "西域/大漠"),
    "骆娴": ("黎城", "西域/大漠"),
    "胡员外": ("仙人渡", "江南"),
    "猪倌": ("程家村", "江南"),
    "上官虹": ("青木舫", "江南"),
    "司马铃": ("青木舫", "江南"),
    "村长-寨阿龙": ("石屏村", "南疆"),
    "隆村长": ("豫村", "天山"),
}

DIRECT_MAP_DIR = {
    "minjianshanzhuang": ("名剑山庄", "江南"),
    "shaolinsi": ("少林寺", "中原"),
    "wudang": ("武当派", "中原"),
    "wudangpai": ("武当派", "中原"),
    "gaibang": ("丐帮总舵", "中原"),
    "liushanmen": ("六扇门", "中原"),
    "pingkang": ("平康城", "中原"),
    "gusu": ("姑苏城", "江南"),
    "xuanhuojiao": ("玄火教", "西域/大漠"),
    "tianjianzong": ("天剑宗", "中原"),
    "wuxianjiao": ("五仙教", "南疆"),
    "pilimen": ("霹雳门", "南疆"),
    "changshengdian": ("长生殿", "南疆"),
    "world": ("大地图/江湖奇遇", "大地图"),
}

GENERIC_INDOOR_NAMES = {"客房", "客栈", "民居", "山洞", "密室", "帐篷", "大殿", "内室", "后殿", "厢房", "测试地图"}
IGNORE_MAP_FOLDERS = {"map02", "test", "testmap", "dev"}

ATTR_NAMES = {
    1: "气血上限", 2: "真气上限", 3: "攻击", 4: "防御", 5: "集气速度",
    6: "身法", 7: "力道", 8: "根骨", 9: "经脉", 10: "暴击", 11: "闪避",
    12: "剑法精通", 13: "刀法精通", 14: "拳掌精通", 15: "棍法精通", 16: "暗器精通",
    28: "锻造经验", 49: "制衣经验", 62: "钓鱼经验", 64: "烹饪经验", 66: "炼丹经验", 68: "采集经验",
}


def main():
    global MAIN_PAK, OUT_DIR
    parser = argparse.ArgumentParser(description="Extract Wandering Sword quest database from vanilla .pak")
    parser.add_argument("--pak", default=MAIN_PAK, help="Path to Wandering_Sword-WindowsNoEditor.pak")
    parser.add_argument("--out", default=OUT_DIR, help="Output directory for quests_db.json and quest_ids.lua")
    args = parser.parse_args()
    MAIN_PAK = args.pak
    OUT_DIR = args.out
    os.makedirs(OUT_DIR, exist_ok=True)
    if hasattr(sys.stdout, "reconfigure"):
        try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    print("Opening MAIN_PAK...")
    mp = Pak(MAIN_PAK)
    loc = {}
    loc_files = [
        "../../../Wandering_Sword/Content/Localization/Quests任务表/zh-Hans/Quests任务表.locres",
        "../../../Wandering_Sword/Content/Localization/Npc/zh-Hans/Npc.locres",
        "../../../Wandering_Sword/Content/Localization/Buff与道具/zh-Hans/Buff与道具.locres",
        "../../../Wandering_Sword/Content/Localization/系统/zh-Hans/系统.locres",
        "../../../Wandering_Sword/Content/Localization/Skills技能表/zh-Hans/Skills技能表.locres",
    ]
    for lk in loc_files:
        if lk in mp.entries:
            for ns, kv in parse_locres(mp.read_file(lk)).items():
                loc.setdefault(ns, {}).update(kv)

    def load_dt(t):
        return UExpReader(
            mp.read_file(f"../../../Wandering_Sword/Content/JH/Tables/{t}.uasset"),
            mp.read_file(f"../../../Wandering_Sword/Content/JH/Tables/{t}.uexp"),
            loc
        ).read_datatable()

    maps_dt = load_dt("Maps")
    npcs_dt = load_dt("NPCs")
    items_dt = load_dt("Items")
    skills_dt = load_dt("Skills")
    guilds_dt = load_dt("Guilds")
    agg_dt = load_dt("Aggregation")
    npc_agg_dt = load_dt("NPCAggregation")
    quests_dt = load_dt("Quests")
    gtrig_dt = load_dt("GlobalTrigger")

    # 1. Build MapName -> (ViewName, Region) and Folder -> (ViewName, Region)
    map_by_name = {}
    map_by_folder = {}
    for _, m in maps_dt.items():
        mname = m.get("MapName", "")
        vname = clean_rich(m.get("ViewName", ""))
        if not vname or vname in ("测试地图", "None"):
            continue
        reg = ""
        dfs = str(m.get("DefaultFightSetting", ""))
        m_reg = re.search(r"/Game/JH/Maps/([^/]+)/([^/]+)/", dfs)
        if m_reg:
            reg = REGION_MAP.get(m_reg.group(1), m_reg.group(1))
            folder = m_reg.group(2)
            reg_final = VIEW_REGION_OVERRIDE.get(vname) or reg
            map_by_folder.setdefault(folder.lower(), (vname, reg_final))
        reg = VIEW_REGION_OVERRIDE.get(vname) or reg
        if mname:
            if vname in MAP_DISPLAY_CLEAN:
                vname, reg = MAP_DISPLAY_CLEAN[vname]
            map_by_name[mname.lower()] = (vname, reg)
            mnum = re.match(r"LV_(\d+)(?:_|$)", mname, re.I)
            if mnum:
                if mname.lower().endswith("_p"):
                    map_by_folder[f"map{mnum.group(1)}"] = (vname, reg)
                else:
                    map_by_folder.setdefault(f"map{mnum.group(1)}", (vname, reg))

    for k in mp.entries:
        if "/Wandering_Sword/Content/JH/Maps/" in k and k.endswith(".umap"):
            parts = k.split("/Wandering_Sword/Content/JH/Maps/")[1].split("/")
            if len(parts) >= 3:
                rkey, folder, fname = parts[0], parts[1], parts[-1][:-5]
                reg = REGION_MAP.get(rkey, rkey)
                fl = fname.lower()
                if fl in map_by_name:
                    vn, old_r = map_by_name[fl]
                    final_r = VIEW_REGION_OVERRIDE.get(vn) or old_r or reg
                    map_by_name[fl] = (vn, final_r)
                    # Prefer primary _P map over indoor submaps (_P1, _P2, _S1, etc.)!
                    is_primary_p = bool(re.search(r"_p$", fl))
                    if is_primary_p or folder.lower() not in map_by_folder:
                        map_by_folder[folder.lower()] = (vn, final_r)
                    mnum = re.match(r"(Map\d+)", folder, re.I)
                    if mnum:
                        if is_primary_p or mnum.group(1).lower() not in map_by_folder:
                            map_by_folder[mnum.group(1).lower()] = (vn, final_r)

    def resolve_map_from_path(s):
        if not s or s == "None": return None
        m = re.search(r"/Game/JH/Maps/([^/]+)/([^/]+)/", str(s))
        if not m:
            m = re.search(r"/Wandering_Sword/Content/JH/Maps/([^/]+)/([^/]+)/", str(s))
        if m:
            rkey, folder = m.group(1), m.group(2)
            if folder.lower() in IGNORE_MAP_FOLDERS:
                return None
            if folder.lower() in ("quest", "quests", "cg", "npc", "textures", "audio"):
                if rkey.lower() in DIRECT_MAP_DIR:
                    return DIRECT_MAP_DIR[rkey.lower()]
                if rkey.lower() in map_by_folder:
                    return map_by_folder[rkey.lower()]
                return None
            if folder.lower() in map_by_folder:
                return map_by_folder[folder.lower()]
            if folder.lower() in DIRECT_MAP_DIR:
                return DIRECT_MAP_DIR[folder.lower()]
            m2 = re.match(r"(Map\d+)", folder, re.I)
            if m2 and m2.group(1).lower() in map_by_folder:
                return map_by_folder[m2.group(1).lower()]
            return None
        return None

    def resolve_umap_loc(umap_pak_key):
        # First check exact filename in map_by_name, then folder!
        fname = os.path.basename(umap_pak_key)[:-5].lower()
        if fname in map_by_name:
            return map_by_name[fname]
        # Strip _s / _s1 / _s2 / _sn / _n suffixes to find base _p
        m_lv = re.match(r"(lv_\d+)", fname)
        if m_lv and (m_lv.group(1) + "_p") in map_by_name:
            return map_by_name[m_lv.group(1) + "_p"]
        return resolve_map_from_path(umap_pak_key)

    # 2. Build NPC, Item, Skill, Guild, Aggregation, Quest lookups
    npc_name = {}
    for _, n in npcs_dt.items():
        nid = int(n.get("Id", 0) or 0)
        nm = clean_rich(n.get("Name", ""))
        if nid and nm:
            npc_name[nid] = nm

    item_name = {int(v.get("Id", 0)): clean_rich(v.get("Name", "")) for v in items_dt.values() if v.get("Id")}
    skill_name = {}
    for k, v in skills_dt.items():
        try: sid = int(k)
        except: sid = 0
        nm = clean_rich(v.get("ViewName", ""))
        if sid and nm: skill_name[sid] = nm
    guild_name = {int(v.get("Id", 0)): clean_rich(v.get("Name", "")) for v in guilds_dt.values() if v.get("Id")}
    agg_name = {int(v.get("Id", 0)): clean_rich(v.get("GroupName", "")) for v in agg_dt.values() if v.get("Id")}
    npc_agg_name = {int(v.get("Id", 0)): clean_rich(v.get("GroupName", "")) for v in npc_agg_dt.values() if v.get("Id")}

    quest_by_id = {}
    children_map = defaultdict(list)
    for _, q in quests_dt.items():
        qid = int(q.get("QuestId", 0) or 0)
        if qid:
            quest_by_id[qid] = q
            oid = int(q.get("OwnerQuestId", 0) or 0)
            children_map[oid].append(q)
    for k in children_map:
        children_map[k].sort(key=lambda x: int(x.get("QuestId", 0)))

    # 3. Scan ALL .umap files ONCE for BOTH:
    #    (a) True placed NPC home maps (NPCId IntProperty in level actors)
    #    (b) JHTriggerBox RequirementActionSettings (with the exact map where the TriggerBox lives!)
    umap_npc_homes = defaultdict(list)   # nid -> list of (ViewName, Region)
    umap_npc_home_set = defaultdict(set) # nid -> set of ViewName
    umap_triggers_by_target_row = defaultdict(list) # target_qid -> list of (umap_loc, reqs)

    print("Scanning .umap files for true NPC placements & map triggers...")
    for k in mp.entries:
        if not k.endswith(".umap") or "/JH/Maps/" not in k:
            continue
        if "/Map02/" in k or "collection.umap" in k.lower():
            continue
        uloc = resolve_umap_loc(k)
        if not uloc or uloc[0] in ("测试地图", "None"):
            continue
        ua = mp.read_file(k)
        has_npc = b"NPCId" in ua
        has_ras = b"RequirementActionSettings" in ua
        if not has_npc and not has_ras:
            continue
        uexp_k = k[:-5] + ".uexp"
        if uexp_k not in mp.entries:
            continue
        ue = mp.read_file(uexp_k)
        try:
            r_umap = UExpReader(ua, ue, loc)
        except Exception:
            continue

        # (a) Placed NPC actors in this map
        if has_npc and "NPCId" in r_umap.names and "IntProperty" in r_umap.names:
            nid_i = r_umap.names.index("NPCId")
            int_i = r_umap.names.index("IntProperty")
            pat_n = struct.pack("<iiii", nid_i, 0, int_i, 0)
            pos = 0
            seen_here = set()
            while True:
                idx = ue.find(pat_n, pos)
                if idx < 0: break
                pos = idx + 16
                if idx + 29 <= len(ue):
                    val = struct.unpack_from("<i", ue, idx + 25)[0]
                    if val in npc_name and val not in seen_here:
                        seen_here.add(val)
                        if uloc[0] not in umap_npc_home_set[val]:
                            umap_npc_home_set[val].add(uloc[0])
                            umap_npc_homes[val].append(uloc)
                        # Also register parent folder town (e.g. indoor room inside WuDang/ or Qingmufang/ -> 武当派 / 青木舫)
                        floc = resolve_map_from_path(k)
                        if floc and floc[0] not in umap_npc_home_set[val]:
                            umap_npc_home_set[val].add(floc[0])
                            umap_npc_homes[val].append(floc)

        # (b) JHTriggerBox RequirementActionSettings
        if has_ras and "RequirementActionSettings" in r_umap.names and "ArrayProperty" in r_umap.names:
            ras_idx = r_umap.names.index("RequirementActionSettings")
            arr_idx = r_umap.names.index("ArrayProperty")
            pat_r = struct.pack("<iiii", ras_idx, 0, arr_idx, 0)
            pos = 0
            while True:
                idx = ue.find(pat_r, pos)
                if idx < 0: break
                pos = idx + 16
                try:
                    sz, _ = struct.unpack_from("<ii", ue, idx + 16)
                    val, _ = r_umap.read_prop_value("ArrayProperty", sz, idx + 24, has_tag_meta=True)
                except Exception:
                    continue
                for item in (val or []):
                    if not isinstance(item, dict): continue
                    reqs = [rq for rq in (item.get("Requirements", []) or []) if isinstance(rq, dict)]
                    acts = item.get("Actions", []) or []
                    for a in acts:
                        if not isinstance(a, dict): continue
                        at = str(a.get("Type", "")).replace("EActionType::", "")
                        if at in ("JumpStep", "RQuest", "CQuestStep"):
                            tid = int(a.get("Id", 0) or 0)
                            if tid:
                                umap_triggers_by_target_row[tid].append((uloc, reqs))

    print(f"  Mapped true .umap home locations for {len(umap_npc_homes)} NPCs.")

    # Secondary NPC map fallback: NPC FightSetting + Quest RequestNPCLocation/FinishNPCLocation (ONLY IsVisible==True!)
    npc_map_fallback = {}
    for _, n in npcs_dt.items():
        nid = int(n.get("Id", 0) or 0)
        for v in n.values():
            if isinstance(v, str) and "/Game/JH/Maps/" in v:
                res = resolve_map_from_path(v)
                if res:
                    npc_map_fallback.setdefault(nid, res)
                    break

    # 4. Track NPC Relocations / Spawns (IsVisible == True) AND Init-Hidden NPCs (IsVisible == False in intro 5000/5011!)
    #    Also track quests that temporarily borrow & return an NPC (both False and True in same quest -> NOT initial arrival!)
    npc_reloc_sources = defaultdict(list) # (nid, vname) -> list of parent_qid
    npc_initial_spawn_maps = defaultdict(set) # nid -> maps where 5000/5011 sets them visible at game start
    npc_init_hidden_maps = defaultdict(set)   # nid -> maps where 5000/5011 hides them at game start (e.g. 白锦 in 洛村!)
    npc_hidden_in_quest = defaultdict(set)    # (nid, parent_qid) -> set of maps where parent_qid sets IsVisible=False
    for _, q in quests_dt.items():
        qid_r = int(q.get("QuestId", 0) or 0)
        oid_r = int(q.get("OwnerQuestId", 0) or 0)
        pid_r = oid_r or qid_r
        for lf in ("RequestNPCLocation", "FinishNPCLocation"):
            for e in (q.get(lf, []) or []):
                if not isinstance(e, dict): continue
                nid = int(e.get("NPCId", 0) or 0)
                mn = str(e.get("MapName", "")).lower()
                if not nid or mn not in map_by_name:
                    continue
                vn, rg = map_by_name[mn]
                if not e.get("IsVisible", True):
                    if pid_r == 5000:
                        npc_init_hidden_maps[nid].add(vn)
                    else:
                        npc_hidden_in_quest[(nid, pid_r)].add(vn)
                    continue
                npc_map_fallback.setdefault(nid, (vn, rg))
                if pid_r == 5000:
                    npc_initial_spawn_maps[nid].add(vn)
                else:
                    if pid_r not in npc_reloc_sources[(nid, vn)]:
                        npc_reloc_sources[(nid, vn)].append(pid_r)

    # 5. Identify Top-Level Shown Quests
    top_quests = [
        q for q in children_map.get(0, [])
        if q.get("bIsShow") and clean_rich(q.get("Name", "")) and "【试玩版】" not in clean_rich(q.get("Name", ""))
    ]
    top_quest_ids = {int(q["QuestId"]) for q in top_quests}

    # Build Hidden Wrapper Graph: hidden quest row H (belonging to a non-top quest) -> top quest Q
    # E.g., 11333/11334 (owner 11332) -> RQuest 11335/11338/11339/11344
    #       18541/18542 (owner 18540) -> JumpStep 18546 (child of 18545)
    def root_of(row_id):
        r = quest_by_id.get(row_id)
        if not r: return row_id
        oid = int(r.get("OwnerQuestId", 0) or 0)
        return oid if oid else row_id

    hidden_wrappers_for_top = defaultdict(set) # top_qid -> set of hidden root_ids (and row_ids)
    for _, q in quests_dt.items():
        qid_r = int(q.get("QuestId", 0) or 0)
        r_root = root_of(qid_r)
        if r_root in top_quest_ids:
            continue # Only trace from hidden / non-shown quests!
        for af in ("FinishedActions", "OptionActions1", "OptionActions2", "OptionActions3", "OptionActions4", "OptionActions5", "ProcessedActions1", "ProcessedActions2"):
            for a in (q.get(af, []) or []):
                if not isinstance(a, dict): continue
                at = str(a.get("Type", "")).replace("EActionType::", "")
                if at in ("JumpStep", "RQuest", "CQuestStep"):
                    tid = int(a.get("Id", 0) or 0)
                    t_root = root_of(tid)
                    if t_root in top_quest_ids and t_root != r_root:
                        # Exclude closing/failing actions (Num==2 or Num==4 on parent itself)
                        num = int(float(a.get("Num", 0) or 0))
                        if at == "CQuestStep" and num in (2, 4) and tid == t_root:
                            continue
                        # Do NOT attach DLC2 hidden wrappers (28xxx/32xxx) onto base-game quests (< 28000)!
                        if r_root >= 28000 and t_root < 28000:
                            continue
                        hidden_wrappers_for_top[t_root].add(r_root)

    # Also build Blueprint / GlobalTrigger / NPC Friendliness lookups
    def resolve_quest_label(rid):
        row = quest_by_id.get(rid)
        if not row:
            return f"隐藏剧情节点#{rid}"
        own_name = clean_rich(row.get("Name", ""))
        oid = int(row.get("OwnerQuestId", 0) or 0)
        parent_name = clean_rich(quest_by_id[oid].get("Name", "")) if oid in quest_by_id else ""
        if own_name and parent_name and own_name != parent_name:
            return f"{parent_name} · {own_name}"
        if own_name:
            return own_name
        if parent_name:
            return f"{parent_name}（流程节点）"
        hint_npcs = []
        for nf in ("RequestNPCIds", "FinishNPCIds", "ProcessingNPCIds"):
            for nid in (row.get(nf, []) or []):
                nn = npc_name.get(nid, "")
                if nn and nn not in hint_npcs:
                    hint_npcs.append(nn)
        if not hint_npcs:
            for df in ("RequestDlgs", "FinishingDlgs"):
                for item in (row.get(df, []) or [])[:4]:
                    if isinstance(item, dict) and item.get("Text"):
                        m_sp = re.match(r"\s*\d+\s*-\s*([^\$@]+?)\s*\$@\$", str(item["Text"]))
                        if m_sp:
                            sp = clean_rich(m_sp.group(1))
                            if sp and sp not in ("宇文逸", "宇文漪") and sp not in hint_npcs:
                                hint_npcs.append(sp)
        loc_info = resolve_map_from_path(row.get("Blueprint", ""))
        loc_str = loc_info[0] if loc_info else ""
        if hint_npcs and loc_str:
            return f"隐藏剧情（{loc_str} · {hint_npcs[0]}对话）"
        if hint_npcs:
            return f"隐藏剧情（与「{hint_npcs[0]}」对话）"
        if loc_str:
            return f"隐藏剧情（{loc_str}）"
        if oid in quest_by_id:
            oloc = resolve_map_from_path(quest_by_id[oid].get("Blueprint", ""))
            if oloc:
                return f"隐藏剧情（{oloc[0]}）"
        for step in range(1, 26):
            for sgn in (-1, 1):
                adj = quest_by_id.get(rid + sgn * step)
                if adj and clean_rich(adj.get("Name", "")):
                    return f"{clean_rich(adj.get('Name', ''))}（关联剧情节点）"
        return f"隐藏剧情节点#{rid}"

    def format_req(r):
        if not isinstance(r, dict): return None
        rt = str(r.get("Type", "")).replace("ERequirementType::", "")
        rid = int(r.get("Id", 0) or 0)
        num = r.get("Num", 0)
        num_i = int(num) if float(num).is_integer() else round(float(num), 1)
        if rt in ("None", ""): return None
        if rt == "PreQuest":
            qn = resolve_quest_label(rid)
            st_txt = {4: "已完成", 1: "进行中", 2: "已失败"}.get(num_i, f"状态{num_i}")
            return f"前置任务「{qn}」({rid}){st_txt}"
        elif rt == "NoQuest":
            qn = resolve_quest_label(rid)
            return f"未触发/未完成「{qn}」({rid})"
        elif rt == "HasQuest":
            qn = resolve_quest_label(rid)
            return f"任务「{qn}」({rid})进行中"
        elif rt in ("Friendliness", "FriendlinessUp"):
            nn = npc_name.get(rid, f"NPC#{rid}")
            return f"与「{nn}」好感度 ≥ {num_i}"
        elif rt == "TeamMember":
            nn = npc_name.get(rid, f"NPC#{rid}")
            return f"「{nn}」在队伍中"
        elif rt == "Item":
            it = item_name.get(rid, f"道具#{rid}")
            return f"拥有「{it}」×{max(1, num_i)}"
        elif rt == "ItemMax":
            it = item_name.get(rid, f"道具#{rid}")
            return f"拥有「{it}」≤ {num_i}"
        elif rt == "AggregationItem":
            an = agg_name.get(rid, f"品类#{rid}")
            return f"提交「{an}」×{max(1, num_i)}"
        elif rt == "Money":
            return f"铜钱 ≥ {num_i}"
        elif rt == "GuildHonor":
            gn = guild_name.get(rid, f"门派#{rid}")
            return f"「{gn}」贡献/声望 ≥ {num_i}"
        elif rt == "SkillLv":
            sn = skill_name.get(rid, f"武学#{rid}")
            return f"武学「{sn}」等级 ≥ {max(1, num_i)}"
        elif rt == "bBuyDLC2":
            return "需拥有 DLC《碧海仙踪》"
        elif rt == "bBuyDLC_WuJiaJiuShi":
            return "需拥有 DLC《武家旧事》"
        elif rt == "IsMaxDifficultyLevelUnlocked":
            return "需已解锁最高难度"
        elif rt == "KillMonster":
            nn = npc_name.get(rid, f"敌人#{rid}")
            return f"击败「{nn}」×{max(1, num_i)}"
        elif rt == "KillMonsterAggre":
            an = npc_agg_name.get(rid, f"敌群#{rid}")
            return f"击败「{an}」×{max(1, num_i)}"
        return f"{rt}({rid}, {num_i})"

    def format_action(a):
        if not isinstance(a, dict): return None
        at = str(a.get("Type", "")).replace("EActionType::", "")
        aid = int(a.get("Id", 0) or 0)
        num = a.get("Num", 0)
        num_i = int(num) if float(num).is_integer() else round(float(num), 1)
        if at in ("None", "", "JumpStep", "CQuestStep", "RQuest", "AutoSaveData", "HealthTeam", "CNPCCantInviteFlag", "CNPCCantLeaveFlag", "RTeam"):
            return None
        if at == "CItem":
            if num_i <= 0: return None
            it = item_name.get(aid)
            if not it: return None
            return f"物品「{it}」×{num_i}"
        elif at == "ARandItem":
            it = item_name.get(aid)
            return f"装备「{it}」" if it else f"随机奖励#{aid}"
        elif at == "CMoney":
            if num_i <= 0: return None
            return f"铜钱 +{num_i}"
        elif at == "ASExp":
            if num_i <= 0: return None
            return f"武学点 +{num_i}"
        elif at == "AJingMaiPoint":
            if num_i <= 0: return None
            return f"经脉点 +{num_i}"
        elif at == "CGuildHonor":
            if num_i <= 0: return None
            gn = guild_name.get(aid, "门派")
            return f"{gn}贡献 +{num_i}"
        elif at == "CYHD":
            if num_i == 0: return None
            nn = npc_name.get(aid, f"NPC#{aid}")
            sign = "+" if num_i > 0 else ""
            return f"「{nn}」好感度 {sign}{num_i}"
        elif at == "ATeam":
            nn = npc_name.get(aid, f"NPC#{aid}")
            return f"「{nn}」加入队伍"
        elif at == "CGuild":
            gn = guild_name.get(aid, f"门派#{aid}")
            return f"加入「{gn}」"
        elif at == "ASkill":
            sn = skill_name.get(aid, f"武学#{aid}")
            return f"习得武学「{sn}」"
        elif at == "CAttr":
            if num_i <= 0: return None
            an = ATTR_NAMES.get(aid, f"属性#{aid}")
            return f"{an} +{num_i}"
        elif at == "ABattleCountBuff":
            return f"获得战斗增益#{aid}"
        return None

    # NPC Friendliness triggers & GlobalTrigger
    npc_friend_reqs_for_quest = defaultdict(list)
    for _, npc_row in npcs_dt.items():
        for ra in (npc_row.get("ReqAndActOnFriendlinessChanged", []) or []):
            if not isinstance(ra, dict): continue
            reqs = ra.get("Requirements", []) or []
            for a in (ra.get("Actions", []) or []):
                if isinstance(a, dict) and str(a.get("Type", "")).endswith(("JumpStep", "RQuest", "CQuestStep")):
                    tid = int(a.get("Id", 0) or 0)
                    if tid:
                        npc_friend_reqs_for_quest[root_of(tid)].extend(reqs)

    gtrig_reqs_for_quest = defaultdict(list)
    for _, gt in gtrig_dt.items():
        target_qids = []
        for a in (gt.get("Actions", []) or []):
            if isinstance(a, dict) and str(a.get("Type", "")).endswith(("JumpStep", "RQuest", "CQuestStep")):
                tid = int(a.get("Id", 0) or 0)
                if tid: target_qids.append(root_of(tid))
        for rg in (gt.get("Reqs", []) or []):
            if isinstance(rg, dict):
                for r in (rg.get("Requirements", []) or []):
                    for tq in target_qids:
                        gtrig_reqs_for_quest[tq].append(r)

    # Blueprint Kismet bytecode GetFriendliness + FailQuest
    def parse_bp_imports(ua):
        p = 0
        tag, leg, ue3, ver4, verL, cv_cnt = struct.unpack_from("<IiiiiI", ua, p); p += 24 + cv_cnt * 20
        p += 4
        _, p = read_fstring(ua, p)
        _, name_cnt, name_off = struct.unpack_from("<III", ua, p); p += 12
        names = []
        q = name_off
        for _ in range(name_cnt):
            s, q = read_fstring(ua, q); q += 4; names.append(s)
        _, _, _, _, imp_cnt, imp_off = struct.unpack_from("<iiiiii", ua, p)
        imports = {}
        q = imp_off
        for idx in range(1, imp_cnt + 1):
            _, _, _, _, _, on_i, _ = struct.unpack_from("<iiiiiii", ua, q); q += 28
            imports[-idx] = names[on_i] if 0 <= on_i < len(names) else "?"
        return names, imports

    bp_to_parent = {}
    for _, q in quests_dt.items():
        bp = str(q.get("Blueprint", "") or "")
        if bp and bp != "None":
            base = bp.split("/")[-1].split(".")[0].lower()
            bp_to_parent.setdefault(base, root_of(int(q.get("QuestId", 0) or 0)))

    CMP_OPS = {"Greater_IntInt", "GreaterEqual_IntInt", "EqualEqual_IntInt"}
    BP_JUMP_FUNCS = {"JumpStep", "RequestQuest", "ChangeQuestStep"}
    bp_goodwill_by_parent = {}
    bp_cross_fail_by_target = {}
    bp_self_fail_kind = {}
    bp_jumps_by_base = defaultdict(set)

    for k in mp.entries:
        if not (k.endswith(".uasset") and ("/Quest/" in k or "Quest" in os.path.basename(k))):
            continue
        ua = mp.read_file(k)
        has_gf = b"GetFriendliness" in ua
        has_fq = b"FailQuest" in ua
        has_jp = (b"JumpStep" in ua) or (b"ChangeQuestStep" in ua) or (b"RequestQuest" in ua)
        if not has_gf and not has_fq and not has_jp:
            continue
        uexp_k = k[:-7] + ".uexp"
        if uexp_k not in mp.entries: continue
        ue = mp.read_file(uexp_k)
        try:
            bp_names, imports = parse_bp_imports(ua)
        except Exception:
            continue
        base = os.path.basename(k)[:-7].lower()
        if base in ("bp_lessonquestinfo", "bp_questinfobase"): continue
        pid_b = bp_to_parent.get(base)
        if not pid_b:
            m_q = re.search(r"(\d{4,6})", base)
            if m_q and int(m_q.group(1)) in quest_by_id:
                pid_b = root_of(int(m_q.group(1)))

        if has_jp:
            jp_ids = [idx for idx, nm in imports.items() if nm in BP_JUMP_FUNCS]
            for jid in jp_ids:
                pat = struct.pack("<iB", jid, 0x1D)
                pos = 0
                while True:
                    idx = ue.find(pat, pos)
                    if idx < 0: break
                    pos = idx + 5
                    if idx + 9 > len(ue): break
                    tid = struct.unpack_from("<i", ue, idx + 5)[0]
                    if tid in quest_by_id:
                        bp_jumps_by_base[base].add(tid)

        if has_gf and pid_b:
            gf_ids = [idx for idx, nm in imports.items() if nm == "GetFriendliness"]
            cmp_map = {idx: nm for idx, nm in imports.items() if nm in CMP_OPS}
            for gfid in gf_ids:
                pat = struct.pack("<iB", gfid, 0x1D)
                pos = 0
                while True:
                    idx = ue.find(pat, pos)
                    if idx < 0: break
                    pos = idx + 5
                    if idx + 9 > len(ue): break
                    nid = struct.unpack_from("<i", ue, idx + 5)[0]
                    if nid not in npc_name or not npc_name[nid]: continue
                    op_found, th_found = None, None
                    for o in range(idx + 9, min(len(ue) - 8, idx + 45)):
                        iv = struct.unpack_from("<i", ue, o)[0]
                        if iv in cmp_map:
                            op_found = cmp_map[iv]
                            for o2 in range(o + 12, min(len(ue) - 6, o + 34)):
                                if ue[o2] == 0x1D and ue[o2 + 5] == 0x16:
                                    v2 = struct.unpack_from("<i", ue, o2 + 1)[0]
                                    if 5 <= v2 <= 100:
                                        th_found = v2; break
                            break
                    if op_found and th_found is not None:
                        if op_found == "Greater_IntInt": sym, val = "≥", th_found + 1
                        elif op_found == "GreaterEqual_IntInt": sym, val = "≥", th_found
                        else: sym, val = "=", th_found
                        if val >= 10:
                            bp_goodwill_by_parent.setdefault(pid_b, {}).setdefault(npc_name[nid], set()).add((sym, val))

        if has_fq:
            fq_ids = [idx for idx, nm in imports.items() if nm == "FailQuest"]
            found_explicit_target = False
            src_name = resolve_quest_label(pid_b) if pid_b else base
            for fqid in fq_ids:
                pat = struct.pack("<iB", fqid, 0x1D)
                pos = 0
                while True:
                    idx = ue.find(pat, pos)
                    if idx < 0: break
                    pos = idx + 5
                    if idx + 9 > len(ue): break
                    tid = struct.unpack_from("<i", ue, idx + 5)[0]
                    tpid = root_of(tid)
                    found_explicit_target = True
                    if tpid != pid_b and pid_b:
                        entry = (pid_b, src_name)
                        lst = bp_cross_fail_by_target.setdefault(tpid, [])
                        if entry not in lst: lst.append(entry)
                    elif tpid == pid_b and pid_b:
                        if "bWinOrLose" in bp_names or "ChangeFightMap" in bp_names:
                            bp_self_fail_kind.setdefault(pid_b, set()).add("battle")
                        elif "OnDlgSelectedOption" in bp_names:
                            bp_self_fail_kind.setdefault(pid_b, set()).add("choice")
            if not found_explicit_target and pid_b:
                if "bWinOrLose" in bp_names or "ChangeFightMap" in bp_names:
                    bp_self_fail_kind.setdefault(pid_b, set()).add("battle")
                elif "OnDlgSelectedOption" in bp_names and "Array_Length" not in bp_names:
                    bp_self_fail_kind.setdefault(pid_b, set()).add("choice")

    all_map_names_sorted = sorted(set(v[0] for v in map_by_name.values() if len(v[0]) >= 2), key=len, reverse=True)
    map_view_to_reg = {v[0]: v[1] for v in map_by_name.values() if v[1]}

    def extract_row_locs(row, allow_npc_fallback=True, exclude_npc_ids=None):
        """Extract locations for a row. NEVER uses IsVisible==False despawn entries or bulk world-init spawns!"""
        locs = []
        # Priority 1: Blueprint / Sequence map path (highest ground truth for where a step executes!)
        for pf in ("Blueprint", "RequestSequence", "FinishSequence"):
            res = resolve_map_from_path(row.get(pf, ""))
            if res and res not in locs:
                locs.append(res)
        # Priority 2: RequestNPCLocation / FinishNPCLocation ONLY when IsVisible == True and NOT a bulk world init (>=8 entries)!
        for lf in ("RequestNPCLocation", "FinishNPCLocation"):
            entries_l = row.get(lf, []) or []
            if len(entries_l) >= 8:
                continue
            for e in entries_l:
                if isinstance(e, dict) and e.get("IsVisible", True):
                    mn = str(e.get("MapName", "")).lower()
                    if mn in map_by_name and map_by_name[mn] not in locs:
                        locs.append(map_by_name[mn])
        # Priority 3: Real .umap placed map of RequestNPCIds / FinishNPCIds
        if allow_npc_fallback:
            ex = exclude_npc_ids or set()
            for nf in ("RequestNPCIds", "FinishNPCIds", "ProcessingNPCIds"):
                for nid in (row.get(nf, []) or []):
                    if nid in ex:
                        continue
                    if nid in umap_npc_homes:
                        for lc in umap_npc_homes[nid]:
                            if lc not in locs: locs.append(lc)
                    elif nid in npc_map_fallback and npc_map_fallback[nid] not in locs:
                        locs.append(npc_map_fallback[nid])
        return locs

    def find_text_loc(text):
        if not text: return None
        # Check explicit map names first (longest match first, preferring earliest appearance in text!)
        best_pos = 10**9
        best_loc = None
        for vn in all_map_names_sorted:
            if vn in GENERIC_INDOOR_NAMES: continue
            idx = text.find(vn)
            if idx != -1 and idx < best_pos:
                best_pos = idx
                best_loc = (vn, VIEW_REGION_OVERRIDE.get(vn) or map_view_to_reg.get(vn, ""))
        if best_loc:
            return best_loc
        for kw, (vn, rg) in [
            ("姑苏", ("姑苏城", "江南")), ("平康", ("平康城", "中原")), ("武当", ("武当派", "中原")),
            ("少林", ("少林寺", "中原")), ("洛村", ("洛村", "中原")), ("梧桐", ("梧桐村", "江南")),
            ("程家村", ("程家村", "江南")), ("名剑", ("名剑山庄", "江南")), ("青木", ("青木舫", "江南")),
            ("霹雳", ("霹雳门", "南疆")), ("五仙", ("五仙教", "南疆")), ("长生", ("长生殿", "南疆")),
            ("天鸣", ("天鸣村", "江南")), ("双河", ("双河村", "江南")), ("樊城", ("樊城", "中原")),
            ("谭城", ("谭城", "江南")), ("阎浮", ("阎浮镇", "西域/大漠")), ("玄火", ("玄火教", "西域/大漠")),
            ("天佛", ("天佛窟", "西域/大漠")), ("幽云", ("幽云泽", "江南")), ("南渝", ("南渝村", "江南")),
            ("清河", ("清河村", "江南")), ("碗子山", ("碗子山", "中原")), ("野猪林", ("野猪林", "中原")),
            ("碧波门", ("碧波门", "东海")), ("仙人渡", ("仙人渡", "江南")), ("蜃楼", ("蜃楼海域", "东海")),
            ("天山", ("天山", "天山")), ("黎城", ("黎城", "西域/大漠")), ("峋谷", ("峋谷关", "西域/大漠")),
            ("石屏村", ("石屏村", "南疆")), ("豫村", ("豫村", "天山")),
        ]:
            if kw in text:
                return (vn, rg)
        return None

    # Pre-compute cross-quest launchers: top quest S -> target (top_qid, target_row_id, src_row_id, completes_src)
    # Used to automatically detect hidden quest-chain prerequisites (e.g. 12050 冲突 -> 12060 公子相邀, 5275 -> 12400, 5176 -> 5200)!
    cross_launchers_by_target = defaultdict(list) # target_top_qid -> list of (src_top_qid, src_row_id, tid, completes_src)
    for _, q in quests_dt.items():
        src_row_id = int(q.get("QuestId", 0) or 0)
        src_top = root_of(src_row_id)
        if src_top not in top_quest_ids:
            continue
        all_acts_row = []
        for af in ("FinishedActions", "OptionActions1", "OptionActions2", "OptionActions3", "OptionActions4", "OptionActions5", "ProcessedActions1", "ProcessedActions2"):
            for a in (q.get(af, []) or []):
                if isinstance(a, dict): all_acts_row.append(a)
        completes_src = any(
            str(a.get("Type", "")).replace("EActionType::", "") in ("CQuestStep", "JumpStep")
            and int(a.get("Id", 0) or 0) == src_top
            and int(float(a.get("Num", 0) or 0)) == 4
            for a in all_acts_row
        )
        for a in all_acts_row:
            at = str(a.get("Type", "")).replace("EActionType::", "")
            tid = int(a.get("Id", 0) or 0)
            num = int(float(a.get("Num", 0) or 0))
            if not tid: continue
            if at in ("JumpStep", "RQuest") or (at == "CQuestStep" and num == 1):
                t_top = root_of(tid)
                # Map hidden wrapper targets onto the top quests they wrap!
                target_tops = []
                if t_top in top_quest_ids and t_top != src_top:
                    target_tops.append((t_top, tid))
                elif at != "RQuest":
                    # Only direct JumpStep/CQuestStep(1) into a hidden wrapper counts as launching it,
                    # and NEVER treat sibling quests sharing the same menu wrapper (e.g. 11335 -> 11334 -> 11338/11339/11344) as prereqs!
                    src_wrs = hidden_wrappers_for_top.get(src_top, set())
                    if t_top not in src_wrs:
                        for tt, wrs in hidden_wrappers_for_top.items():
                            if t_top in wrs and tt != src_top:
                                target_tops.append((tt, tt))
                for tt, eff_tid in target_tops:
                    # Never let DLC2 (28xxx/32xxx) be treated as a mandatory launcher of base-game quests (< 28000)!
                    if src_top >= 28000 and tt < 28000:
                        continue
                    cross_launchers_by_target[tt].append((src_top, src_row_id, eff_tid, completes_src))

    # Helper to extract step transition actions from a row
    def get_row_transitions(row):
        """Return (fin_targets, opt_list) where fin_targets=[(tid, num, type)],
           opt_list=[(oi, text, reqs, rew_acts, jump_targets[(tid, num, type)])]."""
        fin_targets = []
        for af in ("FinishedActions", "ProcessedActions1", "ProcessedActions2"):
            for a in (row.get(af, []) or []):
                if not isinstance(a, dict): continue
                at = str(a.get("Type", "")).replace("EActionType::", "")
                if at in ("JumpStep", "CQuestStep", "RQuest", "FailQuest"):
                    tid = int(a.get("Id", 0) or 0)
                    num = int(float(a.get("Num", 0) or 0))
                    if tid:
                        fin_targets.append((tid, num, at))
        opt_list = []
        for oi in range(1, 6):
            otxt = clean_rich(row.get(f"OptionText{oi}", ""))
            if not otxt: continue
            oreqs = [x for x in (format_req(r) for r in (row.get(f"OptionRequirements{oi}", []) or [])) if x]
            orews = [x for x in (format_action(a) for a in (row.get(f"OptionActions{oi}", []) or [])) if x]
            ojumps = []
            for a in (row.get(f"OptionActions{oi}", []) or []):
                if not isinstance(a, dict): continue
                at = str(a.get("Type", "")).replace("EActionType::", "")
                if at in ("JumpStep", "CQuestStep", "RQuest", "FailQuest"):
                    tid = int(a.get("Id", 0) or 0)
                    num = int(float(a.get("Num", 0) or 0))
                    if tid:
                        ojumps.append((tid, num, at))
            opt_list.append((oi, otxt, oreqs, orews, ojumps))
        return fin_targets, opt_list

    db_quests = []
    loc_stats = Counter()
    unlocated = 0

    for pq in top_quests:
        qid = int(pq["QuestId"])
        qname = clean_rich(pq.get("Name", ""))
        qdesc = clean_rich(pq.get("Descript", ""))
        qcat = "主线" if "Primary" in str(pq.get("ClassFlag", "")) else "支线"
        kids = children_map.get(qid, [])
        all_rows = [pq] + kids
        self_ids = {qid} | {int(k["QuestId"]) for k in kids}
        kid_by_id = {int(k["QuestId"]): k for k in kids}

        # Hidden wrapper rows that dispatch into this quest (e.g. 11332/11333/11334 -> 11335, 18540/18541/18542 -> 18545)
        wrapper_roots = hidden_wrappers_for_top.get(qid, set())
        wrapper_rows = []
        wrapper_all_ids = set()
        for wr in wrapper_roots:
            if wr in quest_by_id:
                wrapper_rows.append(quest_by_id[wr])
                wrapper_all_ids.add(wr)
            for wk in children_map.get(wr, []):
                wrapper_rows.append(wk)
                wrapper_all_ids.add(int(wk["QuestId"]))

        # --- A. Build internal transition graph across ALL child rows ---
        # Forward edges: cid -> list of (target_cid, via_opt_text_or_None)
        fwd_edges = defaultdict(list)
        in_edges = defaultdict(list) # target_cid -> list of (src_cid, via_opt_text_or_None)
        row_fin_targets = {}
        row_opts = {}
        started_by_internal = set() # cids explicitly activated via JumpStep/RQuest/CQuestStep(1)

        for kq in kids:
            cid = int(kq["QuestId"])
            ft, ol = get_row_transitions(kq)
            row_fin_targets[cid] = ft
            row_opts[cid] = ol
            for tid, num, at in ft:
                if tid in kid_by_id and tid != cid and not (at == "CQuestStep" and num in (2, 4)):
                    started_by_internal.add(tid)
            for _, _, _, _, ojumps in ol:
                for tid, num, at in ojumps:
                    if tid in kid_by_id and tid != cid and not (at == "CQuestStep" and num in (2, 4)):
                        started_by_internal.add(tid)

        for kq in kids:
            cid = int(kq["QuestId"])
            ft = row_fin_targets[cid]
            ol = row_opts[cid]
            for tid, num, at in ft:
                if tid in kid_by_id and tid != cid:
                    if at == "CQuestStep" and num in (2, 4) and tid in started_by_internal:
                        continue
                    fwd_edges[cid].append((tid, None))
                    in_edges[tid].append((cid, None))
            for _, otxt, _, _, ojumps in ol:
                for tid, num, at in ojumps:
                    if tid in kid_by_id and tid != cid:
                        if at == "CQuestStep" and num in (2, 4) and tid in started_by_internal:
                            continue
                        fwd_edges[cid].append((tid, otxt))
                        in_edges[tid].append((cid, otxt))
            for rq in (kq.get("RequestRequirements", []) or []):
                if isinstance(rq, dict) and str(rq.get("Type", "")).endswith(("PreQuest", "HasQuest")):
                    src_id = int(rq.get("Id", 0) or 0)
                    if src_id in kid_by_id and src_id != cid:
                        fwd_edges[src_id].append((cid, None))
                        in_edges[cid].append((src_id, None))

        # Cycle-safe internal Blueprint JumpStep edges (connects BP-driven chains like 11960->11973->11961->11962 without creating back-cycles!)
        def can_reach_kid(src, dst):
            seen_c = {src}
            dq_c = deque([src])
            while dq_c:
                u = dq_c.popleft()
                if u == dst: return True
                for v, _ in fwd_edges[u]:
                    if v not in seen_c:
                        seen_c.add(v); dq_c.append(v)
            return False

        for kq in kids:
            cid = int(kq["QuestId"])
            bp_p = str(kq.get("Blueprint", "") or "")
            if not bp_p or bp_p == "None":
                continue
            bp_base = bp_p.split("/")[-1].split(".")[0].lower()
            for btid in sorted(bp_jumps_by_base.get(bp_base, ())):
                if btid in kid_by_id and btid != cid and btid > cid:
                    if not can_reach_kid(btid, cid):
                        if not any(x[0] == btid for x in row_fin_targets[cid]):
                            row_fin_targets[cid].append((btid, 1, "JumpStep"))
                        if not any(x[0] == btid for x in fwd_edges[cid]):
                            fwd_edges[cid].append((btid, None))
                            in_edges[btid].append((cid, None))
                            started_by_internal.add(btid)

        # External triggers pointing into specific children of this quest
        ext_entry_cids = set()
        for wr in wrapper_rows:
            ft_w, ol_w = get_row_transitions(wr)
            for tid, _, _ in ft_w:
                if tid in kid_by_id: ext_entry_cids.add(tid)
            for _, _, _, _, oj in ol_w:
                for tid, _, _ in oj:
                    if tid in kid_by_id: ext_entry_cids.add(tid)
        for cid in kid_by_id:
            if cid in umap_triggers_by_target_row:
                # Only count as entry if the UMAP trigger does NOT require a self-child PreQuest
                for _, ureqs in umap_triggers_by_target_row[cid]:
                    has_self_pre = any(
                        str(rq.get("Type", "")).replace("ERequirementType::", "") in ("PreQuest", "HasQuest")
                        and int(rq.get("Id", 0) or 0) in self_ids
                        for rq in ureqs
                    )
                    if not has_self_pre:
                        ext_entry_cids.add(cid)

        # Determine true entry children (for Accept NPC, Accept Location, Accept Reqs, and Topological Sort!)
        # Ignore retry back-edges (e.g. 11897 -> 11896 in 出师考验) so entry rows with retry loops are NEVER dropped!
        retry_row_ids = set()
        for kq in kids:
            for rq in (kq.get("RequestRequirements", []) or []):
                if isinstance(rq, dict) and str(rq.get("Type", "")).endswith("PreQuest") and int(float(rq.get("Num", 0) or 0)) == 2:
                    if int(rq.get("Id", 0) or 0) in kid_by_id:
                        retry_row_ids.add(int(kq["QuestId"]))

        def has_non_retry_incoming(cid_chk):
            for src_c, _ in in_edges[cid_chk]:
                if src_c not in retry_row_ids and src_c < cid_chk:
                    return True
            return False

        def has_self_pre_req(kq_chk):
            for rq in (kq_chk.get("RequestRequirements", []) or []):
                if isinstance(rq, dict) and str(rq.get("Type", "")).replace("ERequirementType::", "") in ("PreQuest", "HasQuest"):
                    if int(rq.get("Id", 0) or 0) in self_ids:
                        return True
            return False

        # Also mark any child directly launched by an earlier top quest (JumpStep/CQuestStep(1) -> cid) as ext_entry_cids!
        for src_top, _, eff_tid, _ in cross_launchers_by_target.get(qid, []):
            if eff_tid in kid_by_id and src_top != qid:
                # Only count as entry if eff_tid is the earliest child or has no incoming internal edges
                if not has_non_retry_incoming(eff_tid):
                    ext_entry_cids.add(eff_tid)

        min_shown_cid = min((int(k["QuestId"]) for k in kids if k.get("bIsShow")), default=10**9)

        entry_cids = []
        for kq in kids:
            cid = int(kq["QuestId"])
            if cid in retry_row_ids:
                continue
            # Ignore far-later optional show=False side interactions (e.g. 5402 花灯小贩 inside 5368 品剑大会!)
            if (not kq.get("bIsShow")) and min_shown_cid <= qid + 3 and cid > min_shown_cid + 15:
                continue
            if cid in ext_entry_cids or (kq.get("RequestNPCIds") and not has_self_pre_req(kq) and not has_non_retry_incoming(cid)):
                entry_cids.append(cid)
        if not entry_cids:
            for kq in kids:
                cid = int(kq["QuestId"])
                if cid not in retry_row_ids and not has_non_retry_incoming(cid):
                    entry_cids.append(cid)
        if not entry_cids and kids:
            entry_cids = [int(kids[0]["QuestId"])]
        # Ensure min_shown_cid (if it has no incoming edges, e.g. 6051 / 5851 / 5247) is always at the front of entry_cids!
        if min_shown_cid in kid_by_id and min_shown_cid not in entry_cids:
            entry_cids.insert(0, min_shown_cid)

        # Reachable set from entry_cids + all bIsShow==True + any row with RequestNPCIds/Blueprint
        reachable = set(entry_cids)
        for kq in kids:
            cid = int(kq["QuestId"])
            if kq.get("bIsShow") or kq.get("RequestNPCIds"):
                reachable.add(cid)
        q_bfs = deque(reachable)
        while q_bfs:
            u = q_bfs.popleft()
            for v, _ in fwd_edges[u]:
                if v not in reachable:
                    reachable.add(v)
                    q_bfs.append(v)

        # --- B. Accept NPC (Parent + Wrappers + Entry children ONLY; never leak late errand NPCs like 花灯小贩 in 5368!) ---
        accept_npc_ids = []
        for r in [pq] + wrapper_rows + [kid_by_id[c] for c in entry_cids if c in kid_by_id]:
            for nid in (r.get("RequestNPCIds", []) or []):
                if nid and nid in npc_name and nid not in accept_npc_ids:
                    accept_npc_ids.append(nid)
            if accept_npc_ids:
                break
        if not accept_npc_ids:
            # Fallback to FinishNPCIds of first entry child ONLY when it's a single-step / direct turn-in quest without UMAP auto-trigger
            for cid in entry_cids[:1]:
                r = kid_by_id.get(cid)
                if not r: continue
                if r.get("Blueprint"): continue # Scene blueprint auto-trigger
                for nid in (r.get("FinishNPCIds", []) or []):
                    if nid and nid in npc_name and nid not in accept_npc_ids:
                        accept_npc_ids.append(nid)
                if accept_npc_ids: break

        accept_npcs = [npc_name[nid] for nid in accept_npc_ids] or ["场景/剧情自动触发"]

        # --- C. UMAP entry & mid triggers (including triggers targeting hidden wrappers!) ---
        is_dlc2_quest = (qid >= 28000 and "碧海仙踪" in qname)
        umap_entry_locs = []
        umap_entry_reqs_lists = []
        umap_mid_reqs_list = []
        for tid in (self_ids | wrapper_all_ids):
            for uloc, ureqs in umap_triggers_by_target_row.get(tid, []):
                # Skip DLC2 map triggers (e.g. 游仙村) for base-game non-DLC2 quests (like 6050 武林浩劫)!
                if not is_dlc2_quest and uloc[0] in DLC2_MAP_NAMES:
                    continue
                has_self_pre = any(
                    str(rq.get("Type", "")).replace("ERequirementType::", "") in ("PreQuest", "HasQuest")
                    and int(rq.get("Id", 0) or 0) in (self_ids | wrapper_all_ids)
                    for rq in ureqs
                )
                if has_self_pre:
                    umap_mid_reqs_list.append((tid, ureqs))
                else:
                    if uloc not in umap_entry_locs:
                        umap_entry_locs.append(uloc)
                    umap_entry_reqs_lists.append(ureqs)

        # --- D. TRUE ACCEPT LOCATION ---
        # Priority: 1. UMAP entry trigger (for scene-auto quests) & Entry Blueprint
        #           2. Accept NPC's canonical/true .umap home (BEFORE later errand children's Blueprints! Fixes 18000 石屏村, 13800 武当派!)
        #           3. Explicit map in Quest Name / Desc (fixes 29500 姑苏城, 14200 武当派!)
        #           4. Remaining children's Blueprint paths (fixes 18930 豫村, 11305 洛村!)
        #           5. Remaining row locations & step text
        cand_primary = []

        # Priority 1a: Parent / Wrapper / Entry-child Blueprint path FIRST (concrete non-world maps, e.g. 6051 Map_XunGuGuan!)
        for r in [pq] + wrapper_rows + [kid_by_id[c] for c in entry_cids if c in kid_by_id]:
            for pf in ("Blueprint", "RequestSequence", "FinishSequence"):
                res = resolve_map_from_path(r.get(pf, ""))
                if res and res[0] not in WORLD_OR_GENERIC_NAMES and (is_dlc2_quest or res[0] not in DLC2_MAP_NAMES) and res not in cand_primary:
                    cand_primary.append(res)

        # Priority 1b: UMAP entry trigger map (concrete non-world maps, e.g. 18545 阎浮镇!)
        for lc in umap_entry_locs:
            if lc[0] not in WORLD_OR_GENERIC_NAMES and (is_dlc2_quest or lc[0] not in DLC2_MAP_NAMES) and lc not in cand_primary:
                cand_primary.append(lc)

        # Priority 2: Accept NPC's canonical home (NPC_HOME_FALLBACK first for multi-map NPCs like 元启/寨阿龙/隆村长/慧达, then .umap home!)
        # Skip if the quest itself is explicitly located in another map via children BP (e.g. 王钧 relocated to 洛村 in 11305/11335!)
        if not cand_primary:
            desc_loc_hint = find_text_loc(qname + " " + qdesc)
            # Check if any child BP points to a relocated map for accept_npc (like Map20 洛村 for 王钧!)
            child_bp_locs = []
            for kq in kids:
                res = resolve_map_from_path(kq.get("Blueprint", ""))
                if res and res[0] not in WORLD_OR_GENERIC_NAMES and res not in child_bp_locs:
                    child_bp_locs.append(res)
            for nid in accept_npc_ids:
                nn = npc_name.get(nid, "")
                # If NPC was relocated to a child_bp_loc (e.g. 王钧 relocated to 洛村 in 11305/11335/11344!), prefer that relocated loc!
                reloc_bp_match = next(
                    (c_lc for c_lc in child_bp_locs if c_lc[0] not in umap_npc_home_set.get(nid, set()) and npc_reloc_sources.get((nid, c_lc[0]))),
                    None
                )
                if reloc_bp_match:
                    cand_primary.append(reloc_bp_match)
                    break
                if desc_loc_hint and desc_loc_hint in child_bp_locs and desc_loc_hint[0] not in umap_npc_home_set.get(nid, set()):
                    cand_primary.append(desc_loc_hint)
                    break
                if nn in NPC_HOME_FALLBACK:
                    lc = NPC_HOME_FALLBACK[nn]
                    if lc not in cand_primary: cand_primary.append(lc)
                elif nid in umap_npc_homes:
                    homes = [h for h in umap_npc_homes[nid] if h[0] not in WORLD_OR_GENERIC_NAMES]
                    if desc_loc_hint and desc_loc_hint in homes:
                        cand_primary.append(desc_loc_hint)
                    else:
                        for lc in homes:
                            if lc not in cand_primary: cand_primary.append(lc)
                elif nid in npc_map_fallback and npc_map_fallback[nid][0] not in WORLD_OR_GENERIC_NAMES:
                    lc = npc_map_fallback[nid]
                    if lc not in cand_primary: cand_primary.append(lc)

        # Priority 3: Explicit map mentioned in Quest Name / Description (e.g. 29500 姑苏城, 14200 武当派)
        if not cand_primary:
            tloc = find_text_loc(qname + " " + qdesc)
            if tloc and tloc[0] not in WORLD_OR_GENERIC_NAMES:
                cand_primary.append(tloc)

        # Priority 4: Remaining children's Blueprint paths (e.g. 18930 豫村, 11305 洛村)
        if not cand_primary:
            for kq in kids:
                res = resolve_map_from_path(kq.get("Blueprint", ""))
                if res and res[0] not in WORLD_OR_GENERIC_NAMES and res not in cand_primary:
                    cand_primary.append(res)

        # Priority 5: Fallback to remaining rows' locations & step text
        if not cand_primary:
            for r in all_rows:
                for lc in extract_row_locs(r, allow_npc_fallback=True):
                    if lc[0] not in WORLD_OR_GENERIC_NAMES and lc not in cand_primary:
                        cand_primary.append(lc)
        if not cand_primary:
            for kq in kids[:6]:
                tloc = find_text_loc(clean_rich(kq.get("Name", "")) + " " + clean_rich(kq.get("Descript", "")))
                if tloc and tloc[0] not in WORLD_OR_GENERIC_NAMES:
                    cand_primary.append(tloc); break
        # Last-resort NPC name hints in Desc (e.g. 道妙 -> 武当派, 卫霍 -> 梧桐村)
        if not cand_primary:
            for nn_k, lc_v in NPC_HOME_FALLBACK.items():
                if nn_k in (qname + " " + qdesc):
                    cand_primary.append(lc_v); break

        # Filter out generic indoor rooms / WorldMap when a concrete town/sect exists
        if cand_primary:
            non_gen = [lc for lc in cand_primary if lc[0] not in WORLD_OR_GENERIC_NAMES]
            primary_loc, primary_reg = non_gen[0] if non_gen else cand_primary[0]
            primary_reg = VIEW_REGION_OVERRIDE.get(primary_loc) or primary_reg or map_view_to_reg.get(primary_loc, "其他地区")
            primary_reg = REGION_MAP.get(primary_reg, primary_reg)
        else:
            primary_loc, primary_reg = "大地图/江湖奇遇", "大地图"
            unlocated += 1

        # Detect which accept_npcs were relocated OR init-hidden into primary_loc!
        relocated_accept_npcs = set()
        for nid in accept_npc_ids:
            is_native_visible = (
                (primary_loc in umap_npc_home_set.get(nid, set()) or primary_loc in npc_initial_spawn_maps.get(nid, set()))
                and primary_loc not in npc_init_hidden_maps.get(nid, set())
            )
            if not is_native_visible:
                reloc_pids_chk = [p for p in npc_reloc_sources.get((nid, primary_loc), []) if p != qid and p in top_quest_ids and p < qid]
                if reloc_pids_chk:
                    relocated_accept_npcs.add(nid)

        # Build all_locs cleanly (starting with primary_loc, then distinct step locations!)
        all_loc_names = [primary_loc]
        for r in all_rows:
            for vn, _ in extract_row_locs(r, allow_npc_fallback=True, exclude_npc_ids=relocated_accept_npcs):
                if vn not in all_loc_names and vn not in WORLD_OR_GENERIC_NAMES:
                    all_loc_names.append(vn)
        loc_stats[primary_loc] += 1

        # --- E. Accept Requirements ---
        raw_reqs = []
        for rq in (pq.get("RequestRequirements", []) or []):
            raw_reqs.append((rq, "table"))
        # Check ALL entry children (ignoring mis-owned late rows like 6266 in 5850 with PreQuest(other, 1)!)
        checked_req_cids = set()
        for cid in entry_cids:
            if cid in kid_by_id and cid not in checked_req_cids:
                checked_req_cids.add(cid)
                for rq in (kid_by_id[cid].get("RequestRequirements", []) or []):
                    if isinstance(rq, dict):
                        rt_c = str(rq.get("Type", "")).replace("ERequirementType::", "")
                        num_c = int(float(rq.get("Num", 0) or 0))
                        # Skip anomalous mid/other-quest PreQuest(Num==1) on far-away orphan row (like 6266 in 5850)
                        if rt_c == "PreQuest" and num_c == 1 and (cid - qid > 200):
                            continue
                    raw_reqs.append((rq, "table"))
        # Also inherit from hidden wrapper rows!
        for wr in wrapper_rows:
            for rq in (wr.get("RequestRequirements", []) or []):
                raw_reqs.append((rq, "wrapper"))
        for rq in gtrig_reqs_for_quest.get(qid, []):
            raw_reqs.append((rq, "table"))
        for wr_root in wrapper_roots:
            for rq in gtrig_reqs_for_quest.get(wr_root, []):
                raw_reqs.append((rq, "wrapper"))
        for rq in npc_friend_reqs_for_quest.get(qid, []):
            raw_reqs.append((rq, "npc_auto"))

        # Merge UMAP entry triggers cleanly
        umap_branch_extras = []
        if umap_entry_reqs_lists:
            def req_key(rq):
                rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
                rid = int(rq.get("Id", 0) or 0)
                num = int(float(rq.get("Num", 0) or 0))
                return (rt, rid, num)
            key_sets = [{req_key(r) for r in rl} for rl in umap_entry_reqs_lists]
            common_keys = set.intersection(*key_sets)
            seen_u = set()
            for rl in umap_entry_reqs_lists:
                for rq in rl:
                    rk = req_key(rq)
                    if rk in seen_u: continue
                    seen_u.add(rk)
                    rt, rid, num = rk
                    if rt in ("None", ""): continue
                    if rt in ("PreQuest", "NoQuest", "HasQuest") and rid in (self_ids | wrapper_all_ids):
                        continue
                    if qcat == "主线" and rt == "TeamMember":
                        umap_branch_extras.append(rq)
                    elif rk in common_keys or rt in ("bBuyDLC2", "bBuyDLC_WuJiaJiuShi", "Money"):
                        raw_reqs.append((rq, "umap_entry"))
                    elif rt in ("TeamMember", "Friendliness", "FriendlinessUp", "Item"):
                        umap_branch_extras.append(rq)

            # Also check if ALL UMAP trigger variants share a common PARENT quest via PreQuest/HasQuest
            # (e.g. 18545 has variant 1 HasQuest(11304) and variant 2 PreQuest(11301) -> BOTH belong to 11300 同情心!)
            parent_req_sets = []
            for rl in umap_entry_reqs_lists:
                pset = set()
                for rq in rl:
                    rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
                    rid = int(rq.get("Id", 0) or 0)
                    if rt in ("PreQuest", "HasQuest") and rid and rid not in (self_ids | wrapper_all_ids):
                        pr = root_of(rid)
                        if pr in top_quest_ids and pr != qid:
                            pset.add(pr)
                parent_req_sets.append(pset)
            if parent_req_sets:
                common_parents = set.intersection(*parent_req_sets)
                for cp in sorted(common_parents):
                    raw_reqs.append(({"Type": "ERequirementType::PreQuest", "Id": cp, "Num": 4.0}, "umap_entry"))

        accept_reqs = []
        pre_quest_ids = []
        no_quest_ids = []
        fail_warnings = []
        no_quest_warned = set()

        for rq, src_kind in raw_reqs:
            if not isinstance(rq, dict): continue
            rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
            rid = int(rq.get("Id", 0) or 0)
            if rt in ("PreQuest", "NoQuest", "HasQuest") and rid in (self_ids | wrapper_all_ids):
                continue
            if rt == "PreQuest" and rid:
                if rid not in pre_quest_ids:
                    pre_quest_ids.append(rid)
            elif rt == "NoQuest" and rid:
                if rid not in no_quest_ids:
                    no_quest_ids.append(rid)
                if rid not in no_quest_warned:
                    no_quest_warned.add(rid)
                    qn = resolve_quest_label(rid)
                    fail_warnings.append(f"若先触发/完成「{qn}」({rid})，本任务将永久错失/无法接取！")
                continue
            txt = format_req(rq)
            if txt:
                if src_kind == "npc_auto" and rt in ("Friendliness", "FriendlinessUp"):
                    if txt in accept_reqs:
                        accept_reqs[accept_reqs.index(txt)] = txt + "（达标自动触发）"
                    else:
                        t2 = txt + "（达标自动触发）"
                        if t2 not in accept_reqs: accept_reqs.append(t2)
                elif src_kind == "umap_entry" and rt == "TeamMember":
                    t2 = txt + "（带队进入地图触发）"
                    if txt not in accept_reqs and t2 not in accept_reqs: accept_reqs.append(t2)
                elif txt not in accept_reqs:
                    accept_reqs.append(txt)

        # AUTOMATIC NPC RELOCATION / INIT-HIDDEN SPAWN PREREQUISITE DETECTION!
        # Covers BOTH: (a) NPCs not originally in primary_loc (e.g. 王钧 -> 洛村 via 5246),
        #              (b) NPCs placed in primary_loc .umap but HIDDEN at game start by 5000/5011 (e.g. 白锦 -> 洛村 via 5176)!
        # Skips NPCs whose canonical home IS primary_loc (and not init-hidden), and skips borrow-and-return quests!
        for nid in accept_npc_ids:
            nn = npc_name.get(nid, "")
            is_canonical_home = (nn in NPC_HOME_FALLBACK and NPC_HOME_FALLBACK[nn][0] == primary_loc)
            is_native_visible = (
                (is_canonical_home or primary_loc in umap_npc_home_set.get(nid, set()) or primary_loc in npc_initial_spawn_maps.get(nid, set()))
                and primary_loc not in npc_init_hidden_maps.get(nid, set())
            )
            if is_native_visible:
                continue
            reloc_pids = [
                p for p in npc_reloc_sources.get((nid, primary_loc), [])
                if p != qid and p in top_quest_ids and p < qid and primary_loc not in npc_hidden_in_quest.get((nid, p), set())
            ]
            if reloc_pids:
                src_p = min(reloc_pids)
                if src_p not in pre_quest_ids and not any(root_of(x) == src_p for x in pre_quest_ids):
                    pre_quest_ids.append(src_p)
                    src_lbl = resolve_quest_label(src_p)
                    req_txt = f"前置任务「{src_lbl}」({src_p})已完成（完成后「{nn or f'NPC#{nid}'}」才会迁至/现身于「{primary_loc}」）"
                    if req_txt not in accept_reqs:
                        accept_reqs.insert(0, req_txt)

        # AUTOMATIC CROSS-QUEST LAUNCHER PREREQUISITE DETECTION!
        # If another top quest S explicitly launches this quest's entry (JumpStep/RQuest/CQuestStep(1) -> qid or entry_cids),
        # surface S as a prerequisite when not already covered (fixes 12060 公子相邀, 12400 莫问的喜好, 17008 古卷帛书, 5200..25000 etc.!)
        valid_entry_targets = {qid} | set(entry_cids)
        entry_launchers = []
        for src_top, src_row_id, eff_tid, comp_src in cross_launchers_by_target.get(qid, []):
            if eff_tid not in valid_entry_targets:
                continue
            # Avoid mutual cycles (e.g. 28200 <-> 28220 where 28220 jumps back into 28200)
            is_mutual_back = any(st == qid and t_id in ({src_top} | set(c["QuestId"] for c in children_map.get(src_top, [])[:2])) for st, _, t_id, _ in cross_launchers_by_target.get(src_top, []))
            if is_mutual_back and src_top > qid:
                continue
            entry_launchers.append((src_top, src_row_id, comp_src))

        if entry_launchers:
            # Prefer a launcher that completes src_top, else earliest src_top
            entry_launchers.sort(key=lambda x: (0 if x[2] else 1, x[0]))
            # Only add if none of the launchers' roots is already in pre_quest_ids
            covered_roots = {root_of(p) for p in pre_quest_ids}
            if not any(el[0] in covered_roots for el in entry_launchers):
                src_top, src_row_id, comp_src = entry_launchers[0]
                src_top_lbl = resolve_quest_label(src_top)
                if comp_src:
                    pre_quest_ids.append(src_top)
                    req_txt = f"前置任务「{src_top_lbl}」({src_top})已完成（完成后自动/开启本任务）"
                else:
                    pre_quest_ids.append(src_row_id)
                    req_txt = f"前置任务「{src_top_lbl}」({src_row_id})推进至触发阶段（开启本任务）"
                if req_txt not in accept_reqs:
                    accept_reqs.insert(0, req_txt)

        # Check if hidden wrapper has a refusal option that PERMANENTLY closes the wrapper (e.g. 18541 "还是算了")
        # Do NOT warn on repeatable menu options (e.g. 11334 民以食为天 dish picker where options select another dish or RQuest reset!)
        wrapper_row_by_id = {int(wr["QuestId"]): wr for wr in wrapper_rows}
        def wrapper_opt_closes_permanently(oj_list):
            if not oj_list:
                return False
            dq_w = deque()
            seen_w = set()
            closes_root = False
            for tid, num, at in oj_list:
                if tid in self_ids:
                    return False
                if at == "RQuest" and tid in wrapper_all_ids:
                    return False # Resets the wrapper menu, repeatable!
                if at == "FailQuest" or (at == "CQuestStep" and num in (2, 4) and tid in wrapper_roots):
                    closes_root = True
                elif tid in wrapper_row_by_id and tid not in seen_w:
                    seen_w.add(tid)
                    dq_w.append(tid)
            while dq_w:
                u = dq_w.popleft()
                ft_u, _ = get_row_transitions(wrapper_row_by_id[u])
                for tid, num, at in ft_u:
                    if tid in self_ids:
                        return False
                    if at == "RQuest" and tid in wrapper_all_ids:
                        return False
                    if at == "FailQuest" or (at == "CQuestStep" and num in (2, 4) and tid in wrapper_roots):
                        closes_root = True
                    elif tid in wrapper_row_by_id and tid not in seen_w:
                        seen_w.add(tid)
                        dq_w.append(tid)
            return closes_root

        for wr in wrapper_rows:
            _, ol_w = get_row_transitions(wr)
            for _, otxt, _, _, oj in ol_w:
                if otxt and wrapper_opt_closes_permanently(oj):
                    fw = f"触发对话风险：前置触发时若选择「{otxt}」，将直接关闭触发并永久错失本任务！"
                    if fw not in fail_warnings:
                        fail_warnings.append(fw)

        # --- F. Branch Hints (TeamMember / Goodwill / Item) ---
        branch_hints = []
        team_seen_in_accept = {r for r in accept_reqs if "在队伍中" in r}
        team_branch_npcs = []

        def add_team_hint(nn):
            if not nn: return
            if any(f"「{nn}」" in x for x in team_seen_in_accept): return
            if nn not in team_branch_npcs: team_branch_npcs.append(nn)

        gw_seen_npcs = {}
        for r in all_rows + wrapper_rows:
            for rf in ("RequestRequirements", "FinishingRequirements", "OptionRequirements1", "OptionRequirements2", "OptionRequirements3", "OptionRequirements4", "OptionRequirements5"):
                for rq in (r.get(rf, []) or []):
                    if not isinstance(rq, dict): continue
                    rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
                    rid_r = int(rq.get("Id", 0) or 0)
                    if rt == "TeamMember":
                        add_team_hint(npc_name.get(rid_r, ""))
                    elif rt in ("Friendliness", "FriendlinessUp") and rf != "RequestRequirements":
                        nn = npc_name.get(rid_r, "")
                        nv = int(float(rq.get("Num", 0) or 0))
                        if nn and nv >= 10:
                            gw_seen_npcs.setdefault(nn, set()).add(("≥", nv))

        for _, mreqs in umap_mid_reqs_list:
            for rq in mreqs:
                rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
                rid_r = int(rq.get("Id", 0) or 0)
                if rt == "TeamMember": add_team_hint(npc_name.get(rid_r, ""))
                elif rt in ("Friendliness", "FriendlinessUp"):
                    nn = npc_name.get(rid_r, ""); nv = int(float(rq.get("Num", 0) or 0))
                    if nn and nv >= 10: gw_seen_npcs.setdefault(nn, set()).add(("≥", nv))
                elif rt == "Item":
                    it = item_name.get(rid_r, "")
                    if it:
                        h = f"携带道具「{it}」可触发本任务相关流程/分支"
                        if h not in branch_hints and not any(f"「{it}」" in x for x in accept_reqs):
                            branch_hints.append(h)

        for rq in umap_branch_extras:
            rt = str(rq.get("Type", "")).replace("ERequirementType::", "")
            rid_r = int(rq.get("Id", 0) or 0)
            if rt == "TeamMember": add_team_hint(npc_name.get(rid_r, ""))
            elif rt in ("Friendliness", "FriendlinessUp"):
                nn = npc_name.get(rid_r, ""); nv = int(float(rq.get("Num", 0) or 0))
                if nn and nv >= 10: gw_seen_npcs.setdefault(nn, set()).add(("≥", nv))
            elif rt == "Item":
                it = item_name.get(rid_r, "")
                if it:
                    h = f"携带道具「{it}」可触发本任务特定分支"
                    if h not in branch_hints and not any(f"「{it}」" in x for x in accept_reqs):
                        branch_hints.append(h)

        for nn in team_branch_npcs:
            branch_hints.insert(0, f"队伍要求/分支：「{nn}」在队伍中（推进步骤或触发专属剧情）")
        for nn, pairs in bp_goodwill_by_parent.get(qid, {}).items():
            for sym, nv in pairs:
                gw_seen_npcs.setdefault(nn, set()).add((sym, nv))
        for nn in sorted(gw_seen_npcs.keys()):
            vals = sorted(gw_seen_npcs[nn], key=lambda x: x[1])
            seen_v = set()
            parts = []
            for sym, nv in vals:
                if nv in seen_v: continue
                seen_v.add(nv); parts.append(f"{sym} {nv}")
            branch_hints.append(f"与「{nn}」好感度 {' / '.join(parts)}（剧情/隐藏分支判定）")

        # --- G. Fail Warnings ---
        for src_pid, src_name in bp_cross_fail_by_target.get(qid, []):
            fw = f"推进/完成「{src_name}」({src_pid})将直接导致本任务强制失败！"
            if fw not in fail_warnings: fail_warnings.insert(0, fw)

        retryable_cids = set()
        for kq in kids:
            for rq in (kq.get("RequestRequirements", []) or []):
                if isinstance(rq, dict) and str(rq.get("Type", "")).endswith("PreQuest") and int(float(rq.get("Num", 0) or 0)) == 2:
                    retryable_cids.add(int(rq.get("Id", 0) or 0))

        fail_opt_texts = []
        for kq in kids:
            cid_k = int(kq["QuestId"])
            if cid_k not in reachable: continue
            for oi in range(1, 6):
                otxt = clean_rich(kq.get(f"OptionText{oi}", ""))
                oacts = kq.get(f"OptionActions{oi}", []) or []
                causes_fail = any(
                    isinstance(a, dict)
                    and str(a.get("Type", "")).replace("EActionType::", "") in ("CQuestStep", "JumpStep", "FailQuest")
                    and (str(a.get("Type", "")).endswith("FailQuest") or int(float(a.get("Num", 0) or 0)) == 2)
                    and int(a.get("Id", 0) or 0) in self_ids
                    for a in oacts
                )
                closes_parent = any(
                    isinstance(a, dict)
                    and str(a.get("Type", "")).replace("EActionType::", "") in ("CQuestStep", "JumpStep")
                    and int(a.get("Id", 0) or 0) == qid
                    for a in oacts
                )
                if causes_fail and otxt and (cid_k not in retryable_cids or closes_parent):
                    if otxt not in fail_opt_texts: fail_opt_texts.append(otxt)
        if fail_opt_texts:
            if len(fail_opt_texts) <= 4:
                fail_warnings.append(f"流程选项风险：选择「{' / '.join(fail_opt_texts)}」将导致该步骤或任务失败！")
            else:
                fail_warnings.append(f"流程答题/选项风险：本任务包含会直接判负的错误选项（共 {len(fail_opt_texts)} 处），请谨慎作答。")

        sf_kinds = bp_self_fail_kind.get(qid, set())
        if "battle" in sf_kinds:
            fail_warnings.append("战败失败风险：本任务包含关键战斗，战败可能导致步骤/任务失败（建议战前存档）。")
        elif "choice" in sf_kinds and not fail_opt_texts:
            fail_warnings.append("选项失败风险：本任务关键对话若选择拒绝或错误选项可能导致任务失败（建议对话前存档）。")

        # --- H. Rewards ---
        rewards = []
        for r in all_rows:
            if int(r["QuestId"]) != qid and int(r["QuestId"]) not in reachable:
                continue
            for af in ("FinishedActions", "OptionActions1", "OptionActions2", "OptionActions3", "OptionActions4", "OptionActions5", "ProcessedActions1", "ProcessedActions2"):
                for act in (r.get(af, []) or []):
                    txt = format_action(act)
                    if txt and txt not in rewards:
                        rewards.append(txt)

        # --- I. CLEAN, DEDUPLICATED, TOPOLOGICALLY ORDERED BRANCH-AWARE STEPS! ---
        child_ids = [int(kq["QuestId"]) for kq in kids]

        # Decide which child rows become visible steps vs hidden passthrough nodes:
        # 1. Always keep bIsShow==True rows.
        # 2. If NO bIsShow==True rows exist at all, keep reachable rows with name/desc/opts.
        # 3. For bIsShow==False rows: DROP if unreachable (cut drafts like 11228/11229!) OR if it has no opts (like 5008/5010/5011 cutscene duplicates!).
        #    If a reachable bIsShow==False row HAS options AND no name/desc, fold its options into its predecessor visible step!
        has_any_shown = any(kq.get("bIsShow") and (clean_rich(kq.get("Name", "")) or clean_rich(kq.get("Descript", ""))) for kq in kids)
        visible_cids = set()
        fold_opts_to_prev = {} # hidden_cid -> options to attach to predecessor visible step

        for kq in kids:
            cid = int(kq["QuestId"])
            sn = clean_rich(kq.get("Name", ""))
            sd = clean_rich(kq.get("Descript", ""))
            has_opts = bool(row_opts[cid])
            if kq.get("bIsShow") and (sn or sd):
                visible_cids.add(cid)
            elif not has_any_shown and cid in reachable and (sn or sd or has_opts):
                visible_cids.add(cid)
            elif cid in reachable and has_opts:
                # Reachable hidden choice node: if it has NO name & NO desc, fold options onto predecessor visible step;
                # only make it its own step if it has distinct descriptive text AND isn't an accept wrapper!
                if not sn and not sd:
                    fold_opts_to_prev[cid] = row_opts[cid]
                elif sn:
                    visible_cids.add(cid)
                else:
                    fold_opts_to_prev[cid] = row_opts[cid]

        # Compute topological execution order over ALL kids (then filter to visible_cids!)
        # Build in-degree restricted to reachable graph
        order_all = []
        visited_ord = set()

        # Priority queue / BFS from entry_cids respecting execution flow
        def topo_walk():
            indeg = {int(k["QuestId"]): 0 for k in kids}
            adj = defaultdict(list)
            for u in indeg:
                seen_v = set()
                for v, _ in fwd_edges[u]:
                    if v in indeg and v != u and v not in seen_v:
                        seen_v.add(v)
                        adj[u].append(v)
                        indeg[v] += 1
            unlocked_by_edge = set()
            # Priority: 0 = unlocked by visited predecessor (stay on current connected phase, e.g. 5003 -> 5004/5005/5006/5012 before 5007!),
            #           1 = true NPC quest-giver start (RequestNPCIds, e.g. 11316 in 11305),
            #           2 = other in-degree 0 roots in ascending QuestId order (so mid-quest UMAP triggers like 5508 never jump ahead of 5501!)
            def prio(x):
                if x in unlocked_by_edge: return (0, x)
                if kid_by_id[x].get("RequestNPCIds"): return (1, x)
                return (2, x)
            avail = sorted([u for u, d in indeg.items() if d == 0], key=prio)
            while avail:
                u = avail.pop(0)
                if u in visited_ord: continue
                visited_ord.add(u)
                order_all.append(u)
                for v in sorted(adj[u]):
                    indeg[v] -= 1
                    if indeg[v] == 0 and v not in visited_ord:
                        unlocked_by_edge.add(v)
                        avail.append(v)
                avail.sort(key=prio)
            # Append any remaining (cycles) in QuestId order
            for k in kids:
                cid = int(k["QuestId"])
                if cid not in visited_ord:
                    visited_ord.add(cid)
                    order_all.append(cid)

        topo_walk()

        # Attach folded hidden choice nodes onto their nearest preceding visible step (if that hidden node is reached from it)
        extra_opts_for_vis = defaultdict(list)
        for hcid, hopts in fold_opts_to_prev.items():
            # Find visible predecessors of hcid (up to 2 hops back)
            preds = []
            for p1, _ in in_edges[hcid]:
                if p1 in visible_cids:
                    preds.append(p1)
                else:
                    for p2, _ in in_edges[p1]:
                        if p2 in visible_cids:
                            preds.append(p2)
            # Only fold if options are meaningful (not just a single trivial "交给我吧/最近没空" accept dialog)
            meaningful = not (len(hopts) <= 2 and all(o[1] in ("交给我吧", "最近没空", "没问题", "再想想", "好的", "算了", "接受", "拒绝", "说正事", "放心吧", "怎么可能") for o in hopts))
            if preds and meaningful:
                target_vis = preds[0]
                for o in hopts:
                    if not any(ex[1] == o[1] for ex in extra_opts_for_vis[target_vis]):
                        extra_opts_for_vis[target_vis].append(o)

        # Deduplicate parallel identical visible steps (like 18549/18550 赌鬼吴大有 and 18553..18556 舫主收留!)
        ordered_vis = [c for c in order_all if c in visible_cids]
        merged_steps = [] # list of dict
        cid_to_merged_idx = {}

        for cid in ordered_vis:
            kq = kid_by_id[cid]
            sn = clean_rich(kq.get("Name", ""))
            sd = clean_rich(kq.get("Descript", ""))
            s_npcs = []
            for nf in ("FinishNPCIds", "RequestNPCIds", "ProcessingNPCIds"):
                for nid in (kq.get(nf, []) or []):
                    nm = npc_name.get(nid, "")
                    if nm and nm not in s_npcs: s_npcs.append(nm)
            # Step location: NEVER use IsVisible=False!
            s_locs = [x[0] for x in extract_row_locs(kq, allow_npc_fallback=False)]
            if not s_locs:
                # Only use FinishNPC's true .umap home if different from generic
                for nid in (kq.get("FinishNPCIds", []) or []):
                    if nid in umap_npc_homes:
                        s_locs.append(umap_npc_homes[nid][0][0]); break
            s_loc = s_locs[0] if (s_locs and s_locs[0] not in GENERIC_INDOOR_NAMES) else ""
            s_reqs = []
            for rq in (kq.get("FinishingRequirements", []) or []):
                t = format_req(rq)
                if t and t not in s_reqs: s_reqs.append(t)
            s_rew = []
            for act in (kq.get("FinishedActions", []) or []):
                t = format_action(act)
                if t and t not in s_rew: s_rew.append(t)
            combined_opts = list(row_opts[cid]) + list(extra_opts_for_vis.get(cid, []))
            opt_sig = tuple(o[1] for o in combined_opts)
            npc_str = "、".join(s_npcs)
            dedup_key = (sn, sd, npc_str, opt_sig)

            # Check if identical step already exists (merge parallel variants AND empty-option retry duplicates like 5335/5447!)
            existing_idx = None
            for mi, ms in enumerate(merged_steps):
                k_ex = ms["_dedup_key"]
                if k_ex == dedup_key:
                    existing_idx = mi
                    break
                if sd and k_ex[0] == sn and k_ex[1] == sd and k_ex[2] == npc_str and (not k_ex[3] or not opt_sig):
                    existing_idx = mi
                    break
            if existing_idx is not None:
                ms = merged_steps[existing_idx]
                ms["ids"].append(cid)
                if not ms["raw_opts"] and combined_opts:
                    ms["raw_opts"] = combined_opts
                    ms["_dedup_key"] = dedup_key
                for r_it in s_reqs:
                    if r_it not in ms["reqs"]: ms["reqs"].append(r_it)
                for rw_it in s_rew:
                    if rw_it not in ms["rewards"]: ms["rewards"].append(rw_it)
                cid_to_merged_idx[cid] = existing_idx
            else:
                idx_m = len(merged_steps)
                merged_steps.append({
                    "id": cid,
                    "ids": [cid],
                    "name": sn or (sd[:16] + ("…" if len(sd) > 16 else "") if sd else f"步骤 {idx_m+1}"),
                    "desc": sd,
                    "npc": npc_str,
                    "loc": s_loc,
                    "reqs": s_reqs,
                    "rewards": s_rew,
                    "raw_opts": combined_opts,
                    "_dedup_key": dedup_key,
                })
                cid_to_merged_idx[cid] = idx_m

        # Trace through hidden passthrough nodes to find the visible target step(s) of any jump target!
        def resolve_jump_targets(jumps):
            """Returns (vis_step_indices, is_fail, is_complete_parent, ext_quest_labels, is_stay)."""
            if not jumps:
                return [], False, False, [], True
            vis_targets = []
            is_fail = False
            is_complete = False
            ext_quests = []
            # BFS through hidden children
            dq = deque()
            seen_j = set()
            for tid, num, at in jumps:
                if at == "FailQuest" or (at in ("CQuestStep", "JumpStep") and num == 2 and tid in self_ids):
                    is_fail = True
                    continue
                if tid == qid and num == 4:
                    is_complete = True
                    continue
                if tid in kid_by_id:
                    if tid in cid_to_merged_idx:
                        mi = cid_to_merged_idx[tid]
                        if mi not in vis_targets:
                            vis_targets.append(mi)
                        # Only JumpStep(tid, 4) fires tid's FinishedActions (CQuestStep(tid, 4) only marks state silently!)
                        if at == "JumpStep" and num == 4:
                            for ft_id, ft_num, _ in row_fin_targets.get(tid, []):
                                if ft_id == qid and ft_num == 4:
                                    is_complete = True
                    elif tid not in seen_j:
                        seen_j.add(tid)
                        dq.append(tid)
                elif root_of(tid) != qid and root_of(tid) in top_quest_ids:
                    lbl = resolve_quest_label(root_of(tid))
                    if lbl not in ext_quests:
                        ext_quests.append(lbl)
            while dq:
                u = dq.popleft()
                for tid, num, at in row_fin_targets.get(u, []):
                    if tid == qid and num == 4:
                        is_complete = True
                    elif tid in cid_to_merged_idx:
                        mi = cid_to_merged_idx[tid]
                        if mi not in vis_targets:
                            vis_targets.append(mi)
                    elif tid in kid_by_id and tid not in seen_j:
                        seen_j.add(tid)
                        dq.append(tid)
                    elif root_of(tid) != qid and root_of(tid) in top_quest_ids:
                        lbl = resolve_quest_label(root_of(tid))
                        if lbl not in ext_quests:
                            ext_quests.append(lbl)
            return vis_targets, is_fail, is_complete, ext_quests, False

        # Track visible-step transitions for both flat branch tags AND recursive Route Tab Tree (`flow_nodes`)!
        incoming_from_opt = defaultdict(list)  # target_mi -> list of (src_mi, opt_text)
        incoming_non_opt = set()               # target_mi reached via normal linear progression (not option-exclusive)
        vis_lin_next = defaultdict(list)       # mi -> list of linearly reached next step indices
        vis_opt_meta = defaultdict(list)       # mi -> list of dicts with exact jump info for flow_nodes

        for mi, ms in enumerate(merged_steps):
            # Normal FinActs + Blueprint JumpStep progression
            for cid in ms["ids"]:
                vt, _, _, _, _ = resolve_jump_targets(row_fin_targets.get(cid, []))
                for tmi in vt:
                    if tmi != mi:
                        incoming_non_opt.add(tmi)
                        if tmi not in vis_lin_next[mi]:
                            vis_lin_next[mi].append(tmi)
            # Option transitions
            structured_opts = []
            flat_opts = []
            raw_opt_metas = []
            for _, otxt, oreqs, orews, ojumps in ms["raw_opts"]:
                vts, is_fail, is_comp, ext_qs, is_stay = resolve_jump_targets(ojumps)
                other_vts = sorted(x for x in vts if x != mi)
                # Check if this option triggers JumpStep(self_cid, 4) -> inherits self FinishedActions rewards/completion
                triggers_self_fin = any(at == "JumpStep" and num == 4 and tid in ms["ids"] for tid, num, at in ojumps)
                opt_fin_rewards = list(orews)
                if triggers_self_fin:
                    for rw in ms["rewards"]:
                        if rw not in opt_fin_rewards:
                            opt_fin_rewards.append(rw)
                target_parts = []
                if is_fail:
                    target_parts.append("⚠️ 导致步骤/任务失败")
                if len(other_vts) >= 3:
                    is_contig = (other_vts[-1] - other_vts[0] + 1 == len(other_vts))
                    if is_contig:
                        target_parts.append(f"同时开启 第 {other_vts[0]+1}～{other_vts[-1]+1} 步（{len(other_vts)} 个并行目标）")
                    else:
                        nums = "、".join(str(x + 1) for x in other_vts)
                        target_parts.append(f"同时开启 第 {nums} 步")
                    for tmi in other_vts:
                        if (mi, otxt) not in incoming_from_opt[tmi]:
                            incoming_from_opt[tmi].append((mi, otxt))
                else:
                    for tmi in other_vts:
                        tname = merged_steps[tmi]["name"]
                        target_parts.append(f"进入 第 {tmi+1} 步「{tname}」")
                        if (mi, otxt) not in incoming_from_opt[tmi]:
                            incoming_from_opt[tmi].append((mi, otxt))
                if ext_qs:
                    target_parts.append("触发后续任务「" + " / ".join(ext_qs) + "」")
                if is_comp:
                    target_parts.append("完成本任务")
                elif not target_parts:
                    if is_stay:
                        target_parts.append("暂不推进（退出对话）")
                    elif mi in vts:
                        target_parts.append("结束当前步骤（推进剧情）")
                    else:
                        target_parts.append("继续对话 / 推进剧情")

                target_str = "；".join(target_parts)
                so = {
                    "text": otxt,
                    "reqs": "、".join(oreqs),
                    "target": target_str,
                    "effects": "、".join(orews),
                    "is_fail": is_fail,
                    "is_end": is_comp,
                }
                structured_opts.append(so)
                raw_opt_metas.append({
                    "opt": so,
                    "other_vts": other_vts,
                    "is_fail": is_fail,
                    "is_comp": is_comp,
                    "ext_qs": ext_qs,
                    "is_stay": is_stay,
                    "fin_rewards": opt_fin_rewards,
                    "triggers_self_fin": triggers_self_fin,
                })
                fl = f"{otxt} → {target_str}"
                if oreqs: fl += f" [需：{'、'.join(oreqs)}]"
                if orews: fl += f" [效果：{'、'.join(orews)}]"
                flat_opts.append(fl)

            # Filter out meaningless single-option pure-continuation filler (e.g. only 1 button "知道了"/"好说好说")!
            if len(structured_opts) == 1:
                m0 = raw_opt_metas[0]
                o0 = structured_opts[0]
                if not o0["reqs"] and not m0["is_fail"] and not m0["ext_qs"] and not m0["other_vts"]:
                    structured_opts = []
                    flat_opts = []
                    raw_opt_metas = []

            ms["options"] = structured_opts
            ms["opts"] = flat_opts
            vis_opt_meta[mi] = raw_opt_metas

        # Compute clean branch_tag for flat compatibility
        diverging_steps = set()
        for mi, ms in enumerate(merged_steps):
            active_targets = set(
                o["target"] for o in ms["options"]
                if o["target"] != "暂不推进（退出对话）"
            )
            if len(active_targets) >= 2:
                diverging_steps.add(mi)

        final_steps = []
        for mi, ms in enumerate(merged_steps):
            btag = ""
            if mi not in incoming_non_opt and incoming_from_opt[mi]:
                div_sources = [(smi, ot) for smi, ot in incoming_from_opt[mi] if smi < mi and smi in diverging_steps]
                if div_sources:
                    src_strs = [f"第 {smi+1} 步选「{ot}」" for smi, ot in div_sources[:2]]
                    btag = "分支后续 · 来自 " + " / ".join(src_strs)
            final_steps.append({
                "id": ms["id"],
                "ids": ms["ids"],
                "name": ms["name"],
                "desc": ms["desc"],
                "npc": ms["npc"],
                "loc": ms["loc"],
                "branch_tag": btag,
                "has_branch_group": False,
                "reqs": ms["reqs"],
                "opts": ms["opts"],
                "options": ms["options"],
                "rewards": ms["rewards"],
            })

        # --- J. RECURSIVE ROUTE-TAB TREE (`flow_nodes`) ---
        # Build forward adjacency over merged visible steps (forward index order preferred to avoid back-loops!)
        vis_all_next = defaultdict(list)
        for mi in range(len(final_steps)):
            for tmi in vis_lin_next[mi]:
                if tmi > mi and tmi not in vis_all_next[mi]:
                    vis_all_next[mi].append(tmi)
            for om in vis_opt_meta[mi]:
                for tmi in om["other_vts"]:
                    if tmi > mi and tmi not in vis_all_next[mi]:
                        vis_all_next[mi].append(tmi)

        def forward_reachable(starts, allowed):
            seen = set()
            dq_r = deque()
            for s in starts:
                if s in allowed and s not in seen:
                    seen.add(s)
                    dq_r.append(s)
            while dq_r:
                u = dq_r.popleft()
                for v in vis_all_next[u]:
                    if v in allowed and v not in seen:
                        seen.add(v)
                        dq_r.append(v)
            return seen

        def step_completes_quest(mi):
            for cid in final_steps[mi]["ids"]:
                for tid, num, at in row_fin_targets.get(cid, []):
                    if tid == qid and num == 4:
                        return True
            return False

        placed_global = set()

        def build_flow(allowed_set):
            nodes = []
            ordered = sorted(allowed_set)
            for mi in ordered:
                if mi in placed_global:
                    continue
                placed_global.add(mi)
                step_node = {"type": "step", "step_idx": mi, "is_merge": False}
                nodes.append(step_node)

                # Decide if `mi` spawns an interactive Route Tab `branch_group`:
                # Needs >=2 non-exit options with distinct outcomes, AND at least 1 option jumping to unplaced forward step(s)!
                oms = vis_opt_meta[mi]
                active_oms = [om for om in oms if not om["is_stay"]]
                if len(active_oms) >= 2:
                    # Group identical-outcome options ONLY if they share exact same targets + is_fail + is_comp + ext_qs + effects
                    # Usually keep distinct choices separate unless >=2 choices are literally identical no-op flavor!
                    grouped = []
                    for om in active_oms:
                        f_vts = tuple(x for x in om["other_vts"] if x in allowed_set and x not in placed_global)
                        sig = (f_vts, om["is_fail"], om["is_comp"], tuple(om["ext_qs"]), om["opt"]["effects"], om["opt"]["reqs"])
                        # Merge only if BOTH have no forward steps and identical outcome (e.g. flavor answers)
                        merged_here = False
                        if not f_vts:
                            for g in grouped:
                                if g["sig"] == sig:
                                    g["labels"].append(om["opt"]["text"])
                                    merged_here = True
                                    break
                        if not merged_here:
                            grouped.append({
                                "sig": sig,
                                "labels": [om["opt"]["text"]],
                                "om": om,
                                "f_vts": list(f_vts),
                            })

                    has_any_forward = any(len(g["f_vts"]) > 0 for g in grouped)
                    if len(grouped) >= 2 and has_any_forward:
                        rem_allowed = allowed_set - placed_global
                        # Compute full forward reachability for each route
                        reach_sets = []
                        for g in grouped:
                            if g["f_vts"]:
                                rset = forward_reachable(g["f_vts"], rem_allowed)
                            else:
                                # If this route has no explicit jump target (e.g. "就此作罢" / "蹲守将军府" / "以理服人"),
                                # it stays neutral or continues to linear next step if any (not exclusive)
                                rset = set()
                            reach_sets.append(rset)

                        # Reconvergence steps: reachable from >=2 routes!
                        reach_cnt = Counter()
                        for rs in reach_sets:
                            for x in rs:
                                reach_cnt[x] += 1
                        shared_merge = {x for x, c in reach_cnt.items() if c >= 2}

                        # Only build a branch_group if at least one route actually owns >=1 exclusive step!
                        excl_sets = [rs - shared_merge for rs in reach_sets]
                        if any(len(es) > 0 for es in excl_sets):
                            final_steps[mi]["has_branch_group"] = True
                            routes_out = []
                            for idx_g, g in enumerate(grouped):
                                om = g["om"]
                                excl = excl_sets[idx_g]
                                r_nodes = build_flow(excl) if excl else []

                                # Aggregate rewards along this route (immediate option rewards + all exclusive steps' rewards)
                                r_rewards = []
                                for rw in om["fin_rewards"]:
                                    if rw not in r_rewards:
                                        r_rewards.append(rw)
                                for x in sorted(excl):
                                    # Don't leak a step's self-end reward into a parent route unless that step has no diverging sub-choices,
                                    # actually showing all rewards obtainable on this route is super helpful for choosing!
                                    for rw in final_steps[x]["rewards"]:
                                        if rw not in r_rewards:
                                            r_rewards.append(rw)

                                # Watch IDs for auto-selecting active/completed route in live overlay!
                                watch_ids = []
                                for x in sorted(excl):
                                    for wid in final_steps[x]["ids"]:
                                        if wid not in watch_ids:
                                            watch_ids.append(wid)

                                route_ends = om["is_comp"] or any(step_completes_quest(x) for x in excl)
                                # Find first merge target this route connects to (if any)
                                merge_targets = sorted(reach_sets[idx_g] & shared_merge)
                                first_merge = merge_targets[0] if merge_targets else -1

                                # Outcome badge & empty-route note
                                if om["is_fail"]:
                                    outcome_tag = "⚠️ 导致失败"
                                elif len(excl) == 0:
                                    if om["is_comp"]:
                                        outcome_tag = "直接完成任务"
                                    elif om["ext_qs"]:
                                        outcome_tag = "触发后续任务"
                                    elif first_merge >= 0:
                                        outcome_tag = f"直达汇合点"
                                    else:
                                        outcome_tag = "直接推进主线"
                                else:
                                    if route_ends:
                                        outcome_tag = f"后续 {len(excl)} 步 · 完结"
                                    elif om["ext_qs"]:
                                        outcome_tag = f"后续 {len(excl)} 步 · 启新任务"
                                    elif first_merge >= 0:
                                        outcome_tag = f"后续 {len(excl)} 步 · 后汇合"
                                    else:
                                        outcome_tag = f"后续 {len(excl)} 步"

                                target_note = ""
                                if len(excl) == 0:
                                    if om["is_fail"]:
                                        target_note = "选择此项将直接导致当前步骤或任务失败！"
                                    elif om["is_comp"] and om["ext_qs"]:
                                        target_note = f"直接完成本任务，并触发后续任务「{' / '.join(om['ext_qs'])}」。"
                                    elif om["is_comp"]:
                                        target_note = "无额外跑腿步骤，直接结算并完成本任务。"
                                    elif om["ext_qs"]:
                                        target_note = f"触发后续任务「{' / '.join(om['ext_qs'])}」。"
                                    elif first_merge >= 0:
                                        target_note = f"跳过分支步骤，直接进入下方汇合点「{final_steps[first_merge]['name']}」。"
                                    else:
                                        target_note = "无额外分支步骤，直接推进至下方主线剧情。"
                                elif first_merge >= 0 and not route_ends:
                                    target_note = f"本路线完成后，将汇合至下方主线「{final_steps[first_merge]['name']}」。"

                                routes_out.append({
                                    "label": " / ".join(g["labels"]),
                                    "reqs": om["opt"]["reqs"],
                                    "effects": om["opt"]["effects"],
                                    "summary_rewards": r_rewards[:6],
                                    "outcome_tag": outcome_tag,
                                    "target_note": target_note,
                                    "is_fail": om["is_fail"],
                                    "is_end": route_ends,
                                    "step_count": len(excl),
                                    "watch_ids": watch_ids,
                                    "nodes": r_nodes,
                                })

                            # Also append any pure opt-out/exit option as a lightweight hint if present
                            exit_labels = [om["opt"]["text"] for om in oms if om["is_stay"]]
                            nodes.append({
                                "type": "branch_group",
                                "group_id": f"{qid}_s{mi}",
                                "prompt_step_idx": mi,
                                "exit_hint": (" / ".join(exit_labels)) if exit_labels else "",
                                "routes": routes_out,
                            })

                            # Tag the next unplaced step if it is a reconvergence merge point!
                            if shared_merge:
                                next_merges = [x for x in sorted(shared_merge) if x not in placed_global]
                                if next_merges:
                                    # Build them immediately in order, marking the first one as merge point!
                                    first_m_idx = len(nodes)
                                    # Let the outer loop emit them; store pending merge marker
                                    for x in next_merges:
                                        if x not in placed_global:
                                            pass
                                    # Actually let's record merge_markers set!
                                    merge_markers.add(next_merges[0])
            return nodes

        merge_markers = set()
        flow_nodes = build_flow(set(range(len(final_steps))))

        # Apply merge_markers onto the matching step nodes in flow_nodes recursively
        def mark_merges(nlist):
            for n in nlist:
                if n["type"] == "step" and n["step_idx"] in merge_markers:
                    n["is_merge"] = True
                elif n["type"] == "branch_group":
                    for rt in n["routes"]:
                        mark_merges(rt["nodes"])
        mark_merges(flow_nodes)

        # Sanity invariant: 100% of final_steps must appear in flow_nodes!
        assert len(placed_global) == len(final_steps), f"Quest {qid}: placed {len(placed_global)} != {len(final_steps)}"

        db_quests.append({
            "id": qid,
            "name": qname,
            "cat": qcat,
            "region": primary_reg or "其他地区",
            "loc": primary_loc,
            "all_locs": all_loc_names,
            "desc": qdesc,
            "accept_npc": "、".join(accept_npcs),
            "accept_reqs": accept_reqs,
            "branch_hints": branch_hints,
            "fail_warnings": fail_warnings,
            "pre_ids": pre_quest_ids,
            "no_ids": no_quest_ids,
            "rewards": rewards,
            "steps": final_steps,
            "flow": flow_nodes,
            "child_ids": child_ids,
        })

    # Disambiguate duplicate quest names (e.g., 4x 【支线】民以食为天 -> add dish name!)
    name_counts = Counter(q["name"] for q in db_quests)
    for q in db_quests:
        if name_counts[q["name"]] > 1:
            suffix = ""
            if q["steps"] and q["steps"][0]["name"] and not q["steps"][0]["name"].startswith("步骤"):
                s0 = q["steps"][0]["name"]
                # Clean "找柳氏买水芹" -> "碧涧羹" if desc mentions dish
                m_dish = re.search(r"品尝([^\s，。、！]{2,6})，", q["steps"][0]["desc"])
                suffix = m_dish.group(1) if m_dish else s0
            elif q["loc"] and q["loc"] != "大地图/江湖奇遇":
                suffix = q["loc"]
            if suffix and suffix not in q["name"]:
                q["name"] = f"{q['name']}（{suffix}）"

    db_quests.sort(key=lambda x: (x["region"], x["loc"], 0 if x["cat"] == "主线" else 1, x["id"]))

    map_lookup = {k: {"name": v[0], "region": v[1]} for k, v in map_by_name.items()}
    child_to_parent = {}
    for q in db_quests:
        child_to_parent[str(q["id"])] = q["id"]
        for cid in q["child_ids"]:
            child_to_parent[str(cid)] = q["id"]

    out_db = {
        "version": 2,
        "quest_count": len(db_quests),
        "maps": map_lookup,
        "child_to_parent": child_to_parent,
        "quests": db_quests,
    }
    out_path = os.path.join(OUT_DIR, "quests_db.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out_db, f, ensure_ascii=False, indent=2)

    all_watch_ids = set()
    for q in db_quests:
        all_watch_ids.add(q["id"])
        for cid in q["child_ids"]: all_watch_ids.add(cid)
        for pid in q["pre_ids"]: all_watch_ids.add(pid)
        for nid in q["no_ids"]: all_watch_ids.add(nid)
    ids_sorted = sorted(all_watch_ids)
    lua_ids_path = os.path.join(OUT_DIR, "quest_ids.lua")
    with open(lua_ids_path, "w", encoding="utf-8") as f:
        f.write("-- Auto-generated Quest ID watch list for QuestCodex UE4SS mod\nreturn {\n")
        for i in range(0, len(ids_sorted), 20):
            f.write("  " + ",".join(str(x) for x in ids_sorted[i:i+20]) + ",\n")
        f.write("}\n")

    print(f"\nSUCCESS! Exported {len(db_quests)} quests -> {out_path}")
    print(f"Located: {len(db_quests) - unlocated}/{len(db_quests)} | Unlocated: {unlocated} | Watch IDs: {len(ids_sorted)}")

    # Print detailed verification of ALL 5 user-reported test cases!
    qmap = {q["id"]: q for q in db_quests}
    for tid in [11226, 5000, 18545, 11118, 11305, 11335, 11338, 11339, 11344]:
        q = qmap.get(tid)
        if not q: continue
        print(f"\n=== VERIFY [{tid}] {q['name']} ===")
        print(f"  Loc: {q['region']} · {q['loc']} | AllLocs: {q['all_locs']} | AcceptNPC: {q['accept_npc']}")
        print(f"  AcceptReqs: {q['accept_reqs']}")
        print(f"  FailWarnings: {q['fail_warnings']}")
        print(f"  Steps ({len(q['steps'])}):")
        for i, st in enumerate(q["steps"], 1):
            bt = f" [{st['branch_tag']}]" if st["branch_tag"] else ""
            ids_s = f" (merged {len(st['ids'])})" if len(st["ids"]) > 1 else ""
            print(f"    第{i}步: {st['name']}{ids_s}{bt} (loc={st['loc']}, npc={st['npc']})")
            for o in st["options"]:
                print(f"       ▸ 选「{o['text']}」 → {o['target']}" + (f" [需:{o['reqs']}]" if o['reqs'] else "") + (f" [效:{o['effects']}]" if o['effects'] else ""))


if __name__ == "__main__":
    main()
