---
tags: [chisato-2.5d, tts, gpt-sovits, distilasi, vps, eksperimen]
created: 2026-11-30
updated: 2026-12-01 15:20 WIB
status: v2-selesai-terverifikasi
---

# Chisato EN TTS — Distilasi Fish Audio → GPT-SoVITS (`v2ProPlus`)

Eksperimen melatih model TTS lokal untuk karakter **Chisato Nishikigi (English)** agar bisa berjalan cepat di **GPU consumer 4 GB VRAM** (tanpa ketergantungan API berbayar saat inferensi), dipasangkan dengan pipeline avatar 2.5D di repo `chisato-2.5d` (`See-through + Anime2.5DRig + render_talk.py`), serta target integrasi **Grok Bot / Hermes voice** dan **Customer Service**.

**Repo Khusus Training & Evaluasi:** `chisato-tts-distill/` (`https://github.com/heheboi-22/chisato-tts-distill`, private).

## Status Terkini (2026-12-01 15:20 WIB)

- **Tahap v2 (Selesai):** ✅ **Distilasi + Auto-QC + Retrain v2 + Benchmark A/B** selesai dan terverifikasi!
  - **Dataset v2:** `2.220` klip terdistilasi (`226,53` mnt, `fail=0`) → lolos Auto-QC (`faster-whisper` WER ≤ 0.10, durasi 0.7–20.0s, loudness & silence filter): **`2.034` klip bersih (`207,57` menit / ~3,46 jam)**.
  - **Training v2 (`EXP_NAME=chisato_en_v2`):** Dilatih ulang dari *base pretrained* (`s2Gv2ProPlus.pth` + `s1v3.ckpt`), `8` epoch SoVITS + `8` epoch GPT T2S di RTX 4070 Ti.
  - **Kualitas & VRAM v2:** Rata-rata similarity `ERes2NetV2` vs ref naik ke **0,8921** (mengungguli v1 **0,8782** dan Fish Audio **0,8730**), WER `0.0` di 4/6 kalimat uji, dengan VRAM FP16 **1.273,6 MiB load / 2.622,0 MiB peak allocated** (aman untuk GPU 4 GB VRAM).
  - **Hugging Face (`v2/`):** Diunggah ke `aorus22/chisato-en-gpt-sovits-v2proplus` di subfolder `v2/` (v1 di root tetap utuh).
- **Checkpoint v2 di VPS `alyza` (`~/chisato-tts-train/GPT-SoVITS/`):**
  - **GPT (`GPT_weights_v2ProPlus/`):** `chisato_en_v2-e4.ckpt` (149 MB), **`chisato_en_v2-e8.ckpt`** (149 MB).
  - **SoVITS (`SoVITS_weights_v2ProPlus/`):** `chisato_en_v2_e4_s1032.pth` (165 MB), **`chisato_en_v2_e8_s2064.pth`** (165 MB).
- **Checkpoint v1 (Baseline 120 klip, 7,98 mnt):**
  - **GPT:** `chisato_en-e5.ckpt`, `chisato_en-e10.ckpt`, **`chisato_en-e15.ckpt`** (149 MB).
  - **SoVITS:** `chisato_en_e4_s64.pth`, `chisato_en_e8_s128.pth`, **`chisato_en_e12_s192.pth`** (165 MB).

| Tahap | Status | Detail |
|---|---|---|
| 1. Distilasi v1 (`120` klip) | ✅ Selesai | `120/120` WAV (7,98 mnt) dari Fish Audio `s2.1-pro-free` |
| 2. Setup `GPT-SoVITS` + `.venv` (PyTorch `2.8.0+cu128`) | ✅ Selesai | `~/chisato-tts-train/GPT-SoVITS` (`commit 6d51ffc`), `CUDA: True` |
| 3. Training & Evaluasi v1 (`120` klip) | ✅ Selesai | `chisato_en-e15.ckpt` + `chisato_en_e12_s192.pth` |
| 4. Distilasi Korpus v2 (`+2.100` kalimat unik) | ✅ Selesai | `2.100/2.100` baru (`fail=0`), total `2.220` klip (`226,53` mnt) |
| 5. Auto-QC (`qc_dataset.py` + `faster-whisper`) | ✅ Selesai | **`2.034/2.220` lolos (`207,57` mnt)** → `metadata_clean.jsonl` |
| 6. Retrain v2 dari *base pretrained* (`chisato_en_v2`) | ✅ Selesai | `8` epoch SoVITS (`e8_s2064.pth`) + `8` epoch GPT (`e8.ckpt`) |
| 7. Benchmark A/B (v2 vs v1 vs Fish Audio, 6 skenario) | ✅ Selesai | `results/eval_v2_ab_report.json` & `compare_v2_ab_spectrograms.png` |
| 8. Rilis Hugging Face (`v2/`) & Sinkronisasi GitHub/Obsidian | ✅ Selesai | Bobot v2 di `aorus22/chisato-en-gpt-sovits-v2proplus` (`v2/`) |

## Hasil Benchmark A/B v2 vs v1 vs Fish Audio (6 Kalimat Uji Unseen)

Semua inferensi lokal memakai `--split cut0 --fragment-interval 0.1` (FP16 di RTX 4070 Ti).

