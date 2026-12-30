import os, sys, struct
sys.path.insert(0, r"D:\文档\deepseek-harness\default-workspace\逸剑风云决_立绘Mod资料\像素小人_重画")
from pak_v11 import Pak

def read_fstring(buf, p):
    n = struct.unpack_from("<i", buf, p)[0]; p += 4
    if n == 0:
        return "", p
    if n > 0:
        return buf[p:p+n].decode("latin-1", errors="replace").rstrip("\x00"), p + n
    nb = -2 * n
    return buf[p:p+nb].decode("utf-16le", errors="replace").rstrip("\x00"), p + nb

def parse_uasset_header(uas):
    p = 0
    tag, leg, ue3, ver4, verL, cv_cnt = struct.unpack_from("<IiiiiI", uas, p); p += 24
    assert tag == 0x9E2A83C1, f"Bad uasset tag {hex(tag)}"
    p += cv_cnt * 20
    total_hdr = struct.unpack_from("<I", uas, p)[0]; p += 4
    _, p = read_fstring(uas, p)
    pkg_flags, name_cnt, name_off = struct.unpack_from("<III", uas, p); p += 12
    # Skip to ExportCount/Offset: UE4.26 has GatherableTextDataCount(4), Off(4), ExportCount(4), ExportOffset(4), ImportCount(4), ImportOffset(4)
    # Wait let's read NameMap directly first!
    names = []
    q = name_off
    for _ in range(name_cnt):
        s, q = read_fstring(uas, q)
        q += 4 # hashes
        names.append(s)
    return names, total_hdr

