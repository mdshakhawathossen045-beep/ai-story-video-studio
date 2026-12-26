"""General-purpose scene direction for documentary and narrative video images.

The director derives the visual world from each script. It must never assume a
single subject, location, era, or genre.
"""
from __future__ import annotations

import re
from typing import Any


_HISTORICAL = re.compile(
    r"\b(prehistoric|stone age|ancient|antiquity|medieval|middle ages|"
    r"renaissance|victorian|roman empire|ancient rome|ancient greece|"
    r"ancient egypt|pharaoh|dynasty|century|bc|bce|ad|ce|historical|"
    r"archaeolog(?:y|ical|ist)|civilization|empire|kingdom|samurai|"
    r"viking|ottoman|mughal|byzantine|aztec|maya|inca)\b",
    re.I,
)
_MODERN = re.compile(
    r"\b(modern|today|present day|contemporary|current|smartphone|"
    r"laptop|electric car|skyscraper|social media|modern kitchen|"
    r"modern technology)\b",
    re.I,
)
_FUTURE = re.compile(
    r"\b(future|futuristic|sci[- ]?fi|space age|year 2\d{3}|"
    r"advanced technology|hologram|robotics)\b",
    re.I,
)
_SLEEP = re.compile(r"\b(sleeping story|bedtime|sleep|gentle|peaceful|dream)\b", re.I)
_MYSTERY = re.compile(r"\b(mystery|mysterious|unknown|unsolved|secret|hidden|shadow|enigma)\b", re.I)
_DOCUMENTARY = re.compile(r"\b(documentary|research|evidence|discovered|archaeological|study|historian)\b", re.I)


def _scene_text(scene: dict[str, Any]) -> str:
    return str(scene.get("narration") or scene.get("text") or "").strip()


