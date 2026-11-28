import json
import shutil
import sqlite3
import subprocess
import uuid
from datetime import datetime, timedelta
from pathlib import Path

REPO_URL = "https://github.com/buildcores/buildcores-open-db.git"
REPO_DIR = Path("buildcores-open-db")
DB_PATH = Path("pc_picker.db")
BACKUP_DIR = Path("backups")
UPDATE_INTERVAL_DAYS = 30

CATEGORY_MAP = {
    "CPU": "CPU",
    "Motherboard": "Motherboard",
    "RAM": "RAM",
    "VideoCard": "GPU",
    "GPU": "GPU",
    "PCCase": "Case",
    "PowerSupply": "PSU",
    "Storage": "Storage",
    "CPUCooler": "Cooler",
}


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS parts (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                manufacturer TEXT,
                specs_json TEXT NOT NULL,
                is_custom INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS builds (
                name TEXT PRIMARY KEY,
                data_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                specs_json TEXT NOT NULL,
                paid REAL DEFAULT 0.0,
                condition TEXT DEFAULT 'Used',
                notes TEXT DEFAULT '',
                in_use TEXT DEFAULT ''
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cat ON parts(category)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_name ON parts(name)")
    seed_generic_parts()


def backup_db() -> str:
    BACKUP_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = BACKUP_DIR / f"pc_picker_backup_{stamp}.db"
    shutil.copy2(DB_PATH, dest)
    return str(dest)


def needs_monthly_update() -> bool:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'last_sync'").fetchone()
    if not row:
        return True
    last_sync = datetime.fromisoformat(row[0])
    return datetime.now() - last_sync >= timedelta(days=UPDATE_INTERVAL_DAYS)


def sync_opendb(status_callback=None) -> tuple[bool, str]:
    try:
        if status_callback:
            status_callback("Syncing with buildcores-open-db...")

        if REPO_DIR.exists():
            subprocess.run(["git", "-C", str(REPO_DIR), "pull", "--ff-only"], check=True, capture_output=True)
        else:
            subprocess.run(["git", "clone", "--depth", "1", REPO_URL, str(REPO_DIR)], check=True, capture_output=True)

        open_db_root = REPO_DIR / "open-db"
        if not open_db_root.exists():
            return False, "open-db directory not found in repository."

        records = []
        for folder in open_db_root.iterdir():
            if not folder.is_dir() or folder.name not in CATEGORY_MAP:
                continue
            category = CATEGORY_MAP[folder.name]
            for json_file in folder.glob("*.json"):
                try:
                    data = json.loads(json_file.read_text(encoding="utf-8"))
                    part_id = data.get("opendb_id") or json_file.stem
                    meta = data.get("metadata", {})
                    name = meta.get("name") or data.get("name") or json_file.stem
                    manufacturer = meta.get("manufacturer", "")
                    records.append((part_id, category, name, manufacturer, json.dumps(data)))
                except (json.JSONDecodeError, OSError):
                    continue

        with sqlite3.connect(DB_PATH) as conn:
            conn.executemany("""
                INSERT INTO parts (id, category, name, manufacturer, specs_json, is_custom)
                VALUES (?, ?, ?, ?, ?, 0)
                ON CONFLICT(id) DO UPDATE SET
                    category=excluded.category,
                    name=excluded.name,
                    manufacturer=excluded.manufacturer,
                    specs_json=excluded.specs_json
                WHERE is_custom = 0
            """, records)
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('last_sync', ?)",
                (datetime.now().isoformat(),),
            )

        msg = f"Synced {len(records):,} parts ({datetime.now().strftime('%Y-%m-%d')})"
        if status_callback:
            status_callback(msg)
        return True, msg
    except Exception as exc:
        err = f"Sync failed: {exc}"
        if status_callback:
            status_callback(err)
        return False, err


def search_parts(category: str, query: str = "", limit: int = 50):
    tokens = [t.strip() for t in query.split() if t.strip()]
    where_clauses = ["category = ?"]
    params = [category]

    for tok in tokens:
        where_clauses.append("(name LIKE ? OR manufacturer LIKE ? OR specs_json LIKE ?)")
        like = f"%{tok}%"
        params.extend([like, like, like])

    where_sql = " AND ".join(where_clauses)
    order_params = []
    if tokens:
        order_sql = "is_custom DESC, CASE WHEN name LIKE ? THEN 0 ELSE 1 END, name ASC"
        order_params.append(f"%{tokens[0]}%")
    else:
        order_sql = "is_custom DESC, name ASC"

    sql = f"""
        SELECT id, name, specs_json, is_custom FROM parts
        WHERE {where_sql}
        ORDER BY {order_sql}
        LIMIT ?
    """
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(sql, params + order_params + [limit]).fetchall()
    return [(r[0], r[1], json.loads(r[2]), bool(r[3])) for r in rows]


def add_custom_part(category: str, name: str, specs: dict) -> tuple[str, str, dict]:
    part_id = f"custom_{uuid.uuid4().hex[:8]}"
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO parts (id, category, name, manufacturer, specs_json, is_custom)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (part_id, category, name, specs.get("manufacturer", "Custom"), json.dumps(specs)),
        )
    return part_id, name, specs


