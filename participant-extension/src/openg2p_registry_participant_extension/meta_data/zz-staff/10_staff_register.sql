-- Staff register: the people who act for an organisation. The roles are a bank's
-- today (Bank Admin, Bank Agent, Bank Helpdesk), and only for a bank's people.
--
-- The register stands on its own: everything of it is written out here (the
-- register definition, the list / search / filter schema, the sections of the
-- form, the record tab and the intake form). A Bank Admin adds people from A2C,
-- which submits them here. An organisation's first admin is entered with it,
-- in the Organisation registration form: the Staff register's master register is
-- the Organisation register, so that record is linked to the organisation of the
-- same submission and approved with it; its ORG- ID is filled in once the
-- organisation has one (organisation_link.py).
--
-- Fields are A2C's for a team member, with the three names of a person: name,
-- father's and grandfather's name, gender (Master Data GENDER), language, the
-- work email (the sign-in), the phone, and the organisation (its ORG- ID), the
-- role and one woreda. The woreda is required for a Bank
-- Agent and optional for the other roles ("oan-location-depth" on the geo
-- widget: every role ends at the woreda, the "optional" roles may leave it out).
-- The role and the woreda are one section, because a change request carries
-- the fields of one section only. The rules are in
-- register_domain/services/g2p_register_domain_service_staff.py.
--
-- Ids: register ...6c10, intake form ...6c11, intake form tab ...6c12, the
-- admin apps' intake form ...6c13 and its tab ...6c14, AWE bindings ...6c30 to
-- ...6c32; section and tab ids start with "staff_". The Staff
-- ID ("PS-" and 10 digits) comes from the ID generator pool "staff"
-- (id-generator.yaml / registry.idgenerator in the Helm values) and
-- register_domain/id_generator.
--
-- Approval (awe_meta_data/70_staff_approval.sql): an operator adding a person,
-- registry.intake_form.pstaff, two stages; an admin app (A2C) adding one on its
-- own form, registry.intake_form.pstaff_admin, no stage; a change,
-- registry.change_request.pstaff, two stages, skipped when an admin app sends
-- it (register_domain/services/admin_apps.py).

-- 1. Register definition
INSERT INTO "public"."g2p_register_definitions" ("register_id","register_mnemonic","register_subject","register_description","master_register_id","register_rank","functional_id_generation_required","register_purpose","program_id","program_mnemonic","register_icon","has_image","dedup_is_enabled","dedup_threshold_score","completion_score_required","outgest_applicable","requires_registrant_authentication","registrant_authentication_validity_days","registrant_re_auth_warning_days_before") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','Staff','Staff','Staff register: the people who act for an organisation','8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',2,'TRUE','REGISTER',NULL,NULL,'','FALSE','TRUE',70,'FALSE','FALSE','FALSE',730,30)
ON CONFLICT ("register_id") DO UPDATE SET
    "register_mnemonic" = EXCLUDED."register_mnemonic", "register_subject" = EXCLUDED."register_subject",
    "master_register_id" = EXCLUDED."master_register_id",
    "register_description" = EXCLUDED."register_description", "register_rank" = EXCLUDED."register_rank",
    "functional_id_generation_required" = EXCLUDED."functional_id_generation_required",
    "register_purpose" = EXCLUDED."register_purpose", "has_image" = EXCLUDED."has_image",
    "dedup_is_enabled" = EXCLUDED."dedup_is_enabled", "dedup_threshold_score" = EXCLUDED."dedup_threshold_score",
    "completion_score_required" = EXCLUDED."completion_score_required", "outgest_applicable" = EXCLUDED."outgest_applicable";

