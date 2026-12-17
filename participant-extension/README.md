# openg2p-registry-participant-extension

Extension package for the OpenG2P registry platform that implements the
Participant Registry's registers. Selected at runtime with
`REGISTRY_EXTENSION_MODULE=openg2p_registry_participant_extension`.

| Register | Table | Base classes |
|---|---|---|
| `Staff` | `g2p_register_staffs` | `G2PRegister`, `G2PPerson`, `G2PGeo` |

The Staff register is da-registry's register of Ministry staff, kept as the
starting point for the bank staff register. The Organisation register is still
to come.

- `register_domain/models/staff.py`: the Staff columns on top of the platform's person and geo columns.
- `register_domain/services/g2p_register_domain_service_staff.py`: validation (names, Fayda FAN, phone, dates), location names and codes, search text and record name.
- `register_domain/services/`: rules shared by every register (required fields, dropdown values, email and phone uniqueness, approvals only through the approval task).
- `register_domain/id_generator/`: `STAFF-` prefix for functional IDs.
- `meta_data/`: registry configuration, labels, and the Staff register's definition, form, import and AWE mapping (`zz-staff/`).
- `awe_meta_data/`: approval policies for registration and Staff changes.
- `templates/`: the Staff file import template and the DCI response envelope.
