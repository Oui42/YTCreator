"""Avatar worker (stage 7c, experiment) — runs in the AI add-on's own Python, not in the program.

The creator's own footage (a talking head) gets lips that follow the voice-over: MuseTalk 1.5 (MIT; a latent
UNet that repaints the lower half of the face from Whisper audio features, one pass per frame). Re-implemented
around the published weights without MuseTalk's mmcv/mmpose and ffmpeg dependencies:
- face landmarks: `face_alignment` (S3FD + FAN, 68 points — the same layout MuseTalk takes from DWPose);
- the blend mask: the jaw line from those landmarks (instead of the BiSeNet face parser);
- video in/out: PyAV (frames are kept JPEG-compressed in memory, the output is encoded directly, with sound).

Standalone on purpose: no imports from the app. Reads a JSON job file, prints JSON lines on stdout
({"progress", "message"}, then {"done": ...} or {"error": ...}).
"""

from __future__ import annotations

import json
import math
import sys
import time
import traceback
from fractions import Fraction
from pathlib import Path
from typing import Any

MAX_SOURCE_S = 20.0  # longer footage is not needed: frames are played forward and back
MAX_HEIGHT = 1080
BATCH = 8
EXTRA_MARGIN = 10  # MuseTalk 1.5: the crop reaches a little below the chin
PAD_LEFT = PAD_RIGHT = 2  # audio context around each frame (MuseTalk defaults)
ENCODERS = ("libx264", "h264_nvenc", "h264_mf", "libopenh264", "mpeg4")


def emit(**data: object) -> None:
    print(json.dumps(data), flush=True)


def _hf(repo: str, *files: str) -> Path:
    from huggingface_hub import hf_hub_download

    paths = [Path(hf_hub_download(repo, f)) for f in files]
    return paths[0].parent


# ---------------- source footage ----------------


def read_source(path: str, start_s: float, max_s: float) -> tuple[list[bytes], float, tuple[int, int]]:
    import av
    import cv2
    import numpy as np

    frames: list[bytes] = []
    with av.open(path) as container:
        stream = container.streams.video[0]
        fps = float(stream.average_rate or stream.guessed_rate or 25)
        size = (0, 0)
        if start_s > 1:
            container.seek(int(max(0.0, start_s - 1) / float(stream.time_base or 1)), stream=stream)
        for frame in container.decode(stream):
            if frame.time is not None and frame.time < start_s:
                continue
            if frame.time is not None and frame.time > start_s + max_s:
                break
            img = frame.to_ndarray(format="bgr24")
            h, w = img.shape[:2]
            if h > MAX_HEIGHT:
                img = cv2.resize(
                    img, (round(w * MAX_HEIGHT / h) // 2 * 2, MAX_HEIGHT), interpolation=cv2.INTER_AREA
                )
            size = (img.shape[1], img.shape[0])
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if ok:
                frames.append(np.asarray(buf).tobytes())
    if not frames:
        raise RuntimeError("Nie udało się odczytać klatek z nagrania.")
    return frames, fps, size


def decode(jpg: bytes) -> Any:
    import cv2
    import numpy as np

    return cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)


