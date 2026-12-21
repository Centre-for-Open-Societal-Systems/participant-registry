-- Organisation register: approval of registering an organisation and of a
-- change to one (AWE).
--
-- Operators register a bank after its on-ground check and its MOU with ATI;
-- registry operators review it here, in two stages: First approval, then Second
-- approval, each completed by any one of its approvers (mode 'any-n', one
-- decision). A change to an organisation goes through the same two stages under
-- a policy of its own. The Organisation register names both policies in
-- meta_data/zz-org/10_org_register.sql.
--
-- Two different people approve: Stage 1 = alex.carter, Stage 2 = nina.patel,
-- plus admin on both. These are the platform's example users; an environment's
-- approvers are configured in the AWE admin portal, and what is configured there
-- is kept: the named rules below are added only to a stage that has no approver
-- yet.
--
-- The ids and keys are the Participant Registry's own (8b3e4f0a-...), so this
-- seed never touches another registry's policies in the shared AWE.
-- Ids: policies ...5b40 (registration) and ...5b50 (change); stages ...5b41 /
-- ...5b42 and ...5b51 / ...5b52; approver rules ...5b43 to ...5b46 and ...5b53
-- to ...5b56.
WITH v("id","policy_key","version","name","description","status","artifact_type",
       "created_by","forbid_self_approval","forbid_repeat_approvers") AS (VALUES
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b40', 'registry.intake_form.org', 1, 'Approval of organisation registration', NULL::text, 'active', 'registry.intake_form', 'seed', FALSE, FALSE),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b50', 'registry.change_request.org', 1, 'Approval of organisation changes', NULL::text, 'active', 'registry.change_request', 'seed', FALSE, FALSE)
),
inserted AS (
    INSERT INTO "public"."approval_policy" (
        "id", "policy_key", "version", "name", "description", "status", "artifact_type",
        "created_by", "forbid_self_approval", "forbid_repeat_approvers", "created_at", "updated_at"
    )
    SELECT v."id", v."policy_key", v."version", v."name", v."description", v."status",
           v."artifact_type", v."created_by", v."forbid_self_approval",
           v."forbid_repeat_approvers", NOW(), NOW()
    FROM v
    ON CONFLICT DO NOTHING
)
UPDATE "public"."approval_policy" p
SET "name"                    = v."name",
    "description"             = v."description",
    "artifact_type"           = v."artifact_type",
    "forbid_self_approval"    = v."forbid_self_approval",
    "forbid_repeat_approvers" = v."forbid_repeat_approvers",
    "updated_at"              = NOW()
FROM v
WHERE p."id" = v."id"
  AND (p."name", p."description", p."artifact_type", p."forbid_self_approval", p."forbid_repeat_approvers")
      IS DISTINCT FROM
      (v."name", v."description", v."artifact_type", v."forbid_self_approval", v."forbid_repeat_approvers");

INSERT INTO "public"."approval_stage" (
    "id", "policy_id", "stage_order", "name", "mode", "mode_value", "sla_hours",
    "parallel_group", "skip_if", "on_empty", "on_breach", "escalation_rules_json",
    "created_at", "updated_at"
)
SELECT v."id", v."policy_id", v."stage_order"::int, v."name", v."mode",
       v."mode_value"::int, v."sla_hours"::int, v."parallel_group"::int,
       v."skip_if"::json, v."on_empty", v."on_breach",
       v."escalation_rules_json"::json, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b41', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b40', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b42', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b40', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b51', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b50', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b52', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b50', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW())
) AS v("id","policy_id","stage_order","name","mode","mode_value","sla_hours",
        "parallel_group","skip_if","on_empty","on_breach","escalation_rules_json",
        "created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_policy" p WHERE p.id = v."policy_id")
ON CONFLICT ("id") DO UPDATE SET
    "name"       = EXCLUDED."name",
    "mode"       = EXCLUDED."mode",
    "mode_value" = EXCLUDED."mode_value",
    "skip_if"    = EXCLUDED."skip_if",
    "updated_at" = NOW();

INSERT INTO "public"."approver_rule" (
    "id", "stage_id", "rule_type", "rule_value", "kind", "required", "created_at", "updated_at"
)
SELECT v."id", v."stage_id", v."rule_type", v."rule_value"::json, v."kind",
       v."required"::boolean, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b43', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b41', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b45', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b42', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b53', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b51', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b55', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b52', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW())
) AS v("id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
  -- only a stage that has no approver yet: an environment's own approvers are not added to or replaced
  AND NOT EXISTS (SELECT 1 FROM "public"."approver_rule" r WHERE r."stage_id" = v."stage_id")
ON CONFLICT ("id") DO NOTHING;

-- admin, on both stages; also added to a database seeded before this rule.
INSERT INTO "public"."approver_rule" (
    "id", "stage_id", "rule_type", "rule_value", "kind", "required", "created_at", "updated_at"
)
SELECT v."id", v."stage_id", 'user', '{"user_id": "admin"}'::json, 'approver', FALSE, NOW(), NOW()
FROM (VALUES
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b44', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b41'),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b46', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b42'),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b54', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b51'),
    ('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b56', '8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b52')
) AS v("id","stage_id")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
ON CONFLICT ("id") DO NOTHING;
