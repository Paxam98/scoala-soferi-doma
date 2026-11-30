from pathlib import Path
import base64, json, shutil, streamlit as st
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
    db.init_db(); db.ensure_exam_cols(); sch = db.get_school(school_id)
    render_ai_student_assistant(school_id); st.divider()
    st.subheader("Evidenta Cursanti, Examene, Editare / Stergere - Update Final Documente")
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM students WHERE school_id=? ORDER BY id DESC", (school_id,)).fetchall()]
        staff = [dict(i) for i in c.execute("SELECT id, name, categories FROM instructors WHERE school_id=? AND active=1", (school_id,)).fetchall()]
    if not rows:
        st.info("Nu exista inca cursanti inregistrati in contul acestei scoli."); return
    opts = {f"{r['nume']} {r['prenume']} - Cat: {r['categorie']} - Nr. reg: {r['nr_registru']} - CNP: {r['cnp']}": r["id"] for r in rows}
    sid = opts[st.selectbox("Selecteaza cursantul:", list(opts.keys()))]
    with db.conn() as c:
        s = dict(c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone())
        docs = [dict(d) for d in c.execute("SELECT * FROM student_docs WHERE student_id=?", (sid,)).fetchall()]
    raw = json.loads(s.get("raw_json") or "{}")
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
        st.success("Salvat!"); st.rerun()
    st.markdown("**Update Final Scolarizare (Instructor Auto - Profesor Legislatie - Regenerare Dosar ZIP):**")
    u1, u2, u3, u4, u5 = st.columns([1.1, 1.1, 1, 1, 1.2])
    inst_list = ["Neselectat"] + [x["name"] for x in staff if "prof" not in (x.get("categories") or "").lower()]
    prof_list = ["Neselectat"] + [x["name"] for x in staff if "prof" in (x.get("categories") or "").lower()]
    sel_i = u1.selectbox("Instructor auto", inst_list, index=inst_list.index(raw.get("instructor_auto")) if raw.get("instructor_auto") in inst_list else 0, key=f"ui_in_{sid}")
    sel_p = u2.selectbox("Profesor legislatie", prof_list, index=prof_list.index(raw.get("profesor_legislatie")) if raw.get("profesor_legislatie") in prof_list else 0, key=f"ui_pr_{sid}")
    sel_dir = u3.text_input("Director scoala", value=raw.get("director_name") or sch.get("director_name",""), key=f"ui_dr_{sid}")
    sel_sec = u4.text_input("Secretar scoala", value=raw.get("secretary_name") or sch.get("secretary_name",""), key=f"ui_sc_{sid}")
    if u5.button("Aplica Update - Regenereaza Dosarul", use_container_width=True, key=f"up_ip_{sid}"):
        if sel_i != "Neselectat": raw["instructor_auto"] = sel_i
        if sel_p != "Neselectat": raw["profesor_legislatie"] = sel_p
        raw["director_name"] = sel_dir.strip(); raw["secretary_name"] = sel_sec.strip()
        raw["_school_id"] = school_id; raw["_school_dict"] = sch
        with db.conn() as c: c.execute("UPDATE students SET raw_json=? WHERE id=?", (json.dumps(raw, ensure_ascii=False), sid))
        _, zb = logic.generate_full_dosar(raw, [])
        st.session_state[f"zip_upd_{sid}"] = zb; st.success("Dosarul a fost actualizat!")
    if st.session_state.get(f"zip_upd_{sid}"):
        st.download_button("Descarca Dosarul Actualizat (.ZIP)", data=st.session_state[f"zip_upd_{sid}"], file_name=f"Dosar_{s['nume']}_{s['prenume']}.zip", key=f"dl_u_{sid}")
    with st.expander("Editeaza Datele Elevului sau Sterge Elevul"):
        ec1, ec2, ec3, ec4 = st.columns(4)
        enm = ec1.text_input("Nume", value=s.get("nume",""), key=f"en_{sid}"); epr = ec2.text_input("Prenume", value=s.get("prenume",""), key=f"ep_{sid}")
        ecnp = ec3.text_input("CNP", value=s.get("cnp",""), key=f"ec_{sid}"); ecat = ec4.text_input("Categorie", value=s.get("categorie",""), key=f"ect_{sid}")
        ec5, ec6, ec7, ec8 = st.columns(4)
        ereg = ec5.text_input("Nr. registru", value=s.get("nr_registru",""), key=f"er_{sid}"); earr = ec6.text_input("Nr. unic ARR", value=s.get("nr_unic_arr",""), key=f"ea_{sid}")
        egrp = ec7.text_input("Grupa", value=s.get("serie_grupa",""), key=f"eg_{sid}"); etel = ec8.text_input("Telefon", value=s.get("telefon",""), key=f"et_{sid}")
        eadr = st.text_input("Adresa completa", value=s.get("adresa",""), key=f"eadr_{sid}")
        eb1, eb2 = st.columns(2)
        if eb1.button("Salveaza Modificarile Elevului", type="primary", key=f"esv_{sid}"):
            raw.update({"nume":enm.strip(),"prenume":epr.strip(),"cnp":ecnp.strip(),"categorie":ecat.strip(),"nr_registru":ereg.strip(),"nr_unic_arr":earr.strip(),"serie_grupa":egrp.strip(),"telefon":etel.strip(),"adresa_completa":eadr.strip()})
            with db.conn() as c: c.execute("UPDATE students SET nume=?,prenume=?,cnp=?,categorie=?,nr_registru=?,nr_unic_arr=?,serie_grupa=?,telefon=?,adresa=?,raw_json=? WHERE id=?", (enm.strip(),epr.strip(),ecnp.strip(),ecat.strip(),ereg.strip(),earr.strip(),egrp.strip(),etel.strip(),eadr.strip(),json.dumps(raw,ensure_ascii=False),sid))
            st.success("Datele elevului au fost actualizate!"); st.rerun()
        conf_del = eb2.checkbox("Confirm stergerea definitiva a elevului", key=f"cdel_{sid}")
        if eb2.button("Sterge Elevul", key=f"bdel_{sid}") and conf_del:
            if s.get("folder_path") and Path(s["folder_path"]).exists(): shutil.rmtree(s["folder_path"], ignore_errors=True)
            with db.conn() as c:
                c.execute("DELETE FROM student_docs WHERE student_id=?", (sid,))
                c.execute("DELETE FROM students WHERE id=?", (sid,))
            st.success("Elevul a fost sters!"); st.rerun()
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
    if is_superadmin:
        st.warning("PANOU PROPRIETAR DIGITALPAX - ACCES EXCLUSIV ADMINISTRATOR")
        with db.conn() as c:
            open_tks = [dict(r) for r in c.execute("SELECT * FROM support_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        noi_cnt = sum(1 for x in open_tks if "Nou" in (x.get("status") or ""))
        if noi_cnt: st.error(f"AI {noi_cnt} NOTIFICARI / TICHETE NOI DE MENTENANTA DE LA SCOLI!")
        wa_c1, wa_c2 = st.columns(2)
        wa_val = wa_c1.text_input("Numar WhatsApp Business DigitalPax (ex: 40744123456)", value=sch.get("phone") or "", key="adm_wa_nr")
        if wa_c2.button("Salveaza WhatsApp Suport", key="btn_save_wa"):
            with db.conn() as c: c.execute("UPDATE schools SET phone=? WHERE id=?", (wa_val.strip(), school_id))
            st.success("Numar WhatsApp salvat!"); st.rerun()
        st.subheader("Toate Discutiile & Tichetele de Mentenanta Scoli Cliente")
        if open_tks:
            sch_chats = {}
            for tk in reversed(open_tks):
                sch_chats.setdefault((tk["school_id"], tk["school_name"]), []).append(tk)
            for (csid, csnm), msgs in sch_chats.items():
                has_new = any("Interventie" in (m.get("status") or "") or "Nou" in (m.get("status") or "") for m in msgs)
                with st.expander(f"{'[NECESITA INTERVENTIE] ' if has_new else ''}Conversatie Chat: {csnm} ({len(msgs)} mesaje)", expanded=has_new):
                    with st.container(height=280, border=True):
                        for m in msgs:
                            if m.get("question") and m["question"] != "[Mesaj Echipa DigitalPax]":
                                with st.chat_message("user"): st.write(f"**{csnm}:** {m['question']}")
                            if m.get("ai_reply"):
                                with st.chat_message("assistant"): st.write(f"**AI:** {m['ai_reply']}")
                            if m.get("admin_reply"):
                                with st.chat_message("assistant"): st.info(f"**Tu (DigitalPax):** {m['admin_reply']}")
                    ic1, ic2, ic3 = st.columns(3)
                    live_msg = ic1.text_input("Intervino live in chat-ul scolii:", key=f"live_in_{csid}")
                    if ic2.button("Trimite Mesaj in Chat", type="primary", key=f"btn_live_{csid}") and live_msg.strip():
                        with db.conn() as c: c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, admin_reply, status) VALUES (?,?,?,?,?,?)", (csid, csnm, "[Mesaj Echipa DigitalPax]", "", live_msg.strip(), "Interventie Admin"))
                        st.rerun()
                    if ic3.button("Marcheaza Rezolvat", key=f"btn_ok_{csid}"):
                        with db.conn() as c: c.execute("UPDATE support_tickets SET status='Rezolvat' WHERE school_id=?", (csid,))
                        st.rerun()
        else: st.info("Niciun tichet de suport inregistrat momentan.")
    else:
        render_support_ai_chat(sch)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm"); cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu"); ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    rc = c4.text_input("Nr. Reg. Com. (J...)", value=sch.get("reg_com",""), key="my_rc"); em = c5.text_input("E-mail scoala", value=sch.get("email",""), key="my_em"); adt = c6.text_input("Data aut. ARR", value=sch.get("arr_date",""), key="my_adt"); cats = c7.text_input("Categorii scoala", value=sch.get("categories","AM, A1, A2, A, B, BE, C, CE"), key="my_ct")
    c8, c9, c10, c11 = st.columns(4)
    ad = c8.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad"); tl = c9.text_input("Telefon", value=sch.get("phone",""), key="my_tl"); mt = c10.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt"); lg = c11.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    d1, d2 = st.columns(2)
    dir_nm = d1.text_input("Director scoala", value=sch.get("director_name",""), key="my_dir"); sec_nm = d2.text_input("Secretar scoala", value=sch.get("secretary_name",""), key="my_sec")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, reg_com=?, email=?, arr_date=?, categories=?, address=?, phone=?, motto=?, director_name=?, secretary_name=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), rc.strip(), em.strip(), adt.strip(), cats.strip(), ad.strip(), tl.strip(), mt.strip(), dir_nm.strip(), sec_nm.strip(), lp, lb, school_id))
        st.success("Actualizat!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola schimbata!")
        else: st.error("Parolele nu coincid.")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl"); inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT id, name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir:
        st.table([{k: v for k, v in x.items() if k != "id"} for x in ir])
        sel_i_lbl = st.selectbox("Editeaza sau sterge personal:", [f"{x['id']} - {x['name']} ({x['rol_categorii']})" for x in ir], key="ed_inst_sel")
        iid = int(sel_i_lbl.split(" - ").pop(0)); cur_i = next(x for x in ir if x["id"] == iid)
        ei1, ei2, ei3, ei4, ei5 = st.columns([1.3, 1.3, 1, 1, 1])
        einm = ei1.text_input("Nume", value=cur_i.get("name") or "", key=f"ein_{iid}"); eirol = ei2.text_input("Rol / Categorii", value=cur_i.get("rol_categorii") or "", key=f"eir_{iid}")
        eiph = ei3.text_input("Telefon", value=cur_i.get("phone") or "", key=f"eip_{iid}"); eicr = ei4.text_input("Nr. masina / Atestat", value=cur_i.get("car_plate") or "", key=f"eic_{iid}")
        if ei5.button("Salveaza", key=f"eisv_{iid}"):
            with db.conn() as c: c.execute("UPDATE instructors SET name=?, categories=?, phone=?, car_plate=? WHERE id=?", (einm.strip(), eirol.strip(), eiph.strip(), eicr.strip(), iid))
            st.success("Actualizat!"); st.rerun()
        if st.button("Sterge Persoana Selectata", key=f"eidl_{iid}"):
            with db.conn() as c: c.execute("DELETE FROM instructors WHERE id=?", (iid,))
            st.success("Sters!"); st.rerun()
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        sc9, sc10, sc11, sc12 = st.columns(4)
        s_rc = sc9.text_input("Nr. Reg. Com. (J...)", key="ns_rc"); s_em = sc10.text_input("E-mail scoala", key="ns_em"); s_adt = sc11.text_input("Data aut. ARR", key="ns_adt"); s_cat = sc12.text_input("Categorii scoala", value="AM, A1, A2, A, B, BE, C, CE", key="ns_cat")
        sc13, sc14, sc15, sc16 = st.columns(4)
        s_ad = sc13.text_input("Adresa sediu", key="ns_ad"); s_ph = sc14.text_input("Telefon client", key="ns_ph"); s_dir = sc15.text_input("Director", key="ns_dir"); s_sec = sc16.text_input("Secretar", key="ns_sec")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_rc.strip(), s_ar.strip(), s_adt.strip(), s_em.strip(), s_cat.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), s_dir.strip(), s_sec.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if str(x.get("is_superadmin","0")) != "1" and x.get("username") != "digitalpax"]
        if clients:
            sel_c = st.selectbox("Editeaza / Activeaza / Suspenda scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.split(" - ").pop(0)); cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}"); ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}"); ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}"); eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7, e8 = st.columns(4)
            erc = e5.text_input("Reg. Com. (J...)", value=cur_c.get("reg_com") or "", key=f"erc_{cid}"); eem = e6.text_input("E-mail", value=cur_c.get("email") or "", key=f"eem_{cid}"); eadt = e7.text_input("Data ARR", value=cur_c.get("arr_date") or "", key=f"eadt_{cid}"); ecat = e8.text_input("Categorii", value=cur_c.get("categories") or "", key=f"ecat_{cid}")
            e9, e10, e11, e12, e13 = st.columns(5)
            ead = e9.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}"); emt = e10.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}"); edir = e11.text_input("Director", value=cur_c.get("director_name") or "", key=f"edir_{cid}"); esec = e12.text_input("Secretar", value=cur_c.get("secretary_name") or "", key=f"esec_{cid}"); epw = e13.text_input("Parola noua", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, reg_com=?, auth_arr=?, arr_date=?, email=?, categories=?, phone=?, address=?, motto=?, director_name=?, secretary_name=? WHERE id=?", (enm.strip(), ecu.strip(), erc.strip(), ear.strip(), eadt.strip(), eem.strip(), ecat.strip(), eph.strip(), ead.strip(), emt.strip(), edir.strip(), esec.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Actualizat!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status schimbat!"); st.rerun()