class UExpReader:
    def __init__(self, uas, uexp, locres_map=None):
        self.names, self.total_hdr = parse_uasset_header(uas)
        self.buf = uexp
        self.locres = locres_map or {}

    def fname(self, p):
        idx, num = struct.unpack_from("<ii", self.buf, p)
        s = self.names[idx] if 0 <= idx < len(self.names) else f"<BAD_NAME_{idx}>"
        if num > 0:
            s = f"{s}_{num-1}"
        return s, p + 8

    def read_ftext(self, p):
        flags = struct.unpack_from("<I", self.buf, p)[0]; p += 4
        htype = struct.unpack_from("<b", self.buf, p)[0]; p += 1
        if htype == -1: # None
            has_cult = struct.unpack_from("<I", self.buf, p)[0]; p += 4
            if has_cult:
                s, p = read_fstring(self.buf, p)
                return s, p
            return "", p
        elif htype == 0: # Base
            ns, p = read_fstring(self.buf, p)
            key, p = read_fstring(self.buf, p)
            src, p = read_fstring(self.buf, p)
            # Lookup localized zh-Hans text if available!
            loc = self.locres.get(ns, {}).get(key)
            return (loc if loc is not None else src), p
        elif htype == 11: # StringTableEntry
            st_id, p = self.fname(p)
            key, p = read_fstring(self.buf, p)
            return f"ST:{st_id}:{key}", p
        else:
            raise ValueError(f"Unsupported FText HistoryType={htype} at {p}")

    def read_struct_props(self, p):
        obj = {}
        while True:
            name, p = self.fname(p)
            if name == "None":
                break
            ptype, p = self.fname(p)
            size, arr_idx = struct.unpack_from("<ii", self.buf, p); p += 8
            val, p = self.read_prop_value(ptype, size, p, has_tag_meta=True)
            if arr_idx > 0 or name in obj:
                if name not in obj:
                    obj[name] = []
                elif not isinstance(obj[name], list):
                    obj[name] = [obj[name]]
                obj[name].append(val)
            else:
                obj[name] = val
        return obj, p

    def read_prop_value(self, ptype, size, p, has_tag_meta=True):
        if ptype == "BoolProperty":
            bval = self.buf[p] != 0; p += 1
            if has_tag_meta:
                has_guid = self.buf[p]; p += 1
                if has_guid: p += 16
            return bval, p

        struct_name = None
        enum_name = None
        inner_type = None
        map_ktype = None
        map_vtype = None

        if has_tag_meta:
            if ptype == "StructProperty":
                struct_name, p = self.fname(p)
                p += 16 # StructGuid
            elif ptype == "ByteProperty":
                enum_name, p = self.fname(p)
            elif ptype == "EnumProperty":
                enum_name, p = self.fname(p)
            elif ptype == "ArrayProperty":
                inner_type, p = self.fname(p)
            elif ptype == "SetProperty":
                inner_type, p = self.fname(p)
            elif ptype == "MapProperty":
                map_ktype, p = self.fname(p)
                map_vtype, p = self.fname(p)
            has_guid = self.buf[p]; p += 1
            if has_guid: p += 16

        end_p = p + size if has_tag_meta else None

        if ptype == "IntProperty":
            return struct.unpack_from("<i", self.buf, p)[0], p + 4
        elif ptype == "UInt32Property":
            return struct.unpack_from("<I", self.buf, p)[0], p + 4
        elif ptype == "Int64Property":
            return struct.unpack_from("<q", self.buf, p)[0], p + 8
        elif ptype == "UInt64Property":
            return struct.unpack_from("<Q", self.buf, p)[0], p + 8
        elif ptype == "Int16Property":
            return struct.unpack_from("<h", self.buf, p)[0], p + 2
        elif ptype == "UInt16Property":
            return struct.unpack_from("<H", self.buf, p)[0], p + 2
        elif ptype == "Int8Property":
            return struct.unpack_from("<b", self.buf, p)[0], p + 1
        elif ptype == "FloatProperty":
            return round(struct.unpack_from("<f", self.buf, p)[0], 4), p + 4
        elif ptype == "DoubleProperty":
            return round(struct.unpack_from("<d", self.buf, p)[0], 4), p + 8
        elif ptype == "ByteProperty":
            if has_tag_meta and enum_name and enum_name != "None":
                v, p2 = self.fname(p)
                return v, (end_p if end_p is not None else p2)
            return self.buf[p], p + 1
        elif ptype == "EnumProperty":
            if size == 1:
                return self.buf[p], p + 1
            v, p2 = self.fname(p)
            return v, (end_p if end_p is not None else p2)
        elif ptype == "NameProperty":
            v, p2 = self.fname(p)
            return v, (end_p if end_p is not None else p2)
        elif ptype == "StrProperty":
            v, p2 = read_fstring(self.buf, p)
            return v, (end_p if end_p is not None else p2)
        elif ptype == "TextProperty":
            v, p2 = self.read_ftext(p)
            return v, (end_p if end_p is not None else p2)
        elif ptype == "ObjectProperty":
            v = struct.unpack_from("<i", self.buf, p)[0]
            return f"Obj:{v}", p + 4
        elif ptype == "SoftObjectProperty":
            asset_path, p2 = self.fname(p)
            sub_path, p2 = read_fstring(self.buf, p2)
            return (f"{asset_path}:{sub_path}" if sub_path else asset_path), (end_p if end_p is not None else p2)
        elif ptype == "StructProperty":
            v, p2 = self.read_struct_by_name(struct_name, p, end_p)
            return v, (end_p if end_p is not None else p2)
        elif ptype == "ArrayProperty":
            cnt = struct.unpack_from("<i", self.buf, p)[0]; p2 = p + 4
            arr = []
            if inner_type == "StructProperty":
                # Inner tag describes struct type!
                _, p2 = self.fname(p2) # prop name
                _, p2 = self.fname(p2) # StructProperty
                inner_sz, _ = struct.unpack_from("<ii", self.buf, p2); p2 += 8
                inner_sname, p2 = self.fname(p2)
                p2 += 16 # guid
                has_g = self.buf[p2]; p2 += 1
                if has_g: p2 += 16
                for _ in range(cnt):
                    v, p2 = self.read_struct_by_name(inner_sname, p2, None)
                    arr.append(v)
            else:
                for _ in range(cnt):
                    v, p2 = self.read_prop_value(inner_type, 0, p2, has_tag_meta=False)
                    arr.append(v)
            return arr, (end_p if end_p is not None else p2)
        elif ptype == "SetProperty":
            # NumElementsToRemove (4) + NumElements (4)
            p2 = p + 4
            cnt = struct.unpack_from("<i", self.buf, p2)[0]; p2 += 4
            arr = []
            for _ in range(cnt):
                v, p2 = self.read_prop_value(inner_type, 0, p2, has_tag_meta=False)
                arr.append(v)
            return arr, (end_p if end_p is not None else p2)
        elif ptype == "MapProperty":
            # NumKeysToRemove (4) + NumEntries (4)
            p2 = p + 4
            cnt = struct.unpack_from("<i", self.buf, p2)[0]; p2 += 4
            d = {}
            if end_p is not None and cnt == 0:
                return d, end_p
            try:
                for _ in range(cnt):
                    k, p2 = self.read_prop_value(map_ktype, 0, p2, has_tag_meta=False)
                    if map_vtype == "StructProperty":
                        v, p2 = self.read_struct_props(p2)
                    else:
                        v, p2 = self.read_prop_value(map_vtype, 0, p2, has_tag_meta=False)
                    d[str(k)] = v
            except Exception:
                if end_p is not None:
                    return {"_raw_map_cnt": cnt}, end_p
                raise
            return d, (end_p if end_p is not None else p2)
        else:
            if end_p is not None:
                return f"<{ptype}:{size}B>", end_p
            raise ValueError(f"Unknown bare ptype {ptype} at {p}")

    def read_struct_by_name(self, sname, p, end_p):
        if sname == "Vector":
            return list(struct.unpack_from("<fff", self.buf, p)), p + 12
        elif sname == "Vector2D":
            return list(struct.unpack_from("<ff", self.buf, p)), p + 8
        elif sname == "Rotator":
            return list(struct.unpack_from("<fff", self.buf, p)), p + 12
        elif sname == "IntPoint":
            return list(struct.unpack_from("<ii", self.buf, p)), p + 8
        elif sname == "IntVector":
            return list(struct.unpack_from("<iii", self.buf, p)), p + 12
        elif sname == "LinearColor":
            return list(struct.unpack_from("<ffff", self.buf, p)), p + 16
        elif sname == "Color":
            return list(self.buf[p:p+4]), p + 4
        elif sname == "Guid":
            return self.buf[p:p+16].hex(), p + 16
        elif sname == "GameplayTag":
            v, p2 = self.fname(p)
            return v, p2
        elif sname == "GameplayTagContainer":
            cnt = struct.unpack_from("<i", self.buf, p)[0]; p2 = p + 4
            tags = []
            for _ in range(cnt):
                t, p2 = self.fname(p2)
                tags.append(t)
            return tags, p2
        else:
            return self.read_struct_props(p)

    def read_datatable(self):
        # DataTable uexp starts with RowStruct property (ObjectProperty), then "None", then uint32(0), then int32(RowCount), then rows!
        p = 0
        hdr_props, p = self.read_struct_props(p)
        # Skip 4 bytes (bStripFromClient / zero) -> wait verify!
        zero = struct.unpack_from("<i", self.buf, p)[0]; p += 4
        row_cnt = struct.unpack_from("<i", self.buf, p)[0]; p += 4
        rows = {}
        for _ in range(row_cnt):
            rname, p = self.fname(p)
            rdata, p = self.read_struct_props(p)
            rows[rname] = rdata
        return rows

