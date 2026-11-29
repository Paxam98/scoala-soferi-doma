from pathlib import Path
import base64, json, streamlit as st
import saas_db as db
import scoala_logic as logic

def render_top_notifications(school_id=1):
    db.init_db()
    alerts = db.get_upcoming_exams(school_id)
    if alerts: st.warning("NOTIFICARI EXAMENE APROPIATE:\n\n" + "\n\n".join(alerts))

def render_ai_student_assistant(school_id=1):
    st.subheader("Asistent AI - Cautare Instantanee Cursanti")
    q = st.text_input("Intreaba orice despre un cursant (ex: prenume parinti Ion, nr registru arr Popescu, adresa):", key="ai_db_q")
    if q:
        ans, _ = db.ask_students_ai(q, school_id)
        st.info(ans)

def render_students_and_exams_tab(school_id=1):
    db.init_db(); db.ensure_exam_cols()
    render_ai_student_assistant(school_id); st.divider()
    st.subheader("Evidenta Cursanti, Examene Teorie / Practica - Update Final Documente")
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()]
        staff = [dict(i) for i in c.execute("SELECT id, name, categories FROM instructors WHERE school_id=? AND active=1", (school_id,)).fetchall()]
    if not rows:
        st.info("Nu exista inca cursanti inregistrati in contul acestei scoli. Dupa ce inscrieti primul cursant in Tab 1, aici veti putea gestiona: Examenele (Sala si Traseu), Statusul actelor din dosar si Update-ul final cu Instructorul si Profesorul de legislatie.")
        return
    opts = {f"{r['nume']} {r['prenume']} - Cat: {r['categorie']} - Nr. reg: {r['nr_registru']} - CNP: {r['cnp']}": r["id"] for r in rows}
    sid = opts[st.selectbox("Selecteaza cursantul:", list(opts.keys()))]
    with db.conn() as c:
        s = dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
        docs = [dict(d) for d in c.execute("SELECT * FROM student_docs WHERE student_id=?", (sid,)).fetchall()]
    c1, c2, c3, c4 = st.columns(4)
    dt_teo = c1.text_input("Data Examen TEORETIC (Sala)", value=s.get("data_examen_teorie") or "", placeholder="ZZ.LL.AAAA", key=f"td_{sid}")
    rz_teo = c2.selectbox("Rezultat Teorie", ["Programat","Admis","Respins"], index=["Programat","Admis","Respins"].index(s.get("rezultat_teorie") if s.get("rezultat_teorie") in ("Programat","Admis","Respins") else "Programat"), key=f"tr_{sid}")
    dt_pra = c3.text_input("Data Examen PRACTIC (Traseu)", value=s.get("data_examen_practic") or "", placeholder="ZZ.LL.AAAA", key=f"pd_{sid}")
    rz_pra = c4.selectbox("Rezultat Practic", ["Programat","Admis","Respins"], index=["Programat","Admis","Respins"].index(s.get("rezultat_practic") if s.get("rezultat_practic") in ("Programat","Admis","Respins") else "Programat"), key=f"pr_{sid}")
    o1, o2 = st.columns(2)
    ore_ef = o1.number_input("Ore practica efectuate", 0, 100, int(s.get("ore_practica_efectuate") or 0), key=f"or_{sid}")
    st_curs = o2.selectbox("Stadiu cursant", ["Activ","Finalizat","Suspendat"], index=["Activ","Finalizat","Suspendat"].index(s.get("status") if s.get("status") in ("Activ","Finalizat","Suspendat") else "Activ"), key=f"sc_{sid}")
    if st.button("Salveaza Examenele si Progresul", type="primary", key=f"sv_{sid}"):
        with db.conn() as c: c.execute("UPDATE students SET data_examen_teorie=?, rezultat_teorie=?, data_examen_practic=?, rezultat_practic=?, ore_practica_efectuate=?, status=? WHERE id=?", (dt_teo.strip(), rz_teo, dt_pra.strip(), rz_pra, int(ore_ef), st_curs, sid))
        st.success("Examenele si progresul au fost salvate!"); st.rerun()
    st.markdown("**Update Final Scolarizare (Alocare Instructor Auto - Profesor Legislatie):**")
    u1, u2, u3 = st.columns([1.3, 1.3, 1])
    inst_list = ["Neselectat"] + [x["name"] for x in staff if "prof" not in (x.get("categories") or "").lower()]
    prof_list = ["Neselectat"] + [x["name"] for x in staff if "prof" in (x.get("categories") or "").lower()]
    sel_i = u1.selectbox("Instructor auto", inst_list, key=f"ui_in_{sid}")
    sel_p = u2.selectbox("Profesor legislatie rutiera", prof_list, key=f"ui_pr_{sid}")
    if u3.button("Aplica Update Instructor/Profesor", use_container_width=True, key=f"up_ip_{sid}"):
        raw = json.loads(s.get("raw_json") or "{}")
        if sel_i != "Neselectat": raw["instructor_auto"] = sel_i
        if sel_p != "Neselectat": raw["profesor_legislatie"] = sel_p
        with db.conn() as c: c.execute("UPDATE students SET raw_json=? WHERE id=?", (json.dumps(raw, ensure_ascii=False), sid))
        st.success(f"Actualizat: Instructor = {sel_i}, Profesor = {sel_p}!")
    st.markdown("**Status Documente din Dosar:**")
    dcols = st.columns(4); new_st = {}
    for idx, d in enumerate(docs):
        opts_d = ["Lipsa","Generat","Semnat","Verificat"]
        new_st[d["id"]] = dcols[idx % 4].selectbox(d["doc_name"], opts_d, index=opts_d.index(d["status"]) if d["status"] in opts_d else 0, key=f"dc_{d['id']}")
    if st.button("Actualizeaza Status Documente", key=f"sd_{sid}"):
        with db.conn() as c:
            for did, val in new_st.items(): c.execute("UPDATE student_docs SET status=? WHERE id=?", (val, did))
        st.success("Status documente actualizat!")
