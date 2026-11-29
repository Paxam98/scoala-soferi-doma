import base64
from pathlib import Path

def _b64(p):
    return base64.b64encode(p.read_bytes()).decode(), p.suffix.lstrip(".")

def apply_doma_theme(st, school=None):
    is_in = bool(st.session_state.get("logged_in"))
    sch = (school or {}) if is_in else {}
    s_name = (sch.get("name") or "DIGITALPAX") if is_in else "DIGITALPAX"
    s_sub = (sch.get("motto") or "Scoala de Soferi - Partener DigitalPax") if is_in else "DigitalPax alaturi de tine - Digitalizare AI la un alt nivel"
    s_ph = sch.get("phone") or ""
    s_ad = sch.get("address") or ""
    s_addr = (s_ad + (f" - Tel: {s_ph}" if s_ph else "")) if is_in else "Platforma SaaS Inteligenta pentru Scoli de Soferi"
    dp_l = Path("logo_digitalpax.png") if Path("logo_digitalpax.png").exists() else Path("logo_flota.png")
    sc_l = Path(sch.get("logo_path") or "logo_flota.png")
    p_logo = (sc_l if sc_l.exists() else dp_l) if is_in else dp_l
    l1, e1 = (sch["logo_b64"], "png") if (is_in and sch.get("logo_b64")) else (_b64(p_logo) if p_logo.exists() else ("", "png"))
    i1 = f"<img src='data:image/{e1};base64,{l1}' style='height:165px;background:linear-gradient(145deg,#ffffff,#f0f9ff);padding:8px 18px;border-radius:16px;border:2px solid #bae6fd;box-shadow:0 8px 22px rgba(3,105,161,.32),inset 0 2px 4px #ffffff'/>" if l1 else ""
    st.markdown("<style>@keyframes magicPearl{0%{border-color:#0284c7;box-shadow:0 0 6px rgba(2,132,199,.4),inset 0 1px 3px rgba(255,255,255,.9)}50%{border-color:#1d4ed8;box-shadow:0 0 13px rgba(37,99,235,.55),0 0 4px rgba(255,255,255,.95),inset 0 1px 4px #ffffff}100%{border-color:#0284c7;box-shadow:0 0 6px rgba(2,132,199,.4),inset 0 1px 3px rgba(255,255,255,.9)}} .stApp{overflow-anchor:none!important;background:linear-gradient(135deg,#e0f2fe 0%,#bae6fd 50%,#f0f9ff 100%)!important} .block-container{padding-top:1rem!important;max-width:1320px} section[data-testid=stSidebar]{background:linear-gradient(180deg,#f0f9ff 0%,#e0f2fe 100%)!important;border-right:2px solid #7dd3fc!important} div[data-testid=stVerticalBlockBorderWrapper]{background:linear-gradient(180deg,#ffffff 0%,#f0f9ff 100%)!important;border-radius:16px!important;border:1.5px solid #38bdf8!important;border-top:4px solid #0369a1!important;box-shadow:0 8px 24px rgba(2,132,199,.14)!important;padding:16px} [data-testid=stDataEditor],[data-testid=stDataFrame],input,textarea,select{background:linear-gradient(180deg,#ffffff 0%,#f8fafc 100%)!important;color:#0f172a!important;border:2px solid #0284c7!important;border-radius:11px!important;animation:magicPearl 3s infinite ease-in-out!important} input:focus,textarea:focus{border-color:#1e3a8a!important;box-shadow:0 0 0 4px rgba(2,132,199,.28)!important} [data-testid=stFileUploaderDropzone],[data-testid=stFileUploader] section{background:linear-gradient(135deg,#f0f9ff 0%,#e0f2fe 100%)!important;border:2px dashed #0284c7!important;border-radius:12px!important;animation:magicPearl 3.4s infinite ease-in-out!important} [data-testid=stFileUploader] button{background:#0369a1!important;color:#ffffff!important;border:none!important;border-radius:8px!important} .stButton button[kind=primary]{background:linear-gradient(135deg,#0369a1 0%,#1d4ed8 100%)!important;color:#ffffff!important;border:none!important;border-radius:12px!important;font-weight:800!important;box-shadow:0 6px 18px rgba(3,105,161,.32)!important} button[data-baseweb=tab]{background:#ffffff!important;color:#0369a1!important;border:1.5px solid #38bdf8!important;border-radius:12px 12px 0 0!important;margin-right:6px!important;font-weight:700!important} [data-testid=stDataEditor],[data-testid=stDataFrame]{border-radius:14px!important;overflow:hidden!important;background:linear-gradient(180deg,#ffffff 0%,#f0f9ff 100%)!important;padding:4px!important} button[data-baseweb=tab][aria-selected=true]{background:linear-gradient(135deg,#0369a1,#1d4ed8)!important;color:#ffffff!important}</style>", unsafe_allow_html=True)
    st.markdown(f"<div style='background:linear-gradient(135deg,#0c4a6e 0%,#0369a1 50%,#0284c7 100%);padding:26px 32px;border-radius:18px;color:#fff;display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:16px;border:2px solid #7dd3fc;box-shadow:0 10px 26px rgba(3,105,161,.28),inset 0 1px 0 rgba(255,255,255,.35)'><div style='display:flex;flex-direction:column;justify-content:center;height:165px'><div style='font-size:30px;font-weight:900;color:#ffffff;line-height:1.15;text-shadow:0 2px 6px rgba(0,0,0,.25)'>{s_name}</div><div style='font-size:17px;color:#bae6fd;font-weight:700;margin-top:4px'>{s_sub}</div><div style='font-size:12px;color:#e0f2fe;margin-top:4px'>{s_addr}</div></div>{i1}</div>", unsafe_allow_html=True)

def render_sidebar_cars(st):
    pass