if __name__ == "__main__":
    from inspect_tables import parse_locres
    MAIN_PAK = r"D:\SteamLibrary\steamapps\common\Wandering Sword\Wandering_Sword\Content\Paks\Wandering_Sword-WindowsNoEditor.pak"
    mp = Pak(MAIN_PAK)
    loc = {}
    for lkey in [
        "../../../Wandering_Sword/Content/Localization/Quests任务表/zh-Hans/Quests任务表.locres",
        "../../../Wandering_Sword/Content/Localization/Npc/zh-Hans/Npc.locres",
        "../../../Wandering_Sword/Content/Localization/Buff与道具/zh-Hans/Buff与道具.locres",
        "../../../Wandering_Sword/Content/Localization/系统/zh-Hans/系统.locres",
        "../../../Wandering_Sword/Content/Localization/Skills技能表/zh-Hans/Skills技能表.locres",
    ]:
        if lkey in mp.entries:
            d = parse_locres(mp.read_file(lkey))
            for ns, kv in d.items():
                loc.setdefault(ns, {}).update(kv)

    for tbl in ["QuestTypes", "Maps", "GlobalTrigger", "Items", "Skills", "NPCs", "Quests"]:
        uas = mp.read_file(f"../../../Wandering_Sword/Content/JH/Tables/{tbl}.uasset")
        uexp = mp.read_file(f"../../../Wandering_Sword/Content/JH/Tables/{tbl}.uexp")
        rd = UExpReader(uas, uexp, loc)
        rows = rd.read_datatable()
        print(f"PARSED {tbl}: {len(rows)} rows!")
        for k, v in list(rows.items())[:2]:
            s = str(v)
            print(f"  [{k}] {s[:280]}")