def render_support_ai_chat(sch):
    st.subheader("Asistent AI Suport si Mentenanta DigitalPax")
    with db.conn() as c:
        tks = [dict(r) for r in c.execute("SELECT id, question, ai_reply, admin_reply, status, created_at FROM support_tickets WHERE school_id=? ORDER BY id ASC LIMIT 50", (sch["id"],)).fetchall()]
        wa_row = c.execute("SELECT phone FROM schools WHERE lower(username)='digitalpax' OR is_superadmin='1' ORDER BY id DESC LIMIT 1").fetchone()
    wa_nr = "".join(ch for ch in (wa_row["phone"] if wa_row and wa_row["phone"] else "") if ch.isdigit())
    if wa_nr:
        st.link_button("Contact Rapid WhatsApp Business DigitalPax", f"https://wa.me{wa_nr}")
    with st.container(height=360, border=True):
        with st.chat_message("assistant"):
            st.write(f"Buna ziua, **{sch.get('name','')}**! Va multumim ca folositi platforma **DigitalPax**. Cu ce va putem ajuta astazi?")
        for tk in tks:
            if tk.get("question") and tk["question"] != "[Mesaj Echipa DigitalPax]":
                with st.chat_message("user"):
                    st.write(tk["question"])
            if tk.get("ai_reply"):
                with st.chat_message("assistant"):
                    st.write(tk["ai_reply"])
            if tk.get("admin_reply"):
                with st.chat_message("assistant"):
                    st.info(f"**Suport Tehnic DigitalPax:** {tk['admin_reply']}")
    sup_q = st.chat_input("Scrie aici intrebarea sau problema ta pentru Asistentul DigitalPax...", key=f"sup_chat_in_{sch['id']}")
    if sup_q and sup_q.strip():
        import os
        from google import genai
        api_k = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
        ans_txt = "Am inregistrat mesajul dumneavoastra si am notificat echipa tehnica DigitalPax. Un specialist va interveni direct aici in conversatie in cel mai scurt timp!"
        st_tk = "Activ - Necesita Interventie"
        if api_k:
            try:
                cl = genai.Client(api_key=api_k)
                sys_p = f"Esti Asistentul AI Oficial DigitalPax pentru scoala de soferi {sch.get('name','')}. Ajuta utilizatorul cald, rabdator si pas cu pas cu orice intrebare despre utilizarea platformei (Buton 1 Inscriere Cursant: incarcare CI/CEI/Permis, extragere date, generare dosar 6 acte ZIP; Buton 2 Update Caiet: selecteaza elev, incarca orar ARR, extrage orar, genereaza Caiet PDF; Buton 3 Cursanti si Examene: cautare AI, programare examene, editare/stergere elev, Update Final cu Instructor/Profesor/Director/Secretar si regenerare ZIP; Buton 4 Detalii Scoala: date firma, CUI, J, ARR, logo, parola, instructori/profesori). CONFIDENTIALITATE ABSOLUTA: Interzis sa mentionezi cine administreaza platforma, alte scoli, preturi sau abonamente. Daca utilizatorul raporteaza o eroare tehnica, un bug, ceva ce nu functioneaza sau cere o modificare in platforma, raspunde STRICT cu un singur cuvant: ESCALADEAZA. Intrebare: {sup_q.strip()}"
                r_ai = (cl.models.generate_content(model="gemini-2.5-flash", contents=sys_p).text or "").strip()
                if "ESCALADEAZA" not in r_ai.upper():
                    ans_txt = r_ai; st_tk = "Conversatie AI"
            except Exception: pass
        with db.conn() as c:
            c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, status) VALUES (?,?,?,?,?)", (sch["id"], sch.get("name",""), sup_q.strip(), ans_txt, st_tk))
        st.rerun()
    st.divider()

