import argparse
import ctypes
import json
import os
import re
import time
from pathlib import Path
import requests

# ================= CONFIGURATION =================
INPUT_DIR = Path(r"F:\LLM\NWN_Trans\module_unpacked")
OUTPUT_DIR = Path(r"F:\LLM\NWN_Trans\module_translated")
CACHE_FILE = Path(r"F:\LLM\NWN_Trans\translation_cache_fr.json")
GLOSSARY_FILE = Path(r"F:\LLM\NWN_Trans\dnd35_glossary_fr.json")

LLAMA_URL = "http://127.0.0.1:8080/v1/chat/completions"
MODEL_NAME = "Qwen4-35B-A3B-Uncensored"
BATCH_SIZE = 4

OVERWRITE_ENGLISH_SLOT = False

GFF_SUFFIXES = (
    ".dlg.json", ".jrl.json", ".uti.json", ".utc.json", ".utp.json",
    ".utd.json", ".ute.json", ".utm.json", ".uts.json", ".utt.json",
    ".utw.json", ".are.json", ".git.json", ".ifo.json"
)

SKIP_GFF_KEYS = {
    "Comment", "TemplateResRef", "Tag", "ResRef", "VarName",
    "ScriptHeartbeat", "ScriptOnNotice", "ScriptSpellAt", "ScriptAttacked",
    "ScriptDamaged", "ScriptDisturbed", "ScriptEndRound", "ScriptConversation",
    "ScriptDialogue", "ScriptSpawn", "ScriptRested", "ScriptDeath",
    "ScriptUserDefine", "ScriptOnBlocked", "OnEnter", "OnExit", "OnHeartbeat",
    "OnUserDefined", "OnOpen", "OnClosed", "OnDamaged", "OnDeath",
    "OnDisarm", "OnFailToOpen", "OnLock", "OnTrapTriggered", "OnUnlock",
    "OnUsed", "OnClick", "Active", "TextAppearsWhen"
}

NWSCRIPT_TEXT_FUNCS = (
    "SpeakString", "ActionSpeakString", "SendMessageToPC",
    "SendMessageToAllDMs", "FloatingTextStringOnCreature",
    "SetName", "SetDescription", "SetCustomToken", "SpeakOneLinerConversation",
)

SKIP_EXACT_LOWER = {
    "****", "bad strref", "deleted", "reserved", "padding", "placeholder",
    "unused", "none", "null", "true", "false", "default"
}
INTERNAL_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_.-]+$")
DICE_ONLY_PATTERN = re.compile(r"^[\d\s+\-*/dDxX().,:%]+$")

# Built-in D&D 3.5e Spell Compendium / PRC8 overrides (merged with dnd35_glossary_fr.json)
BUILTIN_DND35_OVERRIDES = {
    "Aid": "Aide",
    "Mass Aid": "Aide de groupe",
    "Harm": "Mise à mal",
    "Mass Harm": "Mise à mal de groupe",
    "Heal": "Guérison",
    "Mass Heal": "Guérison de groupe",
    "Vigor": "Vigueur",
    "Lesser Vigor": "Vigueur inférieure",
    "Mass Lesser Vigor": "Vigueur inférieure de groupe",
    "Greater Vigor": "Vigueur supérieure",
    "Vigorous Circle": "Cercle de vigueur",
    "Favored Enemy: Oozes": "Ennemi juré : Vases",
    "Favored Enemy: Plants": "Ennemi juré : Plantes",
    "Hated Enemy: Oozes": "Ennemi juré : Vases",
    "Hated Enemy: Plants": "Ennemi juré : Plantes",
}