| Kasus Uji | Sim vs Ref (v2 / v1 / Fish) | Sim v2 ↔ Fish | Whisper WER (v2 / v1 / Fish) | RTF v2 | Durasi (v2 / v1 / Fish) |
|---|---|---|---|---|---|
| `01_cheerful` | **0,8991** / 0,8669 / 0,8213 | 0,8566 | **0,0** / 0,0 / 0,0 | 0,773 | 5,22s / 4,98s / 6,32s |
| `02_tech_update` | **0,9020** / 0,8683 / 0,8858 | **0,9365** | **0,0** / 0,05 / 0,0 | 0,667 | 6,90s / 6,58s / 7,15s |
| `03_warm_chat` | **0,9049** / 0,9026 / 0,8820 | **0,9361** | **0,0** / 0,0 / 0,0 | 0,642 | 6,46s / 6,14s / 6,04s |
| `04_cs_order` (CS order+harga) | **0,9045** / 0,8921 / 0,9162 | **0,9390** | 0,1111* / 0,0741 / 0,1852 | 0,489 | 9,54s / 8,94s / 9,01s |
| `05_grok_agent` (DevOps/agent) | **0,9016** / 0,8801 / 0,8711 | **0,9045** | **0,05*** / 0,15 / 0,0 | 0,593 | 7,02s / 7,02s / 7,11s |
| `06_realtime_short` (interjeksi) | 0,8406 / 0,8591 / 0,8616 | 0,8738 | **0,0** / 0,0 / 0,0 | **0,236** | 5,22s / 4,86s / 4,55s |
| **Rata-rata** | **0,8921** / 0,8782 / 0,8730 | **0,9078** | **0,0269** / 0,0457 / 0,0309 | **0,567** | — |

*\*Catatan WER: pada `04_cs_order`, Whisper mentranskrip `"A-7492"` menjadi `"A7000. 492"` (vs Fish `"A74-92"`); pada `05_grok_agent`, `"hotfix"` terdeteksi `"Hoftix"`.*

- **VRAM FP16 v2 (`RTX 4070 Ti`):** Load **1.273,6 MiB** allocated (`1.786,0 MiB` reserved) | Peak inferensi **2.622,0 MiB** allocated (`2.730,0 MiB` reserved) — lebih hemat dari v1 (`2.830,4 MiB` allocated / `2.994,0 MiB` reserved) dan sangat aman untuk GPU 4 GB VRAM.

## Infrastruktur & Lokasi File

- **VPS GPU:** `alyza` — `ssh -i ~/.keys/id_ed25519_47 -p 8822 root@20.205.60.31` (`GPU 0`: RTX 4070 Ti 12 GB).
- **Repo lokal:** `chisato-tts-distill/`
  - `scripts/`: `distill_chisato_en.py`, `qc_dataset.py`, `train_chisato_gsv.sh`, `compare_chisato_tts.py`, `eval_compare_audio.py`, `benchmark_v2_ab.py`, `infer_chisato_tts.py`, `push_weights_hf.py`
  - `data/corpus_v2_2100.txt` (2.100 kalimat unik skenario CS, Grok/Hermes, DevOps, angka/harga/OTP)
  - `results/eval_v2_ab_report.json`, `results/compare_v2_ab_spectrograms.png`, `results/samples_v2/*.wav`
- **Hugging Face (weights & dataset, private):** `https://huggingface.co/aorus22/chisato-en-gpt-sovits-v2proplus`
  - Root (`v1`): `GPT_weights_v2ProPlus/`, `SoVITS_weights_v2ProPlus/`, `ref/chisato_en_0001.wav`
  - Subfolder `v2/` (recommended): `v2/GPT_weights_v2ProPlus/`, `v2/SoVITS_weights_v2ProPlus/`
  - Subfolder `dataset_v2/`: `dataset_v2/wavs/` (2.220 WAV, 1,2 GB), `metadata.jsonl`, `metadata_clean.jsonl` (2.034 klip lolos QC), `qc_report.json`, `.list`

## Catatan Teknis (Jangan Diulang)

1. **Pin PyTorch `2.8.0+cu128` di `alyza`:** Wajib dipertahankan (`torch==2.8.0+cu128`, `torchvision==0.23.0+cu128`, `torchaudio==2.8.0+cu128` + `gradio` & `resampy`).
2. **Retraining v2 dari *base pretrained*:** Wajib mulai dari `s2Gv2ProPlus.pth` + `s1v3.ckpt` dengan `EXP_NAME=chisato_en_v2`, bukan resume dari checkpoint v1.
3. **`faster-whisper` di `.venv` VPS:** Set `LD_LIBRARY_PATH` ke `nvidia/cublas/lib` dan `nvidia/cudnn/lib` di dalam `.venv/lib/python3.12/site-packages/` agar `libcublas.so.12` ditemukan; kirim numpy `float32` dari `librosa.load(path, sr=16000)` langsung ke `whisper.transcribe()`.
4. **Evaluasi `SV` (`ERes2NetV2`):** Panggil `SV("cuda", is_half=False)` dan tensor input `.to("cuda")`.
5. **Inferensi EN murni:** Gunakan `--split cut0 --fragment-interval 0.1`.
6. **Aturan wajib:** Semua proses jangka panjang di VPS selalu dijalankan di dalam `tmux`.
