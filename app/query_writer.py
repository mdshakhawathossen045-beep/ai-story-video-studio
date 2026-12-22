"""
Smart visual search-query writer for stock video sites.

- Works offline (no API key)
- Spanish + English narration → short English Mixkit-friendly queries
- Honors explicit `query:` lines in the script
- Optional LLM polish if OPENAI_API_KEY or XAI_API_KEY is set
"""

from __future__ import annotations

import os
import re
from typing import Any


# Historical subjects must win over generic words such as "writing" or "travel".
# This prevents modern-office concepts from hijacking a period documentary scene.
HISTORICAL_CONCEPT_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(atlantis|lost city of atlantis)\b", re.I), "underwater golden Atlantis city grand palace blue ocean"),
    (re.compile(r"\b(pyramid|pyramids|sphinx|pharaoh|ancient egypt|egyptian)\b", re.I), "ancient Egypt pyramids pharaohs"),
    (re.compile(r"\b(nile)\b", re.I), "ancient Nile river boats fertile banks"),
    (re.compile(r"\b(roman|rome|colosseum|caesar)\b", re.I), "ancient Roman city architecture"),
    (re.compile(r"\b(greek|greece|athens|sparta)\b", re.I), "ancient Greek city architecture"),
    (re.compile(r"\b(medieval|middle ages|knight|castle|kingdom)\b", re.I), "medieval castle village historical setting"),
    (re.compile(r"\b(ancient|antiquity|civilization|empire|dynasty|archaeolog)\b", re.I), "ancient historical civilization archaeological setting"),
]

# Scene-specific mystery shots: favor evidence, objects and changing visual beats.
MYSTERY_SCENE_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(abandoned house|empty house|old house|forgotten house)\b", re.I),
     "abandoned old house exterior cinematic fog night"),
    (re.compile(r"\b(locked|lock|key|door|entrance|keyhole)\b", re.I),
     "rusty locked door close up keyhole dramatic light"),
    (re.compile(r"\b(light|glow|lamp|window)\b", re.I),
     "mysterious glowing window isolated house at night"),
    (re.compile(r"\b(footprints|footsteps|tracks)\b", re.I),
     "fresh footprints wet ground cinematic close up"),
    (re.compile(r"\b(storm|lightning|thunder|midnight)\b", re.I),
     "stormy night lightning fog abandoned village"),
    (re.compile(r"\b(shadow|silhouette|figure)\b", re.I),
     "distant anonymous silhouette in doorway fog"),
    (re.compile(r"\b(lighthouse|sea|ocean|waves)\b", re.I),
     "lighthouse beam sweeping stormy ocean night"),
]

