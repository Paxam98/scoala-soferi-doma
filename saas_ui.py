import streamlit as st
import saas_db as db

def render_top_notifications(school_id=1):
    db.init_db()
    alerts = db.get_upcoming_exams(school_id)
    if alerts:
        st.warning("NOTIFICARI EXAMENE APROPIATE:\n\n" + "\n\n".join(alerts))

def render_ai_student_assistant(school_id=1):
    st.subheader("Asistent AI - Cautare Instantanee Cursanti")
    q = st.text_input("Intreaba orice despre un cursant (ex: prenume parinti Ion Marinescu, adresa Ion, nr registru Ion):", key="ai_db_q")
    if q:
        ans, _ = db.ask_students_ai(q, school_id)
        st.info(ans)

def render_students_and_exams_tab(school_id=1):
    db.init_db(); db.ensure_exam_cols()
    render_ai_student_assistant(school_id)
    st.divider()
    st.subheader("Evidenta Cursanti, Examene Teorie / Practica - Status Dosar")
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()]
    if not rows:
        st.info("Nu exista inca cursanti salvati."); return
    opts = {f"{r['nume']} {r['prenume']} - Cat: {r['categorie']} - Nr. reg: {r['nr_registru']} - CNP: {r['cnp']}": r["id"] for r in rows}
    sid = opts[st.selectbox("Selecteaza cursantul:", list(opts.keys()))]
    with db.conn() as c:
        s = dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
        docs = [dict(d) for d in c.execute("SELECT * FROM student_docs WHERE student_id=?", (sid,)).fetchall()]
        insts = [dict(i) for i in c.execute("SELECT id, name FROM instructors WHERE school_id=? AND active=1", (school_id,)).fetchall()]
    c1, c2, c3, c4 = st.columns(4)
    dt_teo = c1.text_input("Data Examen TEORETIC (Sala)", value=s.get("data_examen_teorie") or "", placeholder="ZZ.LL.AAAA", key=f"td_{sid}")
    rz_teo = c2.selectbox("Rezultat Teorie", ["Programat", "Admis", "Respins"], index=["Programat", "Admis", "Respins"].index(s.get("rezultat_teorie") if s.get("rezultat_teorie") in ("Programat","Admis","Respins") else "Programat"), key=f"tr_{sid}")
    dt_pra = c3.text_input("Data Examen PRACTIC (Traseu)", value=s.get("data_examen_practic") or "", placeholder="ZZ.LL.AAAA", key=f"pd_{sid}")
    rz_pra = c4.selectbox("Rezultat Practic", ["Programat", "Admis", "Respins"], index=["Programat", "Admis", "Respins"].index(s.get("rezultat_practic") if s.get("rezultat_practic") in ("Programat","Admis","Respins") else "Programat"), key=f"pr_{sid}")
    o1, o2, o3 = st.columns(3)
    ore_ef = o1.number_input("Ore practica efectuate", 0, 100, int(s.get("ore_practica_efectuate") or 0), key=f"or_{sid}")
    st_curs = o2.selectbox("Stadiu cursant", ["Activ", "Finalizat", "Suspendat"], index=["Activ", "Finalizat", "Suspendat"].index(s.get("status") if s.get("status") in ("Activ","Finalizat","Suspendat") else "Activ"), key=f"sc_{sid}")
    inst_map = {"Nealocat": None, **{i["name"]: i["id"] for i in insts}}
    cur_inst = next((k for k, v in inst_map.items() if v == s.get("instructor_id")), "Nealocat")
    sel_inst = o3.selectbox("Instructor alocat", list(inst_map.keys()), index=list(inst_map.keys()).index(cur_inst), key=f"in_{sid}")
    if st.button("Salveaza Examenele si Progresul", type="primary", key=f"sv_{sid}"):
        with db.conn() as c: c.execute("UPDATE students SET data_examen_teorie=?, rezultat_teorie=?, data_examen_practic=?, rezultat_practic=?, ore_practica_efectuate=?, status=?, instructor_id=? WHERE id=?", (dt_teo.strip(), rz_teo, dt_pra.strip(), rz_pra, int(ore_ef), st_curs, inst_map[sel_inst], sid))
        st.success("Salvat!"); st.rerun()
    st.markdown("**Status Documente din Dosar:**")
    dcols = st.columns(4); new_st = {}
    for idx, d in enumerate(docs):
        opts_d = ["Lipsa", "Generat", "Semnat", "Verificat"]
        new_st[d["id"]] = dcols[idx % 4].selectbox(d["doc_name"], opts_d, index=opts_d.index(d["status"]) if d["status"] in opts_d else 0, key=f"dc_{d['id']}")
    if st.button("Actualizeaza Status Documente", key=f"sd_{sid}"):
        with db.conn() as c:
            for did, val in new_st.items(): c.execute("UPDATE student_docs SET status=? WHERE id=?", (val, did))
        st.success("Status documente actualizat!")

