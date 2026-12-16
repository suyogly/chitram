import numpy as np, subprocess, json
def load(p, sr=16000, a=True):
    b = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-map', '0:a', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True).stdout
    return np.frombuffer(b, np.float32)
SR = 16000
src = load('work/aligned_working.mov')
edl = json.load(open('cut_list.json'))
rep = {}
for name in ['grok_bot_test_cut.mp4', 'renders/grok_bot_test_v2_captions_romanized.mp4', 'renders/grok_bot_test_v2_captions_devanagari.mp4']:
    out = load(name)
    res = []
    for k in edl['keep_ranges']:
        s0, s1 = k['source_start'], k['source_end']
        n0, n1 = k['new_start'], k['new_end']
        # compare interior (skip 60 ms at each edge for fades)
        a0 = s0 + 0.06; a1 = s1 - 0.06
        seg = src[int(a0*SR):int(a1*SR)]
        best = (0, -2)
        base = n0 + 0.06
        for lag in range(-1600, 1601, 2):
            st = int(base*SR) + lag
            if st < 0 or st + len(seg) > len(out): continue
            c = np.corrcoef(out[st:st+len(seg)], seg)[0, 1]
            if c > best[1]: best = (lag, c)
        res.append((round(n0, 3), round(best[0]/SR, 4), round(float(best[1]), 4)))
    print(name); [print('   new_start %.3f lag %+.4f corr %.4f' % r) for r in res]
    # removed retake audio absent: first take 'like I am not giving my full effort' 31.82-33.93
    take1 = src[int(32.71*SR):int(33.93*SR)]
    best = -2
    for st in range(0, len(out) - len(take1), 160):
        c = np.corrcoef(out[st:st+len(take1)], take1)[0, 1]
        best = max(best, c)
    take2 = src[int(34.74*SR):int(36.06*SR)]
    best2 = (-2, 0)
    for st in range(0, len(out) - len(take2), 80):
        c = np.corrcoef(out[st:st+len(take2)], take2)[0, 1]
        if c > best2[0]: best2 = (c, st/SR)
    fs = src[int(0.12*SR):int(1.27*SR)]
    best3 = -2
    for st in range(0, len(out) - len(fs), 160):
        c = np.corrcoef(out[st:st+len(fs)], fs)[0, 1]
        best3 = max(best3, c)
    print('   removed take1 best corr %.3f | kept take2 best corr %.3f at %.3fs (expected %.3f) | removed false start best corr %.3f' % (best, best2[0], best2[1], 26.5333 + (34.74 - 34.0), best3))
    # joins: sample step near joins
    o = out
    for j in edl['joins_new_time']:
        w = o[int((j-0.015)*SR):int((j+0.015)*SR)]
        print('   join %.3f max step %.5f' % (j, float(np.abs(np.diff(w)).max())))
    # levels in first 0.5 s and overall
    print('   first 0.5s rms dB %.1f' % (20*np.log10(np.sqrt(np.mean(o[:SR//2]**2)) + 1e-9)))
