#!/usr/bin/env python3
"""Evaluate already-generated GPT-SoVITS vs Fish Audio WAVs:
1. ERes2NetV2 speaker cosine similarity (vs reference & GSV vs Fish)
2. Faster-Whisper transcription + Word Error Rate (WER) check
3. Acoustic metrics (duration, F0 mean/std, RMS dBFS, silence ratio, peak)
4. Side-by-side Mel-Spectrogram + F0 PNG for visual inspection
"""
import json
import os
import re
import sys

import librosa
import librosa.display
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn.functional as F
from faster_whisper import WhisperModel

REPO_DIR = os.path.expanduser("~/chisato-tts-train/GPT-SoVITS")
BASE_DIR = os.path.expanduser("~/chisato-tts-train")
OUT_DIR = os.path.join(BASE_DIR, "compare_out")
REF_AUDIO = os.path.join(BASE_DIR, "dataset_raw/wavs/chisato_en_0001.wav")

sys.path.insert(0, REPO_DIR)
sys.path.insert(0, os.path.join(REPO_DIR, "GPT_SoVITS"))
os.chdir(REPO_DIR)

from sv import SV

TEST_CASES = [
    (
        "01_cheerful",
        "Oh! Look who finally showed up! I saved the last slice of strawberry cake just for you!",
    ),
    (
        "02_tech_update",
        "Good news! The local voice model finished training in under five minutes and runs smoothly on four gigabytes of memory.",
    ),
    (
        "03_warm_chat",
        "Hey, don't stress too much about tomorrow. Take a quick breather, grab some tea, and we'll figure it out together.",
    ),
]


def norm_words(s: str) -> list[str]:
    s = s.lower()
    s = re.sub(r"[^a-z0-9'\s]", " ", s)
    return [w for w in s.split() if w]


