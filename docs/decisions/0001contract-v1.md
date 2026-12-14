# 0001 — Contract v1 representation choices

Status is proposed for review by both members.

| Question | Draft decision |
| --- | --- |
| How are access classes encoded? | Use the six uppercase names from the task as both Python members and string values. |
| Which equivalent heading is stored at the wrap boundary? | Use the positive x-axis as zero and count counterclockwise in radians. Use the interval `[-π, π)`, so west is `−π`. The inverse returns a SUMO angle in `[0, 360)`. |
| How is a YAML mapping loaded? | Pass its string keys and safe-loaded values directly to the frozen dataclass constructor. Constructor defaults participate in the hash. Nested YAML collections retain their Python dictionary or list representation. |
| Which bytes define a configuration hash? | Serialise dataclasses by field name, dictionaries by string key, and lists and tuples as JSON arrays. Sort keys recursively, preserve array order, use literal Unicode encoded as UTF-8, omit whitespace and the trailing newline, and reject NaN and infinities. Use Python's JSON number formatting. |
| Which decision-record filename applies? | The brief gives two spellings. Use `docs/decisions/0001contract-v1.md`, the spelling in the explicit list of permitted files. |

## Required before approval

Both members need section 2 of the plan to verify each table name, field, unit, type,
nullable flag, key and access assignment. The same source must establish domain enum
values, quantisation steps and forbidden features. Public run metadata and receiver
filtering also need an explicit field-level boundary before Member 2 can consume runs.
