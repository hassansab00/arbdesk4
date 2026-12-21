"""Store a city validation report once where its scopes repeat it (24 Dec).

derived_city_prediction_validation holds one current report per city,
checkpoint and scope (served, wxrd3, wxrd3_raw). Parts of a report do not
depend on the scope at all (learning and model_selection are read from the
city's fitted state, not from the scope's calls), and where every served call
of a city is a WXPredict call the wxrd3 report repeats the served one. The
table stored each repeat in full.

A non-served report now keeps only what differs from the served report of
the same city and checkpoint. Every top-level part that is a non-empty object
or array and whose JSON is exactly the served report's is left out, and its
name goes in SHARED_KEY. public.v_city_prediction_validation puts those parts
back from the served row (sql/ad4_city_validation_trim.sql), so every reader
of the view gets the report it got before, byte for byte. The served report
is always stored whole: the writer's own fingerprint read, predictive_primary
and predictive_regression_audit read the table's served rows directly.

Standard library only: tests/database/city-validation-trim.cjs runs this file
to check that the database puts back exactly what the writer left out.
"""
import json

SHARED_KEY = '_shared_with_served'


def canonical(value):
    """One spelling per JSON value; two equal spellings store the same jsonb."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False)


def stored_report(payload, served):
    """The stored form of a non-served report next to its served report.

    Compares JSON text, not Python values: 1 == 1.0 and True == 1 in Python,
    but their JSON differs, and the view must hand back the very same text.
    """
    if SHARED_KEY in payload:
        raise ValueError('a validation report cannot already name shared parts')
    if served is None:
        return dict(payload)
    shared = sorted(key for key, value in payload.items()
                    if isinstance(value, (dict, list)) and value and key in served
                    and canonical(value) == canonical(served[key]))
    if not shared:
        return dict(payload)
    stored = {key: value for key, value in payload.items() if key not in shared}
    stored[SHARED_KEY] = shared
    return stored


def merged_report(stored, served):
    """What the view returns for a stored row: the inverse of stored_report."""
    names = stored.get(SHARED_KEY)
    if not isinstance(names, list):
        return dict(stored)
    out = {key: (served or {})[key] for key in names if key in (served or {})}
    out.update((key, value) for key, value in stored.items() if key != SHARED_KEY)
    return out


def store_rows(rows):
    """Stored forms for whole rows, each non-served one beside its served row."""
    served = {(r['city_key'], r['checkpoint']): r['report'] for r in rows if r['scope'] == 'served'}
    return [dict(r, report=r['report'] if r['scope'] == 'served'
                 else stored_report(r['report'], served.get((r['city_key'], r['checkpoint']))))
            for r in rows]


if __name__ == '__main__':
    import sys
    json.dump(store_rows(json.load(sys.stdin)), sys.stdout)