def word_error_rate(ref: str, hyp: str) -> float:
    r = norm_words(ref)
    h = norm_words(hyp)
    if not r:
        return 0.0
    dp = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        dp[i][0] = i
    for j in range(len(h) + 1):
        dp[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return round(dp[-1][-1] / len(r), 4)


def acoustic_stats(wav_path: str) -> dict:
    y, sr = librosa.load(wav_path, sr=None, mono=True)
    dur = len(y) / sr
    rms = float(np.sqrt(np.mean(y ** 2)) + 1e-9)
    rms_db = float(20.0 * np.log10(rms))
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    intervals = librosa.effects.split(y, top_db=35)
    voiced_samples = sum(b - a for a, b in intervals)
    silence_ratio = round(1.0 - (voiced_samples / max(len(y), 1)), 3)
    f0, voiced_flag, _ = librosa.pyin(y, fmin=80, fmax=600, sr=sr)
    f0_valid = f0[voiced_flag] if voiced_flag is not None else np.array([])
    f0_valid = f0_valid[~np.isnan(f0_valid)]
    return {
        "sr": int(sr),
        "duration_s": round(dur, 3),
        "rms_dbfs": round(rms_db, 2),
        "peak": round(peak, 4),
        "silence_ratio": silence_ratio,
        "f0_mean_hz": round(float(np.mean(f0_valid)), 1) if len(f0_valid) else 0.0,
        "f0_std_hz": round(float(np.std(f0_valid)), 1) if len(f0_valid) else 0.0,
    }


def sv_embed(sv_model: SV, wav_path: str) -> torch.Tensor:
    y, _ = librosa.load(wav_path, sr=16000, mono=True)
    wav_t = torch.from_numpy(y).float().unsqueeze(0).to("cuda")
    with torch.no_grad():
        emb = sv_model.compute_embedding3(wav_t)
    return F.normalize(emb.float().view(1, -1), dim=-1).cpu()


def main():
    print("Loading ERes2NetV2 (SV)...", flush=True)
    sv_model = SV("cuda", is_half=False)
    ref_emb = sv_embed(sv_model, REF_AUDIO)
    ref_stats = acoustic_stats(REF_AUDIO)

    print("Loading faster-whisper (small, cuda)...", flush=True)
    whisper = WhisperModel("small", device="cuda", compute_type="float16")

    def transcribe(path: str) -> str:
        y16, _ = librosa.load(path, sr=16000, mono=True)
        segs, _ = whisper.transcribe(y16.astype(np.float32), language="en", beam_size=5, vad_filter=False)
        return " ".join(s.text.strip() for s in segs).strip()

    fig, axes = plt.subplots(len(TEST_CASES), 2, figsize=(14, 9), constrained_layout=True)
    rows = []

    for idx, (tag, text) in enumerate(TEST_CASES):
        gsv_wav = os.path.join(OUT_DIR, f"{tag}_gsv.wav")
        fish_wav = os.path.join(OUT_DIR, f"{tag}_fish.wav")

        gsv_emb = sv_embed(sv_model, gsv_wav)
        fish_emb = sv_embed(sv_model, fish_wav)

        gsv_tr = transcribe(gsv_wav)
        fish_tr = transcribe(fish_wav)

        gsv_st = acoustic_stats(gsv_wav)
        fish_st = acoustic_stats(fish_wav)

        row = {
            "tag": tag,
            "target_text": text,
            "gsv_transcript": gsv_tr,
            "gsv_wer": word_error_rate(text, gsv_tr),
            "fish_transcript": fish_tr,
            "fish_wer": word_error_rate(text, fish_tr),
            "sim_gsv_vs_ref": round(float(F.cosine_similarity(gsv_emb, ref_emb).item()), 4),
            "sim_fish_vs_ref": round(float(F.cosine_similarity(fish_emb, ref_emb).item()), 4),
            "sim_gsv_vs_fish": round(float(F.cosine_similarity(gsv_emb, fish_emb).item()), 4),
            "gsv_stats": gsv_st,
            "fish_stats": fish_st,
        }
        rows.append(row)
        print(
            f"[{tag}] sim(GSV,ref)={row['sim_gsv_vs_ref']:.4f} sim(Fish,ref)={row['sim_fish_vs_ref']:.4f} "
            f"sim(GSV,Fish)={row['sim_gsv_vs_fish']:.4f} | WER GSV={row['gsv_wer']} Fish={row['fish_wer']}",
            flush=True,
        )
        print(f"   GSV : {gsv_tr}", flush=True)
        print(f"   FISH: {fish_tr}", flush=True)

        for col, (label, wpath, stats) in enumerate([
            ("GPT-SoVITS v2ProPlus (Local)", gsv_wav, gsv_st),
            ("Fish Audio s2.1-pro-free (Teacher)", fish_wav, fish_st),
        ]):
            ax = axes[idx, col]
            y, sr = librosa.load(wpath, sr=24000, mono=True)
            S = librosa.feature.melspectrogram(y=y, sr=sr, n_mels=80, fmax=10000)
            S_db = librosa.power_to_db(S, ref=np.max)
            librosa.display.specshow(S_db, sr=sr, x_axis="time", y_axis="mel", fmax=10000, ax=ax, cmap="magma")
            ax.set_title(
                f"{tag} — {label} ({stats['duration_s']}s, F0={stats['f0_mean_hz']}±{stats['f0_std_hz']}Hz)",
                fontsize=9,
            )

    spec_path = os.path.join(OUT_DIR, "compare_spectrograms.png")
    fig.savefig(spec_path, dpi=130)
    plt.close(fig)

    report = {
        "ref_audio": REF_AUDIO,
        "ref_stats": ref_stats,
        "cases": rows,
        "spectrogram_png": spec_path,
    }
    report_path = os.path.join(OUT_DIR, "eval_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("EVAL_ALL_DONE:", report_path, flush=True)


if __name__ == "__main__":
    main()