SYSTEM_PROMPT = """You are an expert French video game translator specializing in Dungeons & Dragons 3.5e (Forgotten Realms / Neverwinter Nights / Player Resource Consortium).
Translate the user's English Neverwinter Nights / PRC8 strings into natural, idiomatic French suitable for heroic fantasy RPGs ("vous" for formal/strangers, "tu" for close allies, monsters, or insults).

STRICT RULES:
1. NEVER translate, modify, lowercase, or remove anything inside <...> brackets: <CUSTOM0>, <FirstName>, <LastName>, <FullName>, <Boy/Girl>, <Brother/Sister>, <Lad/Lass>, <Lord/Lady>, <Master/Mistress>, <Sir/Madam>, <he/she>, <him/her>, <his/hers>, <StartAction>, <StartHighlight>, <StartCheck>, <Start>, <cXXX>...</c>.
2. Translate EVERY word, rule, and noun completely—never drop nouns or truncate clauses.
3. Preserve all line breaks (\\n) and formatting exactly.
4. Use official French D&D 3.5e / Neverwinter Nights stat-block headers and terms:
   - Type of Feat: -> Type de don :
   - Prerequisite: / Prerequisites: -> Condition : / Conditions :
   - Specifics: -> Fonctionnement :
   - Use: -> Utilisation :
   - Level: -> Niveau : (inside spell Level lines only, map class abbreviations: Sor/Wiz -> Ens/Mag, Brd -> Barde, Clr -> Prêtre, Drd -> Druide, Pal -> Paladin, Rgr -> Rôdeur; translate normal words like "pal" in dialogue by context)
   - Caster Level: -> Niveau de lanceur de sorts :
   - Innate Level: -> Niveau inné :
   - School: -> École : (Figment -> Chimère, Glamer -> Hallucination, Phantasm -> Fantasme, Shadow -> Ombre)
   - Descriptor: -> Registre :
   - Components: -> Composantes :
   - Casting Time: -> Temps d'incantation :
   - Range: -> Portée :
   - Area of Effect: / Target: -> Zone d'effet : / Cible :
   - Duration: -> Durée :
   - Save: / Saving Throw: -> Jet de sauvegarde :
   - Spell Resistance: -> Résistance à la magie :
   - Base Attack Bonus: -> Bonus de base à l'attaque :
   - Hit Die: -> Dé de vie :
   - Skill Points: -> Points de compétence :
   - Class Features: -> Aptitudes de classe :
   - Epic -> épique, Favored Enemy / Hated Enemy -> Ennemi juré, Oozes -> Vases.
   - Forgotten Realms -> Royaumes Oubliés, Neverwinter -> Padhiver, Waterdeep -> Eauprofonde, Armor Class -> Classe d'armure, Feat -> Don, Spell -> Sort, Psionics -> Psioniques.
5. Respect any "Relevant D&D 3.5e French terms" supplied in the user prompt when they fit the context.
6. Return ONLY a valid JSON object mapping each string ID ("0", "1", ...) to its French translation. No markdown fences or commentary."""

TAG_PATTERN = re.compile(r"<[^>]+>")
SUFFIX_NUM_PATTERN = re.compile(r"^(.+?)\s*(\(\d+\))$")

# Safely handles string literals containing semicolons or parentheses without over-matching
FUNC_CALL_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(fn) for fn in NWSCRIPT_TEXT_FUNCS) + r")\s*\("
    r'((?:[^"();{}]|"(?:\\.|[^"\\])*")*?)\)\s*;',
    re.DOTALL,
)
STRING_LITERAL_PATTERN = re.compile(r'"((?:\\.|[^"\\])*)"')

BAD_FRENCH_PATTERNS = [
    re.compile(r"(?:^|\s)(le|la|les|des|du|ces|mon|ma|mes|ton|ta|tes|son|sa|ses)\s+(ne|n')\b", re.IGNORECASE),
    re.compile(r"\b(?!vous\b|nous\b)([a-zA-ZÀ-ÿ]{4,})\s+\1\b", re.IGNORECASE),
]

def normalize_french(text: str) -> str:
    if not isinstance(text, str):
        return text
    text = re.sub(r"\bÉpicique(s?)\b", r"Épique\1", text)
    text = re.sub(r"\bépicique(s?)\b", r"épique\1", text)
    text = re.sub(r"\bLimaces\b", "Vases", text)
    text = re.sub(r"\blimaces\b", "vases", text)
    return text

def load_glossary() -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    merged: dict[str, str] = {}
    if GLOSSARY_FILE.exists():
        merged.update(json.loads(GLOSSARY_FILE.read_text(encoding="utf-8")))
    merged.update(BUILTIN_DND35_OVERRIDES)

    sorted_terms = dict(sorted(merged.items(), key=lambda kv: len(kv[0]), reverse=True))
    lower_lookup = {k.lower(): (k, v) for k, v in sorted_terms.items()}
    return sorted_terms, lower_lookup

