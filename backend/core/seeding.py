"""Seeds fill values; they never overwrite what an admin changed.

Each seeded object keeps `metadata["seeded"] = {field: value-as-seeded}`. On a later run a field is only written
when it is empty, or when it still holds exactly what the seed wrote last time (so it is "unedited" and the seed
may improve it). A field that differs from the recorded seed value was edited by a person and is left alone.

Limit: an object that was seeded before this record existed has no record; its first run here is treated as
"unedited" (and records the value), because the earlier seed is what put the value there.
"""
import json
from decimal import Decimal


def _canon(value, key=None):
    """Order of the protocol lists in a requirements dict does not matter (the admin editor re-orders them)."""
    if isinstance(value, dict):
        return {k: _canon(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [_canon(v) for v in value]
        return sorted(items) if key == "protocols" and all(isinstance(i, str) for i in items) else items
    return value


def norm(value):
    """A stable, comparable form (a Decimal read back from the database must equal the one the seed wrote)."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (list, tuple, dict)):
        return json.dumps(_canon(value), default=str, sort_keys=True)
    return json.dumps(value, default=str)


def seed_set(obj, values, legacy=None, empty=(None, "", [], {})):
    """Apply `values` ({field: seeded value}) to `obj` without overwriting edits. Does not save.

    legacy: {field: [older seed values]}: a field holding one of those is also treated as unedited (used to
    upgrade rows an earlier version of the seed wrote before the record existed).
    Returns the list of fields that were changed."""
    meta = dict(obj.metadata or {})
    seeded = dict(meta.get("seeded", {}))
    changed = []
    for field, new in values.items():
        if not hasattr(obj, field):  # a historical model from before this field existed (older migration state)
            continue
        cur = getattr(obj, field)
        is_empty = cur in empty if not isinstance(cur, bool) else False
        recorded = seeded.get(field)
        legacy_vals = [norm(v) for v in (legacy or {}).get(field, [])]
        unedited = is_empty or (recorded is not None and recorded == norm(cur)) or norm(cur) in legacy_vals
        if recorded is None and field not in (legacy or {}):
            unedited = True  # first run on a row seeded before the record existed (see module note)
        if not unedited:
            continue
        if norm(cur) != norm(new):
            setattr(obj, field, new)
            changed.append(field)
        seeded[field] = norm(new)
    meta["seeded"] = seeded
    obj.metadata = meta
    return changed


class PreserveSeedRecord:
    """Mixin for models that carry `metadata["seeded"]`: an admin form that rewrites `metadata` (or clears it) must
    not lose the record, otherwise the next seed could not tell edited values from seeded ones."""

    def save(self, *args, **kwargs):
        if self.pk and "seeded" not in (self.metadata or {}):
            old = type(self).objects.filter(pk=self.pk).values_list("metadata", flat=True).first() or {}
            if "seeded" in old:
                self.metadata = {**(self.metadata or {}), "seeded": old["seeded"]}
        super().save(*args, **kwargs)
