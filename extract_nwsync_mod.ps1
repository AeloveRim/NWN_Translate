import shutil
import sqlite3
import subprocess
from pathlib import Path

# ================= CONFIGURATION =================
# Point to the folder containing nwsyncmeta.sqlite3 and nwsyncdata_0.sqlite3
NWSYNC_DIR = Path(r"F:\LLM\NWN_Trans\nwsyncextract\nwsync")
MODULE_NAME = "PRC_Extracted"

NWN_USER_DIR = "F:\LLM\NWN_Trans\nwsyncextract"
MOD_OUT_DIR = NWN_USER_DIR / "modules"
HAK_OUT_DIR = NWN_USER_DIR / "hak"
TLK_OUT_DIR = NWN_USER_DIR / "tlk"

TEMP_MOD_DIR = Path(r"F:\LLM\NWN_Trans\nwsync_mod_extract")
NWN_ERF_EXE = Path(r"F:\LLM\NWN_Trans\tools\nwn_erf.exe")

# Never overwrite your pruned HAKs or French TLK
PROTECTED_FILES = {"prc8_2das.hak", "prc8_race.hak", "prc8_consortium.tlk"}

def main() -> None:
    meta_db = NWSYNC_DIR / "nwsyncmeta.sqlite3"
    if not meta_db.exists():
        raise FileNotFoundError(f"Could not find {meta_db}")

    meta_conn = sqlite3.connect(meta_db)
    cur = meta_conn.cursor()

    # Inspect tables in nwsyncmeta.sqlite3 to support all NWN:EE schema revisions
    tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    print(f"Found metadata tables: {sorted(tables)}")

    # Pick the newest manifest
    manifest_cols = [c[1] for c in cur.execute("PRAGMA table_info(manifests)")]
    order_col = "created_at" if "created_at" in manifest_cols else "rowid"
    manifest_row = cur.execute(f"SELECT id, hash FROM manifests ORDER BY {order_col} DESC LIMIT 1").fetchone()
    if not manifest_row:
        raise RuntimeError("No manifests found inside nwsyncmeta.sqlite3")

    manifest_id, manifest_hash = manifest_row
    print(f"Extracting newest manifest ID={manifest_id} ({manifest_hash})...")

    # Query manifest entries (resref + restype_id or filename, plus sha1)
    entries_cols = [c[1] for c in cur.execute("PRAGMA table_info(manifest_entries)")]
    if "filename" in entries_cols:
        rows = cur.execute("SELECT filename, sha1 FROM manifest_entries WHERE manifest_id = ?", (manifest_id,)).fetchall()
        file_list = [(fn, sha) for fn, sha in rows]
    else:
        # Join with restypes table if resref and restype are stored separately
        rows = cur.execute("""
            SELECT me.resref, rt.ext, me.sha1
            FROM manifest_entries me
            JOIN restypes rt ON me.restype = rt.id
            WHERE me.manifest_id = ?
        """, (manifest_id,)).fetchall()
        file_list = [(f"{res}.{ext.lstrip('.')}", sha) for res, ext, sha in rows]

    # Open all nwsyncdata_*.sqlite3 shards
    data_dbs = sorted(NWSYNC_DIR.glob("nwsyncdata_*.sqlite3"))
    data_conns = [sqlite3.connect(db) for db in data_dbs]

    def fetch_blob(sha1_val) -> bytes | None:
        for dconn in data_conns:
            dcur = dconn.cursor()
            # Match either hex string or raw BLOB sha1
            res = dcur.execute("SELECT data FROM res WHERE sha1 = ?", (sha1_val,)).fetchone()
            if not res and isinstance(sha1_val, str):
                res = dcur.execute("SELECT data FROM res WHERE sha1 = ?", (bytes.fromhex(sha1_val),)).fetchone()
            if not res and isinstance(sha1_val, bytes):
                res = dcur.execute("SELECT data FROM res WHERE sha1 = ?", (sha1_val.hex(),)).fetchone()
            if res:
                return res[0]
        return None

    if TEMP_MOD_DIR.exists():
        shutil.rmtree(TEMP_MOD_DIR)
    TEMP_MOD_DIR.mkdir(parents=True, exist_ok=True)
    MOD_OUT_DIR.mkdir(parents=True, exist_ok=True)
    HAK_OUT_DIR.mkdir(parents=True, exist_ok=True)
    TLK_OUT_DIR.mkdir(parents=True, exist_ok=True)

    mod_count = 0
    for filename, sha1_val in file_list:
        low = filename.lower()
        blob = fetch_blob(sha1_val)
        if blob is None:
            print(f"  [!] Missing blob for {filename}")
            continue

        if low.endswith(".hak"):
            if low not in PROTECTED_FILES:
                dest = HAK_OUT_DIR / filename
                if not dest.exists():
                    print(f"  Copying module HAK: {filename}")
                    dest.write_bytes(blob)
            else:
                print(f"  Keeping your pruned HAK: {filename}")
        elif low.endswith(".tlk"):
            if low not in PROTECTED_FILES:
                dest = TLK_OUT_DIR / filename
                if not dest.exists():
                    print(f"  Copying module TLK: {filename}")
                    dest.write_bytes(blob)
            else:
                print(f"  Keeping your French TLK: {filename}")
        else:
            (TEMP_MOD_DIR / filename).write_bytes(blob)
            mod_count += 1

    out_mod = MOD_OUT_DIR / f"{MODULE_NAME}.mod"
    if out_mod.exists():
        out_mod.unlink()

    files_to_pack = sorted(p.name for p in TEMP_MOD_DIR.iterdir() if p.is_file())
    print(f"Packing {mod_count} module resources into {out_mod}...")
    subprocess.run([str(NWN_ERF_EXE), "-c", "-f", str(out_mod), *files_to_pack], cwd=str(TEMP_MOD_DIR), check=True)
    print(f"\nDone! Launch '{MODULE_NAME}' from New Game -> Other Modules.")

if __name__ == "__main__":
    main()