# High-value Spanish / English concept → stock search terms
CONCEPT_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(inteligencia artificial|artificial intelligence|\bai\b|chatgpt|gpt)\b", re.I), "technology artificial intelligence"),
    (re.compile(r"\b(dinero|money|cash|dolares|dólares|ganancias|ingresos|riqueza)\b", re.I), "money cash"),
    (re.compile(r"\b(negocio|business|empresa|startup|emprend)\b", re.I), "business office"),
    (re.compile(r"\b(laptop|portatil|portátil|computadora|ordenador|computer|pc)\b", re.I), "laptop computer"),
    (re.compile(r"\b(oficina|office|escritorio|desk|trabajo remoto|home office)\b", re.I), "office desk"),
    (re.compile(r"\b(ciudad|city|skyline|rascacielos|metropolis|metrópolis)\b", re.I), "city skyline"),
    (re.compile(r"\b(noche|night|nocturn)\b", re.I), "night city"),
    (re.compile(r"\b(amanecer|sunrise|alba)\b", re.I), "sunrise"),
    (re.compile(r"\b(atardecer|sunset|ocaso)\b", re.I), "sunset"),
    (re.compile(r"\b(montana|montaña|mountain|hills)\b", re.I), "mountain landscape"),
    (re.compile(r"\b(mar|ocean|océano|playa|beach|olas|waves)\b", re.I), "ocean waves"),
    (re.compile(r"\b(naturaleza|nature|bosque|forest|arbol|árbol)\b", re.I), "nature forest"),
    (re.compile(r"\b(persona|people|hombre|mujer|man|woman|gente)\b", re.I), "people working"),
    (re.compile(r"\b(escribir|writing|escribiendo|typing|teclado)\b", re.I), "typing keyboard"),
    (re.compile(r"\b(telefono|teléfono|phone|smartphone|movil|móvil)\b", re.I), "smartphone"),
    (re.compile(r"\b(exito|éxito|success|victoria|logro)\b", re.I), "success celebration"),
    (re.compile(r"\b(futuro|future|futurista|hologram)\b", re.I), "futuristic technology"),
    (re.compile(r"\b(codigo|código|programming|coding|programacion|programación|software)\b", re.I), "programming code"),
    (re.compile(r"\b(redes sociales|social media|instagram|tiktok|youtube)\b", re.I), "social media phone"),
    (re.compile(r"\b(estudiant|student|escuela|school|universidad|university|examen)\b", re.I), "student studying"),
    (re.compile(r"\b(familia|family|padres|hijos|kids|children)\b", re.I), "happy family"),
    (re.compile(r"\b(viaje|travel)\b", re.I), "caravan camel desert trade route"),
    (re.compile(r"\b(cafe|café|coffee)\b", re.I), "coffee laptop"),
    (re.compile(r"\b(lluvia|rain|storm)\b", re.I), "rain window"),
    (re.compile(r"\b(fuego|fire|llama)\b", re.I), "fire flames"),
    (re.compile(r"\b(espacio|space|galaxy|universo|universe)\b", re.I), "space galaxy"),
    (re.compile(r"\b(datos|data|grafico|gráfico|analytics|estadistic)\b", re.I), "data analytics"),
    (re.compile(r"\b(reunion|reunión|meeting|zoom|videollamada)\b", re.I), "business meeting"),
    (re.compile(r"\b(ebook|libro|book|producto digital|digital product)\b", re.I), "books desk"),
    (re.compile(r"\b(freelance|freelancer|cliente|client)\b", re.I), "freelancer laptop"),
]

# Word-level ES → EN for leftover tokens
WORD_MAP = {
    "ciudad": "city", "noche": "night", "dia": "day", "día": "day",
    "hombre": "man", "mujer": "woman", "persona": "person", "gente": "people",
    "dinero": "money", "trabajo": "work", "casa": "home", "oficina": "office",
    "laptop": "laptop", "computadora": "computer", "telefono": "phone",
    "teléfono": "phone", "exito": "success", "éxito": "success",
    "futuro": "future", "tecnologia": "technology", "tecnología": "technology",
    "negocio": "business", "empresa": "business", "naturaleza": "nature",
    "montana": "mountain", "montaña": "mountain", "mar": "ocean",
    "playa": "beach", "sol": "sun", "luna": "moon", "cielo": "sky",
    "calle": "street", "coche": "car", "auto": "car", "viaje": "travel",
    "familia": "family", "amor": "love", "felicidad": "happiness",
    "triste": "sad", "rapido": "fast", "rápido": "fast", "lento": "slow",
    "grande": "big", "pequeno": "small", "pequeño": "small",
    "escribir": "writing", "leer": "reading", "correr": "running",
    "caminar": "walking", "pensar": "thinking", "crear": "creating",
    "aprender": "learning", "ensenar": "teaching", "enseñar": "teaching",
    "ganar": "winning", "vender": "selling", "comprar": "buying",
    "crecimiento": "growth", "libertad": "freedom", "sueno": "dream",
    "sueño": "dream", "meta": "goal", "objetivo": "goal",
    "inteligencia": "intelligence", "artificial": "artificial",
    "digital": "digital", "online": "online", "internet": "internet",
    "contenido": "content", "video": "video", "camara": "camera",
    "cámara": "camera", "luz": "light", "oscuro": "dark",
    "amanecer": "sunrise", "atardecer": "sunset", "bosque": "forest",
    "agua": "water", "fuego": "fire", "tierra": "earth", "aire": "air",
}

