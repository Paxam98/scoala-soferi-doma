from pathlib import Path
import os
import re
import json
import pandas as pd
from datetime import date
import streamlit as st
import scoala_logic as logic

st.set_page_config(page_title="DigitalPax - Platforma Scoli de Soferi", page_icon="logo_digitalpax.png" if os.path.exists("logo_digitalpax.png") else "🚔", layout="wide")
st.markdown("<style>[data-stale=true],.stale-element,[data-testid=stAppViewContainer],[data-testid=stMain]{opacity:1!important;filter:none!important;transition:none!important;pointer-events:auto!important}[data-testid=stStatusWidget]{display:none!important}</style>",unsafe_allow_html=True)

import importlib, _auth, _ui_theme, saas_db as _sdb
if not st.session_state.get("logged_in"):
    _ui_theme.apply_doma_theme(st, None)
    if not _auth.check_login(st):
        st.stop()
    st.rerun()
_sdb.ensure_saas_cols()
_sid = st.session_state.get("school_id", 1)
_sch = st.session_state.get("_sch_cache") or _sdb.get_school(_sid); st.session_state["_sch_cache"] = _sch
st.session_state["is_superadmin"] = (str(_sch.get("username","")).strip().lower() == "digitalpax")
_ui_theme.apply_doma_theme(st, _sch)
import saas_ui; saas_ui.render_top_notifications(_sid)
if st.session_state.get("is_superadmin"):
    import saas_ui
    saas_ui.render_school_and_saas_tab(_sid, True)
    st.stop()

EXTRA_FIELDS = ["categorie", "telefon", "email", "pret_curs", "nr_registru", "data_contract", "nr_unic_arr", "serie_grupa", "orar_saptamanal_json", "sedinte_teorie_json"]
ALL_FIELDS = logic.FIELDS + EXTRA_FIELDS
ZILE = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"]
DISC_ORAR = ["leg", "prev", "prim", "ctrl"]

def get_api_key() -> str:
    if st.session_state.get("api_key"): return st.session_state["api_key"].strip()
    try: return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception: return os.environ.get("GEMINI_API_KEY", "").strip()

