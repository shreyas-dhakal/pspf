# Control catalogues

No catalogue content is bundled: the platform does not invent control text. An authorised user imports a catalogue they hold
(for example an extract of the Australian Government Information Security Manual, https://www.cyber.gov.au/ism) with
`POST /api/v1/controls/catalogues/import` (admin): `{catalogue, source_url, controls:[{name, control_ref, description}]}`.
The import is audited and idempotent per (catalogue, control_ref). Controls reduce residual risk only when a control
assessment is evidenced (see docs/API_CONTRACTS.md).
