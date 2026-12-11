import streamlit as _stc
import os, sqlite3, json, re, io, base64
from datetime import datetime
from pathlib import Path

def _get_db_url():
    u = os.environ.get("DATABASE_URL", "").strip()
    if not u:
        try:
            import streamlit as st
            u = str(st.secrets.get("DATABASE_URL", "")).strip()
        except Exception:
            pass
    return u
class _Row(dict):
    def __getitem__(self, k):
        return list(self.values())[k] if isinstance(k, int) else super().__getitem__(k)

class _PgCur:
    def __init__(self, cur):
        self._c = cur; self.lastrowid = None
    def _tr(self, sql):
        s = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        m = re.match(r"\s*PRAGMA\s+table_info\((\w+)\)", s, flags=re.IGNORECASE)
        if m:
            return f"SELECT ordinal_position-1 AS cid, column_name AS name, data_type AS type FROM information_schema.columns WHERE table_schema='public' AND table_name='{m.group(1)}'"
        has_ign = "INSERT OR IGNORE INTO" in s.upper()
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", s, flags=re.IGNORECASE).replace("?", "%s")
        if has_ign and "ON CONFLICT" not in s.upper(): s = s.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        if re.match(r"\s*INSERT\s+INTO\s+", s, flags=re.IGNORECASE) and "RETURNING" not in s.upper():
            s = s.rstrip().rstrip(";") + " RETURNING id"
        return s
    def execute(self, sql, params=None):
        ts = self._tr(sql)
        self._c.execute(ts, tuple(params) if params is not None else None)
        if re.match(r"\s*(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|TRUNCATE)\b", ts, flags=re.IGNORECASE):
            try:
                _invalidate_cached_reads()
            except Exception:
                pass
        if "RETURNING id" in ts:
            try:
                r = self._c.fetchone()
                if r: self.lastrowid = next(iter(r))
            except Exception: pass
        return self
    def executescript(self, script):
        for stmt in script.split(";"):
            if stmt.strip(): self.execute(stmt)
        return self
    def _wrap(self, r):
        if r is None: return None
        cols = [d.name for d in self._c.description]
        return _Row(zip(cols, r))
    def fetchone(self):
        return self._wrap(self._c.fetchone())
    def fetchall(self):
        return [self._wrap(r) for r in self._c.fetchall()]

class _PgConn:
    def __init__(self, url):
        self._url = url
        self._connect()
    def _connect(self):
        import psycopg2
        self._cn = psycopg2.connect(
            self._url, sslmode="require", connect_timeout=5,
            keepalives=1, keepalives_idle=20, keepalives_interval=5, keepalives_count=3
        )
    def execute(self, sql, params=None):
        try:
            return _PgCur(self._cn.cursor()).execute(sql, params)
        except Exception:
            try: self._cn.close()
            except Exception: pass
            self._connect()
            return _PgCur(self._cn.cursor()).execute(sql, params)
    def executescript(self, script):
        try:
            return _PgCur(self._cn.cursor()).executescript(script)
        except Exception:
            try: self._cn.close()
            except Exception: pass
            self._connect()
            return _PgCur(self._cn.cursor()).executescript(script)
    def commit(self):
        try: self._cn.commit()
        except Exception: pass
    def close(self):
        try: self._cn.close()
        except Exception: pass
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type: self._cn.rollback()
            else: self._cn.commit()
        except Exception:
            pass
        finally:
            try: self._cn.close()
            except Exception: pass
DB_PATH = Path(__file__).parent / "digitalpax_saas.db"
DOSARE_DIR = Path.home() / "Desktop" / "Dosare_Elevi"
DOC_TYPES = ["Contract scolarizare", "Cerere inscriere + GDPR", "Copie CI / Permis", "Caietul cursantului", "Fisa de scolarizare", "Cerere examinare", "Cazier judiciar", "Aviz medical / Psihologic"]

def conn():
    u=_get_db_url()
    if u: return _PgConn(u)
    c=sqlite3.connect(DB_PATH); c.row_factory=sqlite3.Row; return c

