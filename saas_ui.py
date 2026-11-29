from pathlib import Path
import streamlit as st
import saas_db as db

def render_top_notifications(school_id=1):
    db.init_db()
    alerts = db.get_upcoming_exams(school_id)
    if alerts: st.warning("NOTIFICARI EXAMENE APROPIATE:\n\n" + "\n\n".join(alerts))

def render_ai_student_assistant(school_id=1):
    st.subheader("Asistent AI - Cautare Instantanee Cursanti")
    q = st.text_input("Intreaba orice despre un cursant (ex: prenume parinti Ion Marinescu, nr registru arr Ion, adresa Ion):", key="ai_db_q")
    if q:
        ans, _ = db.ask_students_ai(q, school_id)
        st.info(ans)

def render_students_and_exams_tab(school_id=1):
    db.init_db(); db.ensure_exam_cols()
    render_ai_student_assistant(school_id); st.divider()
    st.subheader("Evidenta Cursanti, Examene Teorie / Practica - Status Dosar")
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()]
    if not rows: st.info("Nu exista inca cursanti salvati."); return
    opts = {f"{r['nume']} {r['prenume']} - Cat: {r['categorie']} - Nr. reg: {r['nr_registru']} - CNP: {r['cnp']}": r["id"] for r in rows}
    sid = opts[st.selectbox("Selecteaza cursantul:", list(opts.keys()))]
    with db.conn() as c:
        s = dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
        docs = [dict(d) for d in c.execute("SELECT * FROM student_docs WHERE student_id=?", (sid,)).fetchall()]
        insts = [dict(i) for i in c.execute("SELECT id, name FROM instructors WHERE school_id=? AND active=1", (school_id,)).fetchall()]
    c1, c2, c3, c4 = st.columns(4)
    dt_teo = c1.text_input("Data Examen TEORETIC (Sala)", value=s.get("data_examen_teorie") or "", placeholder="ZZ.LL.AAAA", key=f"td_{sid}")
    rz_teo = c2.selectbox("Rezultat Teorie", ["Programat","Admis","Respins"], index=["Programat","Admis","Respins"].index(s.get("rezultat_teorie") if s.get("rezultat_teorie") in ("Programat","Admis","Respins") else "Programat"), key=f"tr_{sid}")
    dt_pra = c3.text_input("Data Examen PRACTIC (Traseu)", value=s.get("data_examen_practic") or "", placeholder="ZZ.LL.AAAA", key=f"pd_{sid}")
    rz_pra = c4.selectbox("Rezultat Practic", ["Programat","Admis","Respins"], index=["Programat","Admis","Respins"].index(s.get("rezultat_practic") if s.get("rezultat_practic") in ("Programat","Admis","Respins") else "Programat"), key=f"pr_{sid}")
    o1, o2, o3 = st.columns(3)
    ore_ef = o1.number_input("Ore practica efectuate", 0, 100, int(s.get("ore_practica_efectuate") or 0), key=f"or_{sid}")
    st_curs = o2.selectbox("Stadiu cursant", ["Activ","Finalizat","Suspendat"], index=["Activ","Finalizat","Suspendat"].index(s.get("status") if s.get("status") in ("Activ","Finalizat","Suspendat") else "Activ"), key=f"sc_{sid}")
    inst_map = {"Nealocat": None, **{i["name"]: i["id"] for i in insts}}
    cur_inst = next((k for k, v in inst_map.items() if v == s.get("instructor_id")), "Nealocat")
    sel_inst = o3.selectbox("Instructor alocat", list(inst_map.keys()), index=list(inst_map.keys()).index(cur_inst), key=f"in_{sid}")
    if st.button("Salveaza Examenele si Progresul", type="primary", key=f"sv_{sid}"):
        with db.conn() as c: c.execute("UPDATE students SET data_examen_teorie=?, rezultat_teorie=?, data_examen_practic=?, rezultat_practic=?, ore_practica_efectuate=?, status=?, instructor_id=? WHERE id=?", (dt_teo.strip(), rz_teo, dt_pra.strip(), rz_pra, int(ore_ef), st_curs, inst_map[sel_inst], sid))
        st.success("Salvat!"); st.rerun()
    st.markdown("**Status Documente din Dosar:**")
    dcols = st.columns(4); new_st = {}
    for idx, d in enumerate(docs):
        opts_d = ["Lipsa","Generat","Semnat","Verificat"]
        new_st[d["id"]] = dcols[idx % 4].selectbox(d["doc_name"], opts_d, index=opts_d.index(d["status"]) if d["status"] in opts_d else 0, key=f"dc_{d['id']}")
    if st.button("Actualizeaza Status Documente", key=f"sd_{sid}"):
        with db.conn() as c:
            for did, val in new_st.items(): c.execute("UPDATE student_docs SET status=? WHERE id=?", (val, did))
        st.success("Status documente actualizat!")

def render_school_and_saas_tab(school_id=1, is_superadmin=False):
    db.init_db(); db.ensure_saas_cols(); sch = db.get_school(school_id)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm")
    cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu")
    ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    ad = c4.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad")
    tl = c5.text_input("Telefon", value=sch.get("phone",""), key="my_tl")
    mt = c6.text_input("Motto / Slogan bara sus", value=sch.get("motto",""), key="my_mt")
    lg = c7.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        import base64; lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, address=?, phone=?, motto=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), ad.strip(), tl.strip(), mt.strip(), lp, lb, school_id))
        st.success("Datele si logo-ul scolii au fost actualizate!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1")
    np2 = pw2.text_input("Confirma parola noua", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola contului a fost schimbata cu succes!")
        else: st.error("Parolele nu coincid sau sunt prea scurte (minim 4 caractere).")
    st.divider(); st.subheader("Instructori")
    ic1, ic2, ic3, ic4 = st.columns(4)
    inm = ic1.text_input("Nume instructor", key="ni_nm"); iph = ic2.text_input("Telefon", key="ni_ph"); icr = ic3.text_input("Nr. masina", key="ni_cr"); ict = ic4.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Instructor") and inm.strip():
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), ict.strip()))
        st.success("Instructor adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT name, phone, car_plate, categories FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir: st.table(ir)
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, phone, plan, active FROM schools").fetchall()]
        st.table(sr)
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm")
        s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        s_ad = st.text_input("Adresa sediu si telefon", key="ns_ad")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            import base64; lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, auth_arr, address, motto, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_ar.strip(), s_ad.strip(), s_mt.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        a1, a2 = st.columns(2)
        tg_id = a1.selectbox("Selecteaza scoala pentru Activare/Suspendare:", [f"{x['id']} - {x['name']} (Activ={x['active']})" for x in sr if x["id"] != 1] or ["Nicio scoala clienta inca"])
        if a2.button("Schimba Status Abonament (Activ / Suspendat)") and " - " in tg_id:
            tid = int(tg_id.split(" - "))
            with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (tid,))
            st.success("Status abonament actualizat!"); st.rerun()
