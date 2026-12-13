#!/usr/bin/env python3
"""Distill a clean WAV speech dataset for Chisato (EN) from Fish Audio (s2.1-pro-free).

Generates 120 phonetically diverse, expressive English utterances in WAV format,
saves metadata, and resumes cleanly if interrupted.
"""
import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

VOICE_ID = "d2ac6eba6e4440b1a5d8682d2b3fa24e"
MODEL = "s2.1-pro-free"
API_URL = "https://api.fish.audio/v1/tts"

SENTENCES = [
    # Greetings & Cafe LycoReco cheerful vibe
    "Hey there! Welcome to Cafe LycoReco! What can I get for you today?",
    "Good morning! You're up pretty early, aren't you? Want some fresh coffee?",
    "Aha, I knew you'd come back! Grab a seat anywhere you like!",
    "Oh, hey! Long time no see! How have you been holding up lately?",
    "Just leave everything to Chisato! I've got this totally under control.",
    "Wait a second, did you really walk all the way here in this weather?",
    "Here you go, one hot cafe latte with extra foam, made with love!",
    "Careful, it's super hot! Give it a minute before you take a sip.",
    "Thanks a bunch for stopping by! Come visit us again soon, okay?",
    "Whoa, look at the time! We're almost out of pastries already!",
    # Conversational & expressive reactions
    "Seriously? No way! You have got to tell me the whole story right now!",
    "Hmm, let me think about that for a second. That actually sounds pretty clever.",
    "Wait, hold on! Are you sure that's the right button to press?",
    "Hahaha, you should have seen the look on your face just now!",
    "Aw, don't look so down! Tomorrow is a brand new day, right?",
    "Trust me on this one. I've got a really good feeling about how this will turn out.",
    "Oh! That reminds me, I totally forgot to pick up milk on the way home.",
    "You know what? Sometimes the simplest plan is the best plan.",
    "Whoa, easy there! Take a deep breath and tell me what happened from the beginning.",
    "Honestly, I think you're doing way better than you give yourself credit for.",
    # Action, energy, and confident tone
    "Alright, everyone, listen up! Here's how we're going to pull this off.",
    "Don't worry about the details right now, just focus on the next step ahead.",
    "Ready? Three, two, one, go! Move fast and stay sharp!",
    "Gotcha! That was way too close, even for me.",
    "Keep your eyes on the target and don't let anything distract you.",
    "I don't like hurting people, so let's finish this quickly and cleanly, okay?",
    "See? Told you there was nothing to worry about! Piece of cake!",
    "Watch out on your left! There's a sharp corner right up ahead.",
    "Nice timing! If you had been two seconds later, we would have missed it completely.",
    "Let's wrap this up before dinner, because I am starving right now.",
    # Warm, gentle, and reassuring lines
    "Hey, it's okay to take a break once in a while. You've been working really hard.",
    "Whenever you feel stuck, just talk it out with me. Two heads are better than one.",
    "I'm really glad we met. Days are a lot more fun when you're around.",
    "Don't push yourself too hard, alright? Promise me you'll get some sleep tonight.",
    "Even small progress still counts as progress. Keep going at your own pace.",
    "Sometimes things don't go according to plan, and that's completely fine.",
    "Look outside! The sunset looks amazing from this window.",
    "If you ever need a hand, you know exactly where to find me.",
    "Take it slow. There's no rush at all, we have plenty of time.",
    "You did great today. Seriously, I'm proud of you.",
    # Questions & rising intonation
    "Wait, what did you just say? Can you repeat that one more time?",
    "Which one do you prefer, the chocolate parfait or the strawberry shortcake?",
    "Have you ever tried making homemade ramen from scratch on a rainy weekend?",
    "Where did you put the keys? I swear they were sitting right on the counter.",
    "Why is everyone staring at us? Did I leave something on my face?",
    "Could you pass me that blue notebook on the top shelf?",
    "Do you think it's going to rain later, or should I leave my umbrella behind?",
    "How long does it usually take to get to the station from here?",
    "Would you rather travel to the mountains in winter or the beach in summer?",
    "Isn't it wild how fast a whole month can fly by when you're busy?",
    # Phonetic coverage: plosives, fricatives, clusters, numbers, dates
    "The quick brown fox jumps over the lazy dog near the quiet river.",
    "Pack my box with five dozen liquor jugs before the truck leaves at six.",
    "She sells seashells by the seashore while the bright waves crash loudly.",
    "Peter picked a peck of crisp purple peppers from the garden patch.",
    "Thirty-three thousand people gathered downtown for the summer fireworks festival.",
    "Please double-check the schedule for Tuesday, November seventeenth, at nine forty-five.",
    "We need exactly twelve eggs, two cups of flour, and a pinch of salt.",
    "Zero, one, two, three, four, five, six, seven, eight, nine, ten!",
    "The project budget jumped from four hundred dollars to nearly two thousand.",
    "Flight seven forty-two to Tokyo departs from gate B-sixteen in twenty minutes.",
    # Tech, coding, and assistant-style utterances
    "I just finished checking the logs, and everything looks completely green.",
    "Hold on, let me compile that for you. It should only take a few seconds.",
    "Looks like there's a tiny syntax error on line forty-two. Easy fix!",
    "Your server is up and running smoothly with plenty of memory to spare.",
    "I saved the updated file in your project folder so you can review it anytime.",
    "Want me to run the test suite now, or should we tweak the layout first?",
    "Heads up, the download is about eighty percent done. Almost there!",
    "That shader effect looks super clean! The animation feels really smooth now.",
    "Let's keep the architecture simple and modular so it's easy to maintain later.",
    "No worries, I backed up the original config before making any changes.",
    "The audio sync is locked in at thirty frames per second with full transparency.",
    "If the GPU memory gets tight, we can drop the batch size and try again.",
    "Everything passed without a single warning. Ready to push when you are!",
    "Wait, before we deploy, let's verify the environment variables one more time.",
    "Nice! Latency dropped to under half a second, which feels practically instant.",
    # Storytelling & varied pacing (longer sentences)
    "Last night I stayed up way too late watching old movies and eating popcorn on the couch.",
    "When you walk down the main street in autumn, all the golden leaves drift right across the pavement.",
    "I tried baking cinnamon rolls for the first time, and somehow the whole kitchen ended up covered in flour.",
    "There's a tiny bookstore hidden behind the train station that sells rare art books and vintage postcards.",
    "Every morning around seven o'clock, the neighborhood cat sits on the fence waiting for someone to pet it.",
    "Even when the city gets noisy and chaotic, there's always a quiet corner if you know where to look.",
    "I remember the first time we tested the prototype; nobody expected it to actually work on the first try.",
    "If you listen closely at night, you can hear the distant hum of the highway and the wind in the trees.",
    "We spent the whole afternoon sketching ideas on napkins until the table was completely buried in paper.",
    "The secret to a really good cup of coffee is fresh beans, clean water, and a little bit of patience.",
    # Short punchy phrases & interjections
    "Got it! On my way!",
    "Wait, really? That's awesome!",
    "Nope, not even close!",
    "Ooh, shiny! What is that?",
    "Bingo! You nailed it!",
    "Uh-oh, that doesn't sound good.",
    "Sweet! Let's do it!",
    "Hmm, interesting choice.",
    "Yep, totally makes sense to me.",
    "Whoa, check this out!",
    "Alright, fair enough!",
    "Hold that thought!",
    "No problem at all!",
    "Exact match! Nice work!",
    "Wait a minute, let me look closer.",
    # More diverse English vocabulary (R/L, TH, V/W, SH/CH/J, diphthongs)
    "Really lovely lavender ribbons fluttered gently in the cool evening breeze.",
    "Although the weather felt rather chilly, they walked through the thorny path together.",
    "Vivian drove a silver van across the valley to visit her favorite village bakery.",
    "Charlie chose fresh cherries, juicy peaches, and warm ginger tea for lunch.",
    "Around the bright fountain, children laughed and chased glowing soap bubbles.",
    "A cheerful journalist interviewed the jazz musician right after the midnight show.",
    "Bright emerald lights shimmered across the wet asphalt after the sudden thunderstorm.",
    "Please verify your password and avoid sharing private credentials in public repositories.",
    "The museum exhibition features ancient bronze sculptures and delicate porcelain bowls.",
    "She carefully folded the crisp origami crane and placed it beside the wooden lamp.",
    "Occasionally, a bizarre glitch appears only when nobody is watching the screen.",
    "Measuring exact distances requires steady hands and a reliable calibration tool.",
    "The curious squirrel balanced effortlessly on the narrow branch above the porch.",
    "Freshly roasted chestnuts smelled wonderful along the crowded winter market.",
    "Without hesitation, she leaped across the gap and landed gracefully on both feet.",
    "Remember to hydrate, stretch your shoulders, and blink often when staring at monitors.",
    "A gentle melody drifted from the open window as twilight settled over the rooftops.",
    "Surprisingly, the old mechanical keyboard still typed smoother than the brand new one.",
    "Gravity pulls everything downward, while spring physics keeps the motion bouncy and alive.",
    "Thank you for hanging out with me today! Let's make tomorrow even better!",
]


