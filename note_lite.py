import json
import sqlite3
import time
import urllib.parse
import uuid
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DB_FILE = Path(os.environ.get("NOTE_LITE_DB_PATH", BASE_DIR / "note_local.db"))
HTML_FILE = BASE_DIR / "index.html"
HOST = os.environ.get("NOTE_LITE_HOST", "127.0.0.1")
PORT = int(os.environ.get("NOTE_LITE_PORT", 8181))

def get_db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS folders (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_time INTEGER NOT NULL,
                updated_time INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                parent_id TEXT,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                created_time INTEGER NOT NULL,
                updated_time INTEGER NOT NULL,
                FOREIGN KEY (parent_id) REFERENCES folders(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS tags (
                id TEXT PRIMARY KEY,
                title TEXT UNIQUE NOT NULL
            );

            CREATE TABLE IF NOT EXISTS note_tags (
                note_id TEXT NOT NULL,
                tag_id TEXT NOT NULL,
                PRIMARY KEY (note_id, tag_id),
                FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
            );
        """)
        cur = conn.execute("SELECT COUNT(*) FROM folders")
        if cur.fetchone()[0] == 0:
            now = int(time.time() * 1000)
            folder_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO folders (id, title, created_time, updated_time) VALUES (?, ?, ?, ?)",
                (folder_id, "Общий блокнот", now, now),
            )
            conn.execute(
                """INSERT INTO notes (id, parent_id, title, body, created_time, updated_time)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    uuid.uuid4().hex,
                    folder_id,
                    "Добро пожаловать в Joplin Lite!",
                    "# Привет!\n\nЭто локальный аналог **Joplin** на Python + SQLite.\n\n- Поддержка блокнотов\n- Поддержка тегов\n- Мгновенный поиск",
                    now,
                    now,
                ),
            )


class JoplinHandler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/":
            content = HTML_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        with get_db() as conn:
            if path == "/api/folders":
                rows = conn.execute("SELECT * FROM folders ORDER BY title").fetchall()
                return self.send_json([dict(r) for r in rows])

            if path == "/api/tags":
                rows = conn.execute("SELECT * FROM tags ORDER BY title").fetchall()
                return self.send_json([dict(r) for r in rows])

            if path == "/api/notes":
                q = qs.get("q", [""])[0].strip()
                folder_id = qs.get("folder_id", [None])[0]
                tag_id = qs.get("tag_id", [None])[0]

                sql = "SELECT DISTINCT n.* FROM notes n "
                params = []
                where = []

                if tag_id:
                    sql += "JOIN note_tags nt ON n.id = nt.note_id "
                    where.append("nt.tag_id = ?")
                    params.append(tag_id)
                if folder_id:
                    where.append("n.parent_id = ?")
                    params.append(folder_id)
                if q:
                    where.append("(n.title LIKE ? OR n.body LIKE ?)")
                    params.extend([f"%{q}%", f"%{q}%"])

                if where:
                    sql += "WHERE " + " AND ".join(where)
                sql += " ORDER BY n.updated_time DESC"

                rows = conn.execute(sql, params).fetchall()
                return self.send_json([dict(r) for r in rows])

            if path.startswith("/api/notes/"):
                note_id = path.split("/")[-1]
                note = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
                if not note:
                    return self.send_json({"error": "Not found"}, 404)
                tags = conn.execute(
                    """SELECT t.title FROM tags t
                       JOIN note_tags nt ON t.id = nt.tag_id
                       WHERE nt.note_id = ?""",
                    (note_id,),
                ).fetchall()
                res = dict(note)
                res["tags"] = [t["title"] for t in tags]
                return self.send_json(res)

        self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        data = self.read_json()
        now = int(time.time() * 1000)

        with get_db() as conn:
            if self.path == "/api/folders":
                fid = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO folders (id, title, created_time, updated_time) VALUES (?, ?, ?, ?)",
                    (fid, data.get("title", "Новый блокнот"), now, now),
                )
                return self.send_json({"id": fid}, 201)

            if self.path == "/api/notes":
                nid = uuid.uuid4().hex
                conn.execute(
                    """INSERT INTO notes (id, parent_id, title, body, created_time, updated_time)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        nid,
                        data.get("parent_id"),
                        data.get("title", ""),
                        data.get("body", ""),
                        now,
                        now,
                    ),
                )
                return self.send_json({"id": nid}, 201)

        self.send_json({"error": "Not found"}, 404)

    def do_PUT(self):
        if self.path.startswith("/api/notes/"):
            note_id = self.path.split("/")[-1]
            data = self.read_json()
            now = int(time.time() * 1000)

            with get_db() as conn:
                conn.execute(
                    """UPDATE notes
                       SET title = ?, body = ?, parent_id = ?, updated_time = ?
                       WHERE id = ?""",
                    (
                        data.get("title", ""),
                        data.get("body", ""),
                        data.get("parent_id"),
                        now,
                        note_id,
                    ),
                )
                if "tags" in data:
                    conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
                    for tag_name in data["tags"]:
                        row = conn.execute(
                            "SELECT id FROM tags WHERE title = ?", (tag_name,)
                        ).fetchone()
                        if row:
                            tag_id = row["id"]
                        else:
                            tag_id = uuid.uuid4().hex
                            conn.execute(
                                "INSERT INTO tags (id, title) VALUES (?, ?)",
                                (tag_id, tag_name),
                            )
                        conn.execute(
                            "INSERT OR IGNORE INTO note_tags (note_id, tag_id) VALUES (?, ?)",
                            (note_id, tag_id),
                        )
                    conn.execute(
                        "DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM note_tags)"
                    )

            return self.send_json({"status": "ok"})

        self.send_json({"error": "Not found"}, 404)

    def do_DELETE(self):
        if self.path.startswith("/api/notes/"):
            note_id = self.path.split("/")[-1]
            with get_db() as conn:
                conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
                conn.execute(
                    "DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM note_tags)"
                )
            return self.send_json({"status": "deleted"})

        self.send_json({"error": "Not found"}, 404)


if __name__ == "__main__":
    init_db()
    server = HTTPServer((HOST, PORT), JoplinHandler)
    print(f"Joplin Lite запущен: http://{HOST}:{PORT}")
    print(f"База данных SQLite: {DB_FILE}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
