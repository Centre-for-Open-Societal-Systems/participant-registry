# participant-registry

The Participant Registry for OAN: the record of organisations that work with OAN, starting with banks, and of the staff who act for them.

It runs on the same OpenG2P registry platform as `da-registry`, with two registers:

- **Organisation**: the bank or other partner organisation.
- **Staff**: the people who act for it, linked to their organisation.

Approved staff records become sign-in accounts in Keycloak's `partner` realm, used by A2C and the partner APIs.
