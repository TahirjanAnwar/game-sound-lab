r"""
Local engine for Game Sound Lab: Stable Audio Open 1.0 on this PC's NVIDIA GPU (through diffusers).

It runs in its own Python (.venv-local, made by setup-local.cmd) so the app itself stays small, and as a
separate process so the GPU memory is free again as soon as it is done.
  .venv-local\Scripts\python.exe local_engine.py --check          one JSON line: GPU and model status
  .venv-local\Scripts\python.exe local_engine.py --download       fetch the model (after accepting its licence)
  .venv-local\Scripts\python.exe local_engine.py --job job.json   make every sound in the job file
Progress lines for the app:
  LOADING                                   the model is being loaded onto the GPU
  PLAN <id> <versions> <frames> <kept> <steps>   one per sound once it is loaded (latent frames worked on / kept)
  START <id> <n>/<all> <version>/<versions> a version begins (n counts every version of the job)
  STEP <id> <step>/<steps>                  after each denoising step
  FILE <id> <path>                          a version is ready
  ERROR <text>                              something failed (the job goes on with the next version if it can)
  DONE

Stable Audio Open 1.0 uses the Stability AI Community License: free, also for paid games, while your
yearly revenue stays under 1 million dollars. Accept it once at
https://huggingface.co/stabilityai/stable-audio-open-1.0
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import wave
from pathlib import Path

MODEL = "stabilityai/stable-audio-open-1.0"
# A copy of the model's diffusers files (model_index.json, transformer/, vae/, text_encoder/, tokenizer/, scheduler/,
# projection_model/) in this folder is used first: then no Hugging Face login is needed on this PC (download the
# files in a browser where you are logged in and have accepted the licence).
MODEL_DIR = Path(__file__).resolve().parent / "models" / "stable-audio-open-1.0"
MODEL_FILES = ["model_index.json", "projection_model/config.json", "projection_model/diffusion_pytorch_model.safetensors",
               "scheduler/scheduler_config.json", "text_encoder/config.json", "text_encoder/model.safetensors",
               "tokenizer/special_tokens_map.json", "tokenizer/spiece.model", "tokenizer/tokenizer.json",
               "tokenizer/tokenizer_config.json", "transformer/config.json",
               "transformer/diffusion_pytorch_model.safetensors", "vae/config.json",
               "vae/diffusion_pytorch_model.safetensors"]  # the 14 diffusers files (5.3 GB)
# Speed: the model normally works on a 47-second window, even for a half-second sound. A shorter window (the
# sound plus 2 s of room, at least about 6 s) makes short sounds several times faster, and only the part that
# is kept is turned into audio. A job with "window": "full" works the old way.
WINDOW_ROOM_S = 2.0
MIN_WINDOW_FRAMES = 128  # about 6 s
DECODE_MARGIN_FRAMES = 32  # decoded after the sound's end so the decoder's edge doesn't touch it (it is conv-only)
# Decoding more than this (about 12 s) doesn't fit next to the big model on an 8 GB card: Windows then spills into
# shared memory and 45 s of music takes 35-90 s to decode. Moving the big model to RAM for it takes about 4 s.
OFFLOAD_DECODE_FRAMES = 256
LICENSE_HELP = ("Accept the licence at https://huggingface.co/stabilityai/stable-audio-open-1.0 "
                "(free account), then log in with: .venv-local\\Scripts\\hf.exe auth login "
                "(or put the model's files in models\\stable-audio-open-1.0, see the README)")


def say(*parts) -> None:
    print(*parts, flush=True)


def local_copy_ready() -> bool:
    return all((MODEL_DIR / name).is_file() for name in MODEL_FILES)


def model_source() -> str:
    return str(MODEL_DIR) if local_copy_ready() else MODEL


def window_frames(seconds: float, rate: int, hop: int, full: int) -> int:
    """Latent frames for a sound of this length: the sound plus some room, in steps of 16, at most the full window."""
    need = math.ceil((seconds + WINDOW_ROOM_S) * rate / hop)
    return min(full, max(MIN_WINDOW_FRAMES, -(-need // 16) * 16))


def decode(vae, latents, frames: int, chunk: int = 128):
    """Audio for the first `frames` latent frames, made in pieces with overlap: the same result as one big decode
    (the decoder is conv-only), but a 47 s piece of music no longer fills an 8 GB card and slows to a crawl."""
    import torch
    hop, pieces = vae.hop_length, []
    for start in range(0, frames, chunk):
        end = min(frames, start + chunk)
        a, b = max(0, start - DECODE_MARGIN_FRAMES), min(latents.shape[2], end + DECODE_MARGIN_FRAMES)
        audio = vae.decode(latents[:, :, a:b]).sample
        pieces.append(audio[:, :, (start - a) * hop:(end - a) * hop])
    return pieces[0] if len(pieces) == 1 else torch.cat(pieces, dim=2)


def check() -> dict:
    info = {"torch": None, "cuda": False, "gpu": None, "vram_gb": None, "model": False, "error": None}
    try:
        import torch
        info["torch"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
        if info["cuda"]:
            props = torch.cuda.get_device_properties(0)
            info["gpu"] = props.name
            info["vram_gb"] = round(props.total_memory / 1024 ** 3, 1)
    except Exception as exc:  # broken install
        info["error"] = f"{type(exc).__name__}: {exc}"
    try:
        from huggingface_hub import try_to_load_from_cache
        found = try_to_load_from_cache(MODEL, "model_index.json")
        info["model"] = local_copy_ready() or isinstance(found, str)
    except Exception as exc:
        info["model"] = local_copy_ready()
        info["error"] = info["error"] or f"{type(exc).__name__}: {exc}"
    return info


def download() -> int:
    try:
        from huggingface_hub import snapshot_download
        say("Downloading Stable Audio Open 1.0 (about 5 GB)...")
        snapshot_download(MODEL, allow_patterns=["*.json", "*.txt", "*.model", "*.safetensors"],
                          ignore_patterns=["*.ckpt", "model.safetensors"])  # diffusers parts only
        say("Model ready.")
        return 0
    except Exception as exc:
        say(f"ERROR Could not download the model ({type(exc).__name__}). {LICENSE_HELP}")
        return 1


def write_wav(path: Path, audio, rate: int) -> None:
    import numpy as np
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 1.0:  # the model can go past full scale: turn it down instead of clipping (cleaning sets the level)
        audio = audio * (0.999 / peak)
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def run_job(job_file: Path) -> int:
    job = json.loads(Path(job_file).read_text(encoding="utf-8"))
    out_dir = Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import torch
        from diffusers import StableAudioPipeline
    except Exception as exc:
        say(f"ERROR The local engine is not installed correctly ({exc}). Run setup-local.cmd again.")
        return 1
    if not torch.cuda.is_available():
        say("ERROR No NVIDIA GPU found for the local engine.")
        return 1
    say("LOADING")
    try:
        # float32: GTX 10-series cards have no fast float16, and float32 fits in 8 GB for this model
        pipe = StableAudioPipeline.from_pretrained(model_source(), torch_dtype=torch.float32).to("cuda")
    except Exception as exc:
        say(f"ERROR Could not load Stable Audio Open ({type(exc).__name__}). {LICENSE_HELP}")
        return 1
    pipe.set_progress_bar_config(disable=True)  # the STEP lines report progress instead
    rate, hop = pipe.vae.sampling_rate, pipe.vae.hop_length
    full, channels = int(pipe.transformer.config.sample_size), int(pipe.transformer.config.in_channels)
    short = job.get("window", "short") != "full"
    steps = int(job.get("steps", 100))
    sounds = job.get("sounds", [])
    sizes = {}  # id -> (seconds, latent frames worked on, frames kept)
    for s in sounds:
        seconds = min(float(s.get("seconds", 5.0)), full * hop / rate)
        frames = window_frames(seconds, rate, hop, full) if short else full
        sizes[s["id"]] = (seconds, frames, min(frames, math.ceil(seconds * rate / hop)))
        say(f"PLAN {s['id']} {int(s.get('count', 1))} {frames} {sizes[s['id']][2]} {steps}")
    total = sum(int(s.get("count", 1)) for s in sounds)
    number = 0
    for s in sounds:
        count = int(s.get("count", 1))
        seconds, frames, need = sizes[s["id"]]
        for k in range(count):
            number += 1
            say(f"START {s['id']} {number}/{total} {k + 1}/{count}")
            try:
                if pipe.transformer.device.type != "cuda":  # moved to RAM for the last long decode
                    pipe.transformer.to("cuda")
                generator = torch.Generator("cuda").manual_seed(int(s.get("seed", 0)) + k)
                noise = torch.randn((1, channels, frames), generator=generator, device="cuda", dtype=torch.float32)
                with torch.inference_mode():
                    latents = pipe(s["prompt"], negative_prompt=s.get("negative") or None,
                                   num_inference_steps=steps, audio_end_in_s=seconds,
                                   num_waveforms_per_prompt=1, generator=generator, latents=noise,
                                   output_type="latent",
                                   callback=lambda i, _t, _x, sid=s["id"]: say(f"STEP {sid} {i + 1}/{steps}"),
                                   callback_steps=1).audios
                    if need > OFFLOAD_DECODE_FRAMES:
                        pipe.transformer.to("cpu")
                        torch.cuda.empty_cache()
                    audio = decode(pipe.vae, latents, need)[0, :, :int(seconds * rate)]
                path = out_dir / f"{s['id']}_{k + 1}.wav"
                write_wav(path, audio.T.float().cpu().numpy(), rate)
                say(f"FILE {s['id']} {path}")
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                say("ERROR Not enough GPU memory. Close other programs that use the GPU, then try again.")
                return 1
            except Exception as exc:
                say(f"ERROR {s['id']}: {type(exc).__name__}: {exc}")
    say("DONE")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Game Sound Lab local engine (Stable Audio Open)")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--download", action="store_true")
    group.add_argument("--job", type=Path)
    args = ap.parse_args()
    if args.check:
        say(json.dumps(check()))
        return 0
    if args.download:
        return download()
    return run_job(args.job)


if __name__ == "__main__":
    sys.exit(main())
