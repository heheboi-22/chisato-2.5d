#!/usr/bin/env python3
"""Compare our distilled GPT-SoVITS (v2ProPlus) Chisato EN model vs Fish Audio (s2.1-pro-free).

Generates 3 unseen English test sentences with both models, measures:
- Inference latency & Real-Time Factor (RTF)
- Peak GPU VRAM (allocated & reserved) for GPT-SoVITS FP16
- Speaker cosine similarity via ERes2NetV2 (SV) against reference & pairwise
- Acoustic stats (duration, F0 pitch mean/std, RMS dBFS)
"""
import json
import os
import sys
import time
import urllib.request

import librosa
import numpy as np
import soundfile as sf
import torch
import torch.nn.functional as F

REPO_DIR = os.path.expanduser("~/chisato-tts-train/GPT-SoVITS")
BASE_DIR = os.path.expanduser("~/chisato-tts-train")
OUT_DIR = os.path.join(BASE_DIR, "compare_out")

sys.path.insert(0, REPO_DIR)
sys.path.insert(0, os.path.join(REPO_DIR, "GPT_SoVITS"))
os.chdir(REPO_DIR)

from TTS_infer_pack.TTS import TTS, TTS_Config
from sv import SV

VOICE_ID = "d2ac6eba6e4440b1a5d8682d2b3fa24e"
FISH_MODEL = "s2.1-pro-free"
FISH_URL = "https://api.fish.audio/v1/tts"

REF_AUDIO = os.path.join(BASE_DIR, "dataset_raw/wavs/chisato_en_0001.wav")
REF_TEXT = "Hey there! Welcome to Cafe LycoReco! What can I get for you today?"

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


def synth_fish(key: str, text: str, out_wav: str) -> float:
    payload = json.dumps({
        "text": text,
        "reference_id": VOICE_ID,
        "format": "wav",
    }).encode("utf-8")
    req = urllib.request.Request(
        FISH_URL,
        data=payload,
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "model": FISH_MODEL,
        },
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    elapsed = time.perf_counter() - t0
    with open(out_wav, "wb") as f:
        f.write(data)
    return elapsed


def acoustic_stats(wav_path: str) -> dict:
    y, sr = librosa.load(wav_path, sr=None, mono=True)
    dur = len(y) / sr
    rms = float(np.sqrt(np.mean(y ** 2)) + 1e-9)
    rms_db = float(20.0 * np.log10(rms))
    f0, voiced_flag, _ = librosa.pyin(y, fmin=80, fmax=600, sr=sr)
    f0_valid = f0[voiced_flag] if voiced_flag is not None else np.array([])
    f0_valid = f0_valid[~np.isnan(f0_valid)]
    return {
        "sr": int(sr),
        "duration_s": round(dur, 3),
        "rms_dbfs": round(rms_db, 2),
        "f0_mean_hz": round(float(np.mean(f0_valid)), 1) if len(f0_valid) else 0.0,
        "f0_std_hz": round(float(np.std(f0_valid)), 1) if len(f0_valid) else 0.0,
    }


