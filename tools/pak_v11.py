# Minimal UE4 v11 pak reader (header at file END) - for the sprite-redraw work.
import struct

MAGIC = 0x5A6F12E1
FOOTER_SIZE = 221

def read_fstring(buf, pos):
    n, = struct.unpack_from("<i", buf, pos); pos += 4
    if n == 0: return "", pos
    if n > 0: return buf[pos:pos+n].decode("latin-1").rstrip("\x00"), pos+n
    nb = -2*n; return buf[pos:pos+nb].decode("utf-16le").rstrip("\x00"), pos+nb

class Pak:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.size = f.seek(0, 2); f.seek(self.size-FOOTER_SIZE); foot = f.read(FOOTER_SIZE)
        off = 17
        self.magic, self.version = struct.unpack_from("<II", foot, off); off += 8
        self.index_offset, self.index_size = struct.unpack_from("<QQ", foot, off); off += 16
        off += 20
        self.methods = []
        for i in range(5):
            self.methods.append(foot[off+i*32:off+i*32+32].split(b"\x00")[0].decode("latin-1"))
        self.methods.insert(0, "None")
        with open(path, "rb") as f:
            f.seek(self.index_offset); self.primary = f.read(self.index_size)
        self.parse_primary()

    def parse_primary(self):
        b = self.primary; p = 0
        self.mount, p = read_fstring(b, p)
        self.file_count, = struct.unpack_from("<i", b, p); p += 4
        self.seed = struct.unpack_from("<Q", b, p)[0]; p += 8
        self.pathhash_exists = bool(struct.unpack_from("<i", b, p)[0]); p += 4
        self.pathhash_off, self.pathhash_size = struct.unpack_from("<qq", b, p); p += 16; p += 20
        self.dir_exists = bool(struct.unpack_from("<i", b, p)[0]); p += 4
        self.dir_off, self.dir_size = struct.unpack_from("<qq", b, p); p += 16; p += 20
        enc_size, = struct.unpack_from("<i", b, p); p += 4
        self.enc = b[p:p+enc_size]; p += enc_size
        nfiles, = struct.unpack_from("<i", b, p); p += 4
        self.nonenc = []
        for _ in range(nfiles):
            o, c, u = struct.unpack_from("<qqq", b, p); p += 24
            m = struct.unpack_from("<i", b, p)[0]; p += 4; p += 20
            if m != 0: nb, = struct.unpack_from("<i", b, p); p += 4; p += 16*nb
            flags = b[p]; p += 1
            self.nonenc.append(dict(offset=o, comp=c, uncomp=u, method=m))
        self.read_directory()

    def read_directory(self):
        with open(self.path, "rb") as f:
            f.seek(self.dir_off); dd = f.read(self.dir_size)
        p = 0; nd, = struct.unpack_from("<i", dd, p); p += 4
        self.entries = {}
        for _ in range(nd):
            dn, p = read_fstring(dd, p)
            nf, = struct.unpack_from("<i", dd, p); p += 4
            for _ in range(nf):
                fn, p = read_fstring(dd, p); loc, = struct.unpack_from("<i", dd, p); p += 4
                self.entries[self.mount+dn+fn] = loc

    def decode_entry(self, loc):
        if loc < 0: return dict(self.nonenc[-loc-1])
        buf = self.enc; p = loc
        v, = struct.unpack_from("<I", buf, p); p += 4
        bs = (struct.unpack_from("<I", buf, p)[0] if (v & 0x3f) == 0x3f else (v & 0x3f) << 11)
        if (v & 0x3f) == 0x3f: p += 4
        method = self.methods[(v >> 23) & 0x3f]
        off = struct.unpack_from("<I", buf, p)[0] if v & (1 << 31) else struct.unpack_from("<Q", buf, p)[0]
        p += 4 if v & (1 << 31) else 8
        uncomp = struct.unpack_from("<I", buf, p)[0] if v & (1 << 30) else struct.unpack_from("<Q", buf, p)[0]
        p += 4 if v & (1 << 30) else 8
        enc = bool(v & (1 << 22))
        if method != "None":
            comp = struct.unpack_from("<I", buf, p)[0] if v & (1 << 29) else struct.unpack_from("<Q", buf, p)[0]
            p += 4 if v & (1 << 29) else 8
        else: comp = uncomp
        nblk = (v >> 6) & 0xffff
        ssz = 8*3 + 4*2 + 1 + 20 + (4 + nblk*16 if method != "None" else 0)
        blocks = []
        if nblk:
            cbo = off + ssz
            if nblk == 1 and not enc: blocks = [(cbo, cbo+comp)]
            else:
                for _ in range(nblk):
                    ln, = struct.unpack_from("<I", buf, p); p += 4
                    blocks.append((cbo, cbo+ln)); cbo += ln
        return dict(offset=off, comp=comp, uncomp=uncomp, method=method, flags=enc, blocks=blocks, nblocks=nblk, struct_size=ssz)

    def read_file(self, path):
        e = self.decode_entry(self.entries[path])
        with open(self.path, "rb") as f:
            if e["method"] == "None":
                f.seek(e["offset"] + e.get("struct_size", 53)); return f.read(e["uncomp"])
            import zlib
            if e["nblocks"] == 1 and not e["flags"]:
                a, b = e["blocks"][0]; f.seek(a); return zlib.decompress(f.read(b-a))
            out = bytearray()
            for a, b in e["blocks"]:
                f.seek(a); out += zlib.decompress(f.read(b-a))
            return bytes(out)
