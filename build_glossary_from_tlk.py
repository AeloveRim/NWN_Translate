import json
import re
import subprocess
from pathlib import Path

# ================= CONFIGURATION =================
EN_TLK = Path(r"F:\LLM\dialog.tlk")
FR_TLK = Path(r"F:\LLM\dialogfr.tlk")
NWN_TLK_EXE = Path(r"F:\LLM\NWN_Trans\tools\nwn_tlk.exe")
OUT_GLOSSARY = Path(r"F:\LLM\NWN_Trans\dnd35_glossary_fr.json")

TAG_RE = re.compile(r"<[^>]+>")

def tlk_to_map(tlk_path: Path, tmp_json: Path) -> dict[int, str]:
    subprocess.run([str(NWN_TLK_EXE), "-i", str(tlk_path), "-o", str(tmp_json)], check=True)
    data = json.loads(tmp_json.read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else data
    result = {}
    for idx, entry in enumerate(entries):
        if isinstance(entry, dict) and isinstance(entry.get("text"), str):
            result[entry.get("id", idx)] = entry["text"].strip()
    return result

def is_clean_term(en: str, fr: str) -> bool:
    if not en or not fr or en == fr:
        return False
    if "\n" in en or "\n" in fr or TAG_RE.search(en) or TAG_RE.search(fr):
        return False
    # Keep short D&D term titles (1 to 6 words, no sentence-ending punctuation)
    words = en.split()
    if not (1 <= len(words) <= 6) or len(en) > 45:
        return False
    if en[-1] in ".!?:;" or not any(c.isalpha() for c in en):
        return False
    if "_" in en or en.isupper():
        return False
    return True

def main() -> None:
    tmp_en = OUT_GLOSSARY.parent / "_tmp_en_dialog.json"
    tmp_fr = OUT_GLOSSARY.parent / "_tmp_fr_dialog.json"

    print("Extracting English and French dialog.tlk...")
    en_map = tlk_to_map(EN_TLK, tmp_en)
    fr_map = tlk_to_map(FR_TLK, tmp_fr)

    glossary: dict[str, str] = {}
    for strref, en_text in en_map.items():
        fr_text = fr_map.get(strref, "")
        if is_clean_term(en_text, fr_text) and en_text not in glossary:
            glossary[en_text] = fr_text

    # Sort longest-first so multi-word terms ("Mass Aid") match before single words ("Aid")
    sorted_glossary = dict(sorted(glossary.items(), key=lambda kv: len(kv[0]), reverse=True))
    OUT_GLOSSARY.write_text(json.dumps(sorted_glossary, ensure_ascii=False, indent=2), encoding="utf-8")

    tmp_en.unlink(missing_ok=True)
    tmp_fr.unlink(missing_ok=True)
    print(f"Saved {len(sorted_glossary)} official EN->FR D&D terms to {OUT_GLOSSARY}")

if __name__ == "__main__":
    main()
