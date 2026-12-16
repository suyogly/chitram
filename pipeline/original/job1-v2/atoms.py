import sys, struct
for p in sys.argv[1:]:
    data = open(p, 'rb').read()
    out = [p]
    def walk(s, e, depth, track):
        i = s
        while i + 8 <= e:
            sz, typ = struct.unpack('>I4s', data[i:i+8]); hdr = 8
            if sz == 1:
                sz = struct.unpack('>Q', data[i+8:i+16])[0]; hdr = 16
            if sz == 0: sz = e - i
            t = typ.decode('latin1')
            if t == 'trak': track[0] += 1
            if t == 'elst':
                ver = data[i+hdr]; n = struct.unpack('>I', data[i+hdr+4:i+hdr+8])[0]; ents = []; o = i + hdr + 8
                for k in range(n):
                    if ver == 1: d, mt = struct.unpack('>Qq', data[o:o+16]); o += 16
                    else: d, mt = struct.unpack('>Ii', data[o:o+8]); o += 8
                    ents.append((d, mt)); o += 4
                out.append('  track%d elst v%d %s' % (track[0], ver, ents))
            if t == 'mdhd':
                ver = data[i+hdr]
                ts = struct.unpack('>I', data[i+hdr+12:i+hdr+16])[0] if ver == 0 else struct.unpack('>I', data[i+hdr+20:i+hdr+24])[0]
                out.append('  track%d mdhd timescale %d' % (track[0], ts))
            if t == 'tkhd':
                ver = data[i+hdr]; flags = int.from_bytes(data[i+hdr+1:i+hdr+4], 'big')
                out.append('  track%d tkhd flags 0x%x (enabled=%d)' % (track[0], flags, flags & 1))
            if t in ('moov', 'trak', 'edts', 'mdia', 'minf'):
                walk(i + hdr, i + sz, depth + 1, track)
            if t == 'ftyp':
                out.append('  ftyp ' + data[i+8:i+sz].replace(b'\x00', b'').decode('latin1'))
            i += sz
    walk(0, len(data), 0, [0])
    top = []; i = 0
    while i + 8 <= len(data):
        sz, typ = struct.unpack('>I4s', data[i:i+8])
        if sz == 1: sz = struct.unpack('>Q', data[i+8:i+16])[0]
        if sz == 0: break
        top.append(typ.decode()); i += sz
    out.append('  top-level boxes: %s' % top)
    print('\n'.join(out))
