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
    u1, u2, u3 = st.columns([1.2, 1.2, 1.2])
    inst_list = ["Neselectat"] + [x["name"] for x in staff if "prof" not in (x.get("categories") or "").lower()]
    prof_list = ["Neselectat"] + [x["name"] for x in staff if "prof" in (x.get("categories") or "").lower()]
    sel_i = u1.selectbox("Instructor auto", inst_list, index=inst_list.index(raw.get("instructor_auto")) if raw.get("instructor_auto") in inst_list else 0, key=f"ui_in_{sid}")
    sel_p = u2.selectbox("Profesor legislatie", prof_list, index=prof_list.index(raw.get("profesor_legislatie")) if raw.get("profesor_legislatie") in prof_list else 0, key=f"ui_pr_{sid}")
    if u3.button("Aplica Update - Regenereaza Dosarul", use_container_width=True, key=f"up_ip_{sid}"):
        if sel_i != "Neselectat": raw["instructor_auto"] = sel_i
        if sel_p != "Neselectat": raw["profesor_legislatie"] = sel_p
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
