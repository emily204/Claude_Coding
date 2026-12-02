"""SQLite storage. One file (data/wardrobe.db) holds all item details and image embeddings."""
import sqlite3
import threading
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL DEFAULT '',
    size TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    price REAL,
    purchase_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    thumb TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    embedding BLOB,
    model TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_images_item ON images(item_id);
"""

ITEM_FIELDS = ["name", "description", "category", "brand", "size", "color",
               "notes", "url", "price", "purchase_date"]


class DB:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    @contextmanager
    def tx(self):
        with self.lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return dict(r) if r else None

    # ---- items -------------------------------------------------------
    def create_item(self, fields):
        cols = [f for f in ITEM_FIELDS if f in fields]
        with self.tx() as c:
            cur = c.execute(
                f"INSERT INTO items ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [fields[f] for f in cols]) if cols else c.execute("INSERT INTO items DEFAULT VALUES")
            return cur.lastrowid

    def update_item(self, item_id, fields):
        cols = [f for f in ITEM_FIELDS if f in fields]
        if not cols:
            return
        with self.tx() as c:
            c.execute(
                "UPDATE items SET " + ",".join(f"{f}=?" for f in cols) +
                ", updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                [fields[f] for f in cols] + [item_id])

    def touch(self, item_id):
        with self.tx() as c:
            c.execute("UPDATE items SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (item_id,))

    def get_item(self, item_id):
        return self.one("SELECT * FROM items WHERE id=?", (item_id,))

    def list_items(self):
        return self.all("SELECT * FROM items ORDER BY updated_at DESC, id DESC")

    def delete_item(self, item_id):
        """Returns filenames of the removed images so the caller can delete the files."""
        with self.tx() as c:
            rows = c.execute("SELECT filename, thumb FROM images WHERE item_id=?", (item_id,)).fetchall()
            c.execute("DELETE FROM items WHERE id=?", (item_id,))
        return [r["filename"] for r in rows] + [r["thumb"] for r in rows]

    # ---- images ------------------------------------------------------
    def add_image(self, item_id, filename, thumb, width, height, embedding=None, model=None):
        with self.tx() as c:
            pos = c.execute("SELECT COALESCE(MAX(position)+1,0) FROM images WHERE item_id=?", (item_id,)).fetchone()[0]
            cur = c.execute(
                "INSERT INTO images (item_id,filename,thumb,width,height,position,embedding,model) VALUES (?,?,?,?,?,?,?,?)",
                (item_id, filename, thumb, width, height, pos, embedding, model))
            c.execute("UPDATE items SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (item_id,))
            return cur.lastrowid

    def images_for(self, item_id):
        return self.all("SELECT id,item_id,filename,thumb,width,height,position FROM images "
                        "WHERE item_id=? ORDER BY position, id", (item_id,))

    def all_images_meta(self):
        return self.all("SELECT id,item_id,filename,thumb,width,height,position FROM images ORDER BY item_id, position, id")

    def get_image(self, image_id):
        return self.one("SELECT id,item_id,filename,thumb,width,height,position FROM images WHERE id=?", (image_id,))

    def delete_image(self, image_id):
        img = self.get_image(image_id)
        if not img:
            return None
        with self.tx() as c:
            c.execute("DELETE FROM images WHERE id=?", (image_id,))
            c.execute("UPDATE items SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (img["item_id"],))
        return img

    def make_primary(self, image_id):
        img = self.get_image(image_id)
        if not img:
            return False
        with self.tx() as c:
            c.execute("UPDATE images SET position=position+1 WHERE item_id=?", (img["item_id"],))
            c.execute("UPDATE images SET position=0 WHERE id=?", (image_id,))
        return True

    def embeddings(self, model):
        return self.all("SELECT id,item_id,embedding FROM images WHERE embedding IS NOT NULL AND model=?", (model,))

    def images_needing_embedding(self, model):
        return self.all("SELECT id,filename FROM images WHERE embedding IS NULL OR model IS NOT ?", (model,))

    def set_embedding(self, image_id, blob, model):
        with self.tx() as c:
            c.execute("UPDATE images SET embedding=?, model=? WHERE id=?", (blob, model, image_id))