def render_school_and_saas_tab(school_id=1):
    db.init_db(); st.subheader("Instructori - Scoli Cliente DigitalPax")
    ic1, ic2, ic3, ic4 = st.columns(4)
    inm = ic1.text_input("Nume instructor", key="ni_nm"); iph = ic2.text_input("Telefon", key="ni_ph"); icr = ic3.text_input("Nr. masina", key="ni_cr"); ict = ic4.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Instructor") and inm.strip():
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), ict.strip()))
        st.success("Instructor adaugat!"); st.rerun()
    with db.conn() as c:
        ir = [dict(r) for r in c.execute("SELECT name, phone, car_plate, categories FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
        sr = [dict(r) for r in c.execute("SELECT id, code, name, cui, auth_arr, phone, plan, active FROM schools").fetchall()]
    if ir: st.table(ir)
    st.divider(); st.subheader("Administrare Scoli Cliente (DigitalPax SaaS)"); st.table(sr)
    sc1, sc2, sc3 = st.columns(3)
    s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_cu = sc3.text_input("CUI", key="ns_cu")
    sc4, sc5, sc6 = st.columns(3)
    s_ar = sc4.text_input("Autorizatie ARR", key="ns_arr"); s_ad = sc5.text_input("Adresa", key="ns_ad"); s_tl = sc6.text_input("Telefon", key="ns_tl")
    if st.button("Creeaza Cont Scoala Noua", type="primary") and s_cd.strip() and s_nm.strip():
        with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, cui, auth_arr, address, phone, active, plan) VALUES (?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_cu.strip(), s_ar.strip(), s_ad.strip(), s_tl.strip()))
        st.success("Scoala adaugata!"); st.rerun()