def _scene_visual_anchor(text: str) -> str:
    """Choose the most specific physical subject described by this narration beat."""
    value = (text or "").lower()

    # Alexandria library scenes need distinct, narration-matched subjects.
    if re.search(r"\b(alexandria|great library|library of alexandria)\b", value) and re.search(r"\b(library|knowledge|scrolls?|scholars?)\b", value):
        if re.search(r"\b(scrolls?|papyrus|manuscripts?)\b", value):
            return (
                "PRIMARY SUBJECT: close-up of ancient Egyptian papyrus scrolls stored in "
                "wooden library shelves inside the Great Library of Alexandria, a scholar's "
                "hands carefully unrolling a manuscript, warm oil-lamp light, period-accurate "
                "Hellenistic setting; no maps, modern books or printed paper."
            )
        if re.search(r"\b(scholar|travel|travelled|traveled|journey|miles)\b", value):
            return (
                "PRIMARY SUBJECT: ancient Greek and Egyptian scholars arriving at the "
                "harbor district of Alexandria and walking toward the Great Library, "
                "period-accurate Hellenistic clothing and architecture, lively but believable "
                "documentary reconstruction; no maps or modern objects."
            )
        return (
            "PRIMARY SUBJECT: the Great Library of Alexandria in its Hellenistic-era "
            "setting, monumental stone colonnade and scholarly courtyard with papyrus "
            "scrolls visible through the open library entrance; historically grounded "
            "architecture, no map imagery or modern books."
        )

    if re.search(r"\b(faded into history|knowledge was lost|lost knowledge|disappeared|vanished)\b", value):
        return (
            "PRIMARY SUBJECT: a quiet, evocative interior of an ancient library after "
            "its decline, empty wooden scroll shelves, a few scattered papyrus fragments "
            "and dust illuminated by a narrow shaft of light; visual metaphor for lost "
            "knowledge, not a map, atlas or unrelated parchment illustration."
        )

    # Mystery scenes must depict the exact clue/action, not repeat a generic house.
    if re.search(r"\b(abandoned|forgotten|old) house\b", value):
        return (
            "PRIMARY SUBJECT: a distinctive isolated old timber-and-stone house at the edge "
            "of a deserted village at blue hour, wet uneven path leading toward it, one "
            "upper window faintly glowing, layered foreground branches and atmospheric fog. "
            "Wide cinematic establishing composition with strong visual depth; no snow unless "
            "the narration explicitly mentions snow."
        )
    if re.search(r"\b(window|glow|light|midnight)\b", value):
        return (
            "PRIMARY SUBJECT: a tight cinematic view of one old house window glowing warmly "
            "against a deep blue-black night, rain beads on aged glass, subtle curtain movement "
            "and surrounding darkness. The lit window is the unmistakable focal point; do not "
            "show a generic house-wide establishing shot."
        )
    if re.search(r"\b(locked|lock|keyhole|door|doors)\b", value):
        return (
            "PRIMARY SUBJECT: an extreme close-up of a weathered locked front door, aged iron "
            "lock and keyhole sharply visible, peeling paint and tactile wood grain, a narrow "
            "shaft of moonlight across the lock. Make the lock the clear focal point, not an "
            "empty corridor or unrelated exterior."
        )
    if re.search(r"\b(footprints|footsteps|footprint)\b", value):
        return (
            "PRIMARY SUBJECT: fresh distinct footprints pressed into damp soil directly "
            "outside an old locked front door, viewed from a low ground-level angle with "
            "sharp foreground detail and the door softly visible behind. The direction of "
            "the prints must be visually readable; no people or extra tracks."
        )
    if re.search(r"\b(knocks|knocked|knocking)\b", value):
        return (
            "PRIMARY SUBJECT: close-up of the old wooden door from outside as a subtle "
            "vibration disturbs dust near its iron fittings, with suspenseful side lighting "
            "and tactile detail; do not invent a visible ghost or attacker."
        )
    if re.search(r"\b(traveler|traveller|curious|stepped closer|approached)\b", value):
        return (
            "PRIMARY SUBJECT: a lone traveler seen from behind at a distance, standing on "
            "a wet village path and cautiously approaching the isolated old house, coat "
            "moving slightly in the wind, glowing window ahead. No visible face; the house "
            "and traveler's direction of attention must both read clearly."
        )

    # A question about the person buried in a tomb needs burial evidence,
    # not another exterior doorway or a generic desert establishing shot.
    if re.search(r"\b(who had been buried|buried there|burial chamber|sarcophagus|burial)\b", value):
        return (
            "PRIMARY SUBJECT: the interior of an ancient burial chamber, with a sealed "
            "stone sarcophagus, carefully arranged burial objects and distinctive "
            "carved burial markers as archaeological evidence. Frame the sarcophagus "
            "and evidence clearly; no exposed human remains, no idol or worship scene, "
            "and no empty doorway as the main subject."
        )

    # Inscriptions are a separate discovery and must not disappear behind gold props.
    if re.search(r"\b(inscriptions?|hieroglyphs?|engraved symbols?|carved writing)\b", value):
        return (
            "PRIMARY SUBJECT: an extreme close-up of mysterious ancient inscriptions "
            "carved into a weathered stone wall or tablet, with angled light revealing "
            "the grooves and a researcher carefully examining the marks. Keep a few "
            "gold artifacts softly visible in the background as secondary evidence; "
            "the inscription itself must dominate the frame; this is an evidence close-up, not a doorway or corridor."
        )

    if re.search(r"\b(untouched|undisturbed|sealed for centuries|for thousands of years)\b", value):
        return (
            "PRIMARY SUBJECT: a preserved group of ancient objects still in their "
            "original undisturbed arrangement beneath a thin layer of desert dust, "
            "inside a sealed archaeological chamber. Show the age and untouched "
            "condition through fine dust, intact pottery and carefully preserved "
            "gold objects; no modern display cases."
        )

    if re.search(r"\b(artifacts?|treasure|golden|jewels?)\b", value):
        return (
            "PRIMARY SUBJECT: a richly detailed close-up of genuine ancient gold "
            "artifacts, jewelry and engraved objects being carefully examined; "
            "the recovered objects fill the frame, not a doorway or corridor."
        )

    if re.search(r"\b(uncover(?:ed|ing)?|excavat(?:e|ed|ing)|dig(?:ging)?|brush(?:ing)?|archaeologists?|explorers?)\b", value):
        return (
            "PRIMARY SUBJECT: active archaeological excavation in progress, with "
            "one or two archaeologists seen from behind at a distance, or only their hands "
            "carefully brushing sand from a buried tomb and lifting stone fragments. "
            "Show excavation tools, disturbed soil layers and purposeful hand movement; "
            "keep faces out of view and make the discovery itself the focal point."
        )

    if re.search(r"\b(hidden|concealed|secret entrance|buried beneath|beneath the desert)\b", value):
        return (
            "PRIMARY SUBJECT: a high-angle cinematic view of a small ancient stone "
            "tomb almost concealed beneath sweeping desert dunes and partly buried beneath wind-shaped sand, with only part of "
            "its structure visible through the sand. Emphasize how the landscape hides "
            "the structure; do not use a close-up empty doorway."
        )

    if re.search(r"\b(tomb|desert sands?)\b", value):
        return (
            "PRIMARY SUBJECT: a wide cinematic desert landscape with an ancient stone "
            "tomb partly buried beneath wind-shaped sand dunes; show the scale of the "
            "desert and the buried structure, not an empty close-up doorway."
        )

    if re.search(r"\b(secret|forgotten|mystery)\b", value):
        return (
            "PRIMARY SUBJECT: a compelling archaeological evidence arrangement of an "
            "ancient map, weathered scroll, carved tablet and recovered objects under "
            "focused expedition lighting; make the evidence the clear focal point."
        )
    return ""

