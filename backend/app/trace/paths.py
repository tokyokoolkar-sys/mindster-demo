"""Approved learning paths for the prerequisite trace.

Pure reads of the reviewed prerequisite graph. The seed loader re-exports approved_path,
so app code does not import from seeds.
"""

import sqlite3


def approved_path(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    course_id: str,
    version_id: str,
    target_concept_id: str,
    max_depth: int = 3,
) -> list[str]:
    """Returns a learning path of up to max_depth concepts that ends at the target.

    Candidates are the direct approved 'requires' prerequisites of the target that have
    a diagnostic item in this version. They are ordered simplest first: fewest approved
    'requires' ancestors, then higher edge confidence, then smaller slug. The first
    max_depth - 1 candidates are kept, and the target is appended last.
    """
    scope = (user_id, course_id, version_id)
    if max_depth < 1:
        return []

    items_rows = conn.execute(
        "SELECT DISTINCT concept_id FROM diagnostic_items WHERE user_id = ? AND course_id = ? AND source_version_id = ?",
        scope,
    ).fetchall()
    has_item = {row["concept_id"] for row in items_rows}
    if target_concept_id not in has_item:
        return []

    slugs = {
        row["id"]: row["slug"]
        for row in conn.execute(
            "SELECT id, slug FROM concepts WHERE user_id = ? AND course_id = ? AND source_version_id = ?",
            scope,
        )
    }

    # Approved 'requires' edges of this version, as concept -> [(prerequisite_id, confidence)].
    prerequisites: dict[str, list[tuple[str, float]]] = {}
    edge_rows = conn.execute(
        "SELECT from_concept_id, to_concept_id, confidence FROM prerequisite_edges "
        "WHERE user_id = ? AND course_id = ? AND source_version_id = ? "
        "AND edge_type = 'requires' AND review_status = 'approved'",
        scope,
    ).fetchall()
    for row in edge_rows:
        prerequisites.setdefault(row["to_concept_id"], []).append((row["from_concept_id"], row["confidence"]))

    def ancestor_count(concept_id: str) -> int:
        seen: set[str] = set()
        stack = [concept_id]
        while stack:
            for prerequisite_id, _ in prerequisites.get(stack.pop(), []):
                if prerequisite_id not in seen:
                    seen.add(prerequisite_id)
                    stack.append(prerequisite_id)
        return len(seen)

    candidates = [
        (prerequisite_id, confidence)
        for prerequisite_id, confidence in prerequisites.get(target_concept_id, [])
        if prerequisite_id in has_item
    ]
    candidates.sort(
        key=lambda candidate: (
            ancestor_count(candidate[0]),
            -candidate[1],
            slugs[candidate[0]],
        )
    )
    path = [prerequisite_id for prerequisite_id, _ in candidates[: max_depth - 1]]
    path.append(target_concept_id)
    return path
