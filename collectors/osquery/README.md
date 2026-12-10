# osquery inventory collection

Use the pack only on authorised devices. Review the queries and platform-specific tables before distributing the file. The pack collects package versions, device metadata, OS releases, listening ports and interface addresses. It collects service names and state where those tables are supported.

1. Add the pack to your existing osquery configuration under `packs` as `"legacy_inventory": "/approved/path/legacy_inventory.json"`.
2. Enable the osquery filesystem logger or forward snapshot logs through your existing collection infrastructure. Keep the host identifier stable across collections. For fleet-wide installations, prefer a unique hardware UUID or the fleet's stable host identifier.
3. Export the snapshot results as osquery JSON Lines or an array. Each entry includes `hostIdentifier`, `name` and `snapshot` containing rows. Retain the query name and host ID in each row when forwarding results.
4. Upload the log to `POST /api/v1/imports` as multipart `kind=osquery`. Send the same `source_key` on successive full exports of the same host cohort to compare snapshots.

Empty or missing tables have limited coverage. For example, a Linux distribution may expose only one package manager. Inspect your collection health before interpreting differences. This workflow does not initiate connections to hosts.