_INIT_DONE = False
def init_db():
    global _INIT_DONE
    if _INIT_DONE: return
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS schools (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, name TEXT, cui TEXT, reg_com TEXT, auth_arr TEXT, address TEXT, phone TEXT, email TEXT, logo_path TEXT, active INTEGER DEFAULT 1, plan TEXT DEFAULT 'PRO', expires_at TEXT);
        CREATE TABLE IF NOT EXISTS instructors (id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER, name TEXT, phone TEXT, car_plate TEXT, categories TEXT, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER, nr_registru TEXT, nr_unic_arr TEXT, serie_grupa TEXT, data_contract TEXT, nume TEXT, prenume TEXT, cnp TEXT, telefon TEXT, email TEXT, adresa TEXT, categorie TEXT, instructor_id INTEGER, status TEXT DEFAULT 'Activ', ore_practica_efectuate INTEGER DEFAULT 0, ore_practica_total INTEGER DEFAULT 30, data_examen_teorie TEXT DEFAULT '', rezultat_teorie TEXT DEFAULT 'Programat', data_examen_practic TEXT DEFAULT '', rezultat_practic TEXT DEFAULT 'Programat', folder_path TEXT, raw_json TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS student_docs (id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER, doc_name TEXT, status TEXT DEFAULT 'Lipsa', updated_at TEXT);
        """)
        if not c.execute("SELECT id FROM schools WHERE code='doma'").fetchone():
            c.execute("INSERT INTO schools (code,name,cui,reg_com,auth_arr,address,phone,email,logo_path,active,plan) VALUES (?,?,?,?,?,?,?,?,?,1,'OWNER')", ('doma','S.C. DOMA IMPORT-EXPORT S.R.L.','4607359','J38/868/1993','Seria AS nr. 10426 / 04.11.2024','Str. Ferdinand nr. 62, Ramnicu Valcea, Jud. Valcea','0350 407 582','domaimportexport2007@yahoo.com','logo_flota.png'))
    sync_existing_folders()
    _INIT_DONE = True

_EX_DONE = False
def ensure_exam_cols():
    global _EX_DONE
    if _EX_DONE: return
    _EX_DONE = True
    with conn() as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(students)").fetchall()]
        for col, dflt in [("data_examen_teorie","''"),("rezultat_teorie","'Programat'"),("data_examen_practic","''"),("rezultat_practic","'Programat'")]:
            if col not in cols: c.execute(f"ALTER TABLE students ADD COLUMN {col} TEXT DEFAULT {dflt}")

def sync_existing_folders(school_id=1):
    if not DOSARE_DIR.exists(): return
    with conn() as c:
        for d in DOSARE_DIR.iterdir():
            jf = d / "date_elev.json"
            if d.is_dir() and jf.exists() and not c.execute("SELECT id FROM students WHERE folder_path=?", (str(d),)).fetchone():
                save_student(json.loads(jf.read_text(encoding="utf-8")), str(d), school_id, conn_obj=c)

def find_duplicate_cnp(cnp, school_id=1):
    clean = (cnp or "").strip()
    if len(clean) < 10: return None
    with conn() as c:
        r = c.execute("SELECT id, nume, prenume, nr_registru, categorie FROM students WHERE school_id=? AND cnp=?", (school_id, clean)).fetchone()
        return dict(r) if r else None

def save_student(v, folder_path="", school_id=1, conn_obj=None):
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); c = conn_obj or conn()
    cur = c.execute("SELECT id FROM students WHERE school_id=? AND ((cnp!='' AND cnp=?) OR (folder_path!='' AND folder_path=?))", (school_id, (v.get("cnp") or "").strip(), folder_path)).fetchone()
    vals = (school_id, v.get("nr_registru",""), v.get("nr_unic_arr",""), v.get("serie_grupa",""), v.get("data_contract",""), v.get("nume",""), v.get("prenume",""), (v.get("cnp") or "").strip(), v.get("telefon",""), v.get("email",""), v.get("adresa_completa",""), v.get("categorie",""), folder_path, json.dumps(v, ensure_ascii=False), now)
    if cur:
        sid = cur["id"]; c.execute("UPDATE students SET nr_registru=?,nr_unic_arr=?,serie_grupa=?,data_contract=?,nume=?,prenume=?,cnp=?,telefon=?,email=?,adresa=?,categorie=?,folder_path=?,raw_json=? WHERE id=?", vals[1:-1] + (sid,))
    else:
        sid = c.execute("INSERT INTO students (school_id,nr_registru,nr_unic_arr,serie_grupa,data_contract,nume,prenume,cnp,telefon,email,adresa,categorie,folder_path,raw_json,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals).lastrowid
        for dn in DOC_TYPES:
            c.execute("INSERT INTO student_docs (student_id, doc_name, status, updated_at) VALUES (?,?,?,?)", (sid, dn, "Generat" if dn not in ("Copie CI / Permis","Aviz medical / Psihologic") else "Lipsa", now))
    if not conn_obj: c.commit(); c.close()
    return sid

def ask_students_ai(question, school_id=1):
    stop = {"nr","numar","registru","arr","unic","adresa","prenume","parinti","tata","mama","cnp","tel","telefon","grupa","serie","examen","la","de","din","pentru","ce","are","lui","ei","ex"}
    q = [w for w in re.sub(r"[a-z0-9 ]+", " ", (question or "").lower()).split() if len(w) >= 2 and w not in stop]
    rows = get_students_summary(school_id)
    if not rows: return "Nu exista inca cursanti in baza de date.", []
    matches = []
    for row in rows:
        blob = f"{row.get('nume','')} {row.get('prenume','')} {row.get('cnp','')} {row.get('nr_registru','')} {row.get('nr_unic_arr','')} {row.get('serie_grupa','')} {row.get('telefon','')}".lower()
        score = sum(2 if w in f"{row.get('nume','')} {row.get('prenume','')}".lower() else 1 for w in q if w in blob)
        if score > 0: matches.append((score, row))
    matches.sort(key=lambda item: item[0], reverse=True)
    found = [item[1] for item in matches[:5]] if matches else rows[:3]
    out = []
    for row in found:
        detail = get_student_detail(row["id"]) or {}
        raw = json.loads(detail.get("raw_json") or "{}")
        arr = row.get("nr_unic_arr") or raw.get("nr_unic_arr") or "-"
        grp = row.get("serie_grupa") or raw.get("serie_grupa") or "-"
        out.append(f"**{row.get('nume','')} {row.get('prenume','')}** (Cat. **{row.get('categorie','-')}**)\n- Nr. registru: **{row.get('nr_registru','-')}** - Nr. unic ARR: **{arr}** - Grupa: **{grp}** - Data contract: **{row.get('data_contract','-')}**\n- CNP: `{row.get('cnp','-')}` - CI/CEI: {raw.get('ci_serie','')} {raw.get('ci_nr','-')} - Tel: **{row.get('telefon','-')}**\n- Parinti: Tata **{raw.get('prenume_tata','-')}**, Mama **{raw.get('prenume_mama','-')}**\n- Adresa: {row.get('adresa','-')}\n- Examen Teorie: **{row.get('data_examen_teorie') or 'Neprogramat'}** ({row.get('rezultat_teorie','-')}) - Examen Practic: **{row.get('data_examen_practic','-')}** ({row.get('rezultat_practic','-')})")
    return "\n\n---\n\n".join(out), found

def audit_extracted_data(v, school_id=1):
    issues, ok_notes = [], []; s = re.sub(r"\\D", "", str(v.get("cnp") or ""))
    if len(s) == 13 and (sum(int(s[i]) * int("279146358279"[i]) for i in range(12)) % 11) % 10 == int(s) % 10: ok_notes.append("CNP valid matematic")
    else: issues.append("CNP invalid sau incomplet (verifica cifrele citite de AI)")
    for k, lbl in [("nume","Nume"),("prenume","Prenume"),("ci_serie","Serie CI"),("ci_nr","Numar CI"),("prenume_tata","Prenume tata"),("prenume_mama","Prenume mama"),("adresa_completa","Adresa"),("categorie","Categorie")]:
        if not str(v.get(k,"")).strip(): issues.append(f"Lipseste: {lbl}")
    dup = find_duplicate_cnp(v.get("cnp"), school_id)
    if dup: issues.append(f"DUPLICAT IN BAZA DE DATE: {dup['nume']} {dup['prenume']} (Nr. reg: {dup['nr_registru']})")
    return issues, ok_notes

@_stc.cache_data(ttl=60,show_spinner=False)
def get_upcoming_exams(school_id=1, days=4):
    ensure_exam_cols(); today = datetime.now().date(); alerts = []
    with conn() as c: rows = [dict(r) for r in c.execute("SELECT nume, prenume, categorie, telefon, data_examen_teorie, rezultat_teorie, data_examen_practic, rezultat_practic FROM students WHERE school_id=?", (school_id,)).fetchall()]
    for r in rows:
        for kind, dc, rc in [("TEORIE (Sala)", "data_examen_teorie", "rezultat_teorie"), ("PRACTIC (Traseu)", "data_examen_practic", "rezultat_practic")]:
            ds = (r.get(dc) or "").strip()
            if not ds or r.get(rc) in ("Admis", "Respins"): continue
            for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    diff = (datetime.strptime(ds, fmt).date() - today).days
                    if -1 <= diff <= days: alerts.append(f"{'AZI' if diff==0 else ('MAINE' if diff==1 else f'in {diff} zile')} ({ds}) - **{kind}**: {r['nume']} {r['prenume']} (Cat. {r['categorie']}, Tel: {r['telefon']})")
                    break
                except ValueError: pass
    return alerts


_LOGO_MIGRATION_DONE = False

def compress_logo_bytes(raw, max_width=380, max_bytes=40 * 1024):
    from PIL import Image
    if not raw: return b""
    image = Image.open(io.BytesIO(raw)); image.load()
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    image.thumbnail((max_width, 2400), resampling)
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA"); bg = Image.new("RGB", rgba.size, "white")
        bg.paste(rgba, mask=rgba.getchannel("A")); image = bg
    else: image = image.convert("RGB")
    quality = 84
    for _ in range(14):
        out = io.BytesIO(); image.save(out, format="JPEG", quality=quality, optimize=True, progressive=True)
        data = out.getvalue()
        if len(data) <= max_bytes: return data
        if quality > 42: quality -= 7
        else:
            size = (max(80, int(image.width * .88)), max(80, int(image.height * .88)))
            if size == image.size: break
            image = image.resize(size, resampling); quality = 72
    out = io.BytesIO(); image.save(out, format="JPEG", quality=35, optimize=True, progressive=True)
    data = out.getvalue()
    if len(data) > max_bytes: raise ValueError("Logo-ul nu poate fi comprimat sub 40 KB.")
    return data

def compress_logo_data_uri(raw):
    if isinstance(raw, str):
        value = raw.strip()
        if not value: return ""
        if value.startswith("data:"): value = value.split(",", 1)[1] if "," in value else ""
        raw = base64.b64decode(value)
    data = compress_logo_bytes(raw)
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")

def compress_existing_school_logos():
    global _LOGO_MIGRATION_DONE
    if _LOGO_MIGRATION_DONE: return 0
    try:
        changed = 0
        with conn() as c:
            rows = c.execute("SELECT id, logo_b64, logo_path FROM schools").fetchall()
            for row in rows:
                old = (row["logo_b64"] or "").strip(); raw = old
                if not raw and row["logo_path"] and Path(row["logo_path"]).is_file():
                    raw = base64.b64encode(Path(row["logo_path"]).read_bytes()).decode("ascii")
                if not raw: continue
                try: new = compress_logo_data_uri(raw)
                except Exception: continue
                if new != old:
                    c.execute("UPDATE schools SET logo_b64=? WHERE id=?", (new, row["id"])); changed += 1
        _LOGO_MIGRATION_DONE = True
        return changed
    except Exception:
        return 0

_SA_DONE = False
def ensure_saas_cols():
    global _SA_DONE
    if _SA_DONE: return
    _SA_DONE = True
    with conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS support_tickets (id INTEGER PRIMARY KEY AUTOINCREMENT, school_id INTEGER, school_name TEXT, question TEXT, ai_reply TEXT, admin_reply TEXT DEFAULT '', status TEXT DEFAULT 'Nou', created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    with conn() as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(schools)").fetchall()]
        for col, dflt in [("username","''"),("password","''"),("is_superadmin","0"),("motto","'Scoala de Soferi - Partener DigitalPax'"),("logo_b64","''"),("reg_com","''"),("email","''"),("arr_date","''"),("categories","'AM, A1, A2, A, B, BE, C, CE'"),("director_name","''"),("secretary_name","''")]:
            if col not in cols: c.execute(f"ALTER TABLE schools ADD COLUMN {col} TEXT DEFAULT {dflt}")
        c.execute("UPDATE schools SET username='doma', is_superadmin='1', motto='Scoala de Soferi - Din 1998 alaturi de tine!' WHERE code='doma' AND (username IS NULL OR username='')")
    if _get_db_url():
        with conn() as c:
            c.execute("REVOKE SELECT ON TABLE schools FROM anon")
            c.execute("GRANT SELECT (id, code, name, address, phone, motto, categories, logo_b64, logo_path, active) ON TABLE schools TO anon")
            c.execute("ALTER TABLE schools ENABLE ROW LEVEL SECURITY")
            c.execute("DROP POLICY IF EXISTS digitalpax_public_active_schools ON schools")
            c.execute("CREATE POLICY digitalpax_public_active_schools ON schools FOR SELECT TO anon USING (active=1)")

    if _get_db_url():
        with conn() as c:
            c.execute("CREATE OR REPLACE FUNCTION public.check_student_login(p_school_id integer, p_nume text, p_an_nastere text) RETURNS TABLE(id integer, nume text, prenume text, categorie text) LANGUAGE sql SECURITY DEFINER AS $$ SELECT s.id, s.nume, s.prenume, s.categorie FROM public.students s WHERE s.school_id = p_school_id AND (translate(lower(trim(concat(s.nume, ' ', s.prenume))), 'ăâîșț', 'aaist') = translate(lower(trim(p_nume)), 'ăâîșț', 'aaist') OR translate(lower(trim(concat(s.prenume, ' ', s.nume))), 'ăâîșț', 'aaist') = translate(lower(trim(p_nume)), 'ăâîșț', 'aaist') OR translate(lower(trim(s.nume)), 'ăâîșț', 'aaist') = translate(lower(trim(p_nume)), 'ăâîșț', 'aaist')) AND (right(trim(coalesce((s.raw_json::jsonb->>'data_nasterii'),'')), 4) = trim(p_an_nastere) OR concat('19', substr(regexp_replace(coalesce(s.cnp,''), '[^0-9]', '', 'g'), 2, 2)) = trim(p_an_nastere) OR concat('20', substr(regexp_replace(coalesce(s.cnp,''), '[^0-9]', '', 'g'), 2, 2)) = trim(p_an_nastere)) LIMIT 1; $$")
            c.execute("GRANT EXECUTE ON FUNCTION public.check_student_login(integer, text, text) TO anon")
            try: c.execute("GRANT SELECT, INSERT ON TABLE quiz_attempts TO anon")
            except Exception: pass
    compress_existing_school_logos()

import hashlib,secrets,time
_F={}
def hash_pw(w):
 s=secrets.token_hex(16)
 return f"pbkdf2${s}${hashlib.pbkdf2_hmac('sha256',w.strip().encode(),s.encode(),120000).hex()}"
def check_pw(w,st):
 if not st: return False
 if st.startswith("pbkdf2$"):
  _,s,d=st.split("$",2)
  return secrets.compare_digest(hashlib.pbkdf2_hmac('sha256',w.strip().encode(),s.encode(),120000).hex(),d)
 return secrets.compare_digest(w.strip(),st.strip())
def auth_school_user(u,pw):
 init_db();ensure_saas_cols();uk=(u or "").strip().lower();nw=time.time();cnt,ut=_F.get(uk,(0,0))
 if nw<ut: return None
 with conn() as cn:
  r=cn.execute("SELECT * FROM schools WHERE lower(username)=lower(?) AND password!=''",(uk,)).fetchone()
  if r and check_pw(pw or "",r["password"]):
   _F.pop(uk,None)
   if not str(r["password"]).startswith("pbkdf2$"): cn.execute("UPDATE schools SET password=? WHERE id=?",(hash_pw(pw),r["id"]))
   return dict(r)
 _F[uk]=(cnt+1,nw+300 if cnt+1>=5 else 0);return None

@_stc.cache_data(ttl=300, show_spinner=False)
def get_school(school_id):
    init_db(); ensure_saas_cols()
    with conn() as c:
        r = c.execute("SELECT id, code, name, username, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_path, logo_b64, active, plan, is_superadmin FROM schools WHERE id=?", (school_id,)).fetchone()
        return dict(r) if r else None

@_stc.cache_data(ttl=300, show_spinner=False)
def get_students_summary(school_id):
    with conn() as c:
        rows = c.execute("SELECT id, school_id, nr_registru, nr_unic_arr, serie_grupa, data_contract, nume, prenume, cnp, telefon, email, adresa, categorie, status, ore_practica_efectuate, ore_practica_total, data_examen_teorie, rezultat_teorie, data_examen_practic, rezultat_practic, folder_path, created_at FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()
        return [dict(r) for r in rows]

@_stc.cache_data(ttl=300, show_spinner=False)
def get_student_detail(student_id):
    with conn() as c:
        row = c.execute("SELECT * FROM students WHERE id=?", (student_id,)).fetchone()
        return dict(row) if row else None

@_stc.cache_data(ttl=300, show_spinner=False)
def get_instructors(school_id, active_only=True):
    query = "SELECT id, name, categories, phone, car_plate FROM instructors WHERE school_id=?"
    if active_only: query += " AND active=1"
    query += " ORDER BY id DESC"
    with conn() as c:
        rows = c.execute(query, (school_id,)).fetchall()
        return [dict(r) for r in rows]

def _invalidate_cached_reads():
    for name in ("get_school", "get_students_summary", "get_student_detail", "get_instructors", "get_upcoming_exams"):
        cached = globals().get(name); clear = getattr(cached, "clear", None)
        if callable(clear): clear()
    try:
        _stc.session_state.pop("_sch_cache", None)
        _stc.session_state.pop("_top_alerts", None)
    except Exception:
        pass


def enable_pg_security():
    if not _get_db_url(): return
    with conn() as c:
        for tbl in ('schools','instructors','students','student_docs','support_tickets'):
            try: c.execute('ALTER TABLE '+tbl+' ENABLE ROW LEVEL SECURITY')
            except Exception: pass