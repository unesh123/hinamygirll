import numpy as np, subprocess, json
from scipy.io import wavfile
from scipy.signal import find_peaks

sr, data = wavfile.read("assets/song.wav")
if data.ndim > 1: data = data.mean(axis=1)
data = data.astype(np.float32) / 32768.0

# resample to 22050
target = 22050
n = int(len(data) * target / sr)
x = np.interp(np.linspace(0, len(data)-1, n), np.arange(len(data)), data)

hop, win = 512, 2048
frames = 1 + (len(x) - win) // hop
S = np.empty((win//2+1, frames), dtype=np.float32)
w = np.hanning(win).astype(np.float32)
for i in range(frames):
    seg = x[i*hop:i*hop+win] * w
    S[:, i] = np.abs(np.fft.rfft(seg))
S = np.log1p(S * 10)

# spectral flux
flux = np.maximum(0, np.diff(S, axis=1)).sum(axis=0)
flux = np.concatenate([[0], flux])
flux -= np.mean(flux)
flux = np.maximum(flux, 0)
fps_e = target / hop
print("envelope fps", fps_e, "len", len(flux)/fps_e)

# tempo via autocorrelation
env = flux - flux.mean()
ac = np.correlate(env, env, mode='full')[len(env)-1:]
ac /= ac[0]
lags = np.arange(len(ac)) / fps_e
lo, hi = 60/180, 60/60   # 60-180 bpm
mask = (lags > lo) & (lags < hi)
best = np.argmax(ac * mask)
bpm = 60 / lags[best]
print("bpm estimate", round(bpm,2), "lag", round(lags[best],3))

# peaks
peaks, props = find_peaks(flux, distance=int(fps_e*0.12), prominence=np.percentile(flux,92))
times = peaks / fps_e
strength = props["prominent_peaks"] if "prominent_peaks" in props else props["prominences"]
print("num onsets", len(times))
# energy per 0.5s
energy = []
w2 = int(fps_e*0.25)
for i in range(0, len(flux), w2):
    energy.append((i/fps_e, float(flux[i:i+w2].mean())))
json.dump({"bpm": float(bpm), "onsets": [round(float(t),3) for t in times],
           "strength": [round(float(s),2) for s in strength],
           "energy": energy}, open("work/beats.json","w"), indent=1)
# print strong onsets
idx = np.argsort(strength)[::-1][:40]
print("strong onsets:", sorted([round(float(times[i]),2) for i in idx]))