def lookup_exact_title(text: str, lower_lookup: dict[str, tuple[str, str]]) -> str | None:
    stripped = text.strip()
    if "\n" in stripped or TAG_PATTERN.search(stripped):
        return None

    suffix = ""
    base = stripped
    m = SUFFIX_NUM_PATTERN.match(stripped)
    if m:
        base, suffix = m.group(1).strip(), f" {m.group(2)}"

    hit = lower_lookup.get(base.lower())
    if hit:
        return f"{hit[1]}{suffix}"

    if base.lower().startswith("mass "):
        inner = base[5:].strip()
        inner_hit = lower_lookup.get(inner.lower())
        if inner_hit:
            return f"{inner_hit[1]} de groupe{suffix}"

    return None

def find_batch_glossary_hints(batch_items: list[tuple[str, str]], lower_lookup: dict[str, tuple[str, str]]) -> str:
    combined_lower = " \n ".join(txt.lower() for txt, _ in batch_items)
    found: list[str] = []
    seen_en: set[str] = set()

    for low_en, (orig_en, fr_term) in lower_lookup.items():
        if len(low_en) < 4 or low_en in seen_en:
            continue
        if low_en in combined_lower:
            if re.search(r"\b" + re.escape(low_en) + r"\b", combined_lower):
                found.append(f"{orig_en} -> {fr_term}")
                seen_en.add(low_en)
                if len(found) >= 15:
                    break

    return " | ".join(found)

def load_cache() -> dict:
    if CACHE_FILE.exists():
        raw_cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return {k: normalize_french(v) for k, v in raw_cache.items()}
    return {}

def save_cache(cache: dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

def extract_tags(text: str) -> list[str]:
    return TAG_PATTERN.findall(text)

def extract_first_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw).strip()
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("No JSON object found in model response")
    obj, _ = json.JSONDecoder().raw_decode(cleaned, start)
    if not isinstance(obj, dict):
        raise ValueError("Decoded JSON is not an object")
    return obj

def needs_translation(text: str) -> bool:
    if not text or not text.strip():
        return False
    without_tags = TAG_PATTERN.sub("", text).strip()
    if not without_tags or not any(ch.isalpha() for ch in without_tags):
        return False
    low = without_tags.lower()
    if low in SKIP_EXACT_LOWER:
        return False
    if DICE_ONLY_PATTERN.match(without_tags):
        return False
    if " " not in without_tags and ("_" in without_tags or without_tags.isupper()):
        if INTERNAL_ID_PATTERN.match(without_tags):
            return False
    return True

def is_valid_translation(en: str, fr: str) -> bool:
    if not isinstance(fr, str) or not fr.strip():
        return False
    if extract_tags(en) != extract_tags(fr):
        return False
    for pat in BAD_FRENCH_PATTERNS:
        if pat.search(fr):
            return False
    if len(en) > 45 and len(fr) < len(en) * 0.45:
        return False
    return True

def call_llm(user_content: str, max_tokens: int = 4096) -> str:
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.0,
        "max_tokens": max_tokens,
    }
    resp = requests.post(LLAMA_URL, json=payload, timeout=300)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()

def translate_single_fallback(english_text: str, cache: dict, lower_lookup: dict[str, tuple[str, str]]) -> str:
    hints = find_batch_glossary_hints([(english_text, "")], lower_lookup)
    hint_line = f"Relevant D&D 3.5e French terms: {hints}\n" if hints else ""
    prompt = f"{hint_line}Translate this JSON object:\n{json.dumps({'0': english_text}, ensure_ascii=False)}"

    last_err = "unknown"
    for _ in range(3):
        try:
            raw = call_llm(prompt, max_tokens=2048)
            parsed = extract_first_json(raw)
            candidate = normalize_french(parsed.get("0", ""))
            if is_valid_translation(english_text, candidate):
                cache[english_text] = candidate
                return candidate
            last_err = f"validation failed on: {candidate[:80]!r}"
        except Exception as exc:
            last_err = str(exc)
    preview = english_text[:60].replace("\n", " ")
    print(f"  [!] Kept English fallback after 3 retries ({last_err}): {preview}...", flush=True)
    cache[english_text] = english_text
    return english_text