def _joined(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(x) for x in value if str(x).strip())
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in value.items() if str(v).strip())
    return str(value or "").strip()


def _era_lock(scene: dict[str, Any], story: str) -> tuple[str, str]:
    era = str(scene.get("era") or "").strip().lower()
    period = str(
        scene.get("historical_period") or scene.get("time_period") or scene.get("period") or ""
    ).strip()
    if era not in {"", "unknown", "unspecified", "none", "n/a"}:
        if era in {"historical", "history"}:
            label = period or "historical"
            return label, (
                f"Use period-accurate clothing, tools, transport, architecture, materials "
                f"and lighting for {label}. Exclude modern objects unless explicitly required."
            )
        if era == "modern":
            return "modern", "Use present-day locations, clothing, tools, vehicles and technology appropriate to the exact scene."
        if era in {"future", "futuristic"}:
            return "futuristic", "Use coherent futuristic technology and architecture; do not drift into present-day scenes."
        if era == "fantasy":
            return "fantasy", "Keep the fantasy world internally consistent and do not add real historical claims."
        return era, f"Respect the explicitly specified era/time period: {era}."
    if period and period.lower() not in {"unknown", "unspecified", "none", "n/a"}:
        if _HISTORICAL.search(period):
            return period, f"Use period-accurate clothing, tools, transport, architecture and materials for {period}."
        return period, f"Respect the explicitly specified time period: {period}."
    if _FUTURE.search(story):
        return "futuristic", "Use coherent futuristic technology and architecture; do not drift into present-day scenes."
    if _HISTORICAL.search(story):
        return "historical", "Use period-accurate clothing, tools, transport, architecture, materials and lighting. Exclude modern objects unless explicitly required by the scene."
    if _MODERN.search(story):
        return "modern", "Use present-day locations, clothing, tools, vehicles and technology appropriate to the exact scene."
    return "unspecified", "Do not invent a specific historical era. Follow only the time period and setting supported by the script."

