"""Local models. Everything runs on this Mac.

- Embeddings: SigLIP (image + text in one vector space) via open_clip, on the Apple GPU.
- Transcription: Whisper large-v3-turbo via mlx-whisper (multilingual; handles Spanish).
- Captions: a vision LLM served by the local ollama app. Only localhost is allowed.

Weights download once via `pdl models pull`. After that HF_HUB_OFFLINE=1 (set in
pdl/__init__.py) prevents any download attempt.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request
from functools import cache
from pathlib import Path
from urllib.parse import urlparse

EMBED_ARCH, EMBED_WEIGHTS = "ViT-B-16-SigLIP", "webli"
EMBED_MODEL = f"{EMBED_ARCH}/{EMBED_WEIGHTS}"
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"
# Non-thinking "instruct" variant: thinking variants spend ~700 hidden tokens (~40 s) per call.
VLM_MODEL = os.environ.get("PDL_VLM", "qwen3-vl:4b-instruct")
OLLAMA_URL = os.environ.get("PDL_OLLAMA_URL", "http://127.0.0.1:11434")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


# ---------- embeddings ----------

class Embedder:
    model_id = EMBED_MODEL

    def __init__(self):
        import open_clip
        import torch

        self.torch = torch
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        model, _, preprocess = open_clip.create_model_and_transforms(EMBED_ARCH, pretrained=EMBED_WEIGHTS)
        self.model = model.to(self.device).eval()
        self.preprocess = preprocess
        self.tokenizer = open_clip.get_tokenizer(EMBED_ARCH)

    def _norm(self, x):
        return (x / x.norm(dim=-1, keepdim=True)).float().cpu().tolist()

    def images(self, paths: list[Path], batch: int = 32) -> list[list[float]]:
        from PIL import Image

        out = []
        for i in range(0, len(paths), batch):
            ims = [self.preprocess(Image.open(p).convert("RGB")) for p in paths[i:i + batch]]
            with self.torch.no_grad():
                out += self._norm(self.model.encode_image(self.torch.stack(ims).to(self.device)))
        return out

    def text(self, query: str) -> list[float]:
        with self.torch.no_grad():
            return self._norm(self.model.encode_text(self.tokenizer([query]).to(self.device)))[0]


@cache
def embedder() -> Embedder:
    return Embedder()


# ---------- transcription ----------

class Transcriber:
    model_id = WHISPER_MODEL

    def transcribe(self, media_path: Path) -> tuple[str | None, list[dict]]:
        import mlx_whisper

        r = mlx_whisper.transcribe(
            str(media_path), path_or_hf_repo=WHISPER_MODEL,
            condition_on_previous_text=False,  # reduces runaway repetition
            verbose=None,
        )
        spans = []
        for s in r.get("segments", []):
            text = s.get("text", "").strip()
            # Whisper invents text over silence/noise; this is its own standard filter.
            if not text or (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -1.0):
                continue
            spans.append({"start": float(s["start"]), "end": float(s["end"]), "text": text})
        return r.get("language"), spans


@cache
def transcriber() -> Transcriber:
    return Transcriber()


# ---------- captions (local vision LLM) ----------

CAPTION_PROMPT = (
    "{intro} Describe it for a personal media search index. "
    "Be concrete and literal. Return JSON with keys: "
    '"caption" (1-2 sentences: subjects, activity, setting), '
    '"objects" (list of short nouns for notable things visible), '
    '"landmark" (name of a recognizable landmark/building/place if you are confident, else null), '
    '"text" (any legible text in the image, else null).'
)

CAPTION_SCHEMA = {
    "type": "object",
    "properties": {
        "caption": {"type": "string"},
        "objects": {"type": "array", "items": {"type": "string"}},
        "landmark": {"type": ["string", "null"]},
        "text": {"type": ["string", "null"]},
    },
    "required": ["caption", "objects", "landmark", "text"],
}


def assert_local(url: str) -> None:
    host = urlparse(url).hostname
    if host not in LOCAL_HOSTS:
        raise RuntimeError(f"refusing non-local model endpoint (host={host!r}); pdl only talks to this machine")


class Captioner:
    def __init__(self, model: str = VLM_MODEL, url: str = OLLAMA_URL):
        assert_local(url)
        self.model, self.url = model, url.rstrip("/")
        self.model_id = f"ollama:{model}"

    def _post(self, path: str, body: dict, timeout: float = 300) -> dict:
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def available(self) -> bool:
        req = urllib.request.Request(self.url + "/api/tags")
        with urllib.request.urlopen(req, timeout=5) as r:
            names = {m["name"] for m in json.loads(r.read()).get("models", [])}
        return self.model in names or f"{self.model}:latest" in names

    def caption(self, images: list[Path]) -> dict:
        intro = ("This is a photo." if len(images) == 1 else
                 f"These {len(images)} frames are in time order from ONE continuous video clip; "
                 "describe the clip as a whole, including any movement or change.")
        r = self._post("/api/chat", {
            "model": self.model,
            "messages": [{"role": "user", "content": CAPTION_PROMPT.format(intro=intro),
                          "images": [base64.b64encode(p.read_bytes()).decode() for p in images]}],
            "format": CAPTION_SCHEMA,
            "stream": False,
            "think": False,
            # Hard cap on output: a caption needs ~100 tokens. Guards against runaway/"thinking" models.
            # ollama's default context (4096) fits only ~3 images (~1.1k tokens each, fixed size).
            "options": {"temperature": 0, "num_predict": 300, "num_ctx": 8192},
            "keep_alive": "10m",
        })
        content = r["message"].get("content") or ""
        if not content.strip():
            raise RuntimeError("vision model returned no caption (thinking model? use an -instruct variant)")
        d = json.loads(content)
        return {
            "caption": str(d.get("caption") or "").strip(),
            "objects": [str(o).strip().lower() for o in d.get("objects") or [] if str(o).strip()],
            "landmark": (d.get("landmark") or None),
            "text": (d.get("text") or None),
        }


@cache
def captioner() -> Captioner:
    return Captioner()