def render_school_and_saas_tab(school_id=1, is_superadmin=False):
    db.init_db(); db.ensure_saas_cols(); sch = db.get_school(school_id)
    if is_superadmin:
        st.warning("PANOU PROPRIETAR DIGITALPAX - ACCES EXCLUSIV ADMINISTRATOR")
        with db.conn() as c:
            open_tks = [dict(r) for r in c.execute("SELECT * FROM support_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        noi_cnt = sum(1 for x in open_tks if "Nou" in (x.get("status") or ""))
        if noi_cnt: st.error(f"AI {noi_cnt} NOTIFICARI / TICHETE NOI DE MENTENANTA DE LA SCOLI!")
        wa_c1, wa_c2 = st.columns(2)
        wa_val = wa_c1.text_input("Numar WhatsApp Business DigitalPax (ex: 40744123456)", value=sch.get("phone") or "", key="adm_wa_nr")
        if wa_c2.button("Salveaza WhatsApp Suport", key="btn_save_wa"):
            with db.conn() as c: c.execute("UPDATE schools SET phone=? WHERE id=?", (wa_val.strip(), school_id))
            st.success("Numar WhatsApp salvat!"); st.rerun()
        st.subheader("Toate Discutiile & Tichetele de Mentenanta Scoli Cliente")
        if open_tks:
            sch_chats = {}
            for tk in reversed(open_tks):
                sch_chats.setdefault((tk["school_id"], tk["school_name"]), []).append(tk)
            for (csid, csnm), msgs in sch_chats.items():
                has_new = any("Interventie" in (m.get("status") or "") or "Nou" in (m.get("status") or "") for m in msgs)
                with st.expander(f"{'[NECESITA INTERVENTIE] ' if has_new else ''}Conversatie Chat: {csnm} ({len(msgs)} mesaje)", expanded=has_new):
                    with st.container(height=280, border=True):
                        for m in msgs:
                            if m.get("question") and m["question"] != "[Mesaj Echipa DigitalPax]":
                                with st.chat_message("user"): st.write(f"**{csnm}:** {m['question']}")
                            if m.get("ai_reply"):
                                with st.chat_message("assistant"): st.write(f"**AI:** {m['ai_reply']}")
                            if m.get("admin_reply"):
                                with st.chat_message("assistant"): st.info(f"**Tu (DigitalPax):** {m['admin_reply']}")
                    ic1, ic2, ic3 = st.columns(3)
                    live_msg = ic1.text_input("Intervino live in chat-ul scolii:", key=f"live_in_{csid}")
                    if ic2.button("Trimite Mesaj in Chat", type="primary", key=f"btn_live_{csid}") and live_msg.strip():
                        with db.conn() as c: c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, admin_reply, status) VALUES (?,?,?,?,?,?)", (csid, csnm, "[Mesaj Echipa DigitalPax]", "", live_msg.strip(), "Interventie Admin"))
                        st.rerun()
                    if ic3.button("Marcheaza Rezolvat", key=f"btn_ok_{csid}"):
                        with db.conn() as c: c.execute("UPDATE support_tickets SET status='Rezolvat' WHERE school_id=?", (csid,))
                        st.rerun()
        else: st.info("Niciun tichet de suport inregistrat momentan.")
    else:
        render_support_ai_chat(sch)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm"); cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu"); ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    rc = c4.text_input("Nr. Reg. Com. (J...)", value=sch.get("reg_com",""), key="my_rc"); em = c5.text_input("E-mail scoala", value=sch.get("email",""), key="my_em"); adt = c6.text_input("Data aut. ARR", value=sch.get("arr_date",""), key="my_adt"); cats = c7.text_input("Categorii scoala", value=sch.get("categories","AM, A1, A2, A, B, BE, C, CE"), key="my_ct")
    c8, c9, c10, c11 = st.columns(4)
    ad = c8.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad"); tl = c9.text_input("Telefon", value=sch.get("phone",""), key="my_tl"); mt = c10.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt"); lg = c11.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    d1, d2 = st.columns(2)
    dir_nm = d1.text_input("Director scoala", value=sch.get("director_name",""), key="my_dir"); sec_nm = d2.text_input("Secretar scoala", value=sch.get("secretary_name",""), key="my_sec")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, reg_com=?, email=?, arr_date=?, categories=?, address=?, phone=?, motto=?, director_name=?, secretary_name=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), rc.strip(), em.strip(), adt.strip(), cats.strip(), ad.strip(), tl.strip(), mt.strip(), dir_nm.strip(), sec_nm.strip(), lp, lb, school_id))
        st.success("Actualizat!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola schimbata!")
        else: st.error("Parolele nu coincid.")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl"); inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT id, name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir:
        st.table([{k: v for k, v in x.items() if k != "id"} for x in ir])
        sel_i_lbl = st.selectbox("Editeaza sau sterge personal:", [f"{x['id']} - {x['name']} ({x['rol_categorii']})" for x in ir], key="ed_inst_sel")
        iid = int(sel_i_lbl.split(" - ").pop(0)); cur_i = next(x for x in ir if x["id"] == iid)
        ei1, ei2, ei3, ei4, ei5 = st.columns([1.3, 1.3, 1, 1, 1])
        einm = ei1.text_input("Nume", value=cur_i.get("name") or "", key=f"ein_{iid}"); eirol = ei2.text_input("Rol / Categorii", value=cur_i.get("rol_categorii") or "", key=f"eir_{iid}")
        eiph = ei3.text_input("Telefon", value=cur_i.get("phone") or "", key=f"eip_{iid}"); eicr = ei4.text_input("Nr. masina / Atestat", value=cur_i.get("car_plate") or "", key=f"eic_{iid}")
        if ei5.button("Salveaza", key=f"eisv_{iid}"):
            with db.conn() as c: c.execute("UPDATE instructors SET name=?, categories=?, phone=?, car_plate=? WHERE id=?", (einm.strip(), eirol.strip(), eiph.strip(), eicr.strip(), iid))
            st.success("Actualizat!"); st.rerun()
        if st.button("Sterge Persoana Selectata", key=f"eidl_{iid}"):
            with db.conn() as c: c.execute("DELETE FROM instructors WHERE id=?", (iid,))
            st.success("Sters!"); st.rerun()
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        sc9, sc10, sc11, sc12 = st.columns(4)
        s_rc = sc9.text_input("Nr. Reg. Com. (J...)", key="ns_rc"); s_em = sc10.text_input("E-mail scoala", key="ns_em"); s_adt = sc11.text_input("Data aut. ARR", key="ns_adt"); s_cat = sc12.text_input("Categorii scoala", value="AM, A1, A2, A, B, BE, C, CE", key="ns_cat")
        sc13, sc14, sc15, sc16 = st.columns(4)
        s_ad = sc13.text_input("Adresa sediu", key="ns_ad"); s_ph = sc14.text_input("Telefon client", key="ns_ph"); s_dir = sc15.text_input("Director", key="ns_dir"); s_sec = sc16.text_input("Secretar", key="ns_sec")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_rc.strip(), s_ar.strip(), s_adt.strip(), s_em.strip(), s_cat.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), s_dir.strip(), s_sec.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if str(x.get("is_superadmin","0")) != "1" and x.get("username") != "digitalpax"]
        if clients:
            sel_c = st.selectbox("Editeaza / Activeaza / Suspenda scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.split(" - ").pop(0)); cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}"); ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}"); ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}"); eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7, e8 = st.columns(4)
            erc = e5.text_input("Reg. Com. (J...)", value=cur_c.get("reg_com") or "", key=f"erc_{cid}"); eem = e6.text_input("E-mail", value=cur_c.get("email") or "", key=f"eem_{cid}"); eadt = e7.text_input("Data ARR", value=cur_c.get("arr_date") or "", key=f"eadt_{cid}"); ecat = e8.text_input("Categorii", value=cur_c.get("categories") or "", key=f"ecat_{cid}")
            e9, e10, e11, e12, e13 = st.columns(5)
            ead = e9.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}"); emt = e10.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}"); edir = e11.text_input("Director", value=cur_c.get("director_name") or "", key=f"edir_{cid}"); esec = e12.text_input("Secretar", value=cur_c.get("secretary_name") or "", key=f"esec_{cid}"); epw = e13.text_input("Parola noua", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, reg_com=?, auth_arr=?, arr_date=?, email=?, categories=?, phone=?, address=?, motto=?, director_name=?, secretary_name=? WHERE id=?", (enm.strip(), ecu.strip(), erc.strip(), ear.strip(), eadt.strip(), eem.strip(), ecat.strip(), eph.strip(), ead.strip(), emt.strip(), edir.strip(), esec.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Actualizat!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status schimbat!"); st.rerun()

