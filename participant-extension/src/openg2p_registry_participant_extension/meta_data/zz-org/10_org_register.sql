-- Organisation register: the organisations that work with OAN, starting with banks.
--
-- Operators register an organisation after its on-ground check and its MOU with
-- ATI. The register stands on its own, as the Staff register does: everything
-- of it is written out here (the register definition, the list / search /
-- filter schema, the sections of the form, the record tab and the intake form).
--
-- Fields are A2C's for a bank today (A2C Participating Bank), so A2C can take a
-- bank from here: legal name, brand name, entity type, TIN (A2C's bank_code),
-- website, logo, street address with the Master Data place and postal code,
-- work email and phone, the grievance officer and the operations contact, and
-- the KYC document. The rules are in
-- register_domain/services/g2p_register_domain_service_organisation.py.
--
-- The entity type is Bank for now; other types may be added later.
--
-- The record header (section 00) shows the ORG- ID, the status and its reason,
-- and below it the Partner ID the registry gives on approval (read-only).
--
-- The organisation's first admin is entered in the same form (section 05, a
-- section of the Staff register, whose master register is this one): the
-- platform links that staff record to the organisation of the same submission,
-- both are approved together, and the staff record's ORG- ID is filled in once
-- the organisation has one (organisation_link.py). The admin's widget ids start
-- with "admin_": the form keeps values by widget id, and the organisation's own
-- email and phone widgets are "email" and "mobile_number".
--
-- Ids: register ...5b10, intake form ...5b11, intake form tab ...5b12, AWE
-- bindings ...5b30 / ...5b31; section and tab ids start with "org_". The ORG- ID
-- ("ORG-" and 10 digits) comes from the ID generator pool "organisation"
-- (id-generator.yaml / registry.idgenerator in the Helm values) and
-- register_domain/id_generator.
--
-- Approval: registering an organisation and changing one each have a policy of
-- their own, registry.intake_form.org.validator-supervisor and
-- registry.change_request.org.validator-supervisor, two stages each, approved by
-- role (awe_meta_data/60_organisation_approval.sql).

-- 1. Register definition
INSERT INTO "public"."g2p_register_definitions" ("register_id","register_mnemonic","register_subject","register_description","master_register_id","register_rank","functional_id_generation_required","register_purpose","program_id","program_mnemonic","register_icon","has_image","dedup_is_enabled","dedup_threshold_score","completion_score_required","outgest_applicable","requires_registrant_authentication","registrant_authentication_validity_days","registrant_re_auth_warning_days_before") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','Organisation','Organisation','Organisation register: the organisations that work with OAN and their legal identity',NULL,1,'TRUE','REGISTER',NULL,NULL,'','FALSE','TRUE',70,'FALSE','FALSE','FALSE',730,30)
ON CONFLICT ("register_id") DO UPDATE SET
    "register_mnemonic" = EXCLUDED."register_mnemonic", "register_subject" = EXCLUDED."register_subject",
    "register_description" = EXCLUDED."register_description", "register_rank" = EXCLUDED."register_rank",
    "functional_id_generation_required" = EXCLUDED."functional_id_generation_required",
    "register_purpose" = EXCLUDED."register_purpose", "has_image" = EXCLUDED."has_image",
    "dedup_is_enabled" = EXCLUDED."dedup_is_enabled", "dedup_threshold_score" = EXCLUDED."dedup_threshold_score",
    "completion_score_required" = EXCLUDED."completion_score_required", "outgest_applicable" = EXCLUDED."outgest_applicable";

