"""Application bindings; definitions retain their original registration order."""
from __future__ import annotations
from hinaa_api._module_compat import ModuleNamespace
_legacy = ModuleNamespace("hinaa_api.main")

def register_application_catalog(_context):
    @_context.app.get("/v1/generated-docs")
    @_context.app.get("/api/v1/generated-docs")
    async def list_generated_documents(limit: int = 200) -> dict[str, object]:
        """Every document HINAA actually rendered, newest first.

        Lists the files, not the ``.metadata.json`` sidecars. Indexing sidecars
        meant a rendered document was invisible whenever its writer failed to
        record one, which is how the library froze at a dozen rows while 161
        PDFs sat in the same directory.
        """
        from hinaa_api.artifacts.inventory import list_document_artifacts

        docs = list_document_artifacts("document", limit)
        return {"documents": docs, "count": len(docs)}

    @_context.app.get("/v1/artifacts")
    async def list_artifacts(
        kind: str | None = None,
        limit: int = 200,
    ) -> dict[str, object]:
        """Everything HINAA produced that survives on disk, newest first.

        Documents and generated images read straight off the filesystem, so a
        rendered file stays listable after its own turn is gone. Documents
        previously had no list endpoint at all, which left the UI fetching a 404
        and showing nothing.
        """
        from hinaa_api.artifacts.inventory import document_roots, image_roots, list_document_artifacts, list_image_artifacts

        wanted = (kind or "").strip().lower()
        artifacts: list[dict[str, object]] = []
        if wanted not in {"image", "images"}:
            artifacts += list_document_artifacts(kind, limit)
        if wanted in {"", "image", "images", "document", "file", "artifact"}:
            artifacts += list_image_artifacts(limit)
        artifacts.sort(
            key=lambda item: str(item.get("createdAt") or item.get("created_at") or ""),
            reverse=True,
        )
        artifacts = artifacts[: max(1, min(int(limit), 500))]
        return {
            "artifacts": artifacts,
            "count": len(artifacts),
            "kind": kind,
            "documents": sum(1 for item in artifacts if item.get("kind") == "document"),
            "images": sum(1 for item in artifacts if item.get("kind") == "image"),
            "indexed": sum(1 for item in artifacts if item.get("indexed")),
            "roots": [
                str(root)
                for root in [*document_roots(), *image_roots()]
                if root.exists()
            ],
        }

    # ── College & VIP Deep Vault Endpoints ─────────────────────────
    @_context.app.post("/v1/college/students/register", status_code=201)
    async def college_register_student(payload: _legacy.StudentRegistrationRequest) -> dict[str, _legacy.Any]:
        """Register or verify student ID for VIP Deep Vault access."""
        return _legacy.college_vault_service.register_student(payload)

    @_context.app.get("/v1/college/students/{student_id}")
    async def college_verify_student(student_id: str) -> dict[str, _legacy.Any]:
        """Verify institutional student enrollment status."""
        student = _legacy.college_vault_service.verify_student(student_id)
        if not student:
            raise _legacy.HTTPException(status_code=404, detail=f"Student ID '{student_id}' not found in registry.")
        return {"status": "verified", "student": student}

    @_context.app.get("/v1/college/vault/resources")
    async def college_list_resources(category: str | None = None) -> dict[str, _legacy.Any]:
        """Access curated VIP Deep Vault resources."""
        resources = _legacy.college_vault_service.list_vip_resources(category=category)
        return {"resources": resources, "count": len(resources)}

    @_context.app.get("/v1/college/admin/dashboard")
    async def college_admin_dashboard() -> dict[str, _legacy.Any]:
        """College administration and faculty analytics overview."""
        return _legacy.college_vault_service.get_admin_dashboard_stats()

    @_context.app.get("/api/v1/audit/receipts")
    async def get_execution_receipts(
        turn_id: str | None = None,
        limit: int = 50,
    ):
        """Return execution receipts for audit inspection (Milestone 1)."""
        ledger = _legacy.get_run_ledger()
        receipts = ledger.recent_receipts(turn_id=turn_id, limit=min(limit, 200))
        turns = ledger.recent_turns(limit=20)
        return {
            "receipts": receipts,
            "recentTurns": [t.as_dict() for t in turns],
            "ledgerAvailable": ledger.available,
        }
