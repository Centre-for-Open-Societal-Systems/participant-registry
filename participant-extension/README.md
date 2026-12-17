# openg2p-registry-participant-extension

Extension package for the OpenG2P registry platform that implements the
Participant Registry's registers. Selected at runtime with
`REGISTRY_EXTENSION_MODULE=openg2p_registry_participant_extension`.

| Register | Table | Base classes |
|---|---|---|
| `Organisation` | `g2p_register_organisations` | `G2PRegister`, `G2PGeo` |
| `Staff` | `g2p_register_staffs` | `G2PRegister`, `G2PPerson`, `G2PGeo` |

The Organisation register holds the banks and other partner organisations. The
Staff register is da-registry's register of Ministry staff, kept as the
starting point for the bank staff register.

- `register_domain/models/organisation.py`, `register_domain/services/g2p_register_domain_service_organisation.py`: the Organisation columns and rules (TIN, entity type, address, contacts, status).
- `register_domain/models/staff.py`: the Staff columns on top of the platform's person and geo columns.
- `register_domain/services/g2p_register_domain_service_staff.py`: validation (names, Fayda FAN, phone, dates), location names and codes, search text and record name.
- `register_domain/services/`: rules shared by every register (required fields, dropdown values, email and phone uniqueness, approvals only through the approval task).
- `register_domain/id_generator/`: `ORG-` and `STAFF-` prefixes for functional IDs.
- `meta_data/`: registry configuration, labels, and each register's definition, form and AWE mapping (`zz-org/`, `zz-staff/`).
- `awe_meta_data/`: approval policies for registration and changes.
- `templates/`: the Staff file import template and the DCI response envelope.