-- 2. List columns, search and filters
INSERT INTO "public"."g2p_register_schemas" ("register_id","deduplicate_schema","search_result_schema","filter_schema") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',
$org$[
 {
  "field_name": "tin",
  "match_type": "exact",
  "weight": 1.0
 }
]$org$::json,
$org$[
 {
  "order": 1,
  "field_name": "functional_record_id",
  "display_label": "Organisation ID"
 },
 {
  "order": 2,
  "field_name": "legal_name",
  "display_label": "Legal name"
 },
 {
  "order": 3,
  "field_name": "tin",
  "display_label": "TIN"
 },
 {
  "order": 4,
  "field_name": "entity_type",
  "display_label": "Entity type"
 },
 {
  "order": 5,
  "field_name": "region_name",
  "display_label": "Region"
 },
 {
  "order": 6,
  "field_name": "partner_id",
  "display_label": "Partner ID"
 }
]$org$::json,
$org$[
 {
  "order": 1,
  "field_name": "legal_name",
  "filter_type": "text",
  "display_label": "Legal name",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 2,
  "field_name": "brand_name",
  "filter_type": "text",
  "display_label": "Brand name",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 3,
  "field_name": "tin",
  "filter_type": "text",
  "display_label": "TIN",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 4,
  "field_name": "entity_type",
  "filter_type": "dropdown",
  "display_label": "Entity type",
  "options_source": [
   {
    "label": "Bank",
    "value": "BANK"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 5,
  "field_name": "partner_id",
  "filter_type": "text",
  "display_label": "Partner ID",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 6,
  "field_name": "region_name",
  "filter_type": "text",
  "display_label": "Region",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 7,
  "field_name": "last_approved_at",
  "filter_type": "date_range",
  "display_label": "Approved since",
  "allowed_operators": [
   "gt",
   "gte",
   "lt",
   "lte",
   "between"
  ]
 },
 {
  "order": 8,
  "field_name": "record_status",
  "filter_type": "dropdown",
  "display_label": "Record status",
  "options_source": [
   {
    "label": "Active",
    "value": "ACTIVE"
   },
   {
    "label": "Inactive",
    "value": "INACTIVE"
   }
  ],
  "allowed_operators": [
   "eq",
   "in"
  ]
 }
]$org$::json)
ON CONFLICT ("register_id") DO UPDATE SET
    "deduplicate_schema" = EXCLUDED."deduplicate_schema", "search_result_schema" = EXCLUDED."search_result_schema",
    "filter_schema" = EXCLUDED."filter_schema";

-- 3. The sections of the form
INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_record_section_00','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',FALSE,'org_record','Organisation record header (ID, status and the reason for it; Partner ID)',FALSE,0,FALSE,0,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "header-section",
       "widget-id": "registry-header",
       "widget-type": "group",
       "widget-data-path": {
        "name": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.record_name",
        "status": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.record_status",
        "createdAt": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.created_at",
        "createdBy": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.created_by",
        "functionalId": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.functional_record_id",
        "statusReason": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.record_status_reason",
        "lastApprovedAt": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.last_approved_at",
        "lastApprovedBy": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.last_approved_by"
       },
       "widget-data-format": {
        "nameColor": "#ED7C22",
        "statusColors": {
         "ACTIVE": "#16A34A",
         "INACTIVE": "#D97706"
        }
       },
       "widget-field-config": {
        "status": {
         "data-source": {
          "type": "static",
          "options": [
           {
            "label": "Active",
            "value": "ACTIVE"
           },
           {
            "label": "Inactive",
            "value": "INACTIVE"
           }
          ]
         }
        }
       }
      }
     ],
     "panel-id": "panel_org_header",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "partner_id",
       "widget-type": "input",
       "widget-label": "Partner ID",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.partner_id"
      }
     ],
     "panel-id": "panel_org_partner",
     "panel-title": "Partner",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_record_row",
   "panel-orientation": "vertical"
  }
 ],
 "section-id": "org_record",
 "section-title": "",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_identity_section_01','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',FALSE,'org_identity','Organisation legal identity and logo',FALSE,0,FALSE,40,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "header-section",
       "widget-id": "org_logo",
       "widget-type": "group",
       "widget-label": "Logo",
       "widget-variant": "oan-profile-photo",
       "widget-readonly": false,
       "widget-required": false,
       "widget-data-path": {
        "image": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.record_image_document_id",
        "imageUrl": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.record_image_url"
       },
       "widget-data-format": {
        "imageSize": 160,
        "jpegQuality": 0.85,
        "maxDimension": 1024
       },
       "widget-data-validation": {
        "maxSizeKb": 2048
       }
      }
     ],
     "panel-id": "panel_org_logo",
     "panel-title": "Logo",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "legal_name",
       "widget-type": "input",
       "widget-label": "Legal name",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.legal_name",
       "widget-data-validation": {
        "maxLength": 140
       }
      },
      {
       "widget": "text",
       "widget-id": "brand_name",
       "widget-type": "input",
       "widget-label": "Brand name",
       "widget-required": false,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.brand_name",
       "widget-data-validation": {
        "maxLength": 140
       }
      },
      {
       "widget": "select",
       "widget-id": "entity_type",
       "widget-type": "input",
       "widget-label": "Entity type",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.entity_type",
       "widget-data-source": {
        "type": "static",
        "options": [
         {
          "label": "Bank",
          "value": "BANK"
         }
        ]
       }
      },
      {
       "widget": "text",
       "widget-id": "tin",
       "widget-type": "input",
       "widget-label": "TIN",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.tin",
       "widget-data-validation": {
        "pattern": "^[0-9]{9,10}$",
        "patternMessage": "Enter 9 or 10 digits, with no spaces or other signs.",
        "maxLength": 10
       }
      },
      {
       "widget": "text",
       "widget-id": "website",
       "widget-type": "input",
       "widget-label": "Website",
       "widget-required": false,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.website",
       "widget-data-validation": {
        "pattern": "^(https?:\\/\\/)?(www\\.)?[-a-zA-Z0-9@:%._\\+~#=]{1,256}\\.[a-zA-Z0-9()]{2,6}\\b([-a-zA-Z0-9()@:%_\\+.~#?&//=]*)$",
        "patternMessage": "Enter a web address, for example www.example.com.",
        "maxLength": 255
       }
      }
     ],
     "panel-id": "panel_org_identity",
     "panel-title": "Legal identity",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_identity_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "org_identity",
 "section-title": "Organisation",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_address_section_02','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',FALSE,'org_address','Organisation registered address',FALSE,0,FALSE,20,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "address_line_1",
       "widget-type": "input",
       "widget-label": "Street address",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.address_line_1",
       "widget-data-validation": {
        "maxLength": 140
       }
      },
      {
       "widget": "geo-hierarchy",
       "widget-id": "org_geo_hierarchy",
       "widget-type": "input",
       "widget-label": "Region, zone, woreda and kebele",
       "widget-required": true,
       "widget-data-path": {
        "value": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.geo_lowest_level_value_id",
        "hierarchy": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.geo_code_hierarchy_json"
       },
       "widget-geo-layout": {
        "columnSpan": 1
       },
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "service": "master-data",
        "levelsEndpoint": "get-all-g2p-geo-levels",
        "valuesEndpoint": "geo-level-values"
       },
       "widget-data-options": {}
      },
      {
       "widget": "text",
       "widget-id": "postal_code",
       "widget-type": "input",
       "widget-label": "Postal code",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.postal_code",
       "widget-data-validation": {
        "pattern": "^[0-9]{4,6}$",
        "patternMessage": "Enter 4 to 6 digits.",
        "maxLength": 6
       }
      }
     ],
     "panel-id": "panel_org_address",
     "panel-title": "Address",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_address_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "org_address",
 "section-title": "Registered address",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_contact_section_03','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',FALSE,'org_contact','Organisation work email, phone and contacts',FALSE,0,FALSE,30,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "email",
       "widget-type": "input",
       "widget-label": "Work email",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.email",
       "widget-data-validation": {
        "pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$",
        "patternMessage": "Enter a valid email address."
       }
      },
      {
       "widget": "text",
       "widget-id": "mobile_number",
       "widget-type": "input",
       "widget-label": "Work phone number",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.mobile_number",
       "widget-data-validation": {
        "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
        "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
       }
      }
     ],
     "panel-id": "panel_org_work",
     "panel-title": "Organisation",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "gro_name",
       "widget-type": "input",
       "widget-label": "Grievance officer's name",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.gro_name",
       "widget-data-validation": {
        "maxLength": 140
       }
      },
      {
       "widget": "text",
       "widget-id": "gro_mobile",
       "widget-type": "input",
       "widget-label": "Grievance officer's phone number",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.gro_mobile",
       "widget-data-validation": {
        "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
        "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
       }
      }
     ],
     "panel-id": "panel_org_gro",
     "panel-title": "Grievance officer",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "ops_name",
       "widget-type": "input",
       "widget-label": "Operations contact's name",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.ops_name",
       "widget-data-validation": {
        "maxLength": 140
       }
      },
      {
       "widget": "text",
       "widget-id": "ops_mobile",
       "widget-type": "input",
       "widget-label": "Operations contact's phone number",
       "widget-required": true,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.ops_mobile",
       "widget-data-validation": {
        "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
        "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
       }
      }
     ],
     "panel-id": "panel_org_ops",
     "panel-title": "Operations contact",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_contact_row",
   "panel-orientation": "vertical"
  }
 ],
 "section-id": "org_contact",
 "section-title": "Contacts",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_documents_section_04','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',FALSE,'org_documents','Organisation KYC document',FALSE,0,FALSE,10,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "file",
       "widget-id": "kyc_document",
       "widget-type": "input",
       "widget-label": "KYC document",
       "widget-required": false,
       "widget-data-path": "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10.documents.kyc_document",
       "widget-data-options": {
        "accept": ".pdf,.jpg,.jpeg,.png",
        "maxSize": 10485760
       }
      }
     ],
     "panel-id": "panel_org_documents",
     "panel-title": "KYC",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_documents_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "org_documents",
 "section-title": "Documents",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

