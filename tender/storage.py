import json
import sqlite3
import threading
from contextlib import contextmanager


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.Lock()
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalog (id TEXT NOT NULL, batch TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(batch,id));
                CREATE TABLE IF NOT EXISTS history (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS lots (id TEXT PRIMARY KEY, updated_at TEXT NOT NULL, data TEXT NOT NULL);
            """)
            pk=[r[1] for r in db.execute("PRAGMA table_info(catalog)") if r[5]]
            if pk == ["id"]:
                db.executescript("""
                    CREATE TABLE catalog_v2 (id TEXT NOT NULL, batch TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(batch,id));
                    INSERT INTO catalog_v2 SELECT id,batch,data FROM catalog;
                    DROP TABLE catalog;
                    ALTER TABLE catalog_v2 RENAME TO catalog;
                """)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=15)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def catalog(self):
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT data FROM catalog")]

    def batches(self):
        with self.connect() as db:
            return [{"name": r[0], "count": r[1]} for r in db.execute("SELECT batch, count(*) FROM catalog GROUP BY batch ORDER BY batch")]

    def import_products(self, batch, products):
        with self.lock, self.connect() as db:
            if products and all(p.get('origin')=='browser' for p in products):
                # Each reviewed browser page updates only its own offers.
                identity=lambda p:(p.get('url'),p.get('seller'),p.get('unit'))
                keys={identity(p) for p in products}
                for key,raw in db.execute("SELECT id,data FROM catalog WHERE batch=?",(batch,)).fetchall():
                    item=json.loads(raw)
                    if item.get('origin')=='browser' and identity(item) in keys:
                        db.execute("DELETE FROM catalog WHERE batch=? AND id=?",(batch,key))
            else:
                db.execute("DELETE FROM catalog WHERE batch=?", (batch,))
            for product in products:
                db.execute("INSERT OR REPLACE INTO catalog VALUES (?,?,?)", (product["id"], batch, json.dumps(product, ensure_ascii=False)))

    def delete_batch(self, batch):
        with self.lock, self.connect() as db:
            db.execute("DELETE FROM catalog WHERE batch=?", (batch,))

    def save(self, job):
        with self.lock, self.connect() as db:
            db.execute("INSERT OR REPLACE INTO history VALUES (?,?,?)", (job["id"], job["created_at"], json.dumps(job, ensure_ascii=False)))

    def history(self):
        with self.connect() as db:
            entries = [json.loads(r[0]) for r in db.execute("SELECT data FROM history ORDER BY created_at DESC LIMIT 100")]
        return [{"id": j["id"], "created_at": j["created_at"], "request": j["request"], "count": len(j.get("products", [])), "state": j["state"]} for j in entries]

    def get(self, job_id):
        with self.connect() as db:
            row = db.execute("SELECT data FROM history WHERE id=?", (job_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def lots(self):
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT data FROM lots ORDER BY updated_at DESC")]

    def lot(self, lot_id):
        with self.connect() as db:
            row=db.execute("SELECT data FROM lots WHERE id=?",(lot_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_lot(self, lot):
        with self.lock,self.connect() as db:
            db.execute("INSERT OR REPLACE INTO lots VALUES (?,?,?)",(lot["id"],lot["updated_at"],json.dumps(lot,ensure_ascii=False)))

    def delete_lot(self,lot_id):
        with self.lock,self.connect() as db:
            db.execute("DELETE FROM lots WHERE id=?",(lot_id,))
