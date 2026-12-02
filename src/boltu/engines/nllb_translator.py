"""Offline NLLB-200 CTranslate2 translator (zero PyTorch/Transformers bloat)."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import ctranslate2
from huggingface_hub import snapshot_download
from tokenizers import Tokenizer

from boltu.core.device import HardwareProfile
from boltu.core.security import (
    ALLOWED_NLLB_REPOS,
    ALLOWED_NLLB_REVISIONS,
    apply_offline_env,
    validate_model_id,
    validate_safe_subpath,
)

NLLB_LANG_CODES: dict[str, str] = {
    "en": "eng_Latn",
    "bn": "ben_Beng",
}

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")
_NLLB_SPECIAL_TOKENS = frozenset({"<s>", "</s>", "<pad>", "<unk>"})


def nllb_model_dir(repo_id: str, models_dir: Path) -> Path:
    """Return validated local directory path for an NLLB CTranslate2 repository."""
    validated = validate_model_id(repo_id, ALLOWED_NLLB_REPOS)
    folder_name = validated.replace("/", "__")
    base = models_dir / "nllb"
    return validate_safe_subpath(base, base / folder_name)


def is_nllb_model_cached(repo_id: str, models_dir: Path) -> bool:
    """Check whether required CTranslate2 + tokenizer files exist locally."""
    target_dir = nllb_model_dir(repo_id, models_dir)
    return (target_dir / "model.bin").is_file() and (target_dir / "tokenizer.json").is_file()


class NLLBTranslator:
    """Thread-safe offline English <-> Bangla translator powered by CTranslate2."""

    def __init__(
        self,
        repo_id: str,
        hardware: HardwareProfile,
        models_dir: Path,
        offline_only: bool = False,
    ) -> None:
        self.repo_id = validate_model_id(repo_id, ALLOWED_NLLB_REPOS)
        self.hardware = hardware
        self.models_dir = models_dir
        self.offline_only = offline_only
        self._lock = threading.Lock()
        self._translator: ctranslate2.Translator | None = None
        self._tokenizer: Tokenizer | None = None

    def is_loaded(self) -> bool:
        with self._lock:
            return self._translator is not None and self._tokenizer is not None

    def ensure_downloaded(self) -> Path:
        """Download NLLB CTranslate2 model files locally if not already cached."""
        apply_offline_env(self.offline_only)
        target_dir = nllb_model_dir(self.repo_id, self.models_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        if is_nllb_model_cached(self.repo_id, self.models_dir):
            return target_dir
        if self.offline_only:
            raise FileNotFoundError(
                f"Offline mode is enabled, but NLLB model '{self.repo_id}' is not downloaded yet."
            )
        snapshot_download(
            repo_id=self.repo_id,
            revision=ALLOWED_NLLB_REVISIONS[self.repo_id],
            local_dir=str(target_dir),
            allow_patterns=[
                "config.json",
                "model.bin",
                "shared_vocabulary.txt",
                "shared_vocabulary.json",
                "special_tokens_map.json",
                "tokenizer.json",
                "tokenizer_config.json",
                "sentencepiece.bpe.model",
            ],
        )
        return target_dir

    def load(self) -> None:
        """Load the CTranslate2 translator and fast Rust tokenizer."""
        with self._lock:
            if self._translator is not None and self._tokenizer is not None:
                return
            model_dir = self.ensure_downloaded()
            self._tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
            self._translator = ctranslate2.Translator(
                str(model_dir),
                device=self.hardware.device,
                compute_type=self.hardware.compute_type,
                intra_threads=self.hardware.cpu_threads,
            )

    def unload(self) -> None:
        with self._lock:
            self._translator = None
            self._tokenizer = None

    def _translate_segment(self, segment: str, src_code: str, tgt_code: str) -> str:
        if not segment.strip():
            return ""
        if self._tokenizer is None or self._translator is None:
            raise RuntimeError("NLLB translator is not initialized.")
        encoded = self._tokenizer.encode(segment, add_special_tokens=False)
        source_tokens = [src_code, *encoded.tokens, "</s>"]

        results = self._translator.translate_batch(
            [source_tokens],
            target_prefix=[[tgt_code]],
            beam_size=4,
            max_decoding_length=256,
        )
        out_tokens = list(results[0].hypotheses[0])
        filtered_tokens = [
            tok
            for tok in out_tokens
            if tok != tgt_code and tok not in _NLLB_SPECIAL_TOKENS
        ]
        token_ids = [
            tid
            for tok in filtered_tokens
            if (tid := self._tokenizer.token_to_id(tok)) is not None
        ]
        return self._tokenizer.decode(token_ids, skip_special_tokens=True).strip()

    def translate(self, text: str, src_lang: str, tgt_lang: str) -> str:
        """Translate text between 'en' and 'bn' completely offline."""
        cleaned = text.strip()
        if not cleaned:
            return ""
        if src_lang not in NLLB_LANG_CODES or tgt_lang not in NLLB_LANG_CODES:
            raise ValueError(f"Unsupported language pair: {src_lang} -> {tgt_lang}")
        if src_lang == tgt_lang:
            return cleaned

        self.load()
        src_code = NLLB_LANG_CODES[src_lang]
        tgt_code = NLLB_LANG_CODES[tgt_lang]
        segments = [seg.strip() for seg in _SENTENCE_SPLIT_RE.split(cleaned) if seg.strip()]

        with self._lock:
            translated_parts = [
                self._translate_segment(seg, src_code, tgt_code) for seg in segments
            ]
        return " ".join(part for part in translated_parts if part).strip()
