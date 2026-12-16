import numpy as np, subprocess, sys
def load(p, sr=16000):
    b = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-map', '0:a', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True).stdout
    return np.frombuffer(b, np.float32)
cut = load('grok_bot_test_cut.mp4')
for p in sys.argv[1:]:
    a = load(p)
    print(p, 'audio samples', len(a), 'dur %.3f' % (len(a) / 16000))
    seg = cut[16000 * 3:16000 * 50]
    best = (0, -2)
    for lag in range(-1600, 1601):
        s = 16000 * 3 + lag
        if s < 0 or s + len(seg) > len(a):
            continue
        c = np.corrcoef(a[s:s + len(seg)], seg)[0, 1]
        if c > best[1]:
            best = (lag, c)
    print('   lag vs cut %+.4fs corr %.4f' % (best[0] / 16000, best[1]))
    rms = [20 * np.log10(np.sqrt(np.mean(a[i:i + 16000] ** 2)) + 1e-9) for i in range(0, len(a), 16000)]
    print('   per-sec dB', ' '.join('%d' % x for x in rms))
    # tail beyond cut end
    if len(a) > len(cut):
        t = a[len(cut):]
        print('   extra tail %.3fs, peak %.5f' % (len(t) / 16000, float(np.abs(t).max())))
