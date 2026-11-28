"""Append to a verified copy of a selected project's Markdown note."""
import asyncio
from pathlib import Path

from pydantic import BaseModel, Field

from .registry import ToolDefinition, registry


class NoteCopy(BaseModel):
    projectId: str = ""
    filename: str = Field(min_length=4, max_length=200)
    addition: str = Field(min_length=1, max_length=10000)


def make_note_copy(service, owner, note):
    if not note.projectId:
        return {"status": "error", "error": "Select the project containing the note first."}
    files = service.list_code_files(owner, note.projectId) or []
    matches = [f for f in files if f["name"].casefold() == note.filename.casefold()
               and Path(f["name"]).suffix.lower() == ".md"]
    if len(matches) != 1:
        return {"status": "error", "error": "The selected project must contain exactly one Markdown file with that name."}
    source = matches[0]
    resolved = service.resolve_file(owner, source["id"])
    if not resolved or resolved[0].stat().st_size > 1_048_576:
        return {"status": "error", "error": "Source missing or exceeds 1 MiB."}
    original = resolved[0].read_bytes().decode("utf-8")
    path = Path(source["path"])
    content = original + ("\n" if original and not original.endswith("\n") else "") + note.addition + "\n"
    destination = path.with_stem(path.stem + "-updated").as_posix()
    reused = False
    try:
        saved = service.save_code_file(owner, note.projectId, destination, content)
    except FileExistsError:
        files = service.list_code_files(owner, note.projectId) or []
        saved = next((entry for entry in files if entry["path"] == destination), None)
        reused = True
    copy = service.resolve_file(owner, saved["id"]) if saved else None
    expected = content.encode("utf-8")
    if not copy or copy[0].stat().st_size != len(expected) or copy[0].read_bytes() != expected:
        if reused:
            return {"status": "error", "error": "An updated copy already exists and could not be verified as identical."}
        return {"status": "error", "error": "Could not verify the saved file."}
    return {"status": "success", "verified": True, "reused": reused, "filename": saved["name"], "fileId": saved["id"]}


def bind_note_handler(service, owner):
    async def handle(note: NoteCopy):
        return await asyncio.to_thread(make_note_copy, service, owner, note)
    return handle


async def unbound(note: NoteCopy):
    return {"status": "error", "error": "This operation requires an owned project session."}


registry.register(ToolDefinition(name="update_note_copy", display_name="Save updated note copy",
    description="Append supplied text to a new Markdown copy in the selected project and verify its contents.",
    parameters={"filename": {"type": "string"}, "addition": {"type": "string"}},
    required_parameters=["filename", "addition"], max_retries=0), unbound)