-- The bank's first Bank Admin: a record of the Staff register, linked to the organisation of the
-- same submission (the Staff register's master register is this one) and approved with it.
INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_admin_section_05','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'org_admin','First admin of the organisation (a Staff register record)',FALSE,0,FALSE,0,
$org${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "admin_first_name",
       "widget-type": "input",
       "widget-label": "Name",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.first_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only.",
        "maxLength": 100
       }
      },
      {
       "widget": "text",
       "widget-id": "admin_middle_name",
       "widget-type": "input",
       "widget-label": "Father's name",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.middle_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only.",
        "maxLength": 100
       }
      },
      {
       "widget": "text",
       "widget-id": "admin_last_name",
       "widget-type": "input",
       "widget-label": "Grandfather's name",
       "widget-required": false,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.last_name",
       "widget-data-validation": {
        "pattern": "^[A-Za-z\\u1200-\\u137F][A-Za-z\\u1200-\\u137F\\s'-]*$",
        "patternMessage": "Use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only.",
        "maxLength": 100
       }
      }
     ],
     "panel-id": "panel_org_admin_name",
     "panel-title": "Name",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "select",
       "widget-id": "admin_gender",
       "widget-type": "input",
       "widget-label": "Gender",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.gender",
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "params": {
         "page_size": 500,
         "attribute_id": "GENDER"
        },
        "service": "attributes",
        "endpoint": "values",
        "labelKey": "value_display",
        "valueKey": "value_id"
       }
      },
      {
       "widget": "select",
       "widget-id": "admin_language",
       "widget-type": "input",
       "widget-label": "Language",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.language",
       "widget-data-source": {
        "type": "static",
        "options": [
         {
          "label": "English",
          "value": "en"
         },
         {
          "label": "Amharic",
          "value": "am"
         },
         {
          "label": "Swahili",
          "value": "sw"
         },
         {
          "label": "Oromo",
          "value": "om"
         },
         {
          "label": "Tigrinya",
          "value": "ti"
         }
        ]
       }
      },
      {
       "widget": "select",
       "widget-id": "admin_role",
       "widget-type": "input",
       "widget-label": "Role",
       "widget-readonly": false,
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.role",
       "widget-data-source": {
        "type": "static",
        "options": [
         {
          "label": "Bank Admin",
          "value": "BANK_ADMIN"
         }
        ]
       }
      }
     ],
     "panel-id": "panel_org_admin_person",
     "panel-title": "Person",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "admin_email",
       "widget-type": "input",
       "widget-label": "Work email (the sign-in)",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.email",
       "widget-data-validation": {
        "pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$",
        "patternMessage": "Enter a valid email address."
       }
      },
      {
       "widget": "text",
       "widget-id": "admin_mobile_number",
       "widget-type": "input",
       "widget-label": "Phone number",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.mobile_number",
       "widget-data-validation": {
        "pattern": "^(\\+251|0)?[1-9][0-9]{8}$",
        "patternMessage": "Enter an Ethiopian phone number, for example 0911234567."
       }
      }
     ],
     "panel-id": "panel_org_admin_contact",
     "panel-title": "Contact",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "org_admin_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "org_admin",
 "section-title": "Organisation Admin",
 "section-editable": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

