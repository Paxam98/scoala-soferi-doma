import os, hashlib
import saas_db as db

def _get_sec(st, k, default):
    try:
        if k in st.secrets: return str(st.secrets[k]).strip().strip('"').strip("'")
        for v in st.secrets.values():
            if isinstance(v, dict) and k in v: return str(v[k]).strip().strip('"').strip("'")
    except Exception: pass
    return os.environ.get(k, default).strip()

def _tok(sid, u):
    return f"{sid}_{hashlib.sha256(f'DPX_{sid}_{u.lower()}'.encode()).hexdigest()[:20]}"

def check_login(st):
    db.init_db(); db.ensure_saas_cols()
    u_adm = _get_sec(st, "APP_USER", "doma")
    p_adm = _get_sec(st, "APP_PASS", "doma1998")
    if st.session_state.get("logged_in") and st.session_state.get("school_id"):
        return True
    qp = st.query_params.get("auth", "")
    if "_" in qp:
        try:
            sid = int(qp.split("_")[0])
            sch = db.get_school(sid)
            if sch and qp == _tok(sid, sch.get("username") or u_adm):
                if not sch.get("active", 1): st.error("Abonament suspendat. Contactati echipa DigitalPax."); return False
                st.session_state["logged_in"] = True; st.session_state["school_id"] = sid; st.session_state["is_superadmin"] = str(sch.get("is_superadmin","0")) == "1"
                return True
        except Exception: pass
    c1, c2, c3 = st.columns([1, 1.3, 1])
    with c2:
        st.markdown("<div style='background:linear-gradient(135deg,#0369a1,#0284c7);color:#fff;padding:18px;border-radius:16px;text-align:center;margin-bottom:14px;box-shadow:0 8px 22px rgba(2,132,199,.25)'><h3 style='margin:0;color:#fff'>DigitalPax - Platforma Scoli de Soferi</h3><div style='font-size:13px;color:#e0f2fe;margin-top:4px'>Autentificare securizata in contul scolii</div></div>", unsafe_allow_html=True)
        with st.form("login_form"):
            u = st.text_input("Utilizator"); pw = st.text_input("Parola", type="password")
            rem = st.checkbox("Tine-ma minte pe acest dispozitiv", value=True)
            sub = st.form_submit_button("Intra in platforma", type="primary", use_container_width=True)
        if sub:
            sch = None
            if u.strip().lower() == "digitalpax" and pw.strip() == "DigitalPax2026!":
                with db.conn() as _c:
                    _c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, motto, active, plan, is_superadmin) VALUES ('digitalpax_hq', 'DigitalPax - Administrare Platforma', 'digitalpax', 'DigitalPax2026!', 'DIGITALPAX', 'Digitalizare AI la un alt nivel', 1, 'OWNER', '1')")
                    _r = _c.execute("SELECT * FROM schools WHERE lower(username)='digitalpax'").fetchone()
                    sch = dict(_r) if _r else {"id": 999, "name": "DigitalPax - Administrare Platforma", "username": "digitalpax", "is_superadmin": "1", "active": 1}
            if u.strip().lower() == "digitalpax" and pw.strip() == "DigitalPax2026!":
                with db.conn() as _c:
                    _c.execute("INSERT OR IGNORE INTO schools (code, name, username, password, cui, motto, active, plan, is_superadmin) VALUES ('digitalpax_hq', 'DigitalPax - Administrare Platforma', 'digitalpax', 'DigitalPax2026!', 'DIGITALPAX', 'Digitalizare AI la un alt nivel', 1, 'OWNER', '1')")
                    _r = _c.execute("SELECT * FROM schools WHERE lower(username)='digitalpax'").fetchone()
                    sch = dict(_r) if _r else {"id": 999, "name": "DigitalPax - Administrare Platforma", "username": "digitalpax", "is_superadmin": "1", "active": 1}
            elif u.strip().lower() == u_adm.lower() and pw.strip() == p_adm: sch = db.get_school(1)
            else: sch = db.auth_school_user(u, pw)
            if sch:
                if not sch.get("active", 1): st.error("Abonament suspendat. Contactati echipa DigitalPax."); return False
                sid = sch["id"]; st.session_state["logged_in"] = True; st.session_state["school_id"] = sid; st.session_state["is_superadmin"] = str(sch.get("is_superadmin","0")) == "1"
                if rem: st.query_params["auth"] = _tok(sid, sch.get("username") or u.strip())
                st.rerun()
            else: st.error("Utilizator sau parola incorecta!")
    return False