STOP = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "this", "that",
    "it", "its", "we", "you", "they", "he", "she", "i", "my", "your", "our",
    "not", "no", "so", "if", "then", "can", "will", "just", "like", "have",
    "has", "had", "do", "does", "did", "very", "more", "most", "also", "el",
    "la", "los", "las", "un", "una", "y", "o", "de", "del", "en", "con", "por",
    "para", "que", "es", "son", "se", "al", "lo", "su", "sus", "mi", "tu",
    "como", "más", "mas", "muy", "una", "unos", "unas", "este", "esta",
    "estos", "estas", "pero", "porque", "cuando", "donde", "quién", "quien",
    "hay", "ser", "estar", "todo", "todos", "cada", "sin", "sobre", "entre",
    "scene", "clip", "part", "query",
}


def _explicit_query(scene_text: str) -> str | None:
    m = re.search(r"(?im)^\s*query\s*:\s*(.+)$", scene_text)
    if m:
        return m.group(1).strip()
    return None


def _first_visual_line(scene_text: str) -> str:
    lines = [ln.strip() for ln in scene_text.strip().splitlines() if ln.strip()]
    if not lines:
        return scene_text.strip()
    first = re.sub(r"(?i)^(scene|clip|part)\s*\d+\s*[:.\-]\s*", "", lines[0])
    # If first line is only a short visual header, prefer it
    return first or lines[0]


def _atlantis_scene_query(scene_text: str) -> str:
    """Keep every Atlantis shot underwater and tied to the legendary city."""
    text = (scene_text or "").lower()
    if re.search(r"\b(palace|palaces)\b", text):
        return "underwater golden Atlantis palace exterior blue ocean"
    if re.search(r"\b(towers?|buildings?)\b", text):
        return "underwater golden Atlantis city towers architecture"
    if re.search(r"\b(streets?|roads?)\b", text):
        return "underwater golden Atlantis city streets wide view"
    if re.search(r"\b(sunlight|sunbeam|sunbeams|sun)\b", text):
        return "sunlit underwater golden Atlantis palace city blue water"
    if re.search(r"\b(waves?|water|ocean|bubbles)\b", text):
        return "underwater golden Atlantis city blue water floating particles"
    return "underwater golden Atlantis lost city wide view"


def write_visual_query(scene_text: str, max_words: int = 5) -> str:
    """
    Convert a scene (ES or EN) into a short English stock-video query.
    """
    explicit = _explicit_query(scene_text)
    if explicit:
        return explicit

    text = scene_text.strip()
    header = _first_visual_line(text)

    # Mystery stories get concrete evidence/object/location shots, not generic filler.
    mystery_hits = [query for pattern, query in MYSTERY_SCENE_MAP if pattern.search(text)]
    if mystery_hits:
        return mystery_hits[0]

    # Atlantis scenes need different visual searches, not one repeated city query.
    if re.search(r"\batlantis\b", text, re.I):
        return _atlantis_scene_query(text)

    # Historical subject detection takes priority over generic modern concepts.
    # Use only matches present in this scene, keeping the image tied to its narration.
    historical = [
        query for pattern, query in HISTORICAL_CONCEPT_MAP
        if pattern.search(text) or pattern.search(header)
    ]
    if historical:
        return " ".join(dict.fromkeys(" ".join(historical[:2]).split()))[:180]

    # Concept hits on full scene (stronger signal)
    concepts: list[str] = []
    for pattern, query in CONCEPT_MAP:
        if pattern.search(text) or pattern.search(header):
            concepts.append(query)
    if concepts:
        # Deduplicate words while keeping order
        words: list[str] = []
        seen: set[str] = set()
        for c in concepts[:2]:
            for w in c.split():
                if w.lower() not in seen:
                    seen.add(w.lower())
                    words.append(w)
        return " ".join(words[:max_words])

    # Token map from header + body
    tokens = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]+", header + " " + text[:200])
    mapped: list[str] = []
    seen2: set[str] = set()
    for tok in tokens:
        low = tok.lower()
        if low in STOP or len(low) < 3:
            continue
        eng = WORD_MAP.get(low, tok if tok.isascii() else None)
        if not eng:
            continue
        for w in eng.split():
            if w.lower() not in seen2 and w.lower() not in STOP:
                seen2.add(w.lower())
                mapped.append(w.lower())
        if len(mapped) >= max_words:
            break

    if mapped:
        return " ".join(mapped[:max_words])

    # Last resort
    return "nature landscape"