-- The organisation's staff, Active and Inactive: a read-only table of the Staff register's records linked to
-- it (link_internal_record_id, filled in by organisation_link.py). On the record page only. A person is
-- added and changed in the Staff register.
INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_staff_section_06','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'org_staff','Staff of the organisation (Staff register records, read-only)',FALSE,0,TRUE,0,
$org${
 "panels": [
  {
   "widgets": [
    {
     "widget": "dialog-table",
     "widget-id": "organisation_staff",
     "widget-type": "table",
     "widget-label": "Staff",
     "widget-readonly": true,
     "widget-required": false,
     "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.records",
     "widget-data-operations": {
      "add": false,
      "edit": false,
      "remove": false
     },
     "widget-data-columns": [
      {
       "widget": "text",
       "column-key": "record_name",
       "widget-type": "input",
       "widget-label": "Name",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "record_name"
      },
      {
       "widget": "text",
       "column-key": "functional_record_id",
       "widget-type": "input",
       "widget-label": "Staff ID",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "functional_record_id"
      },
      {
       "widget": "select",
       "column-key": "record_status",
       "widget-type": "input",
       "widget-label": "Record status",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "record_status",
       "widget-data-source": {
        "type": "static",
        "options": [
         {
          "label": "Active",
          "value": "ACTIVE"
         },
         {
          "label": "Inactive",
          "value": "INACTIVE"
         }
        ]
       }
      },
      {
       "widget": "select",
       "column-key": "role",
       "widget-type": "input",
       "widget-label": "Role",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "role",
       "widget-data-source": {
        "type": "static",
        "options": [
         {
          "label": "Bank Admin",
          "value": "BANK_ADMIN"
         },
         {
          "label": "Bank Agent",
          "value": "BANK_AGENT"
         },
         {
          "label": "Bank Helpdesk",
          "value": "BANK_HELPDESK"
         }
        ]
       }
      },
      {
       "widget": "text",
       "column-key": "email",
       "widget-type": "input",
       "widget-label": "Work email",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "email"
      },
      {
       "widget": "text",
       "column-key": "mobile_number",
       "widget-type": "input",
       "widget-label": "Phone number",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "mobile_number"
      },
      {
       "widget": "text",
       "column-key": "woreda_name",
       "widget-type": "input",
       "widget-label": "Woreda",
       "widget-readonly": true,
       "widget-required": false,
       "widget-data-path": "woreda_name"
      }
     ]
    }
   ],
   "panel-id": "panel_org_staff",
   "panel-orientation": "vertical"
  }
 ],
 "section-id": "org_staff",
 "section-title": "Staff",
 "section-editable": false,
 "section-hide-edit-button": true
}$org$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

