import os, hashlib, secrets
import saas_db as db

def _get_sec(st, k, default=""):
    try:
        if k in st.secrets: return str(st.secrets[k]).strip().strip('"').strip("'")
        for v in st.secrets.values():
            if isinstance(v, dict) and k in v: return str(v[k]).strip().strip('"').strip("'")
    except Exception: pass
    return os.environ.get(k, default).strip()

def _tok(st, sid, u):
    sec = _get_sec(st, "AUTH_SECRET", "DPX_LOCAL_KEY")
    return f"{sid}_{hashlib.sha256(f'{sec}_{sid}_{u.lower()}'.encode()).hexdigest()[:24]}"

def check_login(st):
    db.init_db(); db.ensure_saas_cols()
    u_adm, p_adm = _get_sec(st,"APP_USER"), _get_sec(st,"APP_PASS")
    su_u, su_p = _get_sec(st,"SUPERADMIN_USER"), _get_sec(st,"SUPERADMIN_PASS")
    if st.session_state.get("logged_in") and st.session_state.get("school_id"): return True
    qp = st.query_params.get("auth", "")
    if "_" in qp:
        try:
            sid = int(qp.split("_")[0]); sch = db.get_school(sid)
            if sch and secrets.compare_digest(qp, _tok(st, sid, sch.get("username") or u_adm)):
                if not sch.get("active",1): st.error("Abonament suspendat."); return False
                st.session_state["logged_in"]=True; st.session_state["school_id"]=sid; st.session_state["is_superadmin"]=str(sch.get("is_superadmin","0"))=="1"; return True
        except Exception: pass
    c1, c2, c3 = st.columns([1, 1.3, 1])
    with c2:
        st.subheader("DigitalPax - Platforma Scoli de Soferi")
        with st.form("login_form"):
            u = st.text_input("Utilizator"); pw = st.text_input("Parola", type="password")
            rem = st.checkbox("Tine-ma minte", value=True)
            sub = st.form_submit_button("Intra in platforma", type="primary", use_container_width=True)
        if sub:
            sch = None
            if su_u and su_p and u.strip().lower()==su_u.lower() and secrets.compare_digest(pw.strip(), su_p):
                with db.conn() as _c:
                    _r = _c.execute("SELECT * FROM schools WHERE lower(username)=lower(?)", (su_u,)).fetchone()
                    if not _r:
                        _c.execute("INSERT INTO schools (code,name,username,password,cui,motto,active,plan,is_superadmin) VALUES ('digitalpax_hq','DigitalPax - Administrare Platforma',?,?,'DIGITALPAX','Digitalizare AI',1,'OWNER','1')", (su_u, db.hash_pw(su_p)))
                        _r = _c.execute("SELECT * FROM schools WHERE lower(username)=lower(?)", (su_u,)).fetchone()
                    sch = dict(_r) if _r else db.get_school(1)
            elif u_adm and p_adm and u.strip().lower()==u_adm.lower() and secrets.compare_digest(pw.strip(), p_adm):
                sch = db.get_school(1)
            else:
                sch = db.auth_school_user(u, pw)
            if sch:
                if not sch.get("active",1): st.error("Abonament suspendat."); return False
                sid = sch["id"]; st.session_state["logged_in"]=True; st.session_state["school_id"]=sid; st.session_state["is_superadmin"]=str(sch.get("is_superadmin","0"))=="1"
                if rem: st.query_params["auth"] = _tok(st, sid, sch.get("username") or u.strip())
                st.rerun()
            else:
                st.error("Utilizator sau parola incorecta!")
    return False
