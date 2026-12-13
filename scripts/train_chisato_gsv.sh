#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
export CUDA_VISIBLE_DEVICES="0"
export _CUDA_VISIBLE_DEVICES="0"

BASE_DIR="$HOME/chisato-tts-train"
REPO_DIR="$BASE_DIR/GPT-SoVITS"
EXP_NAME="chisato_en"
VERSION="v2ProPlus"
EXP_DIR="$REPO_DIR/logs/$EXP_NAME"
LIST_PATH="$BASE_DIR/dataset_raw/chisato_en.list"
LOG_FILE="$BASE_DIR/train_pipeline.log"

exec > >(tee -a "$LOG_FILE") 2>&1

echo "============================================================"
echo "[$(date '+%F %T')] Starting GPT-SoVITS ($VERSION) pipeline for $EXP_NAME"
echo "============================================================"

cd "$REPO_DIR"

# 1. Python 3.12 venv + pinned PyTorch 2.8.0+cu128 + dependencies
if [ ! -x "$REPO_DIR/.venv/bin/python" ]; then
  echo "[STEP 1] Creating uv venv (Python 3.12)..."
  uv venv --python 3.12 "$REPO_DIR/.venv"
fi

PY="$REPO_DIR/.venv/bin/python"

if ! "$PY" -c "import librosa, pytorch_lightning, transformers, g2p_en, nltk, onnxruntime, gradio" 2>/dev/null; then
  echo "[STEP 1] Installing GPT-SoVITS requirements..."
  grep -vE '^(torchaudio|--no-binary=opencc|python_mecab_ko|ko_pron|g2pk2|ToJyutping|pyopenjtalk|funasr|modelscope)' requirements.txt > /tmp/gsv_req_en.txt
  uv pip install --python "$PY" -r /tmp/gsv_req_en.txt
fi

if ! "$PY" -c "import torch, torchvision, torchaudio; assert torch.__version__.startswith('2.8.0') and torch.cuda.is_available()" 2>/dev/null; then
  echo "[STEP 1] Enforcing pinned PyTorch 2.8.0+cu128..."
  uv pip install --python "$PY" \
    torch==2.8.0+cu128 torchvision==0.23.0+cu128 torchaudio==2.8.0+cu128 \
    --index-url https://download.pytorch.org/whl/cu128 \
    --index-strategy unsafe-best-match
fi

"$PY" -c "import torch, torchvision, torchaudio; print('Torch:', torch.__version__, 'CUDA:', torch.cuda.is_available(), torch.cuda.get_device_name(0))"

# 2. Download pretrained models + nltk_data if missing
if [ ! -f "GPT_SoVITS/pretrained_models/v2Pro/s2Gv2ProPlus.pth" ] || [ ! -f "GPT_SoVITS/pretrained_models/s1v3.ckpt" ]; then
  echo "[STEP 2] Downloading pretrained_models.zip from HuggingFace..."
  wget -c --progress=dot:giga "https://huggingface.co/XXXXRT/GPT-SoVITS-Pretrained/resolve/main/pretrained_models.zip" -O pretrained_models.zip
  unzip -q -o pretrained_models.zip -d GPT_SoVITS
  rm -f pretrained_models.zip
fi

if [ ! -d "$HOME/nltk_data/taggers/averaged_perceptron_tagger_eng" ] && [ ! -d "$REPO_DIR/.venv/nltk_data" ]; then
  echo "[STEP 2] Downloading nltk_data.zip..."
  wget -c --progress=dot:giga "https://huggingface.co/XXXXRT/GPT-SoVITS-Pretrained/resolve/main/nltk_data.zip" -O nltk_data.zip
  unzip -q -o nltk_data.zip -d "$REPO_DIR/.venv"
  rm -f nltk_data.zip
fi

echo "[STEP 2] Verifying pretrained files..."
ls -lh \
  GPT_SoVITS/pretrained_models/v2Pro/s2Gv2ProPlus.pth \
  GPT_SoVITS/pretrained_models/v2Pro/s2Dv2ProPlus.pth \
  GPT_SoVITS/pretrained_models/s1v3.ckpt \
  GPT_SoVITS/pretrained_models/chinese-hubert-base/pytorch_model.bin \
  GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large/pytorch_model.bin

