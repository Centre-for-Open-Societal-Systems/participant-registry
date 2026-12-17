-- Staff register: approval of adding a staff member and of a change to one (AWE).
--
-- Two stages each: First approval, then Second approval, each completed by any
-- one of its approvers (mode 'any-n', one decision). The Staff register names
-- both policies in meta_data/zz-staff/10_staff_register.sql.
--
-- Decided, not here yet: a staff member a Bank Admin adds from A2C needs no
-- registry approval (the Bank Admin is the approver; skip_if for A2C's service
-- account), and a bank's first Bank Admin is approved with the organisation.
--
-- Two different people approve: Stage 1 = alex.carter, Stage 2 = nina.patel,
-- plus admin on both. These are the platform's example users; an environment's
-- approvers are configured in the AWE admin portal, and what is configured there
-- is kept: the named rules below are added only to a stage that has no approver
-- yet.
--
-- The ids and keys are the Participant Registry's own (9c4f5a1b-..., and
-- "pstaff", since da-registry's Staff register already has
-- registry.change_request.staff), so this seed never touches another registry's
-- policies in the shared AWE.
-- Ids: policies ...6c40 (adding) and ...6c50 (change); stages ...6c41 / ...6c42
-- and ...6c51 / ...6c52; approver rules ...6c43 to ...6c46 and ...6c53 to ...6c56.
WITH v("id","policy_key","version","name","description","status","artifact_type",
       "created_by","forbid_self_approval","forbid_repeat_approvers") AS (VALUES
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c40', 'registry.intake_form.pstaff', 1, 'Approval of new staff', NULL::text, 'active', 'registry.intake_form', 'seed', FALSE, FALSE),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c50', 'registry.change_request.pstaff', 1, 'Approval of staff changes', NULL::text, 'active', 'registry.change_request', 'seed', FALSE, FALSE)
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
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c41', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c40', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c42', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c40', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c51', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c50', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c52', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c50', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW())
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
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c43', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c41', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c45', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c42', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c53', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c51', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c55', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c52', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW())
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
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c44', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c41'),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c46', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c42'),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c54', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c51'),
    ('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c56', '9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c52')
) AS v("id","stage_id")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
ON CONFLICT ("id") DO NOTHING;