# --- Builds ---
def list_builds() -> list[str]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT name FROM builds ORDER BY updated_at DESC").fetchall()
    return [r[0] for r in rows]


def list_builds_detailed() -> list[tuple[str, dict, str]]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT name, data_json, updated_at FROM builds ORDER BY updated_at DESC").fetchall()
    out = []
    for name, raw, updated in rows:
        data = json.loads(raw)
        if isinstance(data, list):
            data = {"rows": data}
        out.append((name, data, updated))
    return out


def save_build(name: str, data: dict):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO builds (name, data_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                data_json=excluded.data_json,
                updated_at=excluded.updated_at
            """,
            (name, json.dumps(data), datetime.now().isoformat()),
        )


def load_build(name: str):
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT data_json FROM builds WHERE name = ?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def delete_build(name: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM builds WHERE name = ?", (name,))


# --- Spare Parts Inventory ("My Bin") ---
def add_inventory_item(category: str, name: str, specs: dict, paid: float, condition: str, notes: str) -> str:
    item_id = f"inv_{uuid.uuid4().hex[:8]}"
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO inventory (id, category, name, specs_json, paid, condition, notes, in_use)
            VALUES (?, ?, ?, ?, ?, ?, ?, '')
            """,
            (item_id, category, name, json.dumps(specs or {}), paid, condition, notes),
        )
    return item_id


def list_inventory(category: str | None = None, query: str = "") -> list[dict]:
    tokens = [t.strip() for t in query.split() if t.strip()]
    where_clauses = ["1=1"]
    params = []

    if category:
        where_clauses.append("category = ?")
        params.append(category)

    for tok in tokens:
        where_clauses.append("(name LIKE ? OR notes LIKE ? OR specs_json LIKE ?)")
        like = f"%{tok}%"
        params.extend([like, like, like])

    sql = f"""
        SELECT id, category, name, specs_json, paid, condition, notes, in_use
        FROM inventory
        WHERE {" AND ".join(where_clauses)}
        ORDER BY in_use ASC, category ASC, name ASC
    """
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {
            "id": r[0], "category": r[1], "name": r[2],
            "specs": json.loads(r[3]), "paid": r[4],
            "condition": r[5], "notes": r[6], "in_use": r[7],
        }
        for r in rows
    ]


