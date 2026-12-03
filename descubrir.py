"""Descubrir: turn Modrinth and CurseForge results into one list. No GTK here."""
from datetime import datetime, timezone

TAGS = {"optimization": "Optimización", "utility": "Utilidad", "decoration": "Decoración",
        "technology": "Tecnología", "adventure": "Aventura", "magic": "Magia", "library": "Biblioteca",
        "worldgen": "Mundo", "storage": "Almacenaje", "mobs": "Criaturas", "equipment": "Equipo",
        "food": "Comida", "game-mechanics": "Mecánicas", "transportation": "Transporte"}
ORDERS = (("relevance", "Relevancia"), ("downloads", "Descargas"), ("updated", "Actualizados"), ("newest", "Nuevos"))
CATEGORIES = (("mod", "Mods"), ("modpack", "Modpacks"), ("shader", "Shaders"), ("resourcepack", "Texturas"))


def from_modrinth(hit):
    tags = [TAGS[c] for c in hit.get("categories", []) if c in TAGS][:3]
    return {"source": "modrinth", "id": hit["project_id"], "title": hit["title"],
            "summary": hit.get("description", ""), "tags": tags, "icon": hit.get("icon_url") or "",
            "slug": hit.get("slug", ""), "type": hit.get("project_type", "mod"),
            "author": hit.get("author", ""), "downloads": hit.get("downloads", 0)}


def from_curseforge(mod):
    return {"source": "curseforge", "id": mod["id"], "title": mod["name"], "summary": mod["summary"],
            "tags": [], "icon": "", "url": mod["url"], "author": mod["author"], "downloads": mod["downloads"]}


def interleave(*lists):
    """First of each list, then the second of each, and so on."""
    out = []
    for group in zip(*[l + [None] * (max(map(len, lists)) - len(l)) for l in lists]) if lists else []:
        out.extend(item for item in group if item is not None)
    return out


def age_seconds(iso, now=None):
    """Seconds since an ISO-8601 date such as Modrinth's «2026-11-20T10:00:00Z»; None if it does not parse."""
    try:
        when = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return ((now or datetime.now(timezone.utc)) - when).total_seconds()