SV_CKPT=$(ls GPT_SoVITS/pretrained_models/sv/*.ckpt 2>/dev/null | head -n 1 || true)
echo "SV checkpoint: $SV_CKPT"

# 3. Build .list file from distilled metadata.jsonl
echo "[STEP 3] Building dataset list: $LIST_PATH"
"$PY" - <<'PYEOF'
import json, os
base = os.path.expanduser("~/chisato-tts-train/dataset_raw")
meta = os.path.join(base, "metadata.jsonl")
out_list = os.path.join(base, "chisato_en.list")
lines = []
with open(meta, "r", encoding="utf-8") as f:
    for raw in f:
        r = json.loads(raw)
        wav = r["file"]
        text = r["text"].replace("|", " ").strip()
        if os.path.exists(wav) and r.get("duration", 0) >= 0.8:
            lines.append(f"{wav}|chisato_en|EN|{text}")
with open(out_list, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
print(f"Wrote {len(lines)} entries to {out_list}")
PYEOF

mkdir -p "$EXP_DIR" SoVITS_weights_v2ProPlus GPT_weights_v2ProPlus

# 4. Preprocessing (1a text, 1b hubert+wav32k, 1b-sv, 1c semantic)
export inp_text="$LIST_PATH"
export inp_wav_dir="$BASE_DIR/dataset_raw/wavs"
export exp_name="$EXP_NAME"
export i_part="0"
export all_parts="1"
export opt_dir="$EXP_DIR"
export bert_pretrained_dir="GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large"
export cnhubert_base_dir="GPT_SoVITS/pretrained_models/chinese-hubert-base"
export sv_path="$SV_CKPT"
export pretrained_s2G="GPT_SoVITS/pretrained_models/v2Pro/s2Gv2ProPlus.pth"
export s2config_path="GPT_SoVITS/configs/s2v2ProPlus.json"
export is_half="True"
export version="$VERSION"
export PYTHONPATH="$REPO_DIR:$REPO_DIR/GPT_SoVITS"

echo "[STEP 4a] Running 1-get-text.py..."
"$PY" -s GPT_SoVITS/prepare_datasets/1-get-text.py
cp "$EXP_DIR/2-name2text-0.txt" "$EXP_DIR/2-name2text.txt"
echo "2-name2text.txt lines: $(wc -l < "$EXP_DIR/2-name2text.txt")"

echo "[STEP 4b] Running 2-get-hubert-wav32k.py..."
"$PY" -s GPT_SoVITS/prepare_datasets/2-get-hubert-wav32k.py

echo "[STEP 4b-sv] Running 2-get-sv.py..."
"$PY" -s GPT_SoVITS/prepare_datasets/2-get-sv.py

echo "[STEP 4c] Running 3-get-semantic.py..."
"$PY" -s GPT_SoVITS/prepare_datasets/3-get-semantic.py
{
  printf "item_name\tsemantic_audio\n"
  cat "$EXP_DIR/6-name2semantic-0.tsv"
} > "$EXP_DIR/6-name2semantic.tsv"
echo "6-name2semantic.tsv lines: $(wc -l < "$EXP_DIR/6-name2semantic.tsv")"

# 5. Generate configs & train SoVITS (v2ProPlus)
echo "[STEP 5] Training SoVITS ($VERSION)..."
"$PY" - <<'PYEOF'
import json, os, yaml

repo = os.path.expanduser("~/chisato-tts-train/GPT-SoVITS")
exp_name = "chisato_en"
version = "v2ProPlus"
s2_dir = os.path.join(repo, "logs", exp_name)
os.makedirs(os.path.join(s2_dir, f"logs_s2_{version}"), exist_ok=True)
os.makedirs(os.path.join(s2_dir, f"logs_s1_{version}"), exist_ok=True)

with open(os.path.join(repo, "GPT_SoVITS/configs/s2v2ProPlus.json")) as f:
    s2 = json.load(f)
s2["train"]["batch_size"] = 8
s2["train"]["epochs"] = 12
s2["train"]["text_low_lr_rate"] = 0.4
s2["train"]["pretrained_s2G"] = "GPT_SoVITS/pretrained_models/v2Pro/s2Gv2ProPlus.pth"
s2["train"]["pretrained_s2D"] = "GPT_SoVITS/pretrained_models/v2Pro/s2Dv2ProPlus.pth"
s2["train"]["if_save_latest"] = True
s2["train"]["if_save_every_weights"] = True
s2["train"]["save_every_epoch"] = 4
s2["train"]["gpu_numbers"] = "0"
s2["train"]["grad_ckpt"] = False
s2["train"]["fp16_run"] = True
s2["model"]["version"] = version
s2["data"]["exp_dir"] = s2["s2_ckpt_dir"] = s2_dir
s2["save_weight_dir"] = "SoVITS_weights_v2ProPlus"
s2["name"] = exp_name
s2["version"] = version

with open(os.path.join(s2_dir, "tmp_s2.json"), "w") as f:
    json.dump(s2, f, indent=2)

with open(os.path.join(repo, "GPT_SoVITS/configs/s1longer-v2.yaml")) as f:
    s1 = yaml.load(f, Loader=yaml.FullLoader)
s1["train"]["batch_size"] = 8
s1["train"]["epochs"] = 15
s1["train"]["save_every_n_epoch"] = 5
s1["train"]["if_save_every_weights"] = True
s1["train"]["if_save_latest"] = True
s1["train"]["if_dpo"] = False
s1["train"]["half_weights_save_dir"] = "GPT_weights_v2ProPlus"
s1["train"]["exp_name"] = exp_name
s1["pretrained_s1"] = "GPT_SoVITS/pretrained_models/s1v3.ckpt"
s1["train_semantic_path"] = os.path.join(s2_dir, "6-name2semantic.tsv")
s1["train_phoneme_path"] = os.path.join(s2_dir, "2-name2text.txt")
s1["output_dir"] = os.path.join(s2_dir, f"logs_s1_{version}")

with open(os.path.join(s2_dir, "tmp_s1.yaml"), "w") as f:
    yaml.dump(s1, f, default_flow_style=False)

print("Generated tmp_s2.json and tmp_s1.yaml")
PYEOF

"$PY" -s GPT_SoVITS/s2_train.py --config "$EXP_DIR/tmp_s2.json"

# 6. Train GPT (T2S)
echo "[STEP 6] Training GPT (T2S)..."
export hz="25hz"
"$PY" -s GPT_SoVITS/s1_train.py --config_file "$EXP_DIR/tmp_s1.yaml"

echo "============================================================"
echo "[$(date '+%F %T')] TRAINING COMPLETE!"
ls -lh SoVITS_weights_v2ProPlus GPT_weights_v2ProPlus
echo "============================================================"