def set_inventory_in_use(item_id: str, build_name: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("UPDATE inventory SET in_use = ? WHERE id = ?", (build_name, item_id))


def delete_inventory_item(item_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM inventory WHERE id = ?", (item_id,))


GENERIC_PARTS = [
    # Cases by motherboard size
    ("generic_case_itx", "Case", "Generic - Mini-ITX Case", {"supported_motherboard_form_factors": ["Mini-ITX"]}),
    ("generic_case_matx", "Case", "Generic - Micro-ATX Case", {"supported_motherboard_form_factors": ["Mini-ITX", "Micro-ATX"]}),
    ("generic_case_atx", "Case", "Generic - ATX Case", {"supported_motherboard_form_factors": ["Mini-ITX", "Micro-ATX", "ATX"]}),
    ("generic_case_eatx", "Case", "Generic - E-ATX Case", {"supported_motherboard_form_factors": ["Mini-ITX", "Micro-ATX", "ATX", "E-ATX"]}),

    # Coolers by socket
    ("generic_cooler_am5", "Cooler", "Generic - AM5 Cooler", {"cpu_sockets": ["AM5"]}),
    ("generic_cooler_am4", "Cooler", "Generic - AM4 Cooler", {"cpu_sockets": ["AM4"]}),
    ("generic_cooler_am4_am5", "Cooler", "Generic - AM4 / AM5 Cooler", {"cpu_sockets": ["AM4", "AM5"]}),
    ("generic_cooler_lga1851", "Cooler", "Generic - LGA 1851 Cooler", {"cpu_sockets": ["LGA1851"]}),
    ("generic_cooler_lga1700", "Cooler", "Generic - LGA 1700 Cooler", {"cpu_sockets": ["LGA1700"]}),
    ("generic_cooler_lga1200_115x", "Cooler", "Generic - LGA 1200 / 115x Cooler", {"cpu_sockets": ["LGA1200", "LGA1151", "LGA1150", "LGA1155"]}),
    ("generic_cooler_lga2011", "Cooler", "Generic - LGA 2011 / 2011-3 Cooler", {"cpu_sockets": ["LGA2011", "LGA2011-3"]}),
    ("generic_cooler_universal", "Cooler", "Generic - Universal Multi-Socket Cooler", {
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),

    # Generic AIO Liquid Coolers by radiator size
    ("generic_aio_120", "Cooler", "Generic - 120mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 120,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),
    ("generic_aio_140", "Cooler", "Generic - 140mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 140,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),
    ("generic_aio_240", "Cooler", "Generic - 240mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 240,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),
    ("generic_aio_280", "Cooler", "Generic - 280mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 280,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),
    ("generic_aio_360", "Cooler", "Generic - 360mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 360,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),
    ("generic_aio_420", "Cooler", "Generic - 420mm AIO Liquid Cooler", {
        "water_cooled": True, "radiator_size": 420,
        "cpu_sockets": ["AM4", "AM5", "LGA1851", "LGA1700", "LGA1200", "LGA1151", "LGA1150", "LGA1155", "LGA2011", "LGA2011-3"]
    }),

    # Storage types
    ("generic_storage_m2_nvme", "Storage", "Generic - M.2 NVMe SSD", {"form_factor": "M.2-2280", "interface": "M.2 PCIe NVMe", "type": "SSD"}),
    ("generic_storage_m2_sata", "Storage", "Generic - M.2 SATA SSD", {"form_factor": "M.2-2280", "interface": "M.2 SATA", "type": "SSD"}),
    ("generic_storage_25_ssd", "Storage", "Generic - 2.5\" SATA SSD", {"form_factor": "2.5\"", "interface": "SATA 6.0 Gb/s", "type": "SSD"}),
    ("generic_storage_25_hdd", "Storage", "Generic - 2.5\" SATA HDD", {"form_factor": "2.5\"", "interface": "SATA 6.0 Gb/s", "type": "HDD"}),
    ("generic_storage_35_hdd", "Storage", "Generic - 3.5\" SATA HDD", {"form_factor": "3.5\"", "interface": "SATA 6.0 Gb/s", "type": "HDD"}),
]


def seed_generic_parts():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executemany(
            """
            INSERT OR IGNORE INTO parts (id, category, name, manufacturer, specs_json, is_custom)
            VALUES (?, ?, ?, 'Generic', ?, 1)
            """,
            [(pid, cat, name, json.dumps(specs)) for pid, cat, name, specs in GENERIC_PARTS],
        )
