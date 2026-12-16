import numpy as np, subprocess
SR=16000
def load(p):
    b=subprocess.run(['ffmpeg','-v','error','-i',p,'-map','0:a','-ac','1','-ar',str(SR),'-f','f32le','-'],capture_output=True).stdout
    return np.frombuffer(b,np.float32)
def load48(p):
    b=subprocess.run(['ffmpeg','-v','error','-i',p,'-map','0:a','-ac','1','-ar','48000','-f','f32le','-'],capture_output=True).stdout
    return np.frombuffer(b,np.float32)
src=load('work/aligned_working.mov')
def best_match(out, seg, step=16):
    seg = seg - seg.mean()
    best=(-2,0)
    n=len(seg)
    for st in range(0,len(out)-n,step):
        w=out[st:st+n]; w=w-w.mean()
        d=np.sqrt((w*w).sum()*(seg*seg).sum())+1e-12
        c=float((w*seg).sum()/d)
        if c>best[0]: best=(c, st/SR)
    return best
segs = {
 'removed false start "To be honest" (0.12-1.27)': (0.12,1.27),
 'kept restart "Well," (3.27-3.55)': (3.27,3.55),
 'kept "to be honest" (4.14-4.85)': (4.14,4.85),
 'removed take1 "I am not giving my full effort" (32.71-33.93)': (32.71,33.93),
 'kept take2 "I am not giving my full effort" (34.74-36.06)': (34.74,36.06),
}
for name in ['grok_bot_test_cut.mp4','renders/grok_bot_test_v2_captions_romanized.mp4','renders/grok_bot_test_v2_captions_devanagari.mp4']:
    out=load(name)
    print(name)
    for k,(a,b) in segs.items():
        c,t=best_match(out, src[int(a*SR):int(b*SR)])
        print('   %-62s best corr %.3f at %.3fs' % (k,c,t))
    # control: same check on the uncut aligned source itself
# clicks at joins on 48k
for name in ['grok_bot_test_cut.mp4','renders/grok_bot_test_v2_captions_romanized.mp4']:
    o=load48(name)
    steps=[]
    for j in [2.5,26.5333,29.0,34.1667]:
        w=o[int((j-0.015)*48000):int((j+0.015)*48000)]
        steps.append(round(float(np.abs(np.diff(w)).max()),5))
    allstep=float(np.percentile(np.abs(np.diff(o)),99.99))
    print(name,'max sample step within 15ms of joins',steps,' 99.99pct step overall',round(allstep,5))