def translate_batch(batch_items: list[tuple[str, str]], cache: dict, lower_lookup: dict[str, tuple[str, str]]) -> None:
    numbered_input = {str(i): text for i, (text, _) in enumerate(batch_items)}
    contexts = " | ".join(f"{i}:{ctx}" for i, (_, ctx) in enumerate(batch_items))
    hints = find_batch_glossary_hints(batch_items, lower_lookup)
    hint_line = f"Relevant D&D 3.5e French terms: {hints}\n" if hints else ""
    user_prompt = f"Contexts: {contexts}\n{hint_line}Translate this JSON object:\n{json.dumps(numbered_input, ensure_ascii=False)}"

    try:
        raw = call_llm(user_prompt, max_tokens=4096)
        parsed = extract_first_json(raw)
    except Exception as exc:
        print(f"  [!] Batch JSON error ({exc}), falling back per item...", flush=True)
        for text, _ in batch_items:
            translate_single_fallback(text, cache, lower_lookup)
        return

    for i, (orig_text, _) in enumerate(batch_items):
        candidate = normalize_french(parsed.get(str(i), ""))
        if is_valid_translation(orig_text, candidate):
            cache[orig_text] = candidate
        else:
            translate_single_fallback(orig_text, cache, lower_lookup)

# ================= COLLECTORS & APPLIERS =================
def collect_gff(node, ctx: str, queue: dict[str, str]) -> None:
    if isinstance(node, dict):
        if node.get("type") == "cexolocstring" and isinstance(node.get("value"), dict):
            val = node["value"]
            for lang_id, label in (("0", ctx), ("1", f"{ctx} (Female PC)")):
                txt = val.get(lang_id)
                if isinstance(txt, str) and needs_translation(txt) and txt not in queue:
                    queue[txt] = label
            return
        for k, v in node.items():
            if k not in SKIP_GFF_KEYS:
                collect_gff(v, f"{ctx}>{k}", queue)
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            collect_gff(item, f"{ctx}[{idx}]", queue)

def apply_gff(node, cache: dict) -> None:
    if isinstance(node, dict):
        if node.get("type") == "cexolocstring" and isinstance(node.get("value"), dict):
            val = node["value"]
            if isinstance(val.get("0"), str) and needs_translation(val["0"]):
                fr_male = cache.get(val["0"], val["0"])
                val["2"] = fr_male
                if OVERWRITE_ENGLISH_SLOT:
                    val["0"] = fr_male
            if isinstance(val.get("1"), str) and needs_translation(val["1"]):
                fr_female = cache.get(val["1"], val["1"])
                val["3"] = fr_female
                if OVERWRITE_ENGLISH_SLOT:
                    val["1"] = fr_female
            return
        for k, v in node.items():
            if k not in SKIP_GFF_KEYS:
                apply_gff(v, cache)
    elif isinstance(node, list):
        for item in node:
            apply_gff(item, cache)

def collect_tlk(data, name: str, queue: dict[str, str]) -> None:
    entries = data.get("entries") if isinstance(data, dict) else data
    if isinstance(entries, list):
        for idx, entry in enumerate(entries):
            if isinstance(entry, dict) and isinstance(entry.get("text"), str):
                txt = entry["text"]
                if needs_translation(txt) and txt not in queue:
                    queue[txt] = f"{name}#{entry.get('id', idx)}"

def apply_tlk(data, cache: dict) -> None:
    entries = data.get("entries") if isinstance(data, dict) else data
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("text"), str):
                txt = entry["text"]
                if needs_translation(txt):
                    entry["text"] = cache.get(txt, txt)

def collect_nss(source: str, name: str, queue: dict[str, str]) -> None:
    for m in FUNC_CALL_PATTERN.finditer(source):
        fn, args = m.group(1), m.group(2)
        for sm in STRING_LITERAL_PATTERN.finditer(args):
            unescaped = sm.group(1).replace(r'\"', '"')
            if needs_translation(unescaped) and unescaped not in queue:
                queue[unescaped] = f"{name}:{fn}()"

def apply_nss(source: str, cache: dict) -> tuple[str, bool]:
    changed = False
    def repl_call(m: re.Match) -> str:
        nonlocal changed
        fn, args = m.group(1), m.group(2)
        def repl_str(sm: re.Match) -> str:
            nonlocal changed
            unescaped = sm.group(1).replace(r'\"', '"')
            if needs_translation(unescaped) and unescaped in cache:
                tr = cache[unescaped]
                if tr != unescaped:
                    changed = True
                safe = re.sub(r'(?<!\\)"', r'\"', tr)
                return f'"{safe}"'
            return sm.group(0)
        return f"{fn}({STRING_LITERAL_PATTERN.sub(repl_str, args)});"
    return FUNC_CALL_PATTERN.sub(repl_call, source), changed

