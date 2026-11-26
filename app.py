import os
import re
import streamlit as st
import scoala_logic as logic

st.set_page_config(page_title="Dosare Școală de Șoferi – DOMA", page_icon="🚗", layout="wide")

EXTRA_FIELDS = ["categorie", "telefon", "email"]
ALL_FIELDS = logic.FIELDS + EXTRA_FIELDS


def get_api_key() -> str:
    if st.session_state.get("api_key"):
        return st.session_state["api_key"].strip()
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return os.environ.get("GEMINI_API_KEY", "").strip()


def clean_address(addr: str) -> str:
    cleaned = re.sub(r",\s*(?:Bl|Sc|Et|Ap)\.?\s*(?=,|$)", "", addr, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" ,")


def main() -> None:
    for k in ALL_FIELDS:
        st.session_state.setdefault(k, "")

    with st.sidebar:
        st.header("Setări")
        st.text_input("Cheie Google Gemini API", type="password", value=get_api_key(), key="api_key")
        if st.button("🔄 Cursant nou (Golește tot)", use_container_width=True):
            for k in ALL_FIELDS:
                st.session_state[k] = ""
            st.session_state.pop("zip_bytes", None)
            st.session_state.pop("elev_folder", None)
            st.rerun()

    st.title("🚗 Generator Dosar Cursant – S.C. DOMA IMPORT-EXPORT S.R.L.")
    st.caption("Încarcă buletinul (și permisul, dacă există) -> Extrage datele -> Completează categoria/telefon/email (opțional) -> Generează dosarul.")

    c1, c2, c3 = st.columns(3)
    with c1:
        f_ci = st.file_uploader("1. Act identitate (CI / CEI)", type=["jpg", "jpeg", "png", "webp", "pdf"])
    with c2:
        f_dovada = st.file_uploader("2. Dovadă domiciliu CEI (opțional)", type=["jpg", "jpeg", "png", "webp", "pdf"])
    with c3:
        f_permis = st.file_uploader("3. Permis conducere actual (opțional)", type=["jpg", "jpeg", "png", "webp", "pdf"])

    if st.button("✨ Extrage datele cursantului din acte", type="primary"):
        key = get_api_key()
        if not key:
            st.error("Introdu cheia Google Gemini API în bara din stânga.")
        else:
            with st.spinner("Se citesc actele cursantului..."):
                try:
                    data = logic.extract_student_data(key, [f_ci, f_dovada, f_permis])
                    for k, v in data.items():
                        if k in ("nume", "prenume", "prenume_tata", "prenume_mama", "loc_nasterii", "judet_nastere", "ci_serie"):
                            v = v.upper()
                        if k == "adresa_completa":
                            v = clean_address(v)
                        st.session_state[k] = v
                    st.success("Datele au fost extrase! Verifică-le mai jos și apasă pe generarea dosarului.")
                except Exception as exc:
                    st.error(f"Eroare la citire: {exc}")

    st.divider()
    st.subheader("Datele cursantului și detalii înscriere (lasă gol unde vrei linie punctată)")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.text_input("Nume", key="nume")
        st.text_input("Prenume", key="prenume")
        st.text_input("CNP", key="cnp")
        st.text_input("Tip act (CI / CEI)", key="tip_act")
        st.text_input("Serie act", key="ci_serie")
        st.text_input("Număr act", key="ci_nr")
    with col2:
        st.text_input("Eliberat de", key="ci_eliberat_de")
        st.text_input("Data eliberării act (ZZ.LL.AAAA)", key="ci_data_eliberare")
        st.text_input("Valabil până la (ZZ.LL.AAAA)", key="ci_data_expirare")
        st.text_input("Data nașterii (ZZ.LL.AAAA)", key="data_nasterii")
        st.text_input("Locul nașterii", key="loc_nasterii")
        st.text_input("Județ/Țară naștere", key="judet_nastere")
        st.text_input("Prenume tată", key="prenume_tata")
    with col3:
        st.text_input("Prenume mamă", key="prenume_mama")
        st.text_input("Adresă completă", key="adresa_completa")
        st.text_input("Telefon cursant (opțional)", key="telefon")
        st.text_input("E-mail cursant (opțional)", key="email")
        st.selectbox(
            "Categoria solicitată (opțional)",
            ["", "B", "B (Cutie automată)", "BE", "C", "CE", "D", "A", "A1", "A2", "AM"],
            key="categorie",
        )
        st.text_input("Permis actual – Serie/Nr.", key="permis_serie_nr")

    st.divider()
    if st.button("📂 Creează Dosarul Complet al Elevului (6 documente)", type="primary"):
        if not st.session_state.get("nume"):
            st.warning("Completează cel puțin Numele cursantului înainte de generare.")
        else:
            vals = {k: st.session_state.get(k, "") for k in ALL_FIELDS}
            vals["adresa_completa"] = clean_address(vals.get("adresa_completa", ""))
            elev_dir, zip_bytes = logic.generate_full_dosar(vals)
            st.session_state["elev_folder"] = str(elev_dir)
            st.session_state["zip_bytes"] = zip_bytes
            st.session_state["zip_name"] = f"Dosar_{vals['nume']}_{vals['prenume']}.zip".replace(" ", "_")

    if st.session_state.get("elev_folder"):
        st.success(f"Dosarul a fost salvat automat pe Desktop în: `{st.session_state['elev_folder']}`")
        st.download_button(
            "⬇️ Descarcă tot dosarul arhivat (.ZIP)",
            data=st.session_state["zip_bytes"],
            file_name=st.session_state["zip_name"],
            mime="application/zip",
        )


if __name__ == "__main__":
    main()