def sv_embed(sv_model: SV, wav_path: str) -> torch.Tensor:
    y, sr = librosa.load(wav_path, sr=16000, mono=True)
    wav_t = torch.from_numpy(y).float().unsqueeze(0)
    with torch.no_grad():
        emb = sv_model.compute_embedding3(wav_t)
    return F.normalize(emb.float().view(1, -1), dim=-1).cpu()


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    fish_key = open(os.path.join(BASE_DIR, ".fish_key")).read().strip()

    print("=== [1/3] Loading GPT-SoVITS v2ProPlus (FP16) on GPU 0 ===", flush=True)
    torch.cuda.reset_peak_memory_stats()
    t_load0 = time.perf_counter()

    cfg = TTS_Config({
        "custom": {
            "device": "cuda",
            "is_half": True,
            "version": "v2ProPlus",
            "t2s_weights_path": os.path.join(REPO_DIR, "GPT_weights_v2ProPlus/chisato_en-e15.ckpt"),
            "vits_weights_path": os.path.join(REPO_DIR, "SoVITS_weights_v2ProPlus/chisato_en_e12_s192.pth"),
            "cnhuhbert_base_path": os.path.join(REPO_DIR, "GPT_SoVITS/pretrained_models/chinese-hubert-base"),
            "bert_base_path": os.path.join(REPO_DIR, "GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large"),
        }
    })
    tts = TTS(cfg)
    load_time = time.perf_counter() - t_load0
    load_vram_alloc = torch.cuda.memory_allocated() / (1024 ** 2)
    load_vram_res = torch.cuda.memory_reserved() / (1024 ** 2)
    print(f"Loaded in {load_time:.2f}s | VRAM alloc={load_vram_alloc:.0f} MiB, reserved={load_vram_res:.0f} MiB", flush=True)

    # Warmup once so timing reflects steady-state
    print("Running 1 warmup pass...", flush=True)
    for _ in tts.run({
        "text": "Hello! Ready to go!",
        "text_lang": "en",
        "ref_audio_path": REF_AUDIO,
        "prompt_text": REF_TEXT,
        "prompt_lang": "en",
        "top_k": 15,
        "top_p": 1.0,
        "temperature": 1.0,
        "text_split_method": "cut5",
        "speed_factor": 1.0,
        "seed": 42,
        "parallel_infer": True,
    }):
        pass
    torch.cuda.synchronize()

    print("\n=== [2/3] Synthesizing test sentences (GPT-SoVITS vs Fish Audio) ===", flush=True)
    results = []
    for tag, text in TEST_CASES:
        gsv_wav = os.path.join(OUT_DIR, f"{tag}_gsv.wav")
        fish_wav = os.path.join(OUT_DIR, f"{tag}_fish.wav")

        # GPT-SoVITS inference
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        sr_out, audio_out = None, None
        for sr_out, audio_out in tts.run({
            "text": text,
            "text_lang": "en",
            "ref_audio_path": REF_AUDIO,
            "prompt_text": REF_TEXT,
            "prompt_lang": "en",
            "top_k": 15,
            "top_p": 1.0,
            "temperature": 1.0,
            "text_split_method": "cut5",
            "speed_factor": 1.0,
            "seed": 42,
            "parallel_infer": True,
        }):
            pass
        torch.cuda.synchronize()
        gsv_time = time.perf_counter() - t0
        sf.write(gsv_wav, audio_out, sr_out)

        # Fish Audio inference
        fish_time = synth_fish(fish_key, text, fish_wav)

        gsv_stats = acoustic_stats(gsv_wav)
        fish_stats = acoustic_stats(fish_wav)
        gsv_rtf = gsv_time / max(gsv_stats["duration_s"], 1e-3)
        fish_rtf = fish_time / max(fish_stats["duration_s"], 1e-3)

        print(
            f"[{tag}] GSV: {gsv_time:.2f}s (dur={gsv_stats['duration_s']:.2f}s, RTF={gsv_rtf:.2f}) | "
            f"Fish: {fish_time:.2f}s (dur={fish_stats['duration_s']:.2f}s, RTF={fish_rtf:.2f})",
            flush=True,
        )
        results.append({
            "tag": tag,
            "text": text,
            "gsv_wav": gsv_wav,
            "fish_wav": fish_wav,
            "gsv_time_s": round(gsv_time, 3),
            "gsv_rtf": round(gsv_rtf, 3),
            "gsv_stats": gsv_stats,
            "fish_time_s": round(fish_time, 3),
            "fish_rtf": round(fish_rtf, 3),
            "fish_stats": fish_stats,
        })

    peak_vram_alloc = torch.cuda.max_memory_allocated() / (1024 ** 2)
    peak_vram_res = torch.cuda.max_memory_reserved() / (1024 ** 2)

    print("\n=== [3/3] Computing Speaker Similarity (ERes2NetV2) ===", flush=True)
    sv_model = SV("cuda", is_half=False)
    ref_emb = sv_embed(sv_model, REF_AUDIO)
    ref_stats = acoustic_stats(REF_AUDIO)

    for r in results:
        gsv_emb = sv_embed(sv_model, r["gsv_wav"])
        fish_emb = sv_embed(sv_model, r["fish_wav"])
        r["sim_gsv_vs_ref"] = round(float(F.cosine_similarity(gsv_emb, ref_emb).item()), 4)
        r["sim_fish_vs_ref"] = round(float(F.cosine_similarity(fish_emb, ref_emb).item()), 4)
        r["sim_gsv_vs_fish"] = round(float(F.cosine_similarity(gsv_emb, fish_emb).item()), 4)
        print(
            f"[{r['tag']}] sim(GSV,ref)={r['sim_gsv_vs_ref']:.4f} | "
            f"sim(Fish,ref)={r['sim_fish_vs_ref']:.4f} | sim(GSV,Fish)={r['sim_gsv_vs_fish']:.4f}",
            flush=True,
        )

    summary = {
        "gpu": torch.cuda.get_device_name(0),
        "load_time_s": round(load_time, 3),
        "load_vram_alloc_mib": round(load_vram_alloc, 1),
        "load_vram_reserved_mib": round(load_vram_res, 1),
        "peak_vram_alloc_mib": round(peak_vram_alloc, 1),
        "peak_vram_reserved_mib": round(peak_vram_res, 1),
        "ref_audio": REF_AUDIO,
        "ref_stats": ref_stats,
        "cases": results,
    }
    report_path = os.path.join(OUT_DIR, "report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(
        f"\nCOMPARE_DONE | Peak VRAM alloc={peak_vram_alloc:.0f} MiB, reserved={peak_vram_res:.0f} MiB | "
        f"Report: {report_path}",
        flush=True,
    )


if __name__ == "__main__":
    main()