def _genre_direction(style: str, story: str) -> str:
    value = (style or "").strip().lower().replace("_", "-")
    if value in {"sleeping-story", "sleeping story", "bedtime"} or _SLEEP.search(story):
        return "SLEEPING STORY STYLE: calm, soothing, gentle visual rhythm, soft natural light, peaceful compositions, no sudden horror imagery or aggressive contrast."
    if value in {"mystery", "noir", "horror"} or _MYSTERY.search(story):
        return "MYSTERY STYLE: cinematic suspense, selective reveals, atmospheric shadows, intriguing details and controlled tension; do not add supernatural elements unless the script says so."
    if value in {"history", "historical"} or _HISTORICAL.search(story):
        return "HISTORY STYLE: documentary-grade historical reconstruction, period accuracy, maps, artifacts, architecture and daily-life details that support the narration."
    if value in {"facts", "fact", "educational"}:
        return "FACTS STYLE: clear visual explanations, concrete evidence, close-up details, scientific or historical context when relevant, editorial documentary framing."
    if value in {"documentary", "news"} or _DOCUMENTARY.search(story):
        return "DOCUMENTARY STYLE: credible observational imagery, real-world detail, evidence-led visual storytelling, restrained cinematic treatment."
    return "CINEMATIC STORY STYLE: vivid, story-specific compositions with strong visual progression and consistent visual identity."


def _opening_hook_direction(scene: dict[str, Any], current: str, visual_anchor: str) -> str:
    """Make the first frame a truthful visual hook without inventing story events."""
    index = int(scene.get("index") or 1)
    if index != 1:
        return ""
    text = (current or "").lower()
    if re.search(r"\b(discovered|uncovered|found|revealed|opened|entered|emerged)\b", text):
        focus = "the exact discovery or reveal named in the narration"
    elif re.search(r"\b(tomb|treasure|artifact|sarcophagus|inscription|scroll|manuscript|key|letter|photograph)\b", text):
        focus = "the specific object or evidence named in the narration"
    elif re.search(r"\b(city|harbor|port|palace|castle|temple|library|mountain|ocean|desert|village)\b", text):
        focus = "the specific place named in the narration"
    else:
        focus = "the most visually distinctive real subject explicitly supported by the narration"
    return (
        "OPENING HOOK — FIRST FRAME: this is the opening image and must stop the scroll "
        "immediately. Build one unforgettable, premium cinematic reveal around " + focus + ". "
        "Use a bold readable silhouette, striking but believable light, rich foreground-to-background "
        "depth, and a clear focal subject visible at phone-screen size. Compose with immediate "
        "visual impact and a question-provoking sense of scale or detail, while remaining historically "
        "and factually grounded. Do not use a generic landscape, empty room, generic establishing "
        "shot, title card, collage, or unrelated spectacle. Do not add events, danger, people, "
        "symbols or objects absent from the script. The image must make the viewer want to know "
        "what happens next. "
    )


