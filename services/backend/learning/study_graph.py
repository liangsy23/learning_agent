"""An edge can carry practice evidence only from questions explicitly linked to it."""
import time

from sqlalchemy import select

from .advice_policy import settings
from .learning_intent import enabled
from .study_progress import course_map, progress, restricted
from .workspace_schema import activities


def unify_labels(graph):
    """Read old graphs with the same aliases. Never renumber a saved edge or rewrite evidence."""
    from .study_skills import concept_key, readable_edge
    nodes = {}
    for edge in graph["edges"]:
        for label in (edge["start"], edge["end"]):
            key = concept_key(label)
            preferred = nodes.setdefault(key, label)
            if ("等于" in preferred and "=" in label) or ("单位" in preferred and len(label) < len(preferred)):
                nodes[key] = label
    normalized = []
    for e in graph["edges"]:
        start, label, end = readable_edge(nodes[concept_key(e["start"])], e["relation"], nodes[concept_key(e["end"])])
        normalized.append({**e, "start": start, "end": end, "relation": label})
    graph["edges"] = normalized
    if graph.get("focus"):
        graph["focus"] = nodes.get(concept_key(graph["focus"]), graph["focus"])


def components(edges):
    """Use literal endpoint equality only. A common quote does not imply a link."""
    groups = []
    for edge in edges:
        pair = {edge["start"], edge["end"]}
        retained = []
        for group in groups:
            if group & pair:
                pair.update(group)
            else:
                retained.append(group)
        groups = [*retained, pair]
    return [sorted(part) for part in groups]


def neighbours(edges):
    """Offer follow-on relations without inventing a new causal arrow."""
    result = []
    for i, edge in enumerate(edges):
        a, b = edge["start"], edge["end"]
        nearby = []
        for n, other in enumerate(edges):
            if n == i:
                continue
            x, y = other["start"], other["end"]
            if x == b:
                rank, title, node = 0, "接着看", y
            elif y == a:
                rank, title, node = 1, "往前看", x
            elif x == a:
                rank, title, node = 2, "同一起点", y
            elif y == b:
                rank, title, node = 3, "同一结果", x
            else:
                continue
            if node in (a, b):
                node = other["relation"]
            nearby.append((rank, n, title, node))
        result.append([dict(index=n, title=t, node=s) for _, n, t, s in sorted(nearby)[:3]])
    return result


def evidence(db, owner, *, course=None, scope=None, graphs=None):
    now = int(time.time())
    if not enabled("STUDY_GRAPH_PROGRESS") or restricted(db, owner, now):
        return []
    catalog = course_map(db, owner, now, settings(db, owner).timezone)
    facts = progress(db, owner, now, catalog, course=course, scope=scope, graphs=graphs)
    return [f for f in facts["latest"] if not f["pending"] and f["flag"] != "disputed"]


def annotate(db, owner, views):
    """One bounded lookup for all graphs on this page, no quiz keys or reasons."""
    maps = {v["id"]: v for v in views if v["kind"] == "graph"
            and not v["source"].get("unavailable") and not v["source"].get("changed")}
    if not maps:
        return
    for view in maps.values():
        unify_labels(view["product"])
        view["edge_links"] = neighbours(view["product"]["edges"])
    facts = evidence(db, owner, graphs=list(maps))
    for fact in sorted(facts, key=lambda x: x["at"]):
        group = fact["group"]
        if len(group) != 3 or group[1] not in maps:
            continue
        _, key, idx = group
        graph = maps[key]
        if type(idx) is not int or not 0 <= idx < len(graph["product"]["edges"]):
            continue
        label = {"guess": "上次是猜的", "hint": "上次看过提示"}.get(fact["flag"])
        status = graph.setdefault("edge_progress", {"labels": {}})
        status["labels"][str(idx)] = label or ("上次答对" if fact["correct"] else "上次答错")
        if label or not fact["correct"]:
            status["suggested"] = idx


def practice_context(db, owner, source):
    """Help the author choose an initial relation. A page match alone never marks an edge."""
    asset = source.get("asset_id")
    if not asset or not source.get("page"):
        return []
    facts = evidence(db, owner, scope={"asset_id": asset}, course=source.get("course_id"))
    ids = [f["id"] for f in facts if f["flag"] in ("guess", "hint") or not f["correct"]]
    if not ids:
        return []
    a = activities.c
    q = select(a.product["question"].as_string()).where(
        a.owner == owner, a.id.in_(ids), a.source["asset_id"].as_string() == asset,
        a.source["page"].as_integer() == source["page"]
    ).order_by(a.answered_at.desc()).limit(3)
    return [s[:280] for s in db.scalars(q) if s]