-- 2. List columns, search and filters
INSERT INTO "public"."g2p_register_schemas" ("register_id","deduplicate_schema","search_result_schema","filter_schema") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',
$staff$[
 {
  "field_name": "email",
  "match_type": "exact",
  "weight": 1.0
 }
]$staff$::json,
$staff$[
 {
  "order": 1,
  "field_name": "functional_record_id",
  "display_label": "Staff ID"
 },
 {
  "order": 2,
  "field_name": "email",
  "display_label": "Work email"
 },
 {
  "order": 3,
  "field_name": "role",
  "display_label": "Role"
 },
 {
  "order": 4,
  "field_name": "organisation_id",
  "display_label": "Organisation ID"
 },
 {
  "order": 5,
  "field_name": "woreda_name",
  "display_label": "Woreda"
 },
 {
  "order": 6,
  "field_name": "mobile_number",
  "display_label": "Phone number"
 }
]$staff$::json,
$staff$[
 {
  "order": 1,
  "field_name": "first_name",
  "filter_type": "text",
  "display_label": "Name",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 2,
  "field_name": "email",
  "filter_type": "text",
  "display_label": "Work email",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 3,
  "field_name": "mobile_number",
  "filter_type": "text",
  "display_label": "Phone number",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 4,
  "field_name": "organisation_id",
  "filter_type": "text",
  "display_label": "Organisation ID",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 5,
  "field_name": "role",
  "filter_type": "dropdown",
  "display_label": "Role",
  "options_source": [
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
  ],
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
  "field_name": "woreda_name",
  "filter_type": "text",
  "display_label": "Woreda",
  "allowed_operators": [
   "eq",
   "contains"
  ]
 },
 {
  "order": 8,
  "field_name": "woreda_code",
  "filter_type": "text",
  "display_label": "Woreda code (Master Data)",
  "allowed_operators": [
   "eq",
   "in"
  ]
 },
 {
  "order": 9,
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
  "order": 10,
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
]$staff$::json)
ON CONFLICT ("register_id") DO UPDATE SET
    "deduplicate_schema" = EXCLUDED."deduplicate_schema", "search_result_schema" = EXCLUDED."search_result_schema",
    "filter_schema" = EXCLUDED."filter_schema";

