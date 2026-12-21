import struct, sys, os
def sarc(data):
    assert data[:4] == b"SARC"
    hdr, bom, size, dataoff = struct.unpack_from("<HHII", data, 4)
    assert data[0x14:0x18] == b"SFAT"
    _, count, _ = struct.unpack_from("<HHI", data, 0x18)
    nodes = [struct.unpack_from("<IIII", data, 0x20 + 16 * i) for i in range(count)]
    sfnt = 0x20 + 16 * count
    assert data[sfnt:sfnt + 4] == b"SFNT"
    names = sfnt + 8
    out = {}
    for h, attr, start, end in nodes:
        name = None
        if attr & 0x01000000:
            o = names + (attr & 0xFFFF) * 4
            name = data[o:data.index(b"\0", o)].decode()
        out[name or f"{h:08x}"] = data[dataoff + start:dataoff + end]
    return out
if __name__ == "__main__":
    for path in sys.argv[1:]:
        print("==", path)
        for n, d in sarc(open(path, "rb").read()).items():
            tail = d[-0x28:]
            info = ""
            if b"imag" in tail:
                i = tail.index(b"imag")
                w, h = struct.unpack_from("<HH", tail, i + 8)
                fmt = tail[i + 12:i + 16]
                info = f"{w}x{h} fmt={fmt.hex()} magic={d[-0x28:-0x24]}"
            print(f"  {n:45s} {len(d):7d} {d[:4]} {info}")