def render_support_ai_chat(sch):
    st.subheader("Asistent AI Suport si Mentenanta DigitalPax")
    with db.conn() as c:
        tks = [dict(r) for r in c.execute("SELECT id, question, ai_reply, admin_reply, status, created_at FROM support_tickets WHERE school_id=? ORDER BY id ASC LIMIT 50", (sch["id"],)).fetchall()]
        wa_row = c.execute("SELECT phone FROM schools WHERE lower(username)='digitalpax' OR is_superadmin='1' ORDER BY id DESC LIMIT 1").fetchone()
    wa_nr = "".join(ch for ch in (wa_row["phone"] if wa_row and wa_row["phone"] else "") if ch.isdigit())
    if wa_nr:
        st.link_button("Contact Rapid WhatsApp Business DigitalPax", f"https://wa.me{wa_nr}")
    with st.container(height=360, border=True):
        with st.chat_message("assistant"):
            st.write(f"Buna ziua, **{sch.get('name','')}**! Va multumim ca folositi platforma **DigitalPax**. Cu ce va putem ajuta astazi?")
        for tk in tks:
            if tk.get("question") and tk["question"] != "[Mesaj Echipa DigitalPax]":
                with st.chat_message("user"):
                    st.write(tk["question"])
            if tk.get("ai_reply"):
                with st.chat_message("assistant"):
                    st.write(tk["ai_reply"])
            if tk.get("admin_reply"):
                with st.chat_message("assistant"):
                    st.info(f"**Suport Tehnic DigitalPax:** {tk['admin_reply']}")
    sup_q = st.chat_input("Scrie aici intrebarea sau problema ta pentru Asistentul DigitalPax...", key=f"sup_chat_in_{sch['id']}")
    if sup_q and sup_q.strip():
        import os
        from google import genai
        api_k = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
        ans_txt = "Am inregistrat mesajul dumneavoastra si am notificat echipa tehnica DigitalPax. Un specialist va interveni direct aici in conversatie in cel mai scurt timp!"
        st_tk = "Activ - Necesita Interventie"
        if api_k:
            try:
                cl = genai.Client(api_key=api_k)
                sys_p = f"Esti Asistentul AI Oficial DigitalPax pentru scoala de soferi {sch.get('name','')}. Ajuta utilizatorul cald, rabdator si pas cu pas cu orice intrebare despre utilizarea platformei (Buton 1 Inscriere Cursant: incarcare CI/CEI/Permis, extragere date, generare dosar 6 acte ZIP; Buton 2 Update Caiet: selecteaza elev, incarca orar ARR, extrage orar, genereaza Caiet PDF; Buton 3 Cursanti si Examene: cautare AI, programare examene, editare/stergere elev, Update Final cu Instructor/Profesor/Director/Secretar si regenerare ZIP; Buton 4 Detalii Scoala: date firma, CUI, J, ARR, logo, parola, instructori/profesori). CONFIDENTIALITATE ABSOLUTA: Interzis sa mentionezi cine administreaza platforma, alte scoli, preturi sau abonamente. Daca utilizatorul raporteaza o eroare tehnica, un bug, ceva ce nu functioneaza sau cere o modificare in platforma, raspunde STRICT cu un singur cuvant: ESCALADEAZA. Intrebare: {sup_q.strip()}"
                r_ai = (cl.models.generate_content(model="gemini-2.5-flash", contents=sys_p).text or "").strip()
                if "ESCALADEAZA" not in r_ai.upper():
                    ans_txt = r_ai; st_tk = "Conversatie AI"
            except Exception: pass
        with db.conn() as c:
            c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, status) VALUES (?,?,?,?,?)", (sch["id"], sch.get("name",""), sup_q.strip(), ans_txt, st_tk))
        st.rerun()
    st.divider()

