import os, hashlib

def _get_sec(st, k, default):
    try:
        if k in st.secrets: return str(st.secrets[k]).strip().strip('"').strip("'")
        for v in st.secrets.values():
            if isinstance(v, dict) and k in v: return str(v[k]).strip().strip('"').strip("'")
    except Exception:
        pass
    return os.environ.get(k, default).strip()

def _tok(u, p):
    return hashlib.sha256(f"DOMA_AUTH_{u.lower()}_{p}".encode()).hexdigest()[:24]

def check_login(st):
    u_ok = _get_sec(st, "APP_USER", "doma")
    p_ok = _get_sec(st, "APP_PASS", "doma1998")
    tk_ok = _tok(u_ok, p_ok)
    if st.session_state.get("logged_in"):
        return True
    if st.query_params.get("auth") == tk_ok:
        st.session_state["logged_in"] = True
        return True
    c1, c2, c3 = st.columns([1, 1.3, 1])
    with c2:
        st.markdown("<div style='background:linear-gradient(135deg,#0369a1,#0284c7);color:#fff;padding:18px;border-radius:16px;text-align:center;margin-bottom:14px;box-shadow:0 8px 22px rgba(2,132,199,.25)'><h3 style='margin:0;color:#fff'>Autentificare Birou DOMA</h3><div style='font-size:13px;color:#e0f2fe;margin-top:4px'>Introduceti utilizatorul si parola pentru acces</div></div>", unsafe_allow_html=True)
        with st.form("login_form"):
            u = st.text_input("Utilizator")
            pw = st.text_input("Parola", type="password")
            rem = st.checkbox("Tine-ma minte pe acest dispozitiv (intrare directa)", value=True)
            sub = st.form_submit_button("Intra in aplicatie", type="primary", use_container_width=True)
        if sub:
            if u.strip().lower() == u_ok.lower() and pw.strip() == p_ok:
                st.session_state["logged_in"] = True
                if rem: st.query_params["auth"] = tk_ok
                st.rerun()
            else:
                st.error("Utilizator sau parola incorecta!")
    return False
