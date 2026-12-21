import sqlite3

DB_PATH = "inventory.db"


def setup_database(path: str = DB_PATH) -> str:
    conn = sqlite3.connect(path)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS inventory (
            item        TEXT PRIMARY KEY,
            stock       INTEGER NOT NULL,
            unit_price  REAL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS vendors (
            name     TEXT PRIMARY KEY,
            trusted  INTEGER DEFAULT 1,
            notes    TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS processed_invoices (
            invoice_number TEXT PRIMARY KEY,
            processed_at   TEXT NOT NULL,
            status         TEXT NOT NULL
        )
    """)

    c.executemany(
        "INSERT OR REPLACE INTO inventory VALUES (?, ?, ?)",
        [
            ("WidgetA", 15, 250.00),
            ("WidgetB", 10, 500.00),
            ("GadgetX",  5, 750.00),
            ("FakeItem",  0, 1000.00),
        ],
    )

    c.executemany(
        "INSERT OR REPLACE INTO vendors VALUES (?, ?, ?)",
        [
            ("Widgets Inc.",              1, None),
            ("Gadgets Co.",               1, None),
            ("MegaWidgets Corp",          1, None),
            ("Precision Parts Ltd.",      1, None),
            ("Summit Manufacturing Co.",  1, None),
            ("QuickShip Distributers",    1, None),
            ("Atlas Industrial Supply",   1, None),
            ("TechParts International",   1, None),
            ("Reliable Components Inc.",  1, None),
            ("NoProd Industries",         0, "Unknown vendor — items not in inventory"),
            ("Fraudster LLC",             0, "Known fraudulent vendor"),
        ],
    )

    conn.commit()
    conn.close()
    return path


if __name__ == "__main__":
    p = setup_database()
    print(f"Database ready: {p}")
