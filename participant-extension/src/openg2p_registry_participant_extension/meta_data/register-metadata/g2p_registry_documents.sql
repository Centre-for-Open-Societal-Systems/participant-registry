-- Documents the registry's data models read; each register seeds its own
-- next to its definition. Edit here, keep it idempotent.

INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('1f0953d4-f0fb-4336-a126-4d0519a74ffc','dci_commons_response.json.j2','templates','dci_commons_response.json.j2','seeder','2026-10-01 00:00:00')
-- Catalogue rows are environment-managed; only fill in what is missing.
ON CONFLICT ("document_id") DO NOTHING;