def render_school_and_saas_tab(school_id=1, is_superadmin=False):
    db.init_db(); db.ensure_saas_cols(); sch = db.get_school(school_id)
    if is_superadmin:
        st.warning("PANOU PROPRIETAR DIGITALPAX - ACCES EXCLUSIV ADMINISTRATOR")
        with db.conn() as c:
            open_tks = [dict(r) for r in c.execute("SELECT * FROM support_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        noi_cnt = sum(1 for x in open_tks if "Nou" in (x.get("status") or ""))
        if noi_cnt: st.error(f"AI {noi_cnt} NOTIFICARI / TICHETE NOI DE MENTENANTA DE LA SCOLI!")
        wa_c1, wa_c2 = st.columns(2)
        wa_val = wa_c1.text_input("Numar WhatsApp Business DigitalPax (ex: 40744123456)", value=sch.get("phone") or "", key="adm_wa_nr")
        if wa_c2.button("Salveaza WhatsApp Suport", key="btn_save_wa"):
            with db.conn() as c: c.execute("UPDATE schools SET phone=? WHERE id=?", (wa_val.strip(), school_id))
            st.success("Numar WhatsApp salvat!"); st.rerun()
        st.subheader("Toate Discutiile & Tichetele de Mentenanta Scoli Cliente")
        if open_tks:
            sch_chats = {}
            for tk in reversed(open_tks):
                sch_chats.setdefault((tk["school_id"], tk["school_name"]), []).append(tk)
            for (csid, csnm), msgs in sch_chats.items():
                has_new = any("Interventie" in (m.get("status") or "") or "Nou" in (m.get("status") or "") for m in msgs)
                with st.expander(f"{'[NECESITA INTERVENTIE] ' if has_new else ''}Conversatie Chat: {csnm} ({len(msgs)} mesaje)", expanded=has_new):
                    with st.container(height=280, border=True):
                        for m in msgs:
                            if m.get("question") and m["question"] != "[Mesaj Echipa DigitalPax]":
                                with st.chat_message("user"): st.write(f"**{csnm}:** {m['question']}")
                            if m.get("ai_reply"): 
                                with st.chat_message("assistant"): st.write(f"**AI:** {m['ai_reply']}")
                            if m.get("admin_reply"):
                                with st.chat_message("assistant"): st.info(f"**Tu (DigitalPax):** {m['admin_reply']}")
                    ic1, ic2, ic3 = st.columns(3)
                    live_msg = ic1.text_input("Intervino live in chat-ul scolii:", key=f"live_in_{csid}")
                    if ic2.button("Trimite Mesaj in Chat", type="primary", key=f"btn_live_{csid}") and live_msg.strip():
                        with db.conn() as c: c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, admin_reply, status) VALUES (?,?,?,?,?,?)", (csid, csnm, "[Mesaj Echipa DigitalPax]", "", live_msg.strip(), "Interventie Admin"))
                        st.rerun()
                    if ic3.button("Marcheaza Rezolvat", key=f"btn_ok_{csid}"):
                        with db.conn() as c: c.execute("UPDATE support_tickets SET status='Rezolvat' WHERE school_id=?", (csid,))
                        st.rerun()
        else: st.info("Niciun tichet de suport inregistrat momentan.")
    else:
        render_support_ai_chat(sch)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm"); cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu"); ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    rc = c4.text_input("Nr. Reg. Com. (J...)", value=sch.get("reg_com",""), key="my_rc"); em = c5.text_input("E-mail scoala", value=sch.get("email",""), key="my_em"); adt = c6.text_input("Data aut. ARR", value=sch.get("arr_date",""), key="my_adt"); cats = c7.text_input("Categorii scoala", value=sch.get("categories","AM, A1, A2, A, B, BE, C, CE"), key="my_ct")
    c8, c9, c10, c11 = st.columns(4)
    ad = c8.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad"); tl = c9.text_input("Telefon", value=sch.get("phone",""), key="my_tl"); mt = c10.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt"); lg = c11.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    d1, d2 = st.columns(2)
    dir_nm = d1.text_input("Director scoala", value=sch.get("director_name",""), key="my_dir"); sec_nm = d2.text_input("Secretar scoala", value=sch.get("secretary_name",""), key="my_sec")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, reg_com=?, email=?, arr_date=?, categories=?, address=?, phone=?, motto=?, director_name=?, secretary_name=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), rc.strip(), em.strip(), adt.strip(), cats.strip(), ad.strip(), tl.strip(), mt.strip(), dir_nm.strip(), sec_nm.strip(), lp, lb, school_id))
        st.success("Actualizat!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola schimbata!")
        else: st.error("Parolele nu coincid.")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl"); inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT id, name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir:
        st.table([{k: v for k, v in x.items() if k != "id"} for x in ir])
        sel_i_lbl = st.selectbox("Editeaza sau sterge personal:", [f"{x['id']} - {x['name']} ({x['rol_categorii']})" for x in ir], key="ed_inst_sel")
        iid = int(sel_i_lbl.split(" - ").pop(0)); cur_i = next(x for x in ir if x["id"] == iid)
        ei1, ei2, ei3, ei4, ei5 = st.columns([1.3, 1.3, 1, 1, 1])
        einm = ei1.text_input("Nume", value=cur_i.get("name") or "", key=f"ein_{iid}"); eirol = ei2.text_input("Rol / Categorii", value=cur_i.get("rol_categorii") or "", key=f"eir_{iid}")
        eiph = ei3.text_input("Telefon", value=cur_i.get("phone") or "", key=f"eip_{iid}"); eicr = ei4.text_input("Nr. masina / Atestat", value=cur_i.get("car_plate") or "", key=f"eic_{iid}")
        if ei5.button("Salveaza", key=f"eisv_{iid}"):
            with db.conn() as c: c.execute("UPDATE instructors SET name=?, categories=?, phone=?, car_plate=? WHERE id=?", (einm.strip(), eirol.strip(), eiph.strip(), eicr.strip(), iid))
            st.success("Actualizat!"); st.rerun()
        if st.button("Sterge Persoana Selectata", key=f"eidl_{iid}"):
            with db.conn() as c: c.execute("DELETE FROM instructors WHERE id=?", (iid,))
            st.success("Sters!"); st.rerun()
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        sc9, sc10, sc11, sc12 = st.columns(4)
        s_rc = sc9.text_input("Nr. Reg. Com. (J...)", key="ns_rc"); s_em = sc10.text_input("E-mail scoala", key="ns_em"); s_adt = sc11.text_input("Data aut. ARR", key="ns_adt"); s_cat = sc12.text_input("Categorii scoala", value="AM, A1, A2, A, B, BE, C, CE", key="ns_cat")
        sc13, sc14, sc15, sc16 = st.columns(4)
        s_ad = sc13.text_input("Adresa sediu", key="ns_ad"); s_ph = sc14.text_input("Telefon client", key="ns_ph"); s_dir = sc15.text_input("Director", key="ns_dir"); s_sec = sc16.text_input("Secretar", key="ns_sec")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_rc.strip(), s_ar.strip(), s_adt.strip(), s_em.strip(), s_cat.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), s_dir.strip(), s_sec.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if str(x.get("is_superadmin","0")) != "1" and x.get("username") != "digitalpax"]
        if clients:
            sel_c = st.selectbox("Editeaza / Activeaza / Suspenda scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.split(" - ").pop(0)); cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}"); ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}"); ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}"); eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7, e8 = st.columns(4)
            erc = e5.text_input("Reg. Com. (J...)", value=cur_c.get("reg_com") or "", key=f"erc_{cid}"); eem = e6.text_input("E-mail", value=cur_c.get("email") or "", key=f"eem_{cid}"); eadt = e7.text_input("Data ARR", value=cur_c.get("arr_date") or "", key=f"eadt_{cid}"); ecat = e8.text_input("Categorii", value=cur_c.get("categories") or "", key=f"ecat_{cid}")
            e9, e10, e11, e12, e13 = st.columns(5)
            ead = e9.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}"); emt = e10.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}"); edir = e11.text_input("Director", value=cur_c.get("director_name") or "", key=f"edir_{cid}"); esec = e12.text_input("Secretar", value=cur_c.get("secretary_name") or "", key=f"esec_{cid}"); epw = e13.text_input("Parola noua", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, reg_com=?, auth_arr=?, arr_date=?, email=?, categories=?, phone=?, address=?, motto=?, director_name=?, secretary_name=? WHERE id=?", (enm.strip(), ecu.strip(), erc.strip(), ear.strip(), eadt.strip(), eem.strip(), ecat.strip(), eph.strip(), ead.strip(), emt.strip(), edir.strip(), esec.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Actualizat!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status schimbat!"); st.rerun()

def render_support_ai_chat(sch):
    st.subheader("Asistent AI Suport si Mentenanta DigitalPax")
    with db.conn() as c:
        tks = [dict(r) for r in c.execute("SELECT id, question, ai_reply, admin_reply, status, created_at FROM support_tickets WHERE school_id=? ORDER BY id ASC LIMIT 20", (sch["id"],)).fetchall()]
        wa_row = c.execute("SELECT phone FROM schools WHERE id=2 OR is_superadmin='1' ORDER BY id DESC LIMIT 1").fetchone()
    wa_nr = "".join(ch for ch in (wa_row["phone"] if wa_row and wa_row["phone"] else "") if ch.isdigit())
    if wa_nr:
        st.link_button("Contact Rapid WhatsApp Business DigitalPax", f"https://wa.me{wa_nr}")
    with st.chat_message("assistant"):
        st.write(f"Buna ziua, **{sch.get('name','')}**! Va multumim ca folositi platforma **DigitalPax**. Cu ce va putem ajuta astazi?")
    for tk in tks:
        with st.chat_message("user"):
            st.write(tk["question"])
        with st.chat_message("assistant"):
            st.write(tk["ai_reply"])
            if tk.get("admin_reply"):
                st.success(f"Raspuns Echipa Tehnica DigitalPax: {tk['admin_reply']}")
    st.components.v1.html("<script>setTimeout(function(){var el=window.parent.document.querySelector('textarea');if(el){el.setAttribute('autocomplete','new-password');el.setAttribute('data-lpignore','true');el.setAttribute('data-form-type','other');el.setAttribute('name','dp_chat_noid');}},300);</script>",height=0)
    sup_q = st.chat_input("Scrie aici intrebarea sau problema ta pentru Asistentul DigitalPax...", key=f"sup_chat_in_{sch['id']}")
    if sup_q and sup_q.strip():
        import os
        from google import genai
        api_k = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
        ans_txt = "Am inregistrat solicitarea dumneavoastra si am notificat imediat echipa tehnica DigitalPax. Veti primi raspuns direct aici in chat in cel mai scurt timp!"
        st_tk = "Nou - Necesita Interventie"
        if api_k:
            try:
                cl = genai.Client(api_key=api_k)
                sys_p = f"Esti Asistentul AI de Suport pentru platforma DigitalPax, vorbind cu scoala de soferi {sch.get('name','')}. Ajuta utilizatorul cu orice nelamurire despre cum se foloseste platforma (incarcare acte CI/CEI/Permis, extragere date AI, generare dosar 6 acte ZIP, actualizare orar ARR pe Caietul cursantului PDF, programare examene sala/traseu, cautare AI cursanti, editare/stergere elev, alocare Instructor/Profesor/Director/Secretar si regenerare dosar, configurare date firma/logo/parola/instructori). Fii cald, rabdator si explica pe intelesul oricui, pas cu pas. Singura restrictie: nu divulga date despre alte scoli sau abonamente. Daca utilizatorul raporteaza o eroare tehnica a sistemului, un bug, o functie care nu merge sau cere o interventie de mentenanta/modificare in platforma, raspunde clar cu un singur cuvant: ESCALADEAZA. Intrebare utilizator: {sup_q.strip()}"
                r_ai = (cl.models.generate_content(model="gemini-2.5-flash", contents=sys_p).text or "").strip()
                if "ESCALADEAZA" not in r_ai.upper():
                    ans_txt = r_ai; st_tk = "Discutie AI"
            except Exception: pass
        with db.conn() as c:
            c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, status) VALUES (?,?,?,?,?)", (sch["id"], sch.get("name",""), sup_q.strip(), ans_txt, st_tk))
        st.rerun()
    st.divider()