def landmarks(frames: list[bytes], device: str) -> list[Any]:
    """68 face points per frame (the biggest face); frames without a face reuse the nearest found ones."""
    import face_alignment
    import numpy as np

    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D, device=device, flip_input=False)
    found: list[Any] = []
    for i, jpg in enumerate(frames):
        if i % 10 == 0:
            emit(
                progress=0.05 + 0.2 * i / len(frames),
                message=f"Szukam twarzy w nagraniu… ({i}/{len(frames)})",
            )
        img = decode(jpg)
        pts = fa.get_landmarks_from_image(img[:, :, ::-1])
        if pts:
            found.append(max(pts, key=lambda p: float(np.ptp(p[:, 0]) * np.ptp(p[:, 1]))).astype(np.float32))
        else:
            found.append(None)
    known = [i for i, p in enumerate(found) if p is not None]
    if len(known) < max(3, len(frames) // 3):
        raise RuntimeError(
            "Na nagraniu nie widać dobrze twarzy — wybierz ujęcie, na którym patrzysz w kamerę."
        )
    for i, p in enumerate(found):
        if p is None:
            found[i] = found[min(known, key=lambda k: abs(k - i))]
    # steady the points over time (less jitter of the pasted mouth)
    arr = np.stack(found)
    out = arr.copy()
    for i in range(len(arr)):
        lo, hi = max(0, i - 2), min(len(arr), i + 3)
        out[i] = arr[lo:hi].mean(axis=0)
    return list(out)


def face_box(lm: Any, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """MuseTalk's crop: from the jaw sides to the chin, as high above the nose as the chin is below it."""
    import numpy as np

    w, h = size
    half_y = float(lm[29][1])
    half_dist = float(np.max(lm[:, 1])) - half_y
    x1 = int(max(0, np.min(lm[:, 0])))
    x2 = int(min(w, np.max(lm[:, 0])))
    y1 = int(max(0, half_y - half_dist))
    y2 = int(min(h, np.max(lm[:, 1]) + EXTRA_MARGIN))
    return x1, y1, x2, y2


def mouth_mask(lm: Any, box: tuple[int, int, int, int]) -> Any:
    """Soft mask (box-sized, 0–255) of the lower face: jaw line up to the nose tip."""
    import cv2
    import numpy as np

    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    pts = lm.copy()
    top = float(pts[30][1]) + 0.25 * (float(pts[33][1]) - float(pts[30][1]))
    poly = [pts[i] for i in range(2, 15)]
    poly += [np.array([pts[14][0], top]), np.array([pts[2][0], top])]
    shape = np.array([[p[0] - x1, p[1] - y1] for p in poly], dtype=np.int32)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask, [shape], 255)
    k = max(3, int(0.12 * w) // 2 * 2 + 1)
    mask = cv2.erode(mask, np.ones((k // 3 or 1, k // 3 or 1), np.uint8))
    return cv2.GaussianBlur(mask, (k, k), 0)


# ---------------- audio features ----------------


def whisper_chunks(audio_path: str, fps: float, device: str, dtype: Any, max_s: float | None) -> Any:
    import librosa
    import torch
    from einops import rearrange
    from transformers import AutoFeatureExtractor, WhisperModel

    wdir = _hf("openai/whisper-tiny", "config.json", "model.safetensors", "preprocessor_config.json")
    extractor = AutoFeatureExtractor.from_pretrained(str(wdir))
    whisper = WhisperModel.from_pretrained(str(wdir)).to(device=device, dtype=dtype).eval()
    audio, sr = librosa.load(audio_path, sr=16_000)
    if max_s:
        audio = audio[: int(max_s * sr)]
    seg = 30 * sr
    feats = []
    with torch.no_grad():
        for i in range(0, len(audio), seg):
            inp = extractor(audio[i : i + seg], return_tensors="pt", sampling_rate=sr).input_features
            hidden = whisper.encoder(
                inp.to(device=device, dtype=dtype), output_hidden_states=True
            ).hidden_states
            feats.append(torch.stack(hidden, dim=2))
    feature = torch.cat(feats, dim=1)
    per_frame = 2 * (PAD_LEFT + PAD_RIGHT + 1)
    mult = 50 / fps
    n_frames = math.floor(len(audio) / sr * fps)
    feature = feature[:, : math.floor(len(audio) / sr * 50)]
    pad = math.ceil(mult)
    feature = torch.cat(
        [
            torch.zeros_like(feature[:, : pad * PAD_LEFT]),
            feature,
            torch.zeros_like(feature[:, : pad * 3 * PAD_RIGHT]),
        ],
        1,
    )
    prompts = []
    for f in range(n_frames):
        a = math.floor(f * mult)
        clip = feature[:, a : a + per_frame]
        if clip.shape[1] < per_frame:
            clip = torch.cat([clip, torch.zeros_like(feature[:, : per_frame - clip.shape[1]])], 1)
        prompts.append(clip)
    del whisper
    out = rearrange(torch.cat(prompts, dim=0), "b c h w -> b (c h) w")
    return out, len(audio) / sr


# ---------------- output ----------------


def open_output(path: str, fps: float, size: tuple[int, int]) -> tuple[Any, Any, Any]:
    import av

    out = av.open(path, mode="w")
    rate = Fraction(round(fps * 1000), 1000).limit_denominator(1001)
    last: Exception | None = None
    for name in ENCODERS:
        try:
            stream = out.add_stream(name, rate=rate)
            stream.width, stream.height = size
            stream.pix_fmt = "yuv420p"
            if name == "libx264":
                stream.options = {"crf": "18", "preset": "medium"}
            elif name != "mpeg4":
                stream.bit_rate = 12_000_000
            else:
                stream.bit_rate = 16_000_000
            return out, stream, name
        except Exception as exc:  # noqa: BLE001 — encoder not in this build of FFmpeg
            last = exc
    raise RuntimeError(f"Brak kodera wideo ({last}).")


def mux_audio(video_only: str, audio_path: str, target: str, seconds: float) -> None:
    """Copy the encoded picture and add the voice-over as AAC (one file Premiere opens directly)."""
    import av
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(audio_path, dtype="float32", always_2d=True)
    data = data[: int(seconds * sr)]
    with av.open(video_only) as src, av.open(target, mode="w") as out:
        vin = src.streams.video[0]
        vout = out.add_stream_from_template(vin)
        aout = out.add_stream("aac", rate=sr)
        aout.layout = "mono" if data.shape[1] == 1 else "stereo"
        aout.bit_rate = 192_000
        for packet in src.demux(vin):
            if packet.dts is None:
                continue
            packet.stream = vout
            out.mux(packet)
        step = 1024
        pcm = np.ascontiguousarray(data.T)
        for i in range(0, pcm.shape[1], step):
            frame = av.AudioFrame.from_ndarray(pcm[:, i : i + step], format="fltp", layout=aout.layout.name)
            frame.sample_rate = sr
            frame.pts = i
            for p in aout.encode(frame):
                out.mux(p)
        for p in aout.encode(None):
            out.mux(p)


# ---------------- the task ----------------


def avatar(job: dict[str, Any]) -> dict[str, Any]:
    import cv2
    import numpy as np
    import torch
    from diffusers import AutoencoderKL, UNet2DConditionModel

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    preview_s = float(job.get("preview_s") or 0) or None
    emit(progress=0.01, message="Czytam Twoje nagranie…")
    start = float(job.get("start_s") or 0)
    end = float(job.get("end_s") or 0)
    length = min(MAX_SOURCE_S, end - start) if end > start else MAX_SOURCE_S
    frames, fps, size = read_source(job["source"], start, length)
    fps = min(30.0, fps)  # 50/60 fps footage: every frame is a pass of the model — 30 is plenty for a face
    lms = landmarks(frames, device)
    boxes = [face_box(lm, size) for lm in lms]

    emit(progress=0.27, message="Wczytuję model avatara…")
    unet_dir = _hf("TMElyralab/MuseTalk", "musetalkV15/musetalk.json", "musetalkV15/unet.pth")
    config = json.loads((unet_dir / "musetalk.json").read_text(encoding="utf-8"))
    unet = UNet2DConditionModel(**config)
    unet.load_state_dict(torch.load(unet_dir / "unet.pth", map_location="cpu", weights_only=True))
    unet = unet.to(device=device, dtype=dtype).eval()
    vae_dir = _hf("stabilityai/sd-vae-ft-mse", "config.json", "diffusion_pytorch_model.safetensors")
    vae = AutoencoderKL.from_pretrained(str(vae_dir)).to(device=device, dtype=dtype).eval()
    scale = vae.config.scaling_factor

    def pos_enc(x: Any) -> Any:  # MuseTalk's PositionalEncoding(d_model=384)
        b, n, d = x.shape
        position = torch.arange(n, device=x.device, dtype=torch.float32).unsqueeze(1)
        div = torch.exp(torch.arange(0, d, 2, device=x.device).float() * (-math.log(10000.0) / d))
        pe = torch.zeros(n, d, device=x.device)
        pe[:, 0::2] = torch.sin(position * div)
        pe[:, 1::2] = torch.cos(position * div)
        return x + pe.to(x.dtype).unsqueeze(0)

    emit(progress=0.3, message="Analizuję lektora…")
    audio_feats, audio_s = whisper_chunks(job["audio"], fps, device, dtype, preview_s)
    n_out = int(audio_feats.shape[0])

    emit(progress=0.33, message="Przygotowuję klatki twarzy…")
    latents: list[Any] = []
    with torch.no_grad():
        for i, (jpg, box) in enumerate(zip(frames, boxes, strict=True)):
            x1, y1, x2, y2 = box
            crop = cv2.resize(decode(jpg)[y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
            img = torch.from_numpy(crop[:, :, ::-1].copy()).permute(2, 0, 1).float() / 255.0
            img = (img - 0.5) / 0.5
            masked = img.clone()
            masked[:, 128:, :] = -1.0  # lower half hidden (MuseTalk: zeroed before normalisation)
            both = torch.stack([masked, img]).to(device=device, dtype=dtype)
            lat = vae.encode(both).latent_dist.sample() * scale
            latents.append(torch.cat([lat[0:1], lat[1:2]], dim=1).cpu())
            if i % 20 == 0:
                emit(progress=0.33 + 0.07 * i / len(frames), message="Przygotowuję klatki twarzy…")
    order = list(range(len(frames))) + list(range(len(frames) - 1, -1, -1))  # forward, then back

    tmp = str(Path(job["out"]).with_suffix(".video.mp4"))
    out, stream, encoder = open_output(tmp, fps, size)
    t0 = time.time()
    timestep = torch.tensor([0], device=device)
    with torch.no_grad():
        for start in range(0, n_out, BATCH):
            idx = [order[k % len(order)] for k in range(start, min(n_out, start + BATCH))]
            lat = torch.cat([latents[i] for i in idx]).to(device=device, dtype=dtype)
            audio = pos_enc(audio_feats[start : start + len(idx)].to(device=device, dtype=dtype))
            pred = unet(lat, timestep, encoder_hidden_states=audio).sample
            faces = vae.decode(pred / scale).sample
            faces = ((faces / 2 + 0.5).clamp(0, 1) * 255).round().byte().permute(0, 2, 3, 1).cpu().numpy()
            for face_rgb, i in zip(faces, idx, strict=True):
                frame = decode(frames[i])
                x1, y1, x2, y2 = boxes[i]
                face = cv2.resize(face_rgb[:, :, ::-1], (x2 - x1, y2 - y1), interpolation=cv2.INTER_LANCZOS4)
                m = (mouth_mask(lms[i], boxes[i]).astype(np.float32) / 255.0)[:, :, None]
                region = frame[y1:y2, x1:x2].astype(np.float32)
                frame[y1:y2, x1:x2] = (face * m + region * (1 - m)).astype(np.uint8)
                vf = __import__("av").VideoFrame.from_ndarray(frame, format="bgr24")
                for p in stream.encode(vf):
                    out.mux(p)
            done = min(n_out, start + BATCH) / n_out
            left = (time.time() - t0) / done * (1 - done) if done > 0.03 else None
            msg = f"Tworzę avatara: klatka {min(n_out, start + BATCH)} z {n_out}"
            if left:
                msg += f" (zostało ok. {int(left // 60) + 1} min)"
            emit(progress=0.4 + 0.55 * done, message=msg)
    for p in stream.encode(None):
        out.mux(p)
    out.close()

    emit(progress=0.96, message="Dodaję dźwięk…")
    mux_audio(tmp, job["audio"], job["out"], audio_s)
    Path(tmp).unlink(missing_ok=True)
    emit(progress=1.0, message="Gotowe")
    return {
        "path": job["out"],
        "encoder": encoder,
        "media": {
            "duration": round(n_out / fps, 3),
            "width": size[0],
            "height": size[1],
            "fps": round(fps, 3),
            "sample_rate": 48000,
            "channels": 1,
        },
        "seconds_per_frame": round((time.time() - t0) / max(1, n_out), 3),
    }


if __name__ == "__main__":
    try:
        job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        emit(done=avatar(job))
    except Exception as exc:
        emit(error=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc()[-3000:])
        sys.exit(1)