-- 4. Record page: tabs and their sections
INSERT INTO "public"."g2p_register_ui_tabs" ("tab_id","register_id","tab_label","tab_order","is_active") VALUES
('org_details_tab','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details',0,'TRUE'),
('org_staff_tab','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_staff',1,'TRUE')
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."g2p_register_ui_tab_sections" ("tab_section_id","register_id","tab_id","section_id","section_order") VALUES
('org_tab_section_record','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details_tab','org_record_section_00',5),
('org_tab_section_identity','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details_tab','org_identity_section_01',10),
('org_tab_section_address','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details_tab','org_address_section_02',15),
('org_tab_section_contact','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details_tab','org_contact_section_03',20),
('org_tab_section_documents','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_details_tab','org_documents_section_04',25),
('org_tab_section_staff','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','org_staff_tab','org_staff_section_06',5)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 5. Intake form, its tab and the tab's sections
INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id","form_mnemonic","form_description","number_of_verifications","used_only_in_ingestion_pipeline") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b11','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','Organisation registration','Organisation registration',1,'FALSE')
ON CONFLICT ("form_id") DO UPDATE SET
    "form_mnemonic" = EXCLUDED."form_mnemonic", "form_description" = EXCLUDED."form_description",
    "number_of_verifications" = EXCLUDED."number_of_verifications";

INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label","tab_order") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b11','Organisation registration',1)
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order";

INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id","tab_id","section_id","section_order") VALUES
('org_intake_section_identity','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','org_identity_section_01',10),
('org_intake_section_address','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','org_address_section_02',15),
('org_intake_section_contact','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','org_contact_section_03',20),
('org_intake_section_documents','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','org_documents_section_04',25),
('org_intake_section_admin','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b12','org_admin_section_05',30)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 6. Approval: the register's own two policies (awe_meta_data/60_organisation_approval.sql)
INSERT INTO "public"."g2p_registry_awe_policy_configurations" ("awe_policy_config_id","policy_scope","register_id","intake_form_id","section_id","policy_type","policy_key","context_field_names") VALUES
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b30','REGISTER','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','','','registry.change_request','registry.change_request.org.validator-supervisor',NULL),
('8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b31','INTAKE_FORM','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b11','','registry.intake_form','registry.intake_form.org.validator-supervisor',NULL)
ON CONFLICT ("awe_policy_config_id") DO UPDATE SET
    "policy_scope" = EXCLUDED."policy_scope", "register_id" = EXCLUDED."register_id",
    "intake_form_id" = EXCLUDED."intake_form_id", "section_id" = EXCLUDED."section_id",
    "policy_type" = EXCLUDED."policy_type", "policy_key" = EXCLUDED."policy_key";

-- 7. Labels. The staff portal labels a field by its name, one label for the
-- whole registry; the register list (ui/staff-ui override of
-- register/[type]/page.tsx) takes "<key>_organisation" first, so the
-- Organisation list reads "Organisation ID", and an entity type code its name.
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
$org${
 "organisation": "Organisations",
 "org_details": "Details",
 "org_staff": "Staff",
 "functional_record_id_organisation": "Organisation ID",
 "legal_name": "Legal name",
 "brand_name": "Brand name",
 "entity_type": "Entity type",
 "tin": "TIN",
 "website": "Website",
 "partner_id": "Partner ID",
 "postal_code": "Postal code",
 "gro_name": "Grievance officer",
 "gro_mobile": "Grievance officer's phone number",
 "ops_name": "Operations contact",
 "ops_mobile": "Operations contact's phone number",
 "BANK_organisation": "Bank"
}$org$::jsonb)::json
WHERE "language_code" = 'en';

UPDATE "public"."registry_languages"
SET "core_translation" = (COALESCE("core_translation"::jsonb, '{}'::jsonb) || '{"id_organisation": "Organisation ID"}'::jsonb)::json
WHERE "language_code" = 'en';
