"""Explicit, checksum-verified model installation and resumable vector backfill."""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hinaa_api.memory.embeddings import DEFAULT_DIRECTORY, REVISION, MODEL_SHA256, TOKENIZER_SHA256, LocalEmbedding


def install(directory):
    directory.mkdir(parents=True, exist_ok=True)
    files = [("onnx/model_quantized.onnx", "model_quantized.onnx", MODEL_SHA256),
             ("tokenizer.json", "tokenizer.json", TOKENIZER_SHA256)]
    for remote, name, digest in files:
        target = directory / name
        if target.is_file():
            with target.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == digest:
                    continue
        url = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/" + REVISION + "/" + remote + "?download=true"
        temporary = target.with_suffix(target.suffix + ".download")
        try:
            with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as stream:
                shutil.copyfileobj(response, stream)
        except OSError:
            # curl handles OS TLS stores on Windows; fixed URL/args, no shell.
            command = shutil.which("curl.exe") or shutil.which("curl")
            if not command:
                raise
            subprocess.run([command, "--fail", "--location", "--retry-all-errors", "--retry", "3",
                            "--connect-timeout", "20", "--max-time", "600", url,
                            "--output", str(temporary)], check=True)
        with temporary.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Downloaded embedding asset checksum mismatch: " + name)
        temporary.replace(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--backfill", action="store_true")
    parser.add_argument("--owner", help="Optional canonical owner ID to limit re-indexing")
    parser.add_argument("--env-file", default=None)
    args = parser.parse_args()
    if args.download:
        install(args.directory)
    encoder = LocalEmbedding(args.directory)
    vector = encoder.encode("Memory encoder health check", query=True)
    report = {"model": encoder.identity, "dimensions": len(vector), "verified": True}
    if args.backfill:
        from hinaa_api.config import Settings
        from hinaa_api.persistence.db import make_engine
        from hinaa_api.persistence.migrations import run_migrations
        from sqlalchemy.orm import sessionmaker
        from hinaa_api.memory import MemorySystem
        from hinaa_api.memory.reindex import backfill
        settings = Settings(_env_file=args.env_file)
        settings.memory_embedding_directory = args.directory
        engine = make_engine(settings.database_url)
        try:
            run_migrations(engine)
            memory = MemorySystem(sessionmaker(engine, expire_on_commit=False), settings)
            report["backfill"] = backfill(memory, owner=args.owner)
        finally:
            engine.dispose()
    print(json.dumps(report))


if __name__ == "__main__":
    main()