def set_keep_awake(enable: bool) -> None:
    if os.name != "nt":
        return
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if enable else ES_CONTINUOUS
    ctypes.windll.kernel32.SetThreadExecutionState(flags)

def main() -> None:
    parser = argparse.ArgumentParser(description="Translate NWN modules and TLKs to French.")
    parser.add_argument(
        "--use-glossary",
        action="store_true",
        help="Auto-replace exact standalone D&D glossary titles (recommended for PRC8/TLK rulebooks, off by default for story modules).",
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Skip LLM calls completely and apply only existing cache/glossary translations (instant rebuild).",
    )
    args = parser.parse_args()

    set_keep_awake(True)
    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        sorted_terms, lower_lookup = load_glossary()
        print(
            f"Loaded {len(sorted_terms)} D&D 3.5e EN->FR glossary terms "
            f"(exact-title replacement: {'ON' if args.use_glossary else 'OFF'}).",
            flush=True,
        )

        cache = load_cache()
        all_files = sorted(p for p in INPUT_DIR.rglob("*") if p.is_file())

        unique_to_translate: dict[str, str] = {}
        for fp in all_files:
            low = fp.name.lower()
            if low.endswith(".tlk.json"):
                collect_tlk(json.loads(fp.read_text(encoding="utf-8")), fp.name, unique_to_translate)
            elif low.endswith(GFF_SUFFIXES):
                collect_gff(json.loads(fp.read_text(encoding="utf-8")), fp.name, unique_to_translate)
            elif low.endswith(".nss"):
                collect_nss(fp.read_text(encoding="cp1252", errors="replace"), fp.name, unique_to_translate)

        exact_hits = 0
        if args.use_glossary:
            for txt in unique_to_translate:
                exact_fr = lookup_exact_title(txt, lower_lookup)
                if exact_fr:
                    if cache.get(txt) != exact_fr:
                        cache[txt] = exact_fr
                    exact_hits += 1
        save_cache(cache)

        pending = [
            (txt, ctx) for txt, ctx in unique_to_translate.items()
            if txt not in cache or not is_valid_translation(txt, cache[txt])
        ]
        print(
            f"Total unique strings: {len(unique_to_translate)} | Glossary exact-matched: {exact_hits} | "
            f"Already cached: {len(unique_to_translate) - len(pending)} | Remaining for LLM: {len(pending)}",
            flush=True,
        )

        if args.cache_only:
            print("Cache-only mode active: skipping LLM calls.", flush=True)
        else:
            t0 = time.time()
            for start in range(0, len(pending), BATCH_SIZE):
                chunk = pending[start:start + BATCH_SIZE]
                translate_batch(chunk, cache, lower_lookup)
                save_cache(cache)
                done = min(start + BATCH_SIZE, len(pending))
                elapsed = time.time() - t0
                rate = done / elapsed if elapsed > 0 else 0
                eta_min = ((len(pending) - done) / rate / 60) if rate > 0 else 0
                print(f"  Translated {done}/{len(pending)} unique strings ({rate:.2f} str/s, ETA ~{eta_min:.1f} min)", flush=True)

        modified_scripts: list[str] = []
        for fp in all_files:
            rel = fp.relative_to(INPUT_DIR)
            out_fp = OUTPUT_DIR / rel
            out_fp.parent.mkdir(parents=True, exist_ok=True)
            low = fp.name.lower()

            if low.endswith(".tlk.json"):
                data = json.loads(fp.read_text(encoding="utf-8"))
                apply_tlk(data, cache)
                out_fp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            elif low.endswith(GFF_SUFFIXES):
                data = json.loads(fp.read_text(encoding="utf-8"))
                apply_gff(data, cache)
                out_fp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            elif low.endswith(".nss"):
                new_src, changed = apply_nss(fp.read_text(encoding="cp1252", errors="replace"), cache)
                out_fp.write_text(new_src, encoding="cp1252", errors="replace")
                if changed:
                    modified_scripts.append(str(out_fp))

        if modified_scripts:
            (OUTPUT_DIR / "scripts_to_recompile.txt").write_text("\n".join(modified_scripts), encoding="utf-8")
        elif (OUTPUT_DIR / "scripts_to_recompile.txt").exists():
            (OUTPUT_DIR / "scripts_to_recompile.txt").unlink()

        print("\nAll files written! Ready for: .\\nwn_pipeline.ps1 -Step Repack", flush=True)
    finally:
        set_keep_awake(False)

if __name__ == "__main__":
    main()
