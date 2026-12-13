"""Image generator worker — runs in the add-on's own Python (PyTorch + diffusers), not in the program.

Standalone on purpose: no imports from the app. Reads a JSON job file, writes PNG files, and prints one JSON
object per line on stdout: {"progress": 0..1, "message": ...}, then {"done": [paths]} or {"error": ...}.
Exits when done, which frees all GPU memory.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path


def emit(**data: object) -> None:
    print(json.dumps(data), flush=True)


def main(job_file: str) -> None:
    job = json.loads(Path(job_file).read_text(encoding="utf-8"))
    emit(progress=0.02, message="loading")
    import torch
    from diffusers import AutoPipelineForText2Image

    cuda = torch.cuda.is_available()
    dtype = torch.float16 if cuda else torch.float32
    kwargs = {"torch_dtype": dtype, "cache_dir": job["cache_dir"], "use_safetensors": True}
    if job.get("variant"):
        kwargs["variant"] = job["variant"]  # fp16 weights; on the CPU they are cast to float32
    pipe = AutoPipelineForText2Image.from_pretrained(job["model"], **kwargs)
    if cuda:
        vram_gb = torch.cuda.get_device_properties(0).total_memory / 1024**3
        if vram_gb < job.get("min_vram_gb", 10):
            pipe.enable_model_cpu_offload()  # slower, but fits smaller cards
        else:
            pipe.to("cuda")
        if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_tiling"):
            pipe.vae.enable_tiling()
    out = Path(job["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    prompts = job["prompts"]
    paths = []
    for i, prompt in enumerate(prompts):
        emit(progress=0.1 + 0.85 * i / len(prompts), message=f"image {i + 1}/{len(prompts)}")
        generator = torch.Generator("cuda" if cuda else "cpu").manual_seed(int(job.get("seed", 1234)) + i)
        image = pipe(
            prompt=prompt + job.get("prompt_suffix", ""),
            negative_prompt=job.get("negative") or None,
            width=job["width"],
            height=job["height"],
            num_inference_steps=job["steps"],
            guidance_scale=job["guidance"],
            generator=generator,
        ).images[0]
        path = out / f"{job['name']}_{i + 1}.png"
        image.save(path)
        paths.append(str(path))
    emit(done=paths)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:  # report to the program instead of a bare traceback
        emit(error=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc()[-2000:])
        sys.exit(1)