def render_students_and_exams_tab(school_id=1):
    db.init_db(); db.ensure_exam_cols()
    render_ai_student_assistant(school_id)
    st.divider()
    st.subheader("Evidenta Cursanti, Examene Teorie / Practica - Status Dosar")
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()]
    if not rows:
        st.info("Nu exista inca cursanti salvati."); return
    opts = {f"{r['nume']} {r['prenume']} - Cat: {r['categorie']} - Nr. reg: {r['nr_registru']} - CNP: {r['cnp']}": r["id"] for r in rows}
    sid = opts[st.selectbox("Selecteaza cursantul:", list(opts.keys()))]
    with db.conn() as c:
        s = dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
        docs = [dict(d) for d in c.execute("SELECT * FROM student_docs WHERE student_id=?", (sid,)).fetchall()]
        insts = [dict(i) for i in c.execute("SELECT id, name FROM instructors WHERE school_id=? AND active=1", (school_id,)).fetchall()]
    c1, c2, c3, c4 = st.columns(4)
    dt_teo = c1.text_input("Data Examen TEORETIC (Sala)", value=s.get("data_examen_teorie") or "", placeholder="ZZ.LL.AAAA", key=f"td_{sid}")
    rz_teo = c2.selectbox("Rezultat Teorie", ["Programat", "Admis", "Respins"], index=["Programat", "Admis", "Respins"].index(s.get("rezultat_teorie") if s.get("rezultat_teorie") in ("Programat","Admis","Respins") else "Programat"), key=f"tr_{sid}")
    dt_pra = c3.text_input("Data Examen PRACTIC (Traseu)", value=s.get("data_examen_practic") or "", placeholder="ZZ.LL.AAAA", key=f"pd_{sid}")
    rz_pra = c4.selectbox("Rezultat Practic", ["Programat", "Admis", "Respins"], index=["Programat", "Admis", "Respins"].index(s.get("rezultat_practic") if s.get("rezultat_practic") in ("Programat","Admis","Respins") else "Programat"), key=f"pr_{sid}")
    o1, o2, o3 = st.columns(3)
    ore_ef = o1.number_input("Ore practica efectuate", 0, 100, int(s.get("ore_practica_efectuate") or 0), key=f"or_{sid}")
    st_curs = o2.selectbox("Stadiu cursant", ["Activ", "Finalizat", "Suspendat"], index=["Activ", "Finalizat", "Suspendat"].index(s.get("status") if s.get("status") in ("Activ","Finalizat","Suspendat") else "Activ"), key=f"sc_{sid}")
    inst_map = {"Nealocat": None, **{i["name"]: i["id"] for i in insts}}
    cur_inst = next((k for k, v in inst_map.items() if v == s.get("instructor_id")), "Nealocat")
    sel_inst = o3.selectbox("Instructor alocat", list(inst_map.keys()), index=list(inst_map.keys()).index(cur_inst), key=f"in_{sid}")
    if st.button("Salveaza Examenele si Progresul", type="primary", key=f"sv_{sid}"):
        with db.conn() as c: c.execute("UPDATE students SET data_examen_teorie=?, rezultat_teorie=?, data_examen_practic=?, rezultat_practic=?, ore_practica_efectuate=?, status=?, instructor_id=? WHERE id=?", (dt_teo.strip(), rz_teo, dt_pra.strip(), rz_pra, int(ore_ef), st_curs, inst_map[sel_inst], sid))
        st.success("Salvat!"); st.rerun()
    st.markdown("**Status Documente din Dosar:**")
    dcols = st.columns(4); new_st = {}
    for idx, d in enumerate(docs):
        opts_d = ["Lipsa", "Generat", "Semnat", "Verificat"]
        new_st[d["id"]] = dcols[idx % 4].selectbox(d["doc_name"], opts_d, index=opts_d.index(d["status"]) if d["status"] in opts_d else 0, key=f"dc_{d['id']}")
    if st.button("Actualizeaza Status Documente", key=f"sd_{sid}"):
        with db.conn() as c:
            for did, val in new_st.items(): c.execute("UPDATE student_docs SET status=? WHERE id=?", (val, did))
        st.success("Status documente actualizat!")

def render_school_and_saas_tab(school_id=1):
    db.init_db(); st.subheader("Instructori - Scoli Cliente DigitalPax")
    ic1, ic2, ic3, ic4 = st.columns(4)
    inm = ic1.text_input("Nume instructor", key="ni_nm"); iph = ic2.text_input("Telefon", key="ni_ph"); icr = ic3.text_input("Nr. masina", key="ni_cr"); ict = ic4.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Instructor") and inm.strip():
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), ict.strip()))
        st.success("Instructor adaugat!"); st.rerun()
    with db.conn() as c:
        ir = [dict(r) for r in c.execute("SELECT name, phone, car_plate, categories FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
        sr = [dict(r) for r in c.execute("SELECT id, code, name, cui, auth_arr, phone, plan, active FROM schools").fetchall()]
    if ir: st.table(ir)
    st.divider(); st.subheader("Administrare Scoli Cliente (DigitalPax SaaS)"); st.table(sr)
    sc1, sc2, sc3 = st.columns(3)
    s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_cu = sc3.text_input("CUI", key="ns_cu")
    sc4, sc5, sc6 = st.columns(3)
    s_ar = sc4.text_input("Autorizatie ARR", key="ns_arr"); s_ad = sc5.text_input("Adresa", key="ns_ad"); s_tl = sc6.text_input("Telefon", key="ns_tl")
    if st.button("Creeaza Cont Scoala Noua", type="primary") and s_cd.strip() and s_nm.strip():
        with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, cui, auth_arr, address, phone, active, plan) VALUES (?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_cu.strip(), s_ar.strip(), s_ad.strip(), s_tl.strip()))
        st.success("Scoala adaugata!"); st.rerun()
