-- Readable labels for Master Data codes and place levels, by language. Display
-- text only; ids, codes and mnemonics are untouched. Every statement merges
-- named translation keys, so it is idempotent. It sorts after
-- 30_readable_text_checks.sql.

UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
'{
 "country": "Country",
 "region": "Region",
 "zone": "Zone",
 "woreda": "Woreda",
 "kebele": "Kebele",
 "MALE": "Male",
 "FEMALE": "Female",
 "Male": "Male",
 "Female": "Female",
 "SINGLE": "Single",
 "MARRIED": "Married",
 "WIDOWED": "Widowed",
 "DIVORCED": "Divorced",
 "SEPARATED": "Separated",
 "CERTIFICATE": "Certificate",
 "DIPLOMA": "Diploma",
 "DEGREE": "Bachelor''s degree",
 "MASTERS": "Master''s degree",
 "LIVESTOCK": "Livestock",
 "OTHER": "Other",
 "UNKNOWN": "Unknown",
 "MR": "Mr",
 "MRS": "Mrs",
 "MISS": "Miss",
 "MS": "Ms",
 "DR": "Dr",
 "CROP_PRODUCTION": "Crop production",
 "NATURAL_RESOURCES": "Natural resources",
 "AGRONOMY": "Agronomy",
 "HORTICULTURE": "Horticulture",
 "WEB_INTAKE": "Web intake",
 "CSV_IMPORT": "File import",
 "INTAKE_FORM": "Intake form",
 "FINAL": "Submitted",
 "DRAFT": "Draft",
 "PENDING": "Pending approval",
 "APPROVED": "Approved",
 "REJECTED": "Rejected",
 "PROCESSED": "Done",
 "FAILED": "Failed",
 "NOT_APPLICABLE": "Not applicable",
 "PARTNER": "Imported from another system",
 "STAFF_PORTAL": "Staff portal",
 "PARTNER_STAFF_PORTAL": "Staff portal",
 "IMPORT_FILE": "File import",
 "completed": "Done",
 "skipped": "Closed by another approver",
 "in_review-stage1": "In review (first approval)",
 "in_review-stage2": "In review (second approval)"
}'::jsonb)::json
WHERE "language_code" = 'en';