def build_scene_image_prompt(
    scene: dict[str, Any],
    scenes: list[dict[str, Any]],
    style: str = "cinematic",
) -> str:
    """Build a topic-agnostic, scene-specific image prompt with story continuity."""
    story_parts = [_scene_text(item) for item in scenes]
    story = " ".join(story_parts)
    current = _scene_text(scene)
    era, era_instruction = _era_lock(scene, story)

    explicit_visual = _joined(scene.get("visual"))
    location = _joined(scene.get("location"))
    characters = _joined(scene.get("characters"))
    objects = _joined(scene.get("objects"))
    actions = _joined(scene.get("actions"))
    camera = _joined(scene.get("camera_notes"))

    details = [
        item for item in (explicit_visual, location, characters, objects, actions, current)
        if item
    ]
    exact_moment = "; ".join(details) or current or "a scene relevant to the story topic"

    story_context = " ".join(story_parts)
    if len(story_context) > 600:
        story_context = story_context[:597].rsplit(" ", 1)[0] + "..."

    continuity = (
        "Keep recurring people, clothing, important objects, architecture, geography, "
        "weather and color palette visually consistent across this story. Each scene "
        "must show a different, narration-specific moment rather than repeating a generic "
        "establishing shot. Use the scene's actual action and subject as the focal point. "
        "Use people only when the narration benefits from them; keep most people small, "
        "distant, turned away, or shown through partial hands and working gestures. "
        "Avoid close-up faces, portrait framing, crowds, and unnecessary human figures."
    )
    if era == "historical":
        exclusions = (
            "Exclude anachronisms: modern clothing, cars, phones, electric lights, "
            "glass skyscrapers, modern roads, contemporary signs and modern appliances, "
            "unless the script explicitly requires them."
        )
    elif era == "modern":
        exclusions = (
            "Do not turn a present-day story into an ancient, medieval or fantasy setting. "
            "Use contemporary objects and environments only when they fit the narration."
        )
    elif era == "futuristic":
        exclusions = "Do not mix unrelated historical costumes or present-day city details into the future setting."
    else:
        exclusions = "Do not add unsupported period details, unrelated locations or objects."

    shot_index = int(scene.get("index") or 1) % 6
    shot_variants = [
        "macro close-up of the most important physical clue or object, tactile real-world detail and shallow depth of field",
        "wide establishing shot with a strong sense of real location, scale and atmosphere",
        "distant rear-view or over-the-shoulder investigative viewpoint, with no visible face",
        "documentary mid-action frame capturing the exact narrated event with natural, believable movement",
        "top-down evidence composition revealing artifacts, maps, documents or environmental clues",
        "low-angle location shot with a strong foreground subject and layered natural background",
    ]
    varied_shot = shot_variants[shot_index]
    camera_instruction = f"Camera/composition guidance: {camera}. Preserve this requested composition while keeping the scene visually active." if camera else (
        f"Distinct shot direction: {varied_shot}. Change shot scale and viewpoint from neighboring scenes."
    )
    visual_quality = (
        "VISUAL STORYTELLING PRIORITY: create an immediately compelling, highly realistic frame "
        "that could pass as a frame captured by a professional real-world documentary camera. "
        "Use physically plausible but expressive cinematic lighting, rich tonal contrast, natural exposure, realistic lens depth, subtle film grain, "
        "authentic surface wear, true-to-life materials, carefully art-directed color grading, natural colors and believable atmospheric "
        "detail. Make every frame visually memorable with a strong focal subject, foreground framing, layered depth, deliberate composition and a clear emotional mood. Favor premium cinematic live-action photography over flat generic stock framing. Avoid CGI, "
        "3D render appearance, illustration, cartoon, anime, plastic skin, waxy surfaces, game "
        "graphics, artificial symmetry, oversaturated colors, impossible lighting and fantasy "
        "ornamentation. Show a specific narration-relevant action, object, clue, environment or "
        "consequence, with a clear focal point and layered depth. People may appear only when "
        "the story needs them; prefer one or two small distant figures, rear views, cropped hands "
        "or natural working gestures. Do not make faces, portraits, crowds or bodies dominate "
        "the frame; do not invent people absent from the narration. Do not use an empty doorway, "
        "generic corridor or generic wall as a substitute for the narrated subject. Only show "
        "a doorway when the narration specifically describes entering, opening or sealing it. "
        "When the narration mentions treasure, show it clearly; when it mentions a clue, show "
        "the clue in close detail; when it mentions a discovery, show the discovery moment."
    )

    visual_anchor = _scene_visual_anchor(current)
    opening_hook = _opening_hook_direction(scene, current, visual_anchor)
    prompt = (
        "Professional real-world documentary camera image. Avoid close-up faces, portrait framing, crowds. "
        "No worship imagery. "
        "Create ONE premium photorealistic live-action documentary camera frame, not a collage, "
        "not CGI and not an illustration; avoid CGI. "
        f"Video genre/style: {style or 'cinematic'}. {_genre_direction(style, story)} "
        f"Era and setting: {era}. {era_instruction} {exclusions} "
        f"{opening_hook}{visual_anchor} "
        f"Exact scene to depict: {exact_moment}. "
        f"Whole-story context for continuity: {story_context}. "
        f"{continuity} {camera_instruction} "
        f"{visual_quality} Use believable materials, natural human proportions, meaningful foreground/midground/"
        "background, realistic lighting, atmospheric depth and clear subject focus. "
        "Show the actual subject described; do not replace it with generic scenery. "
        "No text, captions, letters, logos, watermarks, decorative borders, "
        "unrelated modern skylines, or worship imagery. Do not depict maps, atlases or map-like parchment unless the narration explicitly mentions a map, atlas or mapmaking."
    )
    return re.sub(r"\s+", " ", prompt).strip()[:2048]
