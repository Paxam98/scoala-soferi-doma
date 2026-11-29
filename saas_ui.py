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
    mt = c6.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt")
    lg = c7.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, address=?, phone=?, motto=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), ad.strip(), tl.strip(), mt.strip(), lp, lb, school_id))
        st.success("Datele si logo-ul scolii au fost actualizate!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola a fost schimbata!")
        else: st.error("Parolele nu coincid (minim 4 caractere).")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl")
    inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir: st.table(ir)
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm")
        s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        s_ad = st.text_input("Adresa sediu", key="ns_ad"); s_ph = st.text_input("Telefon client", key="ns_ph")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, auth_arr, address, phone, motto, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_ar.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if x["id"] != 1]
        if clients:
            st.markdown("**Editeaza sau Activeaza / Suspenda o Scoala Clienta:**")
            sel_c = st.selectbox("Alege scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.partition(" - ")[0])
            cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}")
            ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}")
            ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}")
            eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7 = st.columns(3)
            ead = e5.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}")
            emt = e6.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}")
            epw = e7.text_input("Reseteaza parola (optional)", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, phone=?, address=?, motto=? WHERE id=?", (enm.strip(), ecu.strip(), ear.strip(), eph.strip(), ead.strip(), emt.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Datele firmei au fost actualizate!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status abonament schimbat!"); st.rerun()