def synthesize(key: str, text: str, out_wav: str, retries: int = 3) -> bool:
    payload = json.dumps({
        "text": text,
        "reference_id": VOICE_ID,
        "format": "wav",
    }).encode("utf-8")

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            API_URL,
            data=payload,
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
                "model": MODEL,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = resp.read()
                if len(data) < 4000:
                    raise RuntimeError(f"audio too small ({len(data)} bytes)")
                with open(out_wav, "wb") as f:
                    f.write(data)
                return True
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")[:200]
            print(f"  [attempt {attempt}] HTTP {e.code}: {body}", flush=True)
            time.sleep(2.0 * attempt)
        except Exception as e:
            print(f"  [attempt {attempt}] ERR: {e}", flush=True)
            time.sleep(2.0 * attempt)
    return False


def audio_duration(path: str) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            text=True,
        ).strip()
        return float(out)
    except Exception:
        return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--limit", type=int, default=0, help="0 = all sentences")
    ap.add_argument("--delay", type=float, default=0.35)
    args = ap.parse_args()

    key = open(args.key_file).read().strip()
    wav_dir = os.path.join(args.out_dir, "wavs")
    os.makedirs(wav_dir, exist_ok=True)

    items = SENTENCES[: args.limit] if args.limit > 0 else SENTENCES
    meta_path = os.path.join(args.out_dir, "metadata.jsonl")

    total_dur = 0.0
    ok_count = 0
    records = []

    for idx, text in enumerate(items, 1):
        fname = f"chisato_en_{idx:04d}.wav"
        fpath = os.path.join(wav_dir, fname)
        if os.path.exists(fpath) and os.path.getsize(fpath) > 4000:
            dur = audio_duration(fpath)
            if dur >= 0.8:
                total_dur += dur
                ok_count += 1
                records.append({"id": idx, "file": fpath, "text": text, "duration": round(dur, 3)})
                continue

        ok = synthesize(key, text, fpath)
        if ok:
            dur = audio_duration(fpath)
            total_dur += dur
            ok_count += 1
            records.append({"id": idx, "file": fpath, "text": text, "duration": round(dur, 3)})
            if idx % 10 == 0 or idx == len(items):
                print(f"[{idx}/{len(items)}] ok={ok_count} total={total_dur/60:.2f}m last={dur:.2f}s", flush=True)
        else:
            print(f"[{idx}/{len(items)}] FAILED: {text[:50]}", flush=True)
        time.sleep(args.delay)

    with open(meta_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"DISTILL_DONE ok={ok_count}/{len(items)} total_min={total_dur/60:.2f}", flush=True)


if __name__ == "__main__":
    main()