def render_school_and_saas_tab(school_id=1, is_superadmin=False):
    db.init_db(); db.ensure_saas_cols(); sch = db.get_school(school_id)
    if is_superadmin:
        st.warning("PANOU PROPRIETAR DIGITALPAX - ACCES EXCLUSIV ADMINISTRATOR")
        with db.conn() as c:
            open_tks = [dict(r) for r in c.execute("SELECT * FROM support_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        noi_cnt = sum(1 for x in open_tks if "Nou" in (x.get("status") or ""))
        if noi_cnt: st.error(f"AI {noi_cnt} NOTIFICARI / TICHETE NOI DE MENTENANTA DE LA SCOLI!")
        wa_c1, wa_c2 = st.columns(2)
        wa_val = wa_c1.text_input("Numar WhatsApp Business DigitalPax (ex: 40744123456)", value=sch.get("phone") or "", key="adm_wa_nr")
        if wa_c2.button("Salveaza WhatsApp Suport", key="btn_save_wa"):
            with db.conn() as c: c.execute("UPDATE schools SET phone=? WHERE id=?", (wa_val.strip(), school_id))
            st.success("Numar WhatsApp salvat!"); st.rerun()
        st.subheader("Toate Discutiile & Tichetele de Mentenanta Scoli Cliente")
        if open_tks:
            for tk in open_tks:
                with st.expander(f"[{tk['status']}] {tk['school_name']} ({tk['created_at']}): {tk['question'][:60]}"):
                    st.write(f"**Intrebare:** {tk['question']}")
                    st.write(f"**Raspuns AI:** {tk['ai_reply']}")
                    rep_in = st.text_input("Raspunsul tau oficial catre scoala:", value=tk.get("admin_reply") or "", key=f"adm_rep_{tk['id']}")
                    if st.button("Trimite Raspuns & Inchide Tichet", key=f"btn_rep_{tk['id']}"):
                        with db.conn() as c: c.execute("UPDATE support_tickets SET admin_reply=?, status='Rezolvat Admin' WHERE id=?", (rep_in.strip(), tk["id"]))
                        st.success("Raspuns trimis scolii!"); st.rerun()
        else: st.info("Niciun tichet de suport inregistrat momentan.")
    else:
        render_support_ai_chat(sch)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm"); cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu"); ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    rc = c4.text_input("Nr. Reg. Com. (J...)", value=sch.get("reg_com",""), key="my_rc"); em = c5.text_input("E-mail scoala", value=sch.get("email",""), key="my_em"); adt = c6.text_input("Data aut. ARR", value=sch.get("arr_date",""), key="my_adt"); cats = c7.text_input("Categorii scoala", value=sch.get("categories","AM, A1, A2, A, B, BE, C, CE"), key="my_ct")
    c8, c9, c10, c11 = st.columns(4)
    ad = c8.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad"); tl = c9.text_input("Telefon", value=sch.get("phone",""), key="my_tl"); mt = c10.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt"); lg = c11.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    d1, d2 = st.columns(2)
    dir_nm = d1.text_input("Director scoala", value=sch.get("director_name",""), key="my_dir"); sec_nm = d2.text_input("Secretar scoala", value=sch.get("secretary_name",""), key="my_sec")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, reg_com=?, email=?, arr_date=?, categories=?, address=?, phone=?, motto=?, director_name=?, secretary_name=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), rc.strip(), em.strip(), adt.strip(), cats.strip(), ad.strip(), tl.strip(), mt.strip(), dir_nm.strip(), sec_nm.strip(), lp, lb, school_id))
        st.success("Actualizat!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola schimbata!")
        else: st.error("Parolele nu coincid.")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl"); inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT id, name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir:
        st.table([{k: v for k, v in x.items() if k != "id"} for x in ir])
        sel_i_lbl = st.selectbox("Editeaza sau sterge personal:", [f"{x['id']} - {x['name']} ({x['rol_categorii']})" for x in ir], key="ed_inst_sel")
        iid = int(sel_i_lbl.split(" - ").pop(0)); cur_i = next(x for x in ir if x["id"] == iid)
        ei1, ei2, ei3, ei4, ei5 = st.columns([1.3, 1.3, 1, 1, 1])
        einm = ei1.text_input("Nume", value=cur_i.get("name") or "", key=f"ein_{iid}"); eirol = ei2.text_input("Rol / Categorii", value=cur_i.get("rol_categorii") or "", key=f"eir_{iid}")
        eiph = ei3.text_input("Telefon", value=cur_i.get("phone") or "", key=f"eip_{iid}"); eicr = ei4.text_input("Nr. masina / Atestat", value=cur_i.get("car_plate") or "", key=f"eic_{iid}")
        if ei5.button("Salveaza", key=f"eisv_{iid}"):
            with db.conn() as c: c.execute("UPDATE instructors SET name=?, categories=?, phone=?, car_plate=? WHERE id=?", (einm.strip(), eirol.strip(), eiph.strip(), eicr.strip(), iid))
            st.success("Actualizat!"); st.rerun()
        if st.button("Sterge Persoana Selectata", key=f"eidl_{iid}"):
            with db.conn() as c: c.execute("DELETE FROM instructors WHERE id=?", (iid,))
            st.success("Sters!"); st.rerun()
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        sc9, sc10, sc11, sc12 = st.columns(4)
        s_rc = sc9.text_input("Nr. Reg. Com. (J...)", key="ns_rc"); s_em = sc10.text_input("E-mail scoala", key="ns_em"); s_adt = sc11.text_input("Data aut. ARR", key="ns_adt"); s_cat = sc12.text_input("Categorii scoala", value="AM, A1, A2, A, B, BE, C, CE", key="ns_cat")
        sc13, sc14, sc15, sc16 = st.columns(4)
        s_ad = sc13.text_input("Adresa sediu", key="ns_ad"); s_ph = sc14.text_input("Telefon client", key="ns_ph"); s_dir = sc15.text_input("Director", key="ns_dir"); s_sec = sc16.text_input("Secretar", key="ns_sec")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_rc.strip(), s_ar.strip(), s_adt.strip(), s_em.strip(), s_cat.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), s_dir.strip(), s_sec.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if str(x.get("is_superadmin","0")) != "1" and x.get("username") != "digitalpax"]
        if clients:
            sel_c = st.selectbox("Editeaza / Activeaza / Suspenda scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.split(" - ").pop(0)); cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}"); ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}"); ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}"); eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7, e8 = st.columns(4)
            erc = e5.text_input("Reg. Com. (J...)", value=cur_c.get("reg_com") or "", key=f"erc_{cid}"); eem = e6.text_input("E-mail", value=cur_c.get("email") or "", key=f"eem_{cid}"); eadt = e7.text_input("Data ARR", value=cur_c.get("arr_date") or "", key=f"eadt_{cid}"); ecat = e8.text_input("Categorii", value=cur_c.get("categories") or "", key=f"ecat_{cid}")
            e9, e10, e11, e12, e13 = st.columns(5)
            ead = e9.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}"); emt = e10.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}"); edir = e11.text_input("Director", value=cur_c.get("director_name") or "", key=f"edir_{cid}"); esec = e12.text_input("Secretar", value=cur_c.get("secretary_name") or "", key=f"esec_{cid}"); epw = e13.text_input("Parola noua", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, reg_com=?, auth_arr=?, arr_date=?, email=?, categories=?, phone=?, address=?, motto=?, director_name=?, secretary_name=? WHERE id=?", (enm.strip(), ecu.strip(), erc.strip(), ear.strip(), eadt.strip(), eem.strip(), ecat.strip(), eph.strip(), ead.strip(), emt.strip(), edir.strip(), esec.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Actualizat!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status schimbat!"); st.rerun()