-- 3. The sections of the form
INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_record_section_00','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'staff_record','Staff record header (Staff ID, status and the reason for it)',FALSE,0,FALSE,0,
$staff${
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
        "name": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.record_name",
        "status": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.record_status",
        "createdAt": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.created_at",
        "createdBy": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.created_by",
        "functionalId": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.functional_record_id",
        "statusReason": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.record_status_reason",
        "lastApprovedAt": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.last_approved_at",
        "lastApprovedBy": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.last_approved_by"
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
     "panel-id": "panel_staff_header",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_record_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_record",
 "section-title": "",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_identity_section_01','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'staff_identity','Staff personal details',FALSE,0,FALSE,35,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "first_name",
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
       "widget-id": "middle_name",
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
       "widget-id": "last_name",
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
     "panel-id": "panel_staff_names",
     "panel-title": "Name",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "select",
       "widget-id": "gender",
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
       "widget-id": "language",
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
      }
     ],
     "panel-id": "panel_staff_person",
     "panel-title": "Person",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_identity_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_identity",
 "section-title": "Personal details",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_contact_section_02','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'staff_contact','Staff work email and phone',FALSE,0,FALSE,30,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "email",
       "widget-type": "input",
       "widget-label": "Work email (the sign-in)",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.email",
       "oan-fixed-after-registration": true,
       "widget-data-options": {
        "action": "disable",
        "condition": {
         "field": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.functional_record_id",
         "operator": "notEmpty"
        }
       },
       "widget-data-validation": {
        "pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$",
        "patternMessage": "Enter a valid email address."
       }
      },
      {
       "widget": "text",
       "widget-id": "mobile_number",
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
     "panel-id": "panel_staff_contact",
     "panel-title": "Contact",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_contact_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_contact",
 "section-title": "Contact details",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

INSERT INTO "public"."g2p_register_sections" ("register_id","section_id","section_register_id","is_core_section","section_mnemonic","section_description","documents_required","no_of_verifications_required","is_list","section_weightage","section_ui_schema","cr_auto_approve_for_bene_portal","cr_auto_approve_for_agent_portal","cr_auto_approve_for_staff_portal","cr_auto_approve_for_partner") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_bank_section_03','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10',FALSE,'staff_bank','Staff organisation, role and woreda',FALSE,0,FALSE,35,
$staff${
 "panels": [
  {
   "panels": [
    {
     "widgets": [
      {
       "widget": "text",
       "widget-id": "organisation_id",
       "widget-type": "input",
       "widget-label": "Organisation ID",
       "widget-required": true,
       "widget-data-path": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.organisation_id",
       "widget-data-validation": {
        "pattern": "^ORG-[0-9]{10}$",
        "patternMessage": "Enter the organisation's ID: ORG- and 10 digits."
       }
      },
      {
       "widget": "select",
       "widget-id": "role",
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
      }
     ],
     "panel-id": "panel_staff_bank",
     "panel-title": "Organisation and role",
     "panel-orientation": "vertical"
    },
    {
     "widgets": [
      {
       "widget": "geo-hierarchy",
       "widget-id": "staff_geo_hierarchy",
       "widget-type": "input",
       "widget-label": "Region, zone and woreda",
       "widget-required": false,
       "widget-data-path": {
        "value": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.geo_lowest_level_value_id",
        "hierarchy": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.geo_code_hierarchy_json"
       },
       "widget-geo-layout": {
        "columnSpan": 1
       },
       "oan-location-depth": {
        "field": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10.role",
        "levels": {
         "BANK_ADMIN": "woreda",
         "BANK_AGENT": "woreda",
         "BANK_HELPDESK": "woreda"
        },
        "default": "woreda",
        "optional": [
         "BANK_ADMIN",
         "BANK_HELPDESK"
        ]
       },
       "widget-data-source": {
        "type": "api",
        "method": "POST",
        "service": "master-data",
        "levelsEndpoint": "get-all-g2p-geo-levels",
        "valuesEndpoint": "geo-level-values"
       },
       "widget-data-options": {}
      }
     ],
     "panel-id": "panel_staff_woreda",
     "panel-title": "Woreda",
     "panel-orientation": "vertical"
    }
   ],
   "panel-id": "staff_bank_row",
   "panel-orientation": "horizontal"
  }
 ],
 "section-id": "staff_bank",
 "section-title": "Organisation, role and woreda",
 "section-editable": true
}$staff$::jsonb,
FALSE,FALSE,FALSE,FALSE)
ON CONFLICT ("section_id") DO UPDATE SET
    "is_core_section" = EXCLUDED."is_core_section", "section_mnemonic" = EXCLUDED."section_mnemonic",
    "section_description" = EXCLUDED."section_description", "documents_required" = EXCLUDED."documents_required",
    "no_of_verifications_required" = EXCLUDED."no_of_verifications_required", "is_list" = EXCLUDED."is_list",
    "section_weightage" = EXCLUDED."section_weightage", "section_ui_schema" = EXCLUDED."section_ui_schema";

-- 4. Record page: tab and its sections
INSERT INTO "public"."g2p_register_ui_tabs" ("tab_id","register_id","tab_label","tab_order","is_active") VALUES
('staff_details_tab','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_details',0,'TRUE')
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order", "is_active" = EXCLUDED."is_active";

INSERT INTO "public"."g2p_register_ui_tab_sections" ("tab_section_id","register_id","tab_id","section_id","section_order") VALUES
('staff_tab_section_record','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_details_tab','staff_record_section_00',5),
('staff_tab_section_identity','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_details_tab','staff_identity_section_01',10),
('staff_tab_section_contact','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_details_tab','staff_contact_section_02',15),
('staff_tab_section_bank','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','staff_details_tab','staff_bank_section_03',20)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 5. Intake form, its tab and the tab's sections
INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id","form_mnemonic","form_description","number_of_verifications","used_only_in_ingestion_pipeline") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c11','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','Staff registration','Staff registration',1,'FALSE')
ON CONFLICT ("form_id") DO UPDATE SET
    "form_mnemonic" = EXCLUDED."form_mnemonic", "form_description" = EXCLUDED."form_description",
    "number_of_verifications" = EXCLUDED."number_of_verifications";

INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label","tab_order") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c12','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c11','Staff registration',1)
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order";

INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id","tab_id","section_id","section_order") VALUES
('staff_intake_section_identity','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c12','staff_identity_section_01',10),
('staff_intake_section_contact','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c12','staff_contact_section_02',15),
('staff_intake_section_bank','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c12','staff_bank_section_03',20)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 5b. The intake form of admin apps: a person added by an organisation's admin
-- in an app that acts for them (A2C first), with the same sections. Its policy
-- skips the approval stage, because the admin is the approver; only an admin
-- app's service account may send it (register_domain/services/admin_apps.py).
-- It is listed in the staff portal too, where finalizing it is refused.
INSERT INTO "public"."g2p_intake_form_definitions" ("form_id","register_id","form_mnemonic","form_description","number_of_verifications","used_only_in_ingestion_pipeline") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','Staff added by an organisation admin','Staff added by an organisation''s admin in an app that acts for them (A2C); not for the staff portal',1,'FALSE')
ON CONFLICT ("form_id") DO UPDATE SET
    "form_mnemonic" = EXCLUDED."form_mnemonic", "form_description" = EXCLUDED."form_description",
    "number_of_verifications" = EXCLUDED."number_of_verifications";

INSERT INTO "public"."g2p_intake_form_ui_tabs" ("tab_id","form_id","tab_label","tab_order") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c14','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13','Staff added by an organisation admin',1)
ON CONFLICT ("tab_id") DO UPDATE SET "tab_label" = EXCLUDED."tab_label", "tab_order" = EXCLUDED."tab_order";

INSERT INTO "public"."g2p_intake_form_ui_tab_sections" ("tab_section_id","tab_id","section_id","section_order") VALUES
('staff_admin_intake_section_identity','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c14','staff_identity_section_01',10),
('staff_admin_intake_section_contact','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c14','staff_contact_section_02',15),
('staff_admin_intake_section_bank','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c14','staff_bank_section_03',20)
ON CONFLICT ("tab_section_id") DO UPDATE SET
    "tab_id" = EXCLUDED."tab_id", "section_id" = EXCLUDED."section_id", "section_order" = EXCLUDED."section_order";

-- 6. Approval: the register's own policies (awe_meta_data/70_staff_approval.sql)
INSERT INTO "public"."g2p_registry_awe_policy_configurations" ("awe_policy_config_id","policy_scope","register_id","intake_form_id","section_id","policy_type","policy_key","context_field_names") VALUES
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c30','REGISTER','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','','','registry.change_request','registry.change_request.pstaff',NULL),
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c31','INTAKE_FORM','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c11','','registry.intake_form','registry.intake_form.pstaff',NULL),
('9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c32','INTAKE_FORM','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10','9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13','','registry.intake_form','registry.intake_form.pstaff_admin',NULL)
ON CONFLICT ("awe_policy_config_id") DO UPDATE SET
    "policy_scope" = EXCLUDED."policy_scope", "register_id" = EXCLUDED."register_id",
    "intake_form_id" = EXCLUDED."intake_form_id", "section_id" = EXCLUDED."section_id",
    "policy_type" = EXCLUDED."policy_type", "policy_key" = EXCLUDED."policy_key";

-- 7. Labels. The staff portal labels a field by its name, one label for the
-- whole registry; the register list (ui/staff-ui override of
-- register/[type]/page.tsx) takes "<key>_staff" first, so the Staff list reads
-- "Staff ID", and a role code its name.
UPDATE "public"."registry_languages"
SET "domain_translation" = (COALESCE("domain_translation"::jsonb, '{}'::jsonb) ||
$staff${
 "staff": "Staff",
 "staff_details": "Details",
 "functional_record_id_staff": "Staff ID",
 "organisation_id": "Organisation ID",
 "role": "Role",
 "language": "Language",
 "BANK_ADMIN_staff": "Bank Admin",
 "BANK_AGENT_staff": "Bank Agent",
 "BANK_HELPDESK_staff": "Bank Helpdesk"
}$staff$::jsonb)::json
WHERE "language_code" = 'en';

UPDATE "public"."registry_languages"
SET "core_translation" = (COALESCE("core_translation"::jsonb, '{}'::jsonb) || '{"id_staff": "Staff ID"}'::jsonb)::json
WHERE "language_code" = 'en';
