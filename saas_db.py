
def ensure_exam_cols():
    with conn() as c:
        cols = [r for r in c.execute("PRAGMA table_info(students)").fetchall()]
        for col, dflt in [("data_examen_teorie","''"),("rezultat_teorie","'Programat'"),("data_examen_practic","''"),("rezultat_practic","'Programat'")]:
            if col not in cols: c.execute(f"ALTER TABLE students ADD COLUMN {col} TEXT DEFAULT {dflt}")

def get_upcoming_exams(school_id=1, days=4):
    ensure_exam_cols()
    today = datetime.now().date()
    alerts = []
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT id, nume, prenume, categorie, telefon, data_examen_teorie, rezultat_teorie, data_examen_practic, rezultat_practic FROM students WHERE school_id=?", (school_id,)).fetchall()]
    for r in rows:
        for kind, d_col, r_col in [("TEORIE (Sala)", "data_examen_teorie", "rezultat_teorie"), ("PRACTIC (Traseu)", "data_examen_practic", "rezultat_practic")]:
            ds = (r.get(d_col) or "").strip()
            if not ds or r.get(r_col) in ("Admis", "Respins"):
                continue
            for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    dt = datetime.strptime(ds, fmt).date()
                    diff = (dt - today).days
                    if -1 <= diff <= days:
                        when = "AZI" if diff == 0 else ("MAINE" if diff == 1 else f"in {diff} zile")
                        alerts.append(f"{when} ({ds}) - **{kind}**: {r['nume']} {r['prenume']} (Cat. {r['categorie']}, Tel: {r['telefon']})")
                    break
                except ValueError:
                    pass
    return alerts