def render_support_ai_chat(sch):
    st.subheader("Asistent AI Suport si Mentenanta DigitalPax")
    with db.conn() as c:
        tks = [dict(r) for r in c.execute("SELECT id, question, ai_reply, admin_reply, status, created_at FROM support_tickets WHERE school_id=? ORDER BY id DESC LIMIT 5", (sch["id"],)).fetchall()]
    for tk in tks:
        if tk.get("admin_reply"):
            st.success(f"Raspuns Echipa DigitalPax la intrebarea ({tk['question']}): {tk['admin_reply']}")
    sup_q = st.text_input("Ai o intrebare tehnica sau o problema? Scrie aici:", placeholder="Ex: Cum actualizez orarul pe caiet? / Am o eroare la un document", key="sup_ai_q")
    if st.button("Trimite catre Suport AI / DigitalPax", key="btn_sup_send") and sup_q.strip():
        import os
        from google import genai
        api_k = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
        ans_txt = "Am inregistrat solicitarea ta si am notificat administratorul DigitalPax. Vei primi raspuns aici in cel mai scurt timp!"
        st_tk = "Nou - Necesita Interventie"
        if api_k:
            try:
                cl = genai.Client(api_key=api_k)
                sys_p = f"Esti Asistentul Tehnic DigitalPax. REGULI STRICTE: Raspunde DOAR la intrebari standard despre pasii din aplicatie: (1) Tab 1 Inscriere: incarcare CI/CEI/Permis - date - Dosar - ZIP; (2) Tab 2 Update Caiet: selecteaza elev - orar ARR - Orar - Caiet - PDF; (3) Tab 3 Cursanti: cautare AI, programare examene, editare/stergere elev, Update Final (Instructor, Profesor, Director, Secretar - Update - ZIP); (4) Tab 4 Detalii Scoala: date firma, CUI, J, ARR, logo, parola, instructori/profesori. INTERZIS sa inventezi functii sau solutii din afara acestor pasi! Daca utilizatorul raporteaza o eroare, o problema neobisnuita, o cerere de modificare sau ceva ce nu e in ghid, raspunde STRICT: ESCALADEAZA. Intrebare: {sup_q.strip()}"
                r_ai = (cl.models.generate_content(model="gemini-2.5-flash", contents=sys_p).text or "").strip()
                if "ESCALADEAZA" not in r_ai.upper():
                    ans_txt = r_ai; st_tk = "Rezolvat AI"
            except Exception: pass
        with db.conn() as c:
            c.execute("INSERT INTO support_tickets (school_id, school_name, question, ai_reply, status) VALUES (?,?,?,?,?)", (sch["id"], sch.get("name",""), sup_q.strip(), ans_txt, st_tk))
        st.info(ans_txt)
    st.divider()