def _underwater_city_query(scene_text: str) -> str:
    """Create scene-specific searches while retaining an established setting."""
    text = (scene_text or "").lower()
    if any(w in text for w in ("light", "glow", "glowing", "illuminat", "shimmer", "mysterious")):
        return "underwater glowing light ancient ruins"
    if any(w in text for w in ("fish", "creature", "swim", "marine")):
        return "underwater fish swimming ancient ruins"
    if any(w in text for w in ("palace", "palaces")):
        return "underwater palace ancient city"
    if any(w in text for w in ("tower", "building", "city")):
        return "underwater ancient city towers"
    return "underwater lost city ruins blue ocean"


def enrich_scenes_with_queries(
    scenes: list[dict[str, Any]],
    use_llm: bool = False,
) -> list[dict[str, Any]]:
    """Attach smart `search_query` (and keep original if any)."""
    out: list[dict[str, Any]] = []
    # A subject mentioned only once in the script must still govern every
    # scene. Otherwise early Atlantis scenes get generic ocean/beach footage.
    full_script = " ".join(str(s.get("text") or s.get("narration") or "") for s in scenes)
    is_atlantis_story = bool(re.search(r"\batlantis\b", full_script, re.I))
    underwater_city_story = (
        any(w in full_script.lower() for w in ("underwater", "undersea", "beneath the ocean", "deep blue ocean"))
        and any(w in full_script.lower() for w in ("city", "palace", "towers", "civilization"))
    )
    for s in scenes:
        row = dict(s)
        original = row.get("search_query")
        if is_atlantis_story:
            row["is_atlantis"] = True
            smart = _atlantis_scene_query(row.get("text", ""))
        elif underwater_city_story:
            row["is_underwater_city"] = True
            smart = _underwater_city_query(row.get("text", ""))
        else:
            smart = write_visual_query(row.get("text", ""))
        row["search_query_original"] = original
        # AI Director scenes already contain a scene-specific visual/query.
        # Do not replace that semantic plan with broad keyword heuristics.
        if is_atlantis_story:
            # Keep the Atlantis subject lock even when an AI visual plan exists.
            row["search_query"] = smart
        elif row.get("visual") or row.get("ai"):
            row["search_query"] = str(original or row.get("visual") or smart).strip()
        else:
            row["search_query"] = smart
        out.append(row)

    if use_llm:
        out = _llm_polish_queries(out)
    return out


def _llm_polish_queries(scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Optional: polish queries via OpenAI-compatible API.
    Never required — silent fallback on failure.
    """
    api_key = (
        os.getenv("XAI_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or ""
    ).strip()
    if not api_key:
        return scenes

    base = os.getenv("OPENAI_BASE_URL") or os.getenv("XAI_BASE_URL")
    if os.getenv("XAI_API_KEY") and not os.getenv("OPENAI_BASE_URL"):
        base = "https://api.x.ai/v1"
    if not base:
        base = "https://api.openai.com/v1"

    model = os.getenv("LLM_MODEL") or (
        "grok-2-latest" if "x.ai" in base else "gpt-4o-mini"
    )

    lines = []
    for s in scenes:
        preview = s.get("text", "").replace("\n", " ")[:180]
        lines.append(f"{s['index']}. {preview}")
    prompt = (
        "For each numbered narration scene, output ONE short English stock-video "
        "search query (2-5 concrete visual words). No explanations.\n"
        "Format exactly:\n1: query here\n2: query here\n\nScenes:\n"
        + "\n".join(lines)
    )

    try:
        import requests

        resp = requests.post(
            f"{base.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You write stock footage search queries only.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.3,
            },
            timeout=45,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        mapping: dict[int, str] = {}
        for m in re.finditer(r"(?m)^\s*(\d+)\s*[:.\-]\s*(.+)$", content):
            mapping[int(m.group(1))] = m.group(2).strip().strip('"')
        for s in scenes:
            if s["index"] in mapping and mapping[s["index"]]:
                s["search_query_llm"] = mapping[s["index"]]
                s["search_query"] = mapping[s["index"]]
    except Exception:
        # Keep heuristic queries
        pass
    return scenes
