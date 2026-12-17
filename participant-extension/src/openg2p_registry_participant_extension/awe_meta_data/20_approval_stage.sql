-- Approval stages of the registration policy, the same shape in every OAN
-- registry: two stages (First approval, then Second approval), each completed
-- by any one of its listed approvers (mode 'any-n', one decision). The
-- approvers are in 30_approver_rule.sql.
--
-- NOTE: the ids and the policy key below are still da-registry's. The Staff
-- register's intake uses this policy until the Staff register gets its own
-- (before any deploy: AWE is shared, so the same ids would update DA's rows).
--
-- The upsert sets name, mode and skip_if on stages seeded earlier. Approvers
-- for a real environment are configured in the AWE admin portal after
-- deployment (decision of 27-28 Oct 2026, Faiz / Asmit: AWE is configuration).
-- Stage ids: 3fd1/3fd3 = intake form.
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
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd1', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc1', 1, 'First approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW()),
    ('6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fd3', '6f1c2d8e-4a7b-4c3e-9d2f-8b5a1e7c3fc1', 2, 'Second approval', 'any-n', 1, NULL, NULL, 'null', 'block', NULL, 'null', NOW(), NOW())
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