def clean_address(addr: str) -> str:
    cleaned = re.sub(r"\s*(?:Bl|Sc|Et|Ap)\.?\s*(?=,|$)", "", addr, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,")

def _pack_orar(vals):
    import json as _j
    vals["sedinte_teorie_json"] = _j.dumps({dk: [{"data": ln.partition("=")[0].strip(), "ore": int(re.sub(r"\D", "", ln.partition("=")[2]) or 0)} for ln in st.session_state.get(f"man_{dk}", "").splitlines() if "=" in ln] for dk in DISC_ORAR}, ensure_ascii=False)
    vals["orar_saptamanal_json"] = _j.dumps({zi: {d: {"de": st.session_state.get(f"or_{zi}_{d}_de", ""), "la": st.session_state.get(f"or_{zi}_{d}_la", "")} for d in DISC_ORAR} for zi in ZILE}, ensure_ascii=False)

def main() -> None:
    for k in ALL_FIELDS:
        st.session_state.setdefault(k, date.today().strftime("%d.%m.%Y") if k == "data_contract" else "")
    with st.sidebar:
        st.header("Setari")
        if not get_api_key():
            st.text_input("Cheie Google Gemini API", type="password", value="", key="api_key")
        else:
            st.success("API Conectat (Securizat)")
        _ui_theme.render_sidebar_cars(st)
        if st.button("Cursant nou (Goleste tot)", use_container_width=True):
            for k in ALL_FIELDS: st.session_state[k] = date.today().strftime("%d.%m.%Y") if k == "data_contract" else ""
            for zi in ZILE:
                for d in DISC_ORAR: st.session_state[f"or_{zi}_{d}_de"] = st.session_state[f"or_{zi}_{d}_la"] = ""
            for dk in DISC_ORAR: st.session_state[f"man_{dk}"] = ""
            st.session_state["docs_1"] = []; st.session_state["up_v"] = st.session_state.get("up_v", 0) + 1
            for _k2 in ("nr_reg_2","data_c_2","nr_arr_2","grupa_2"): st.session_state[_k2] = ""
            st.rerun()
    st.title(f"Generator Dosare - {_sch.get('name','S.C. DOMA IMPORT-EXPORT S.R.L.')}")
    import saas_db, saas_ui
    if "_top_alerts" not in st.session_state: st.session_state["_top_alerts"] = saas_db.get_upcoming_exams(_sid)
    if st.session_state["_top_alerts"]: st.warning("NOTIFICARI EXAMENE APROPIATE:\n\n" + "\n\n".join(st.session_state["_top_alerts"]))
    _act_tab = st.session_state.get("act_tab", 1)
    _nc1, _nc2, _nc3, _nc4, _nc5 = st.columns(5)
    if _nc1.button("1. INSCRIERE CURSANT", use_container_width=True, type="primary" if _act_tab==1 else "secondary", key="nav_t1"): st.session_state["act_tab"]=1; st.rerun()
    if _nc2.button("2. UPDATE CAIET", use_container_width=True, type="primary" if _act_tab==2 else "secondary", key="nav_t2"): st.session_state["act_tab"]=2; st.rerun()
    if _nc3.button("3. EXAMENE & EVIDENTA", use_container_width=True, type="primary" if _act_tab==3 else "secondary", key="nav_t3"): st.session_state["act_tab"]=3; st.rerun()
    if _nc4.button("4. SCOALA & ANGAJATI", use_container_width=True, type="primary" if _act_tab==4 else "secondary", key="nav_t4"): st.session_state["act_tab"]=4; st.rerun()
    if _nc5.button("5. CURSANTI & AI", use_container_width=True, type="primary" if _act_tab==5 else "secondary", key="nav_t5"): st.session_state["act_tab"]=5; st.rerun()
    st.divider()

    if _act_tab == 1:
        if st.button("Cursant nou (Goleste tot)", use_container_width=True):
            for k in ALL_FIELDS: st.session_state[k] = date.today().strftime("%d.%m.%Y") if k == "data_contract" else ""
            for zi in ZILE:
                for d in DISC_ORAR: st.session_state[f"or_{zi}_{d}_de"] = st.session_state[f"or_{zi}_{d}_la"] = ""
            for dk in DISC_ORAR: st.session_state[f"man_{dk}"] = ""
            st.session_state["docs_1"] = []
            st.session_state["up_v"] = st.session_state.get("up_v", 0) + 1
            for _k2 in ("nr_reg_2","data_c_2","nr_arr_2","grupa_2"): st.session_state[_k2] = ""
            st.rerun()
        c1, c2, c3 = st.columns(3)
        _uv = st.session_state.get("up_v", 0)
        f_ci = c1.file_uploader("1. Act identitate (CI / CEI - fata/verso)", type=["jpg", "jpeg", "png", "webp", "pdf"], accept_multiple_files=True, key=f"u_ci_{_uv}")
        f_dovada = c2.file_uploader("2. Dovada domiciliu CEI (optional)", type=["jpg", "jpeg", "png", "webp", "pdf"], accept_multiple_files=True, key=f"u_dv_{_uv}")
        f_permis = c3.file_uploader("3. Permis conducere actual (fata/verso)", type=["jpg", "jpeg", "png", "webp", "pdf"], accept_multiple_files=True, key=f"u_pr_{_uv}")
        if st.button("Extrage datele cursantului din acte", type="primary"):
            key = get_api_key()
            if key:
                with st.spinner("Se citesc actele..."):
                    docs_1 = list(f_ci or []) + list(f_dovada or []) + list(f_permis or []); st.session_state["docs_1"] = [(d.name, d.getvalue()) for d in docs_1]
                    try:
                        data = logic.extract_student_data(key, docs_1)
                    except Exception as _ex_ai:
                        st.error(f"Eroare la citirea actelor: {_ex_ai}"); st.stop()
                    for k, v in data.items():
                        if k in ("neme", "prenume", "prenume_tata", "prenume_mama", "loc_nasterii", "judet_nastere", "ci_serie", "permis_serie_nr", "permis_categorii"): v = v.upper()
                        if k == "adresa_completa": v = clean_address(v)
                        st.session_state[k] = v
                st.success("Datele au fost extrase!")
                import saas_db
                iss, ok_n = saas_db.audit_extracted_data({k: st.session_state.get(k, "") for k in ALL_FIELDS}, _sid)
                for okm in ok_n: st.info(f"Reverificare AI: {okm}")
                if iss: st.warning("ATENTIE REVERIFICARE DATE AI:\n- " + "\n- ".join(iss))

        r1, r2, r3, r4 = st.columns(4)
        r1.text_input("Nr. registru / contract (ex. 74)", key="nr_registru")
        r2.text_input("Data contract (ZZ.LL.AAAA)", key="data_contract")
        r3.text_input("Nr. unic registru ARR", key="nr_unic_arr")
        r4.text_input("Serie / Grupa", key="serie_grupa")
        col1, col2, col3 = st.columns(3)
        for k, lbl in (("nume","Nume"),("prenume","Prenume"),("cnp","CNP"),("tip_act","Tip act (CI/CEI)"),("ci_serie","Serie act"),("ci_nr","Numar act"),("ci_eliberat_de","Eliberat de"),("ci_data_eliberare","Data eliberarii act")): col1.text_input(lbl, key=k)
        for k, lbl in (("ci_data_expirare","Valabil pana la act"),("data_nasterii","Data nasterii"),("loc_nasterii","Locul nasterii"),("judet_nastere","Judet nastere"),("prenume_tata","Prenume tata"),("prenume_mama","Prenume mama"),("adresa_completa","Adresa completa"),("telefon","Telefon")): col2.text_input(lbl, key=k)
        col3.text_input("E-mail", key="email")
        col3.selectbox("Categoria solicitata", ["","B","B(Cutie automata)","BE","C","CE","D","A","A1","A2","AM"], key="categorie")
        for k, lbl in (("pret_curs","Pret curs"),("permis_serie_nr","Permis Serie/Nr"),("permis_categorii","Permis Categorii"),("permis_eliberat_de","Permis Eliberat de"),("permis_data_eliberare","Permis Data eliberare"),("permis_data_expirare","Permis Expira la")): col3.text_input(lbl, key=k)
        if st.button("Creeaza Dosarul Complet (6 documente)", type="primary"):
            vals = {k: st.session_state.get(k, "") for k in ALL_FIELDS}
            vals["_school_id"] = _sid; vals["_school_dict"] = _sch
            vals["sedinte_teorie_json"] = json.dumps({dk:[{"data":ln.split("=")[0].strip(),"ore":int(ln.split("=")[1].strip() or 0)} for ln in st.session_state.get(f"man_{dk}","").splitlines() if "=" in ln] for dk in DISC_ORAR}, ensure_ascii=False)
            vals["orar_saptamanal_json"] = json.dumps({zi:{d:{"de":st.session_state.get(f"or_{zi}_{d}_de",""),"la":st.session_state.get(f"or_{zi}_{d}_la","")} for d in DISC_ORAR} for zi in ZILE}, ensure_ascii=False)
            _pack_orar(vals); elev_dir, zip_bytes = logic.generate_full_dosar(vals, st.session_state.get("docs_1", []))
            if st.session_state.get("docs_1"):
                ao = Path(elev_dir) / "Acte_Originale"; ao.mkdir(exist_ok=True)
                _ = [(ao / fn).write_bytes(fb) for fn, fb in st.session_state["docs_1"]]
            import saas_db
            saas_db.save_student(vals, str(elev_dir), _sid)
            st.success(f"Dosar salvat in: {elev_dir}")
            st.toast("Dosar generat!")
            st.download_button("Descarca ZIP (6 acte)", data=zip_bytes, file_name=f"Dosar_{vals['nume']}_{vals['prenume']}.zip", key=f"dl_{_sid}_{vals['cnp']}_{vals['nr_registru']}")

    elif _act_tab == 2:
        st.subheader("2. Update Caiet Cursant (Orar ARR, Grupa, Orele de Teorie)")
        import saas_db as _db2
        with _db2.conn() as _c2:
            _srows = [dict(r) for r in _c2.execute("SELECT id, nume, prenume, nr_registru, folder_path FROM students WHERE school_id=? ORDER BY id DESC", (_sid,)).fetchall()]
        _fmap = {f"{r['nume']} {r['prenume']} (Nr. reg: {r['nr_registru']})": f"_stu_id_{r['id']}" for r in _srows}
        _sel_lbl2 = st.selectbox("Selecteaza elevul scolii tale pentru Caietul actualizat:", list(_fmap.keys()) if _fmap else ["Niciun elev inregistrat inca"])
        sel_folder = _fmap.get(_sel_lbl2, "")
        f_orar = st.file_uploader("Incarca Orarul grupei si/cau Componenta grupei ARR (Poze, PDF sau Word .docx)", type=["pdf", "docx", "jpg", "jpeg", "png", "webp"], accept_multiple_files=True, key=f"u_or_{st.session_state.get('up_v',0)}")
        if st.button("Extrage Orarul, Grupa si Codul ARR din fisiere", type="primary"):
            key = get_api_key()
            if key and f_orar:
                with st.spinner("Se citeste orarul..."):
                    od = logic.extract_orar_data(key, list(f_orar), st.session_state.get("nume", ""))
                    if isinstance(od, list): od = od[0] if od else {}
                    if od.get("grupa"): st.session_state["grupa_2"] = od["grupa"]
                    if od.get("cod_unic_arr"): st.session_state["nr_arr_2"] = od["cod_unic_arr"]
                    sd_o = od.get("sedinte", {})
                    if not isinstance(sd_o, dict): sd_o = {}
                    for dk in DISC_ORAR: st.session_state[f"man_{dk}"] = "\n".join(f"{x.get('data','')}={x.get('ore','')}" for x in sd_o.get(dk, []))
                    sapt = od.get("orar_saptamanal", {})
                    if not isinstance(sapt, dict): sapt = {}
                    from datetime import datetime as _dt
                    if not sapt:
                        sapt = {}
                        for dk in DISC_ORAR:
                            for it in sd_o.get(dk, []):
                                try:
                                    wd = ZILE[_dt.strptime(it["data"].strip(), "%d.%m.%Y").weekday()]
                                    ore_i = int(it.get("ore", 4) or 4)
                                    sapt.setdefault(wd, {})[dk] = {"de": "18:00", "la": f"{18+ore_i:02d}:00"}
                                except Exception: pass
                    for zi in ZILE:
                        for d in DISC_ORAR:
                            zi_v = (sapt.get(zi) or sapt.get(zi.replace("ț","t").replace("ă","a").replace("â","a"), {}))
                            dv = zi_v.get(d, {}) if isinstance(zi_v, dict) else {}
                            if isinstance(dv, str) and "-" in dv: dv = {"de": dv.split("-").strip(), "la": dv.split("-").strip()}
                            elif not isinstance(dv, dict): dv = {}
                            st.session_state[f"or_{zi}_{d}_de"] = dv.get("de", "")
                            st.session_state[f"or_{zi}_{d}_la"] = dv.get("la", "")
                    st.rerun()
                    st.success(f"Orar extras! Grupa: {od.get('grupa','-')} | Cod ARR:. {od.get('cod_unic_arr','-')}")

        c1b, c2b, c3b, c4b = st.columns(4)
        c1b.text_input("Nr. registru scoala (ex. 74)", key="nr_reg_2", )
        c2b.text_input("Data contract (ZZ.LL.AAAA)", key="data_c_2", )
        c3b.text_input("Nr. unic ARR", key="nr_arr_2", )
        c4b.text_input("Serie / Grupa (ex. 509)", key="grupa_2", )
        pass
        st.markdown("**Orar Săptămânal (completează manual sau automat după extragere)**")
        st.markdown("<table style=width:100%;border-collapse:collapse;table-layout:fixed;text-align:center;font-size:13px;background:linear-gradient(180deg,#f0f9ff,#e0f2fe);color:#0c4a6e;border:2px solid #0284c7;border-radius:12px 12px 0 0;overflow:hidden;box-shadow:0 4px 14px rgba(2,132,199,.18)><tr><th colspan=9 style=border:1px solid #38bdf8;padding:6px;background:linear-gradient(135deg,#0369a1,#0284c7);color:#fff;font-size:14px;letter-spacing:.4px>ORARUL pentru pregatirea teoretica</th></tr><tr><th rowspan=3 style=border:1px solid #38bdf8;padding:6px;width:13.04%;background:#bae6fd;color:#0c4a6e>Zilele</th><th colspan=8 style=border:1px solid #38bdf8;padding:4px;background:#bae6fd;color:#0c4a6e>Disciplina</th></tr><tr><th colspan=2 style=border:1px solid #38bdf8;padding:4px>Legislatie rutiera</th><th colspan=2 style=border:1px solid #38bdf8;padding:4px>Conducere preventiva</th><th colspan=2 style=border:1px solid #38bdf8;padding:4px>Prim ajutor</th><th colspan=2 style=border:1px solid #38bdf8;padding:4px>Controlul si intretinerea autovehiculului</th></tr><tr style=font-size:11px;background:#bae6fd;color:#0c4a6e><th style=border:1px solid #38bdf8;padding:3px>de la ora</th><th style=border:1px solid #38bdf8;padding:3px>la ora</th><th style=border:1px solid #38bdf8;padding:3px>de la ora</th><th style=border:1px solid #38bdf8;padding:3px>la ora</th><th style=border:1px solid #38bdf8;padding:3px>de la ora</th><th style=border:1px solid #38bdf8;padding:3px>la ora</th><th style=border:1px solid #38bdf8;padding:3px>de la ora</th><th style=border:1px solid #38bdf8;padding:3px>la ora</th></tr></table>", unsafe_allow_html=True)
        for zi in ZILE:
            zc = st.columns([1.2, 1, 1, 1, 1, 1, 1, 1, 1])
            zc[0].markdown(f"**{zi}**")
            for idx, d in enumerate(DISC_ORAR):
                zc[1 + idx * 2].text_input("de", key=f"or_{zi}_{d}_de", label_visibility="collapsed", placeholder="de la ora")
                zc[2 + idx * 2].text_input("la", key=f"or_{zi}_{d}_la", label_visibility="collapsed", placeholder="la ora")
        st.markdown("**Ore si Date pe Disciplina in Caiet (ex. 05.11.2026=4 - un rand pe zi)**")
        oc1, oc2, oc3, oc4 = st.columns(4)
        oc1.text_area("Legislatie rutiera", key="man_leg", height=110)
        oc2.text_area("Conducere preventiva", key="man_prev", height=110)
        oc3.text_area("Prim ajutor", key="man_prim", height=110)
        oc4.text_area("Control si Intretinere", key="man_ctrl", height=110)
        if st.button("Genereaza / Actualizeaza DOAR Caietul Cursantului (PDF)", type="primary"):
            vals = {k: st.session_state.get(k, "") for k in ALL_FIELDS}
            vals["_school_id"] = _sid; vals["_school_dict"] = _sch
            vals["sedinte_teorie_json"] = json.dumps({dk:[{"data":ln.split("=")[0].strip(),"ore":int(ln.split("=")[1].strip() or 0)} for ln in st.session_state.get(f"man_{dk}","").splitlines() if "=" in ln] for dk in DISC_ORAR}, ensure_ascii=False)
            vals["orar_saptamanal_json"] = json.dumps({zi: {d: {"de": st.session_state.get(f"or_{zi}_{d}_de", ""), "la": st.session_state.get(f"or_{zi}_{d}_la", "")} for d in DISC_ORAR} for zi in ZILE}, ensure_ascii=False)
            vals["_school_id"] = _sid; vals["_school_dict"] = _sch
            vals.update({"_school_id":_sid,"_school_dict":_sch,"nr_registru":st.session_state.get("nr_reg_2",""),"data_contract":st.session_state.get("data_c_2",""),"nr_unic_arr":st.session_state.get("nr_arr_2",""),"serie_grupa":st.session_state.get("grupa_2","")}); _pack_orar(vals); pdf_p, pdf_b = logic.generate_only_caiet_pdf(vals, sel_folder)
            st.success(f"Caietul a fost actualizat in: {pdf_p}")
            st.download_button("Descarca Caietul Cursantului (PDF)", data=pdf_b, file_name=f"3_Caiet_{vals.get('nume','Elev')}.pdf")

    elif _act_tab == 3:
        saas_ui.render_students_and_exams_tab(_sid)
    elif _act_tab == 4:
        saas_ui.render_school_and_saas_tab(_sid, st.session_state.get("is_superadmin", False))
    elif _act_tab == 5:
        saas_ui.render_students_search_ai_tab(_sid)

if __name__ == "__main__":
    main()

# chat_v3

# chat_v3
