"""Phase 6: build the noisy test set the judges asked for.

1. Record each test question as a WAV (phone voice recorder is fine) into eval/clean/,
   named like q01_te.wav, q02_hi.wav, q03_mix.wav. List them in eval/questions.csv.
2. Put one or more plant-noise recordings into eval/noise_src/ (record a real factory/workshop,
   a mixer grinder, an exhaust fan, or use a free industrial-noise clip you have rights to).
3. Run:  python scripts/make_noise_set.py
   -> eval/noise/<name>_snr20.wav, _snr10.wav, _snr5.wav (16 kHz mono, ready for latency_bench.py)

SNR 20 dB = mild noise, 10 dB = loud floor, 5 dB = very loud.
"""
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ROOT = Path(__file__).parent.parent / "eval"
CLEAN, NOISE_SRC, OUT = ROOT / "clean", ROOT / "noise_src", ROOT / "noise"
SNRS = [20, 10, 5]


def load16k(path):
    x, sr = sf.read(path, always_2d=True)
    x = x.mean(axis=1)
    if sr != 16000:
        from math import gcd
        g = gcd(sr, 16000)
        x = resample_poly(x, 16000 // g, sr // g)
    return x.astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(x ** 2)) + 1e-9)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cleans = sorted(CLEAN.glob("*.wav"))
    noises = sorted(NOISE_SRC.glob("*.wav"))
    if not cleans:
        sys.exit(f"No WAV files in {CLEAN}")
    if not noises:
        sys.exit(f"No noise WAV files in {NOISE_SRC}")
    noise = np.concatenate([load16k(n) for n in noises])
    rng = np.random.default_rng(7)
    for c in cleans:
        speech = load16k(c)
        sf.write(OUT / f"{c.stem}_clean.wav", speech, 16000, subtype="PCM_16")
        for snr in SNRS:
            start = rng.integers(0, max(1, len(noise) - len(speech)))
            n = np.resize(noise[start:start + len(speech)], len(speech))
            n = n * (rms(speech) / rms(n)) / (10 ** (snr / 20))
            mix = speech + n
            mix = mix / max(1.0, np.abs(mix).max() / 0.98)
            sf.write(OUT / f"{c.stem}_snr{snr}.wav", mix, 16000, subtype="PCM_16")
        print("mixed", c.name)
    print(f"Done -> {OUT}")


if __name__ == "__main__":
    main()