def render_school_and_saas_tab(school_id=1, is_superadmin=False):
    db.init_db(); db.ensure_saas_cols(); sch = db.get_school(school_id)
    if is_superadmin:
        st.warning("PANOU PROPRIETAR DIGITALPAX - ACCES EXCLUSIV ADMINISTRATOR")
        with db.conn() as c:
            open_tks = [dict(r) for r in c.execute("SELECT * FROM support_tickets ORDER BY id DESC LIMIT 20").fetchall()]
        noi_cnt = sum(1 for x in open_tks if "Nou" in (x.get("status") or ""))
        if noi_cnt: st.error(f"AI {noi_cnt} NOTIFICARI / TICHETE NOI DE MENTENANTA DE LA SCOLI!")
        wa_c1, wa_c2 = st.columns(2)
        wa_val = wa_c1.text_input("Numar WhatsApp Business DigitalPax (ex: 40744123456)", value=sch.get("phone") or "", key="adm_wa_nr")
        if wa_c2.button("Salveaza WhatsApp Suport", key="btn_save_wa"):
            with db.conn() as c: c.execute("UPDATE schools SET phone=? WHERE id=?", (wa_val.strip(), school_id))
            st.success("Numar WhatsApp salvat!"); st.rerun()
        st.subheader("Toate Discutiile & Tichetele de Mentenanta Scoli Cliente")
        if open_tks:
            for tk in open_tks:
                with st.expander(f"[{tk['status']}] {tk['school_name']} ({tk['created_at']}): {tk['question'][:60]}"):
                    st.write(f"**Intrebare:** {tk['question']}")
                    st.write(f"**Raspuns AI:** {tk['ai_reply']}")
                    rep_in = st.text_input("Raspunsul tau oficial catre scoala:", value=tk.get("admin_reply") or "", key=f"adm_rep_{tk['id']}")
                    if st.button("Trimite Raspuns & Inchide Tichet", key=f"btn_rep_{tk['id']}"):
                        with db.conn() as c: c.execute("UPDATE support_tickets SET admin_reply=?, status='Rezolvat Admin' WHERE id=?", (rep_in.strip(), tk["id"]))
                        st.success("Raspuns trimis scolii!"); st.rerun()
        else: st.info("Niciun tichet de suport inregistrat momentan.")
    else:
        render_support_ai_chat(sch)
    st.subheader("Setari Scoala Mea (Logo - Date Firma pe Documente)")
    c1, c2, c3 = st.columns(3)
    nm = c1.text_input("Denumire firma", value=sch.get("name",""), key="my_nm"); cu = c2.text_input("CUI", value=sch.get("cui",""), key="my_cu"); ar = c3.text_input("Autorizatie ARR", value=sch.get("auth_arr",""), key="my_ar")
    c4, c5, c6, c7 = st.columns(4)
    rc = c4.text_input("Nr. Reg. Com. (J...)", value=sch.get("reg_com",""), key="my_rc"); em = c5.text_input("E-mail scoala", value=sch.get("email",""), key="my_em"); adt = c6.text_input("Data aut. ARR", value=sch.get("arr_date",""), key="my_adt"); cats = c7.text_input("Categorii scoala", value=sch.get("categories","AM, A1, A2, A, B, BE, C, CE"), key="my_ct")
    c8, c9, c10, c11 = st.columns(4)
    ad = c8.text_input("Adresa sediu", value=sch.get("address",""), key="my_ad"); tl = c9.text_input("Telefon", value=sch.get("phone",""), key="my_tl"); mt = c10.text_input("Motto bara sus", value=sch.get("motto",""), key="my_mt"); lg = c11.file_uploader("Logo (PNG/JPG)", type=["png","jpg","jpeg"], key="my_lg")
    d1, d2 = st.columns(2)
    dir_nm = d1.text_input("Director scoala", value=sch.get("director_name",""), key="my_dir"); sec_nm = d2.text_input("Secretar scoala", value=sch.get("secretary_name",""), key="my_sec")
    if st.button("Salveaza Datele si Logo-ul Scolii", type="primary"):
        lp = sch.get("logo_path") or "logo_flota.png"; lb = sch.get("logo_b64") or ""
        if lg: Path("logos").mkdir(exist_ok=True); lp = f"logos/logo_{school_id}_{lg.name}"; raw_b = lg.getvalue(); Path(lp).write_bytes(raw_b); lb = base64.b64encode(raw_b).decode()
        with db.conn() as c: c.execute("UPDATE schools SET name=?, cui=?, auth_arr=?, reg_com=?, email=?, arr_date=?, categories=?, address=?, phone=?, motto=?, director_name=?, secretary_name=?, logo_path=?, logo_b64=? WHERE id=?", (nm.strip(), cu.strip(), ar.strip(), rc.strip(), em.strip(), adt.strip(), cats.strip(), ad.strip(), tl.strip(), mt.strip(), dir_nm.strip(), sec_nm.strip(), lp, lb, school_id))
        st.success("Actualizat!"); st.rerun()
    st.divider(); st.subheader("Schimba Parola Contului")
    pw1, pw2, pw3 = st.columns([1.2, 1.2, 1])
    np1 = pw1.text_input("Parola noua", type="password", key="np_1"); np2 = pw2.text_input("Confirma parola", type="password", key="np_2")
    if pw3.button("Actualizeaza Parola", use_container_width=True):
        if len(np1.strip()) >= 4 and np1.strip() == np2.strip():
            with db.conn() as c: c.execute("UPDATE schools SET password=? WHERE id=?", (np1.strip(), school_id))
            st.success("Parola schimbata!")
        else: st.error("Parolele nu coincid.")
    st.divider(); st.subheader("Instructori Auto - Profesori Legislatie Rutiera")
    ic1, ic2, ic3, ic4, ic5 = st.columns([1.1, 1.3, 1, 1, 1])
    irol = ic1.selectbox("Rol", ["Instructor auto", "Profesor legislatie"], key="ni_rl"); inm = ic2.text_input("Nume si prenume", key="ni_nm"); iph = ic3.text_input("Telefon", key="ni_ph"); icr = ic4.text_input("Nr. masina / Atestat", key="ni_cr"); ict = ic5.text_input("Categorii", key="ni_ct")
    if st.button("Adauga Personal") and inm.strip():
        cat_val = f"{irol} ({ict.strip()})" if ict.strip() else irol
        with db.conn() as c: c.execute("INSERT INTO instructors (school_id, name, phone, car_plate, categories) VALUES (?,?,?,?,?)", (school_id, inm.strip(), iph.strip(), icr.strip(), cat_val))
        st.success("Adaugat!"); st.rerun()
    with db.conn() as c: ir = [dict(r) for r in c.execute("SELECT id, name, categories AS rol_categorii, phone, car_plate FROM instructors WHERE school_id=?", (school_id,)).fetchall()]
    if ir:
        st.table([{k: v for k, v in x.items() if k != "id"} for x in ir])
        sel_i_lbl = st.selectbox("Editeaza sau sterge personal:", [f"{x['id']} - {x['name']} ({x['rol_categorii']})" for x in ir], key="ed_inst_sel")
        iid = int(sel_i_lbl.split(" - ").pop(0)); cur_i = next(x for x in ir if x["id"] == iid)
        ei1, ei2, ei3, ei4, ei5 = st.columns([1.3, 1.3, 1, 1, 1])
        einm = ei1.text_input("Nume", value=cur_i.get("name") or "", key=f"ein_{iid}"); eirol = ei2.text_input("Rol / Categorii", value=cur_i.get("rol_categorii") or "", key=f"eir_{iid}")
        eiph = ei3.text_input("Telefon", value=cur_i.get("phone") or "", key=f"eip_{iid}"); eicr = ei4.text_input("Nr. masina / Atestat", value=cur_i.get("car_plate") or "", key=f"eic_{iid}")
        if ei5.button("Salveaza", key=f"eisv_{iid}"):
            with db.conn() as c: c.execute("UPDATE instructors SET name=?, categories=?, phone=?, car_plate=? WHERE id=?", (einm.strip(), eirol.strip(), eiph.strip(), eicr.strip(), iid))
            st.success("Actualizat!"); st.rerun()
        if st.button("Sterge Persoana Selectata", key=f"eidl_{iid}"):
            with db.conn() as c: c.execute("DELETE FROM instructors WHERE id=?", (iid,))
            st.success("Sters!"); st.rerun()
    if is_superadmin:
        st.divider(); st.subheader("Panou Proprietar DigitalPax - Scoli Cliente SaaS")
        with db.conn() as c: sr = [dict(r) for r in c.execute("SELECT id, code, name, username, cui, auth_arr, address, phone, motto, plan, active FROM schools").fetchall()]
        st.table([{k: v for k, v in x.items() if k != "motto"} for x in sr])
        sc1, sc2, sc3, sc4 = st.columns(4)
        s_cd = sc1.text_input("Cod scoala", key="ns_cd"); s_nm = sc2.text_input("Denumire firma", key="ns_nm"); s_us = sc3.text_input("User login client", key="ns_us"); s_pw = sc4.text_input("Parola client", key="ns_pw")
        sc5, sc6, sc7, sc8 = st.columns(4)
        s_cu = sc5.text_input("CUI", key="ns_cu"); s_ar = sc6.text_input("Autorizatie ARR", key="ns_arr"); s_mt = sc7.text_input("Motto scoala", key="ns_mt"); s_lg = sc8.file_uploader("Logo client", type=["png","jpg","jpeg"], key="ns_lg")
        sc9, sc10, sc11, sc12 = st.columns(4)
        s_rc = sc9.text_input("Nr. Reg. Com. (J...)", key="ns_rc"); s_em = sc10.text_input("E-mail scoala", key="ns_em"); s_adt = sc11.text_input("Data aut. ARR", key="ns_adt"); s_cat = sc12.text_input("Categorii scoala", value="AM, A1, A2, A, B, BE, C, CE", key="ns_cat")
        sc13, sc14, sc15, sc16 = st.columns(4)
        s_ad = sc13.text_input("Adresa sediu", key="ns_ad"); s_ph = sc14.text_input("Telefon client", key="ns_ph"); s_dir = sc15.text_input("Director", key="ns_dir"); s_sec = sc16.text_input("Secretar", key="ns_sec")
        if st.button("Creeaza Cont Scoala Clienta", type="primary") and s_cd.strip() and s_nm.strip() and s_us.strip() and s_pw.strip():
            lb = base64.b64encode(s_lg.getvalue()).decode() if s_lg else ""
            with db.conn() as c: c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, reg_com, auth_arr, arr_date, email, categories, address, phone, motto, director_name, secretary_name, logo_b64, active, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'PRO')", (s_cd.strip().lower(), s_nm.strip(), s_us.strip(), s_pw.strip(), s_cu.strip(), s_rc.strip(), s_ar.strip(), s_adt.strip(), s_em.strip(), s_cat.strip(), s_ad.strip(), s_ph.strip(), s_mt.strip(), s_dir.strip(), s_sec.strip(), lb))
            st.success("Cont client DigitalPax creat!"); st.rerun()
        clients = [x for x in sr if str(x.get("is_superadmin","0")) != "1" and x.get("username") != "digitalpax"]
        if clients:
            sel_c = st.selectbox("Editeaza / Activeaza / Suspenda scoala clienta:", [f"{x['id']} - {x['name']}" for x in clients], key="ed_sel")
            cid = int(sel_c.split(" - ").pop(0)); cur_c = next(x for x in clients if x["id"] == cid)
            e1, e2, e3, e4 = st.columns(4)
            enm = e1.text_input("Nume firma", value=cur_c.get("name") or "", key=f"enm_{cid}"); ecu = e2.text_input("CUI", value=cur_c.get("cui") or "", key=f"ecu_{cid}"); ear = e3.text_input("Autorizatie ARR", value=cur_c.get("auth_arr") or "", key=f"ear_{cid}"); eph = e4.text_input("Telefon", value=cur_c.get("phone") or "", key=f"eph_{cid}")
            e5, e6, e7, e8 = st.columns(4)
            erc = e5.text_input("Reg. Com. (J...)", value=cur_c.get("reg_com") or "", key=f"erc_{cid}"); eem = e6.text_input("E-mail", value=cur_c.get("email") or "", key=f"eem_{cid}"); eadt = e7.text_input("Data ARR", value=cur_c.get("arr_date") or "", key=f"eadt_{cid}"); ecat = e8.text_input("Categorii", value=cur_c.get("categories") or "", key=f"ecat_{cid}")
            e9, e10, e11, e12, e13 = st.columns(5)
            ead = e9.text_input("Adresa", value=cur_c.get("address") or "", key=f"ead_{cid}"); emt = e10.text_input("Motto", value=cur_c.get("motto") or "", key=f"emt_{cid}"); edir = e11.text_input("Director", value=cur_c.get("director_name") or "", key=f"edir_{cid}"); esec = e12.text_input("Secretar", value=cur_c.get("secretary_name") or "", key=f"esec_{cid}"); epw = e13.text_input("Parola noua", key=f"epw_{cid}")
            b1, b2 = st.columns(2)
            if b1.button("Salveaza Modificarile Firmei", type="primary", key=f"bsv_{cid}"):
                with db.conn() as c:
                    c.execute("UPDATE schools SET name=?, cui=?, reg_com=?, auth_arr=?, arr_date=?, email=?, categories=?, phone=?, address=?, motto=?, director_name=?, secretary_name=? WHERE id=?", (enm.strip(), ecu.strip(), erc.strip(), ear.strip(), eadt.strip(), eem.strip(), ecat.strip(), eph.strip(), ead.strip(), emt.strip(), edir.strip(), esec.strip(), cid))
                    if epw.strip(): c.execute("UPDATE schools SET password=? WHERE id=?", (epw.strip(), cid))
                st.success("Actualizat!"); st.rerun()
            if b2.button(f"Schimba Status Abonament (acum: {'ACTIV' if cur_c.get('active') else 'SUSPENDAT'})", key=f"btg_{cid}"):
                with db.conn() as c: c.execute("UPDATE schools SET active = CASE WHEN active=1 THEN 0 ELSE 1 END WHERE id=?", (cid,))
                st.success("Status schimbat!"); st.rerun()
