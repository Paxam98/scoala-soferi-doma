from reportlab.pdfgen import canvas as _cv
_tr=str.maketrans("ȘșȚț","ŞşŢţ")
for _m in ("drawString","drawCentredString","drawRightString"):
    _orig=getattr(_cv.Canvas,_m)
    setattr(_cv.Canvas,_m,lambda self,x,y,s,_o=_orig:_o(self,x,y,str(s).translate(_tr)))

def _safe_img(c, src, x, y, w, h):
    try:
        from PIL import Image as _I
        from reportlab.lib.utils import ImageReader as _R
        import io as _io; _b=_io.BytesIO(); _I.open(src).convert("RGBA").save(_b,format="PNG"); _b.seek(0)
        c.drawImage(_R(_b), x, y, width=w, height=h, preserveAspectRatio=True, anchor="c", mask="auto")
    except Exception:
        pass

import white_label_docs as _wld
import io
import json
import os
import re
import zipfile
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from docx import Document
from google import genai
from google.genai import types
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

BASE_DIR = Path(__file__).resolve().parent
SABLON_DIR = BASE_DIR / "sabloane"
DOSARE_DIR = Path.home() / "Desktop" / "Dosare_Elevi"

FIELDS = ["nume","prenume","cnp","tip_act","ci_serie","ci_nr","ci_eliberat_de","ci_data_eliberare","ci_data_expirare","data_nasterii","loc_nasterii","judet_nastere","prenume_tata","prenume_mama","adresa_completa","permis_serie_nr","permis_categorii","permis_eliberat_de","permis_data_eliberare","permis_data_expirare"]

SYSTEM_INSTRUCTION = """Ești un asistent expert în extragerea datelor din acte românești pentru o școală de șoferi.
Extragi STRICT din imaginile/PDF-urile furnizate (CI vechi, Carte Electronică de Identitate CEI + dovadă RoCEIReader, Permis de conducere).
Returnează DOAR un obiect JSON valid cu exact aceste chei (fără text suplimentar):
- nume, prenume, cnp, tip_act ("CI" sau "CEI"), ci_serie, ci_nr, ci_eliberat_de, ci_data_eliberare (ZZ.LL.AAAA), ci_data_expirare (ZZ.LL.AAAA - valabil până la)
- data_nasterii (ZZ.LL.AAAA - extrage din act sau deduce din CNP), loc_nasterii, judet_nastere
- prenume_tata, prenume_mama (dacă nu apar pe CEI, lasă "")
- adresa_completa (format: Loc. ..., Str. ..., Nr. ..., Bl. ..., Sc. ..., Et. ..., Ap. ..., Jud. ...)
- permis_serie_nr (numărul permisului de conducere din rubrica 5 dacă s-a încărcat permis, altfel "")
- permis_categorii (categoriile deținute din rubrica 9 ex. "AM, B1, B", altfel "")
- permis_eliberat_de (rubrica 4c, altfel "")
- permis_data_expirare (rubrica 4b ZZ.LL.AAAA, altfel "")
- permis_data_eliberare (data eliberării din rubrica 4a ZZ.LL.AAAA, altfel "")
Dacă o informație lipsește, lasă "". Nu inventa date."""


def _register_font() -> str:
    for p in (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), BASE_DIR / "arial.ttf", Path(r"C:\Windows\Fonts\arial.ttf")):
        if p.exists():
            try:
                pdfmetrics.registerFont(TTFont("DocFont", str(p)))
                return "DocFont"
            except Exception:
                pass
    return "Helvetica"


def file_to_parts(uploaded_files: list[Any]) -> list[types.Part]:
    parts: list[types.Part] = []
    for f in uploaded_files:
        if f is None:
            continue
        raw = f.getvalue()
        name = (getattr(f, "name", "") or "").lower()
        if name.endswith(".pdf"):
            pdf = pdfium.PdfDocument(raw)
            for i in range(min(len(pdf), 6)):
                bmp = pdf[i].render(scale=2.0).to_pil()
                buf = io.BytesIO()
                bmp.save(buf, format="JPEG", quality=88)
                parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))
        else:
            try:
                img = Image.open(io.BytesIO(raw)).convert("RGB")
            except Exception:
                parts.append(types.Part.from_bytes(data=raw, mime_type="application/pdf" if raw[:4]==b"%PDF" else "image/jpeg"))
                continue
            img.thumbnail((1800, 1800))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88)
            parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))
    return parts


def extract_student_data(api_key: str, files: list[Any]) -> dict[str, str]:
    parts = []
    for f in (files or []):
        if f and getattr(f, "name", "").lower().endswith(".docx"):
            d = Document(f)
            txt_d = "\n".join([x.text for x in d.paragraphs] + [c.text for tb in d.tables for r in tb.rows for c in r.cells])
            parts.append(types.Part.from_text(text=txt_d))
        elif f:
            parts.extend(file_to_parts([f]))
    if not parts:
        raise ValueError("Încarcă cel puțin o poză/PDF cu buletinul cursantului.")
    parts.append(types.Part.from_text(text="Extrage toate datele cursantului în format JSON."))
    client = genai.Client(api_key=api_key.strip())
    config = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        system_instruction=SYSTEM_INSTRUCTION,
    )
    models = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash"]
    resp = None
    last_err = None
    for m in models:
        try:
            resp = client.models.generate_content(model=m, contents=parts, config=config)
            break
        except Exception as exc:
            last_err = exc
            if any(c in str(exc) for c in ("503", "UNAVAILABLE", "429", "404", "400")):
                continue
            raise
    if resp is None:
        raise RuntimeError(f"Eroare API Gemini: {last_err}")
    raw_txt = (resp.text or "").strip()
    raw_txt = re.sub(r"^```json\s*|\s*```$", "", raw_txt)
    parsed = json.loads(raw_txt)
    return {k: str(parsed.get(k, "") or "").strip() for k in FIELDS}


def chat_support_ai(api_key: str, school_name: str, q: str) -> str:
    sys_p = f"Esti Asistentul AI Oficial DigitalPax pentru scoala de soferi {school_name}. Raspunde cald, prietenos si pas cu pas la orice intrebare de utilizare a platformei: (1) Buton 1 Inscriere Cursant: incarcare CI/CEI/Permis, Extrage datele, Creeaza Dosarul Complet, Descarca ZIP cu 6 acte; (2) Buton 2 Update Caiet: selecteaza elevul, incarca orar ARR, Extrage Orar, Genereaza Caiet, Descarca PDF; (3) Buton 3 Cursanti si Examene: cautare AI, programare examene sala/traseu, editare/stergere elev, Update Final cu Instructor/Profesor/Director/Secretar si regenerare ZIP; (4) Buton 4 Detalii Scoala: date firma, CUI, J, ARR, logo, parola, instructori/profesori. CONFIDENTIALITATE: Nu mentiona alte scoli, tarife sau abonamente. Daca utilizatorul raporteaza o eroare tehnica, un bug sau cere o modificare in aplicatie, raspunde STRICT cu: ESCALADEAZA. Mesaj: {q}"
    client = genai.Client(api_key=api_key.strip())
    for m in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash", "gemini-2.5-flash"):
        try:
            r = client.models.generate_content(model=m, contents=[types.Part.from_text(text=sys_p)])
            if r and r.text: return r.text.strip()
        except Exception as _e: last_err = _e; continue
    return f"[ERR: {last_err}]"

def extract_orar_data(api_key: str, files: list, student_nume: str = "") -> dict:
    parts = []
    for f in (files or []):
        if f and getattr(f, "name", "").lower().endswith(".docx"):
            d = Document(f)
            parts.append(types.Part.from_text(text="\n".join([x.text for x in d.paragraphs] + [c.text for tb in d.tables for r in tb.rows for c in r.cells])))
        elif f:
            parts.extend(file_to_parts([f]))
    if not parts: raise ValueError("Incarca un fisier cu orarul grupei.")
    prompt = f"Cursant cautat: {student_nume}. Analizeaza tabelele din PDF/poze ARR. Returneaza STRICT JSON cu cheile exacte: grupa (str), categorie (str), cod_unic_arr (str din tabelul Componenta grupa), total_ore (int), sedinte (dict cu cheile leg, prev, prim, ctrl; fiecare e o lista de obiecte {{\"data\": \"ZZ.LL.AAAA\", \"ore\": 4}} grupate pe zi calendaristica: leg=Legislatie rutiera + Legislatie specifica, prev=Conducere preventiva, prim=Prim ajutor, ctrl=Cunoasterea si intretinerea autovehiculelor)."
    parts.append(types.Part.from_text(text=prompt))
    client = genai.Client(api_key=api_key.strip())
    cfg = types.GenerateContentConfig(temperature=0, response_mime_type="application/json")
    for m in ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash"]:
        try:
            r = client.models.generate_content(model=m, contents=parts, config=cfg)
            return json.loads((r.text or "{}").strip().removeprefix("```json").removesuffix("```").strip())
        except Exception as e:
            last_e = e
    raise RuntimeError(f"Eroare API: {last_e}")

def _replace_in_paragraph(p, mapping: dict) -> None:
    if "{{" not in p.text:
        return
    parts = re.split(r"(\{\{[^}]+\}\})", p.text)
    for r in p.runs:
        r.text = ""
    for idx_pt, pt in enumerate(parts):
        if not pt:
            continue
        if pt.startswith("{{") and pt.endswith("}}"):
            k = pt[2:-2].strip()
            val = str(mapping.get(k, "")).strip() if not k.startswith("_") else ""
            run = p.runs[0] if idx_pt == 0 and p.runs else p.add_run()
            run.text = val if val else "......................."
            if val:
                run.bold = True
        else:
            run = p.runs[0] if idx_pt == 0 and p.runs else p.add_run()
            run.text = pt

def render_docx(template_path: Path, values: dict[str, str]) -> bytes:
    doc = Document(str(template_path))
    for p in doc.paragraphs:
        _replace_in_paragraph(p, values)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    _replace_in_paragraph(p, values)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
def generate_caiet_brosura_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Caietul Cursantului (3 foi A4 landscape fata-verso = 12 pagini A5) 1:1 cu caietul scolii."""
    font = _register_font()
    bold_font = "Helvetica-Bold"
    for bp in (str(BASE_DIR / "arialbd.ttf"), r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"):
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBoldCaiet", bp))
                bold_font = "DocBoldCaiet"
                break
            except Exception:
                pass

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=landscape(A4))
    w, h = landscape(A4)  # 841.89 x 595.27 pt
    half_w = w / 2

    def draw_fleet_graphic(gx: float, gy: float, gw: float, gh: float):
        from PIL import Image as _PILImg
        from reportlab.lib.utils import ImageReader as _ImgR
        for lp in (_wld.get_logo_for_values(values, BASE_DIR / "logo_flota.png"),):
            try:
                if lp and lp.exists():
                    _b = io.BytesIO(); _PILImg.open(lp).convert("RGBA").save(_b, format="PNG"); _b.seek(0)
                    c.drawImage(_ImgR(_b), gx, gy, width=gw, height=gh, preserveAspectRatio=True, anchor="c", mask="auto"); break
            except Exception:
                continue

    def draw_practica_page(ox: float, p_num: str):
        c.setFont(font, 8.8); c.drawCentredString(ox + half_w / 2, h - 22, "EVIDENTA EFECTUARII ORELOR DE INSTRUIRE PRACTICA")
        c.setFont(font, 7.5); c.drawString(ox + 40, h - 35, "Categoria/Subcategoria: " + (values.get("categorie") or "......................")); c.drawString(ox + 40, h - 46, f"Instructor: {values.get('instructor_auto') or '......................................................'}")
        cols = (33, 24, 27, 27, 38, 38, 38, 28, 52, 52); py = h - 54; c.setFont(bold_font, 5.2)
        c.rect(ox+32, py-24, 35, 24); c.drawCentredString(ox+48.5, py-14, "Data")
        c.rect(ox+65, py-24, 24, 24); c.drawCentredString(ox+77, py-11, "Nr. ore"); c.drawCentredString(ox+67, py-18, "efectuate")
        c.rect(ox+89, py-12, 54, 12); c.drawCentredString(ox+112, py-8.5, "Durata")
        c.rect(ox+89, py-24, 27, 12); c.drawCentredString(ox+98, py-20.5, "De la ora"); c.rect(ox+116, py-24, 27, 12); c.drawCentredString(ox+126, py-20.5, "La ora")
        c.rect(ox+143, py-12, 114, 12); c.drawCentredString(ox+200, py-8.5, "Km. parcursi")
        for ki, kl in enumerate(("Km. plecare", "Km. sosire", "Km. total")):
            c.rect(ox+143+ki*38, py-24, 38, 12); c.drawCentredString(ox+160+ki*40, py-20.5, kl)
        c.rect(ox+257, py-24, 28, 24); c.drawCentredString(ox+274.5, py-11, "Ore"); c.drawCentredString(ox+276, py-18, "cumulat")
        c.rect(ox+285, py-12, 104, 12); c.drawCentredString(ox+343, py-8.5, "Confirmat")
        c.rect(ox+285, py-24, 52, 12); c.drawCentredString(ox+316, py-20.5, "De la cursant"); c.rect(ox+337, py-24, 52, 12); c.drawCentredString(ox+370, py-20.5, "La instructor")
        py -= 24
        for _ in range(25):
            cx = ox + 32
            for cw in cols: c.rect(cx, py - 19.5, cw, 19.5); cx += cw
            py -= 19.5

    def draw_teorie_page(ox: float, p_num: str):
        c.setFont(bold_font, 9.5); c.drawCentredString(ox + half_w / 2, h - 22, "Pregătirea teoretică")
        x0 = ox + 32; tot_w = 357; sub_cols = (24, 41, 54); ty = h - 30; rh = 15.2
        sed = json.loads(values.get("sedinte_teorie_json", "") or "{}") if values.get("sedinte_teorie_json") else {}
        fill = (p_num == "4")
        leg_r = sed.get("leg", []) if fill else []
        prev_r = sed.get("prev", []) if fill else []
        prim_r = sed.get("prim", []) if fill else []
        ctrl_r = sed.get("ctrl", []) if fill else []
        def draw_block(tx, ty_b, title, n_rows, rows_data, offset=0, has_total=True, tot_list=None):
            c.setFont(bold_font, 6.1); c.rect(tx, ty_b - 16, 119, 16); c.drawCentredString(tx + 59.5, ty_b - 11, title)
            c.setFont(font, 5.4); cx = tx
            for cname, cw in zip(("Nr. ore", "Data", "Semnătura prof."), sub_cols):
                c.rect(cx, ty_b - 31, cw, 15); c.drawCentredString(cx + cw/2, ty_b - 26, cname); cx += cw
            ry = ty_b - 31
            for i in range(n_rows):
                cx = tx
                for cw in sub_cols: c.rect(cx, ry - rh, cw, rh); cx += cw
                if offset + i < len(rows_data):
                    it = rows_data[offset + i]
                    c.setFont(bold_font, 6.2); c.drawCentredString(tx + 13, ry - rh + 4.5, str(it.get("ore", "")))
                    c.drawCentredString(tx + 48, ry - rh + 4.5, str(it.get("data", ""))); c.setFont(font, 5.4)
                ry -= rh
            if has_total:
                c.setFont(bold_font, 6); c.rect(tx, ry - 16, 65, 16); c.drawCentredString(tx + 32.5, ry - 11.5, "Total ore"); c.rect(tx + 65, ry - 16, 54, 16)
                tlist = tot_list if tot_list is not None else rows_data
                if tlist:
                    s = sum(int(x.get("ore", 0) or 0) for x in tlist)
                    if s: c.drawCentredString(tx + 92, ry - 11.5, str(s))
                ry -= 16
            return ry
        draw_block(x0, ty, "Legislatie rutiera", 24, leg_r, 0, False)
        ry1 = draw_block(x0 + 119, ty, "Legislatie rutiera", 9, leg_r, 24, True, leg_r)
        draw_block(x0 + 119, ry1, "Conducere preventiva", 9, prev_r, 0, True)
        ry2 = draw_block(x0 + 238, ty, "Prim ajutor", 9, prim_r, 0, True)
        draw_block(x0 + 238, ry2, "Control si intretinere", 9, ctrl_r, 0, True)
        ty3 = ty - 31 - 23 * 15.5 - 14
        c.setFont(bold_font, 7.5); c.drawCentredString(x0 + tot_w / 2, ty3, "Rezultatele obtinute la testele de verificare a cunostintelor")
        ty3 -= 5; res_cols = (34, 60, 34, 50.5)
        for hi in range(2):
            tx = x0 + hi * 178.5; c.setFont(font, 5.4); cx = tx
            for cname, cw in zip(("Data", "Disciplina", "Punctaj (nota)", "Semn. prof."), res_cols):
                c.rect(cx, ty3 - 16, cw, 16); c.drawCentredString(cx + cw/2, ty3 - 11, cname); cx += cw
            ry = ty3 - 16
            for _ in range(4):
                cx = tx
                for cw in res_cols: c.rect(cx, ry - 15.5, cw, 15.5); cx += cw
                ry -= 15.5
        c.setFont(font, 7); c.drawCentredString(ox + half_w / 2, 12, f"- {p_num} -")

    # ==================== FOAIA 1 - FATA (Coperta 4 stanga | Coperta 1 dreapta - 1:1 cu caietul vechi) ====================
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); c.saveState()

    # STANGA: Coperta 4 (Spatele caietului)
    c.setFillColor(colors.black)
    c.setFont(bold_font, 13)
    c.drawCentredString(half_w / 2, h - 44, _wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."))
    c.setFont(bold_font, 9)
    c.drawCentredString(half_w / 2, h - 62, _wld.sd(values, "ȘCOALA DE CONDUCĂTORI AUTO • CATEGORIILE AM, A1, A2, A, B, BE, C, CE"))
    c.setFillColor(colors.black)

    # Caseta Ora didactica (exact ca in caietul vechi)
    c.rect(32, h - 195, half_w - 64, 108)
    c.setFont(bold_font, 9)
    c.drawCentredString(half_w / 2, h - 104, "ORA DIDACTICĂ REPREZINTĂ:")
    c.setFont(font, 8.5)
    c.drawString(40, h - 125, "1. CONDUCERE ÎN TRAFIC – 45 MIN. SAU 13,3 KM")
    c.drawString(40, h - 144, "2. CUNOAȘTEREA MOTORULUI – 5 MIN.")
    c.drawString(40, h - 163, "3. PAUZĂ – 10 MIN.")
    c.setFont(font, 8)
    c.drawString(40, h - 185, _wld.sd(values, "Autorizație A.R.R.: seria AS nr. 10426 / 04.11.2024"))

    if int(values.get("_school_id", 1) or 1) == 1:
        c.rect(32, h - 320, half_w - 64, 112, fill=0, stroke=1)
        c.setFillColor(colors.black); c.setFont(bold_font, 9.5)
        c.drawCentredString(half_w / 2, h - 226, "TARIFE SERVICII SUPLIMENTARE")
        c.setFont(bold_font, 9)
        c.drawString(44, h - 252, "• Taxă întocmire dosar:"); c.drawRightString(half_w - 44, h - 252, "100 LEI")
        c.drawString(44, h - 276, "• Oră pregătire practică Cat. B:"); c.drawRightString(half_w - 44, h - 276, "200 LEI")
        c.drawString(44, h - 300, "• Oră pregătire practică Camion (Cat. C / CE):"); c.drawRightString(half_w - 44, h - 300, "400 LEI")

    # Caseta Date contact & Obligatii scurte
    c.rect(32, 32, half_w - 64, 230)
    c.setFont(bold_font, 9)
    c.drawCentredString(half_w / 2, 244, "OBLIGAȚIILE CURSANTULUI")
    c.setFont(font, 7.0)
    oy = 224
    for ol in (
        "1. Să se prezinte la orele de pregătire teoretică și practică conform programării.",
        "2. Să aibă asupra sa la fiecare ședință actul de identitate și prezentul caiet.",
        "3. Să respecte indicațiile profesorului de legislație și ale instructorului auto.",
        "4. Să anunțe cu cel puțin 24 de ore înainte imposibilitatea prezentării la ședință.",
        "5. Să confirme prin semnătură efectuarea fiecărei ședințe de pregătire practică.",
    ):
        c.drawString(38, oy, ol)
        oy -= 20
    c.line(36, 112, half_w - 36, 112)
    c.setFont(font, 8.5)
    c.drawCentredString(half_w / 2, 92, _wld.sd(values, "Sediu: Râmnicu Vâlcea, Str. Ferdinand nr. 62, Jud. Vâlcea"))
    c.drawCentredString(half_w / 2, 74, _wld.sd(values, "Telefon / Fax: 0350 407 582"))
    c.drawCentredString(half_w / 2, 56, _wld.sd(values, "E-mail: domaimportexport2007@yahoo.com"))

    # DREAPTA: Coperta 1 (1:1 cu designul caietului vechi + Flota)
    ox = half_w
    c.setLineWidth(0.6)

    # Banda albastra sus (identica cu caietul vechi)
    c.setFillColor(colors.black)
    c.setFont(bold_font, 11.5)
    c.drawCentredString(ox + half_w / 2, h - 42, "ȘCOALA DE CONDUCĂTORI AUTO")
    c.setFillColor(colors.black)

    # Numele scolii mare + categorii
    c.setFont(bold_font, 19)
    c.drawCentredString(ox + half_w / 2, h - 82, _wld.sd(values, "S.C. DOMA"))
    if int(values.get("_school_id", 1) or 1) == 1: c.drawCentredString(ox + half_w / 2, h - 105, "IMPORT-EXPORT S.R.L.")
    c.setFont(bold_font, 9.5)
    c.drawCentredString(ox + half_w / 2, h - 126, "Categoriile: " + ((values.get("_school_dict") or {}).get("categories") or ""))

    # Grafica flotei (Logan 2020, Sharan + remorca, Iveco Eurocargo + remorca)
    draw_fleet_graphic(ox + 20, h - 282, half_w - 40, 142)
    c.setFillColorRGB(0.08, 0.25, 0.55)
    c.setFont(bold_font, 11.5)
    c.drawCentredString(ox + half_w / 2, 290, ((values.get("_school_dict") or {}).get("motto") or ""))
    c.setFillColor(colors.black)

    # Caseta datele elevului mai compacta
    c.rect(ox + 32, 74, half_w - 64, 202)
    cy = 252
    for lbl, val in (
        ("NUMELE:", values.get("nume", "")),
        ("PRENUMELE:", values.get("prenume", "")),
        ("CATEGORIA:", values.get("categorie", "")),
        ("SERIE / GRUPA:", values.get("serie_grupa", "......................................")),
        ("NUMĂR REGISTRU:", f"{values.get('nr_registru', '')} / {values.get('nr_unic_arr', '')}".strip(" /") or "......................................"),
    ):
        c.setFont(font, 8.5)
        c.drawString(ox + 42, cy, lbl)
        c.setFont(bold_font, 10)
        c.drawString(ox + 138, cy, val if val else "......................................")
        cy -= 36

    # Banda albastra jos (identica cu caietul vechi)
    c.setFillColor(colors.black)
    c.setFont(bold_font, 16)
    c.drawCentredString(ox + half_w / 2, 36, "CAIETUL CURSANTULUI")
    c.setFillColor(colors.black)
    c.restoreState(); c.showPage()

                                        # ==================== PAGINA 2 PDF (Poza 2: Plan invatamant stanga | Date firma & cursant dreapta) ====================
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); c.saveState()
    def _draw_fisa_examen_practic(x_left):
        w_tot = 357; c0 = 293; c1 = 32; c2 = 32; yy = h - 22
        c.setFont(bold_font, 8.2); c.drawCentredString(x_left + w_tot/2, yy, "EVIDENTA EFECTUARII ORELOR DE INSTRUCTIE PRACTICA"); yy -= 10
        c.setFont(bold_font, 7.6); c.drawCentredString(x_left + w_tot/2, yy, "FISA EXAMEN PRACTIC SUSTINUT IN CADRUL SCOLII"); yy -= 9
        c.setFont(font, 5.4); c.drawCentredString(x_left + w_tot/2, yy, "Anexa pentru proba practica a examinarii pentru obtinerea permisului de conducere"); yy -= 5
        c.rect(x_left, yy - 17, c0, 17); c.setFont(bold_font, 5.4); c.drawCentredString(x_left + c0/2, yy - 7, "PENALIZAREA GRESELILOR COMISE DE CANDIDAT"); c.drawCentredString(x_left + c0/2, yy - 14, "(PUNCTE DE PENALIZARE)")
        c.rect(x_left + c0, yy - 17, c1, 17); c.drawCentredString(x_left + c0 + c1/2, yy - 7, "Puncte"); c.drawCentredString(x_left + c0 + c1/2, yy - 14, "penaliz.")
        c.rect(x_left + c0 + c1, yy - 17, c2, 17); c.drawCentredString(x_left + c0 + c1 + c2/2, yy - 11, "B / BE"); yy -= 17
        rows_ep=[("H","I. PREGATIREA SI VERIFICAREA TEHNICA A AUTOVEHICULULUI/ANSAMBLULUI",""),("I","- neverificarea prin aparatura de bord/comenzi a directiei, franei, ungerii/racirii, luminilor, semnalizarii","3"),("I","- neverificarea dispozitivului de cuplare si conexiunilor instalatiei de franare/electrice (numai BE)","9"),("I","- neverificarea elementelor de siguranta legate de incarcatura vehiculului, inchidere usi/obloane (BE)","9"),("I","- nereglarea scaunului, oglinzilor retrovizoare, nefixarea centurii de siguranta, neeliberarea franei de ajutor","3"),("I","- necunoasterea aparaturii de bord sau a comenzilor autovehiculului","3"),("H","II. COMPORTARE IN TRAFIC - MANEVRAREA SI POZITIA IN TIMPUL MERSULUI",""),("I","- nesincronizarea comenzilor (oprirea motorului, accelerare excesiva, folosirea incorecta a treptelor)","5"),("I","- nementinerea directiei de mers / folosirea incorecta a drumului cu sau fara marcaj","9 / 6"),("I","- manevrarea incorecta la incrucisarea cu alte vehicule sau pe strada cu mai multe benzi pe sens","6 / 5"),("I","- manevrarea incorecta la urcarea rampelor / coborarea pantelor lungi, circulatia in tuneluri","5"),("I","- folosirea incorecta a luminilor de intalnire/drum / conducere neeconomica si agresiva","3 / 5"),("H","MANEVRE SPECIALE PRIVIND SIGURANTA TRAFICULUI",""),("I","- executarea incorecta a mersului inapoi / intoarcerii din 3 miscari / parcarii / franarii cu precizie","5"),("I","- executarea incorecta a cuplarii/decuplarii remorcii la/de la autovehiculul tragator (numai BE)","5")]
        rows_ep+=[("H","SCHIMBAREA DIRECTIEI DE MERS SI EFECTUAREA VIRAJELOR",""),("I","- neasigurarea la schimbarea directiei de mers/plecare de pe loc / viraje / semnalizare gresita","9 / 6"),("H","CIRCULATIA IN INTERSECTII, DEPASIRI, PRIORITATE, INDICATOARE, VITEZA, TIMP NEFAVORABIL",""),("I","- incadrare gresita / manevre interzise / neasigurare in intersectii / benzi autostrada / distanta","6 / 9"),("I","- ezitare repetata la depasire (3 pct) / depasire neregulamentara ori in locuri interzise (21 pct)","3 / 21"),("I","- neacordarea prioritatii vehiculelor si pietonilor care au acest drept (21 pct) / cedare nejustificata (6 pct)","21 / 6"),("I","- nerespectarea indicatoarelor/marcajelor (9 pct) / culorii rosii a semaforului sau semnalelor politistului (21 pct)","9 / 21"),("I","- depasirea vitezei maxime admise (9 pct) / conducere cu viteza redusa nejustificat (3 pct)","9 / 3"),("I","- conducere neadaptata pe ploaie, zapada, mazga, polei / nerespectare reguli trecere la nivel CF","9 / 21"),("H","III. ALTE SITUATII CARE CONDUC LA ACORDAREA CALIFICATIVULUI RESPINS",""),("I","- alcool, substante stupefiante, manifestari ce perturba examinarea / interventia examinatorului (pericol)","21")]
        for kind, txt_r, pts in rows_ep:
            rh_e = 13.0 if kind == "H" else 16.5
            if kind == "H": c.rect(x_left, yy - rh_e, w_tot, rh_e); c.setFont(bold_font, 5.1); c.drawString(x_left + 2.5, yy - rh_e + 4.0, txt_r)
            else: c.rect(x_left, yy - rh_e, c0, rh_e); c.rect(x_left + c0, yy - rh_e, c1, rh_e); c.rect(x_left + c0 + c1, yy - rh_e, c2, rh_e); c.setFont(font, 4.85); c.drawString(x_left + 2.5, yy - rh_e + 5.2, txt_r); c.setFont(bold_font, 5.8); c.drawCentredString(x_left + c0 + c1/2, yy - rh_e + 5.2, pts)
            yy -= rh_e
        c.rect(x_left, yy - 28.5, c0, 28.5); c.setFont(bold_font, 4.9); c.drawString(x_left + 2.5, yy - 10, "MENTIUNI: Am finalizat examinarea la proba practica in traseu la ora ........"); c.setFont(font, 5.3); c.drawString(x_left + 3, yy - 21, "si mi-a fost inmanat un exemplar al anexei la testul de examen.")
        c.rect(x_left + c0, yy - 28.5, c1, 28.5); c.setFont(bold_font, 5.8); c.drawCentredString(x_left + c0 + c1/2, yy - 16, "TOTAL"); c.rect(x_left + c0 + c1, yy - 28.5, c2, 28.5); yy -= 28.5
        c.rect(x_left, yy - 80, 111, 80); c.setFont(font, 5.4); c.drawString(x_left + 3, yy - 16, "Examinat cu auto nr. ................."); c.drawString(x_left + 3, yy - 34, "Data examinarii: ......................."); c.drawString(x_left + 3, yy - 52, "Ora/min. inceperii: ................."); c.drawString(x_left + 3, yy - 70, "Ora/min. terminarii: ................")
        c.rect(x_left + 111, yy - 28, 126, 28); c.drawString(x_left + 114, yy - 11, "In prezenta martorului: ...................."); c.drawCentredString(x_left + 174, yy - 23, "Semnatura martor")
        c.rect(x_left + 111, yy - 80, 126, 52); c.drawCentredString(x_left + 174, yy - 38, "Grad profesional, numele si prenumele"); c.drawCentredString(x_left + 174, yy - 47, "examinatorului in clar si semnatura")
        c.rect(x_left + 237, yy - 80, 60, 80); c.setFont(bold_font, 5.8); c.drawCentredString(x_left + 267, yy - 14, "CALIFICATIV"); c.rect(x_left + 297, yy - 80, 60, 80); c.setFont(font, 5.5); c.drawCentredString(x_left + 327, yy - 14, "Semnatura"); c.drawCentredString(x_left + 327, yy - 23, "candidatului")
    _draw_fisa_examen_practic(32)
    ox = half_w
    c.rect(ox + 32, h - 165, half_w - 64, 140); c.setFont(bold_font, 9.5); c.drawString(ox + 40, h - 42, _wld.sd(values, "Scoala de conducatori auto: S.C. DOMA IMPORT-EXPORT S.R.L."))
    c.setFont(font, 8.2); c.drawString(ox + 40, h - 58, _wld.sd(values, "Autorizatia: seria AS, nr. 10426 / 04.11.2024")); c.drawString(ox + 40, h - 73, _wld.sd(values, "Adresa: Ramnicu Valcea, Str. Ferdinand nr. 62, Jud. Valcea")); c.drawString(ox + 40, h - 88, _wld.sd(values, "Telefon: 0350 407 582  /  E-mail: domaimportexport2007@yahoo.com"))
    c.setFont(font, 8.5); c.drawCentredString(ox + half_w / 2, h - 118, "DIRECTOR,"); c.drawCentredString(ox + half_w / 2, h - 133, ((values.get("_school_dict") or {}).get("director_name") or "").upper()); c.setFont(font, 8); c.drawCentredString(ox + half_w / 2, h - 148, "Semnatura ..............................   L.S.")
    c.rect(ox + 32, h - 415, half_w - 64, 236); c.setFont(bold_font, 10); c.drawString(ox + 40, h - 196, "Cursant:"); cy = h - 222
    for lbl, val in (("Numele:", values.get("nume", "")), ("Prenumele:", values.get("prenume", "")), ("C.N.P.:", values.get("cnp", "")), ("Adresa:", values.get("adresa_completa", "")[:58]), ("Telefon:", values.get("telefon", "")), ("Categoria:", values.get("categorie", ""))):
        c.setFont(font, 8.8); c.drawString(ox + 40, cy, lbl); c.setFont(bold_font, 9.5); c.drawString(ox + 100, cy, val if val else "................................................."); cy -= 31
    c.rect(ox + 32, 32, half_w - 64, 136); c.setFont(bold_font, 9); c.drawString(ox + 40, 148, "Alte informatii:"); c.setFont(font, 8.2)
    c.drawString(ox + 40, 122, "Nr. din registrul de evidenta a cursantilor: " + (values.get("nr_unic_arr") or "......................................"))
    c.drawString(ox + 40, 92, "Nr. si data incheierii contractului de scolarizare: " + (f"{values.get('nr_registru','')} / {values.get('data_contract','')}".strip(" /") or "............................"))
    c.drawString(ox + 40, 62, "Seria: ............................   Grupa: " + (values.get("serie_grupa") or "............................"))
    c.restoreState(); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); c.saveState(); draw_practica_page(half_w, "10"); ox = 0
    c.setFont(bold_font, 9.5); c.drawCentredString(half_w / 2, h - 26, "ORARUL pentru pregatirea teoretica")
    ocols = (53, 38, 38, 38, 38, 38, 38, 38, 38); oy = h - 36
    c.setFont(bold_font, 6); c.rect(32, oy - 36, 53, 36); c.drawCentredString(58.5, oy - 21, "Zilele")
    c.rect(85, oy - 11, 304, 11); c.drawCentredString(237, oy - 8.5, "Disciplina")
    for di, dname in enumerate(("Legislatie rutiera", "Conducere prev.", "Prim ajutor", "Control si intret.")):
        dx = 85 + di * 76; c.rect(dx, oy - 24, 76, 13); c.drawCentredString(dx + 38, oy - 20, dname); c.setFont(font, 5.5)
        c.rect(dx, oy - 36, 38, 12); c.drawCentredString(dx + 19, oy - 32.5, "de la ora"); c.rect(dx + 38, oy - 36, 38, 12); c.drawCentredString(dx + 57, oy - 32.5, "la ora"); c.setFont(bold_font, 6)
    oy -= 36
    or_s = json.loads(values.get("orar_saptamanal_json", "") or "{}") if values.get("orar_saptamanal_json") else {}
    dk = ("leg", "prev", "prim", "ctrl")
    for zi_n in ("Luni", "Marti", "Miercuri", "Joi", "Vineri", "Sambata", "Duminica"):
        cx = 32; zd = or_s.get(zi_n) or or_s.get(zi_n.replace("Marti","Marți").replace("Sambata","Sâmbătă").replace("Duminica","Duminică"), {})
        for ci, cw in enumerate(ocols):
            c.rect(cx, oy - 17, cw, 17)
            if ci == 0: c.setFont(font, 7); c.drawString(cx + 4, oy - 11.5, zi_n)
            else:
                vo = zd.get(dk[(ci-1)//2], {}).get("la" if (ci-1)%2==1 else "de", "")
                if vo: c.setFont(bold_font, 6.2); c.drawCentredString(cx + cw/2, oy - 11.5, str(vo))
            cx += cw
        oy -= 17
    ey2 = oy - 30; nume_complet = f"{values.get('nume','')} {values.get('prenume','')}".strip() or "........................................"
    c.setFont(bold_font, 9); c.drawCentredString(half_w / 2, ey2, "EVALUARE FINALA LA PREGATIREA TEORETICA SI PRACTICA")
    c.rect(32, 42, 357, ey2 - 50); c.setFont(bold_font, 8); c.drawString(38, ey2 - 26, "Examenul teoretic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(38, ey2 - 42, f"D-ul(na) {nume_complet} a absolvit pregatirea teoretica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(38, ey2 - 74, "Examenul practic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(38, ey2 - 90, f"D-ul(na) {nume_complet} a absolvit pregatirea practica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(42, 96, "Director, ............................ L.S."); c.drawString(220, 96, "Manager, ............................")
    c.restoreState(); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); c.saveState(); draw_practica_page(0, "9"); draw_teorie_page(half_w, "4"); c.restoreState(); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); c.saveState(); draw_teorie_page(0, "5"); draw_practica_page(half_w, "8"); c.restoreState(); c.showPage()
    c.save(); return buf.getvalue()

def generate_fisa_scolarizare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Fisa de Scolarizare tipizata oficial DRPCIV (2 pagini A4 fata-verso)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4  # 595.27 x 841.89 pt

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 13.5, box_h: float = 15):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 10)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3.5, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 13.5, 15)
        c.drawString(x + 56, y + 3, "-")
        draw_boxes(x + 62, y, luna, 2, 13.5, 15)
        c.drawString(x + 91, y + 3, "-")
        draw_boxes(x + 97, y, zi, 2, 13.5, 15)
        c.setFont(font, 6.5)
        c.drawCentredString(x + 27, y - 7.5, "Anul")
        c.drawCentredString(x + 75, y - 7.5, "luna")
        c.drawCentredString(x + 110, y - 7.5, "ziua")

    def draw_check(x: float, y: float, checked: bool, label: str, size: float = 9.5):
        c.rect(x, y, 10.5, 10.5)
        if checked:
            c.setFont(font, 9.5)
            c.drawCentredString(x + 5.2, y + 1.5, "X")
        c.setFont(font, size)
        c.drawString(x + 15, y + 1.5, label)

    # ==================== PAGINA 1 (FATA) ====================
    c.setFont(font, 9)
    c.drawString(30, h - 30, "Instituția Prefectului județului ..............................")
    c.drawString(30, h - 42, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 54, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    # Tabelul cu 10 randuri (cu celule unite corect in antet)
    ty = h - 66
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]  # total = 535 pt (de la x=30 la x=565)
    hdr_h = 42
    cx = 30
    # Desenam antetul cu celule unite exact ca in original
    c.setFont(font, 6.8)
    # 0: Nr. crt.
    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 18, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 28, "crt.")
    cx += tcols[0]

    # 1: Data programarii
    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 24, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 34, "la examen")
    cx += tcols[1]

    # 2: Gradul profesional...
    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 11, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 20, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 29, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 38, "și verificat dosarul")
    cx += tcols[2]

    # 3..6: Rezultatul examenului (latime = 44+48+42+42 = 176)
    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 14, rez_w, 14)
    c.drawCentredString(cx + rez_w / 2, ty - 10, "Rezultatul examenului")
    # 3: Proba teoretica
    c.rect(cx, ty - hdr_h, tcols[3], 28)
    c.drawCentredString(cx + tcols[3] / 2, ty - 25, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 35, "teoretică")
    # 4: Semnatura lucrator
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 28)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 25, "Semnătură")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 35, "lucrător")
    # 5..6: Proba practica -> Poligon / Traseu
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 28, prac_w, 14)
    c.drawCentredString(prac_x + prac_w / 2, ty - 24, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 14)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 38, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 14)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 38, "Traseu")
    cx += rez_w

    # 7: Categoria obtinuta
    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 18, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 28, "obținută")
    cx += tcols[7]

    # 8: Data obtinerii categoriei
    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 24, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 34, "categoriei")
    cx += tcols[8]

    # 9: Semnatura examinator
    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 18, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 28, "examinator")

    ty -= hdr_h
    c.setFont(font, 7.5)
    for r in range(1, 11):
        rh = 14.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10.5, str(r))
            cx += cw
        ty -= rh

    # Date scoala + Titlu
    y = ty - 18
    c.setFont(font, 9.5)
    c.drawString(30, y, "Școala de conducători auto:")
    c.setFont(font, 10.5)
    c.drawString(155, y, _wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."))
    y -= 15
    c.setFont(font, 9)
    c.drawString(30, y, _wld.sd(values, "Autorizație:   AS 10426   emisă de   ARR   valabilă din   04.11.2024   până la ......................."))

    y -= 26
    c.setFont(font, 12.5)
    c.drawCentredString(w / 2, y, "FIȘA DE ȘCOLARIZARE PENTRU CONDUCEREA AUTOVEHICULELOR")
    y -= 16
    c.setFont(font, 10)
    c.drawCentredString(w / 2, y, f"Nr.  {values.get('nr_unic_arr') or '....................'}  din  {values.get('data_contract') or '..............................'}")

    # CNP & Motivul emiterii
    y -= 24
    c.setFont(font, 10)
    c.drawString(30, y + 3, "CNP")
    cnp_val = values.get("cnp", "")
    draw_boxes(62, y, cnp_val, 13, 14.5, 16)

    has_permis = bool((values.get("permis_serie_nr") or values.get("permis_categorii") or "").strip())
    y -= 16
    c.setFont(font, 9.5)
    c.drawString(30, y, "Motivul emiterii:")
    y -= 15
    draw_check(55, y, not has_permis, "EXAMEN PENTRU OBȚINERE PERMIS", 9.5)
    y -= 15
    draw_check(55, y, has_permis, "EXAMEN PENTRU ADĂUGARE CATEGORII PERMIS", 9.5)
    y -= 15
    draw_check(55, y, False, "EXAMEN PENTRU OBȚINEREA UNUI NOU PERMIS", 9.5)

    # Date personale (scris mai mare si aerisit)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Numele:  {values.get('nume', '')}      prenumele:  {values.get('prenume', '')}      Nume anterior: ...........................")
    y -= 16
    c.drawString(30, y, f"Prenumele părinților:  Tata:  {values.get('prenume_tata', '')}      Mama:  {values.get('prenume_mama', '')}      Cetățenie:  ROMANA")
    y -= 20
    sex_m = cnp_val.startswith(("1", "3", "5", "7"))
    sex_f = cnp_val.startswith(("2", "4", "6", "8"))
    c.drawString(30, y + 2, "Sex:")
    draw_check(58, y, sex_m, "M", 9.5)
    draw_check(88, y, sex_f, "F", 9.5)
    c.drawString(125, y + 2, "Data nașterii:")
    draw_date_boxes(188, y - 1, values.get("data_nasterii", ""))

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Locul nașterii:  Țara  ROMANIA   jud. (sect.)  {values.get('judet_nastere', '')}   localitatea  {values.get('loc_nasterii', '')}")
    y -= 16
    c.drawString(30, y, f"Domiciliu:  {values.get('adresa_completa', '')[:78]}")
    y -= 18
    c.drawString(30, y + 2, f"Act de identitate:  {values.get('tip_act', '')}   seria  {values.get('ci_serie', '')}   nr.  {values.get('ci_nr', '')}")
    y -= 20
    c.drawString(30, y + 2, f"Eliberat de:  {values.get('ci_eliberat_de', '')}   la data de:")
    draw_date_boxes(275, y - 1, values.get("ci_data_eliberare", ""))

    # Permis anterior
    y -= 24
    draw_check(30, y, not has_permis, "Nu am posedat permis de conducere", 9.5)
    y -= 15
    draw_check(30, y, False, "Am posedat permis de conducere categoria .............., care a fost anulat în anul  [   ][   ][   ][   ]", 9.5)
    y -= 15
    draw_check(30, y, has_permis, f"Posed permis de conducere categoria  {values.get('permis_categorii', '..........')}   numărul  {values.get('permis_serie_nr', '....................')}", 9.5)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, f"Eliberat de  {(values.get('permis_eliberat_de') or ('S.P.C.R.P.C.I.V. ' + values.get('judet', 'VÂLCEA').upper() if has_permis else '.................................'))}  la data de:")
    draw_date_boxes(245, y - 1, values.get("permis_data_eliberare", ""))

    y -= 26
    c.setFont(font, 10)
    c.drawRightString(w - 38, y, "Semnătura candidatului  ..............................")

    # Chenar gri jos DRPCIV (pozitionat jos pe pagina)
    box_y = 26
    c.setFillColorRGB(0.86, 0.86, 0.86)
    c.rect(30, box_y, w - 60, 82, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 9)
    c.drawString(36, box_y + 67, "Certific autenticitatea imaginii și corectitudinea datelor:")
    c.drawString(36, box_y + 50, "Lucrător serviciul public comunitar ...................................................... , Semnătura ..............................")
    c.drawString(36, box_y + 30, "Operator introducere date .................................................................. , Semnătura ..............................")
    c.drawString(36, box_y + 10, "Chitanța reprezentând contravaloarea permisului de conducere, cu seria ............... nr. .........................")

    c.showPage()

    # ==================== PAGINA 2 (VERSO - CERTIFICAT DE ABSOLVIRE) ====================
    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(w / 2 - 125, h - 98, 250, 28, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 88, "CERTIFICAT DE ABSOLVIRE")

    c.setFont(font, 10.5)
    cat_txt = values.get("categorie") or ".........."
    c.drawString(52, h - 140, "Se certifică absolvirea cursurilor de pregătire teoretică și practică în vederea susținerii examenului")
    c.drawString(40, h - 158, f"pentru obținerea permisului de conducere categoria   {cat_txt}   organizat de   {_wld.sd(values, "S.C. DOMA IMPORT-EXPORT")}")
    c.drawString(40, h - 176, "S.R.L.   în perioada   ..................................................")
    c.drawString(40, h - 205, "Data eliberării   ...................................")

    # Semnaturi stanga / dreapta (linii punctate libere)
    c.setFont(font, 10)
    _sch_f = values.get("_school_dict") or {}
    _dir_n = (values.get("director_name") or _sch_f.get("director_name") or "").strip()
    _sec_n = (values.get("secretary_name") or _sch_f.get("secretary_name") or "").strip()
    c.drawCentredString(155, h - 246, "Director școală,")
    if _dir_n:
        c.setFont(font, 8.8)
        c.drawCentredString(155, h - 259, _dir_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(155, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(155, h - 280, "(nume, prenume, semnătura și ștampila)")

    c.setFont(font, 10)
    c.drawCentredString(435, h - 246, "Secretar,")
    if _sec_n:
        c.setFont(font, 8.8)
        c.drawCentredString(435, h - 259, _sec_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(435, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(435, h - 280, "(nume, prenume și semnătura)")

    def _get_at(nm, role=""):
        if not nm: return ""
        try:
            import saas_db as _sba
            with _sba.conn() as _ca:
                rows_a = [dict(x) for x in _ca.execute("SELECT categories, car_plate FROM instructors WHERE school_id=? AND lower(name)=lower(?)", (int(values.get("_school_id",1) or 1), nm.strip())).fetchall()]
                for ra in rows_a:
                    cat_s = (ra.get("categories") or "").lower(); cp_s = (ra.get("car_plate") or "").strip()
                    if role == "prof" and ("prof" in cat_s or "apl" in cp_s.lower()): return cp_s
                    if role == "inst" and ("prof" not in cat_s or "aic" in cp_s.lower()): return cp_s
                return (rows_a.get("car_plate") or "").strip() if rows_a else ""
        except Exception: return ""
    _p_nm = (values.get("profesor_legislatie") or "").strip().upper()
    _p_at = (values.get("profesor_atestat") or _get_at(_p_nm, "prof")).strip()
    _i_nm = (values.get("instructor_auto") or "").strip().upper()
    _i_at = (values.get("instructor_atestat") or _get_at(_i_nm, "inst")).strip()
    c.setFont(font, 9)
    c.drawCentredString(135, h - 330, "PROFESOR DE")
    c.drawCentredString(135, h - 343, "LEGISLAȚIE")
    c.drawCentredString(135, h - 356, "RUTIERĂ")
    if _p_nm:
        c.setFont(font, 8.5); c.drawCentredString(135, h - 385, _p_nm)
    if _p_at:
        c.setFont(font, 8.0); c.drawCentredString(135, h - 397, _p_at)
    c.setFont(font, 9); c.drawCentredString(135, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(135, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(135, h - 429, "Nr. atestat/valabil până la data de")

    c.setFont(font, 9)
    c.drawCentredString(295, h - 330, "INSTRUCTOR AUTO DE")
    c.drawCentredString(295, h - 343, "PREGĂTIRE PRACTICĂ")
    if _i_nm:
        c.setFont(font, 8.5); c.drawCentredString(295, h - 385, _i_nm)
    if _i_at:
        c.setFont(font, 8.0); c.drawCentredString(295, h - 397, _i_at)
    c.setFont(font, 9); c.drawCentredString(295, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(295, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(295, h - 429, "Nr. atestat/valabil până la data de")

    # Bloc MEDIC (dreapta mijloc/jos)
    c.setFont(font, 10)
    c.drawCentredString(465, h - 318, "MEDIC")
    c.setFont(font, 9)
    c.drawCentredString(465, h - 333, "APT / INAPT")
    c.setFont(font, 7.5)
    c.drawCentredString(465, h - 346, "PENTRU CONDUCEREA AUTOVEHICULELOR")
    c.drawCentredString(465, h - 357, "DIN")
    c.drawCentredString(465, h - 368, "GRUPA:   I   /   II")
    c.drawCentredString(465, h - 379, "și restricții aplicate (după caz)")
    c.drawCentredString(465, h - 415, "..................................................")
    c.drawCentredString(465, h - 427, "(parafa, ștampila și semnătura)")

    c.setFont(font, 8.5)
    c.drawString(360, h - 490, "Fișa medicală nr. .............. din ...................")
    c.drawString(360, h - 506, "Unitatea medicală ....................................")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_cerere_examinare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Cererea de examinare DRPCIV Valcea (1 pagina A4, identica cu tipizatul oficial)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 12, box_h: float = 13.5):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 9)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 11, 13)
        c.drawString(x + 45, y + 2, "-")
        draw_boxes(x + 50, y, luna, 2, 11, 13)
        c.drawString(x + 73, y + 2, "-")
        draw_boxes(x + 78, y, zi, 2, 11, 13)

    def draw_chk(x: float, y: float, label: str, size: float = 7.8):
        c.rect(x, y, 8.5, 8.5)
        c.setFont(font, size)
        c.drawString(x + 12, y + 1, label)

    c.setFont(font, 8.5)
    c.drawString(30, h - 28, "Instituția Prefectului Județului  VÂLCEA")
    c.drawString(30, h - 39, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 50, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 68, "CERERE")
    c.setFont(font, 7)
    c.drawCentredString(w / 2, h - 79, "(Se completează de reprezentanții instituției prefectului numai în situațiile prevăzute la art. 116 din Ordonanța de urgență")
    c.drawCentredString(w / 2, h - 88, "a Guvernului nr. 195/2002 privind circulația pe drumurile publice, republicată, cu modificările și completările ulterioare.)")

    # Tabelul cu 9 randuri (total = 535 pt, x=30..565)
    ty = h - 98
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]
    hdr_h = 38
    cx = 30
    c.setFont(font, 6.5)

    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 16, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 26, "crt.")
    cx += tcols[0]

    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 22, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 31, "la examen")
    cx += tcols[1]

    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 10, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 19, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 28, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 36, "și verificat dosarul")
    cx += tcols[2]

    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 13, rez_w, 13)
    c.drawCentredString(cx + rez_w / 2, ty - 9.5, "Rezultatul examenului")
    c.rect(cx, ty - hdr_h, tcols[3], 25)
    c.drawCentredString(cx + tcols[3] / 2, ty - 23, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 32, "teoretică")
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 25)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 23, "Semnătura")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 32, "lucrătorului")
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 25, prac_w, 12)
    c.drawCentredString(prac_x + prac_w / 2, ty - 22, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 13)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 34, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 13)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 34, "Traseu")
    cx += rez_w

    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 16, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 26, "obținută")
    cx += tcols[7]

    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 22, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 31, "categoriei")
    cx += tcols[8]

    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 16, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 26, "examinatorului")

    ty -= hdr_h
    c.setFont(font, 7)
    for r in range(1, 10):
        rh = 13.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10, str(r))
            cx += cw
        ty -= rh

        bold_font = "Helvetica-Bold"
    for bp in [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"]:
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBold", bp))
                bold_font = "DocBold"
                break
            except Exception:
                pass

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 9.8):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = ty - 28
    c.setFont(bold_font, 10.5)
    c.drawCentredString(w / 2, y, "Domnule şef de serviciu,")

    y -= 26
    draw_mixed(42, y, [
        ("Subsemnatul/Subsemnata  ", False),
        (f"{values.get('nume', '')} {values.get('prenume', '')}", True),
        (",  cu domiciliul/reședința/adresa:", False),
    ])
    y -= 17
    c.setFont(bold_font, 9.8)
    c.drawString(30, y, f"{values.get('adresa_completa', '')[:82]}")
    y -= 18
    draw_mixed(30, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        ("  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  eliberat de  ", False),
        (f"{values.get('ci_eliberat_de', '')}", True),
    ])
    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, "la data de:")
    draw_date_boxes(85, y - 1, values.get("ci_data_eliberare", ""))
    c.drawString(196, y + 2, "valabil până la:")
    draw_date_boxes(265, y - 1, values.get("ci_data_expirare", ""))
    c.drawString(375, y + 2, "CNP")
    draw_boxes(400, y - 1, values.get("cnp", ""), 13, 12.5, 13.5)

    y -= 22
    cat_txt = values.get("categorie") or ".............."
    draw_mixed(30, y, [
        ("solicit prezentarea la examenul pentru obținerea permisului de conducere categoria   ", False),
        (f"{cat_txt}", True),
        (" .", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Menționez că pregătirea necesară susținerii acestui examen am efectuat-o în cadrul Școlii de conducători auto")
    y -= 17
    draw_mixed(30, y, [
        (_wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."), True),
        (f"   cu instructorul auto {values.get('instructor_auto') or '........................................................................'}", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Anexez dosarul de examinare.")
    y -= 16
    draw_chk(30, y, "[  ] Solicit / [  ] Nu solicit editarea permisului de conducere.", 8.8)
    y -= 16
    draw_chk(30, y, "Solicit examinarea teoretică în limba:  [  ] engleză   [  ] franceză   [  ] germană   [  ] maghiară", 8.8)
    y -= 18
    c.setFont(font, 9)
    c.drawString(42, y, "Declar pe propria răspundere, sub sancțiunea prevăzută de art. 326 din Codul penal, că:")
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit cel puțin 185 de zile într-un an calendaristic la adresa sus-menționată din România;", 8.3)
    y -= 15
    draw_chk(30, y, "revin periodic la adresa sus-menționată din România datorită unor legături personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit la adresa sus-menționată din România datorită legăturilor personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "mă aflu la studii în România de cel puțin 6 luni și locuiesc la adresa sus-menționată.", 8.3)

    c.setFont(font, 10)
    c.drawString(45, 82, "DATA  ...................................")
    c.drawRightString(w - 45, 82, "Semnătura  ...................................")

    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(30, 22, w - 60, 44, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 6.8)
    c.drawString(35, 55, "NOTĂ DE INFORMARE: Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor din cadrul Instituției Prefectului Județului VÂLCEA,")
    c.drawString(35, 45, "prelucrează datele cu caracter personal furnizate de dumneavoastră prin mijloace automatizate în scopul eliberării permisului de conducere,")
    c.drawString(35, 35, "în conformitate cu prevederile Regulamentului (UE) 2016/679 (GDPR). Informațiile înregistrate sunt destinate utilizării de către operator.")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_formular_cazier_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Formularul privind consimtamantul/depunerea certificatului de cazier judiciar (1 pagina A4)."""
    font = _register_font()
    bold_font = "Helvetica-Bold"
    for bp in (str(BASE_DIR / "arialbd.ttf"), r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"):
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBoldCaz", bp))
                bold_font = "DocBoldCaz"
                break
            except Exception:
                pass

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 10.2):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = h - 75
    c.setFont(bold_font, 13)
    c.drawCentredString(w / 2, y, "FORMULAR")
    y -= 18
    c.setFont(bold_font, 10.8)
    c.drawCentredString(w / 2, y, "privind exprimarea consimțământului/depunerea personală a certificatului de cazier")
    y -= 15
    c.drawCentredString(w / 2, y, "judiciar")

    y -= 38
    parts = re.findall(r"\d+", values.get("data_nasterii", ""))
    zi, luna, an = ("........", "........", "........")
    if len(parts) == 3:
        p0, p1, p2 = parts
        if len(p0) == 4:
            an, luna, zi = p0, p1.zfill(2), p2.zfill(2)
        else:
            zi, luna, an = p0.zfill(2), p1.zfill(2), p2

    draw_mixed(52, y, [
        ("Subsemnatul(a) numele de familie  ", False),
        (f"{values.get('nume', '....................')}", True),
        (",  prenumele  ", False),
        (f"{values.get('prenume', '....................')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("numele anterior  .......................,  fiul/fiica lui  ", False),
        (f"{values.get('prenume_tata', '................')}", True),
        ("  și  ", False),
        (f"{values.get('prenume_mama', '................')}", True),
        (",  născut(ă) în anul  ", False),
        (f"{an}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("luna  ", False),
        (f"{luna}", True),
        (",  ziua  ", False),
        (f"{zi}", True),
        (",  în  ", False),
        (f"{values.get('loc_nasterii', '....................')}", True),
        (",  județul (sectorul)  ", False),
        (f"{values.get('judet_nastere', '............')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("cu domiciliul în  ", False),
        (f"{values.get('adresa_completa', '')[:74]}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        (",  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  CNP  ", False),
        (f"{values.get('cnp', '')}", True),
    ])

    y -= 36
    c.rect(36, y - 2, 11, 11)
    c.setFont(font, 10)
    c.drawString(54, y, "Sunt de acord ca S.P.C.R.P.C.I.V. să îmi prelucreze datele pentru obținerea informațiilor din")
    y -= 15
    c.drawString(36, y, "cazierul judiciar necesare la dosarul de examinare pentru obținerea permisului de conducere.")
    y -= 15
    c.drawString(36, y, "Declar pe propria răspundere că nu am avut și nici nu am folosit alte nume și date de identificare")
    y -= 15
    c.drawString(36, y, "în afară de cele înscrise în prezenta cerere și îmi exprim acordul pentru prelucrarea datelor cu")
    y -= 15
    c.drawString(36, y, "caracter personal.")

    y -= 30
    c.rect(36, y - 2, 11, 11)
    c.drawString(54, y, "Depun personal certificatul de cazier judiciar necesar la dosarul de examinare pentru")
    y -= 15
    c.drawString(36, y, "obținerea permisului de conducere.")

    y -= 36
    c.setFont(font, 9.5)
    gdpr_lines = [
        "S.P.C.R.P.C.I.V. din cadrul Instituției Prefectului județul Vâlcea, înregistrat la Autoritatea Națională",
        "de Supraveghere a Prelucrării Datelor cu Caracter Personal cu nr. 4502, prelucrează datele cu caracter",
        "personal prin mijloace automatizate, cu privire la cazierul judiciar în scopul examinării pentru permisul",
        "de conducere. Informațiile înregistrate sunt destinate utilizării de către operator și sunt comunicate",
        "numai destinatarilor legali.",
        "Conform Regulamentului U.E. 679/2016 privind protecția persoanelor fizice în ceea ce privește",
        "prelucrarea datelor cu caracter personal și privind libera circulație a acestor date, beneficiați de dreptul",
        "de acces, de intervenție asupra datelor și de dreptul de a nu fi supus unei decizii individuale.",
    ]
    for gl in gdpr_lines:
        c.drawString(36, y, gl)
        y -= 15

    y -= 42
    c.setFont(font, 10.5)
    c.drawString(45, y, "Data  ...................................")
    c.drawRightString(w - 45, y, "Semnătura  ...................................")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_full_dosar(values: dict[str, str], orig_docs: list = None) -> tuple[Path, bytes]:

    """Genereaza toate cele 6 documente in folderul elevului de pe Desktop si returneaza si o arhiva ZIP."""
    _sid_a = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdba
    _sch_a = values.get("_school_dict") or _sdba.get_school(_sid_a)
    values = {k: (str(v).strip() if k == "email" else str(v).strip().upper()) for k, v in values.items() if not isinstance(v, dict)}
    values["_school_id"] = _sid_a; values["_school_dict"] = _sch_a
    DOSARE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{values.get('nume', 'ELEV')}_{values.get('prenume', '')}".strip()).strip("_")
    cnp = re.sub(r"\D+", "", values.get("cnp", ""))
    folder_name = f"{safe_name}_{cnp}" if cnp else safe_name
    sid_w = str(values.get("_school_id", 1))
    base_s = DOSARE_DIR if sid_w == "1" else (DOSARE_DIR / f"scoala_{sid_w}")
    elev_dir = base_s / folder_name
    elev_dir.mkdir(parents=True, exist_ok=True)

    docs_to_create = [
        ("1_Contract_scolarizare.docx", SABLON_DIR / "1_Contract_scolarizare.docx"),
        ("2_Cerere_inscriere.docx", SABLON_DIR / "2_Cerere_inscriere.docx"),
    ]

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for out_name, tpl_path in docs_to_create:
            import white_label_docs as _wld
            doc_bytes = _wld.brand_docx(render_docx(tpl_path, values), values.get("_school_dict"), values)
            (elev_dir / out_name).write_bytes(doc_bytes)
            zf.writestr(out_name, doc_bytes)

        caiet_bytes = generate_caiet_brosura_pdf(values)
        (elev_dir / "3_Caiet_cursant_brosura.pdf").write_bytes(caiet_bytes)
        (elev_dir / "date_elev.json").write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        zf.writestr("3_Caiet_cursant_brosura.pdf", caiet_bytes)

        fisa_bytes = generate_fisa_scolarizare_pdf(values)
        (elev_dir / "4_Fisa_scolarizare.pdf").write_bytes(fisa_bytes)
        zf.writestr("4_Fisa_scolarizare.pdf", fisa_bytes)

        cerere_ex_bytes = generate_cerere_examinare_pdf(values)
        (elev_dir / "5_Cerere_examinare_DRPCIV.pdf").write_bytes(cerere_ex_bytes)
        zf.writestr("5_Cerere_examinare_DRPCIV.pdf", cerere_ex_bytes)

        cazier_bytes = generate_formular_cazier_pdf(values)
        (elev_dir / "6_Formular_cazier_GDPR.pdf").write_bytes(cazier_bytes)
        zf.writestr("6_Formular_cazier_GDPR.pdf", cazier_bytes)
        for fn, fb in (orig_docs or []):
            zf.writestr(f"Acte_Originale/{fn}", fb)

    return elev_dir, zip_buf.getvalue()

def generate_only_caiet_pdf(values: dict, target_folder: str = "") -> tuple:
    _sid_c = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdbc
    _sch_c = values.get("_school_dict") or _sdbc.get_school(_sid_c)
    values["_school_id"] = _sid_c; values["_school_dict"] = _sch_c
    if target_folder:
        sid_w = str(values.get("_school_id", 1))
        base_s = (Path.home() / "Desktop" / "Dosare_Elevi") if sid_w == "1" else (Path.home() / "Desktop" / "Dosare_Elevi" / f"scoala_{sid_w}")
        out_dir = base_s / target_folder
        saved = {}
        if (out_dir / "date_elev.json").exists(): saved = json.loads((out_dir / "date_elev.json").read_text(encoding="utf-8"))
        elif "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc:
                _sr = _cc.execute("SELECT raw_json FROM students WHERE id=? AND school_id=?", (_stid, _sid_c)).fetchone()
                if _sr and _sr["raw_json"]: saved = json.loads(_sr["raw_json"])
        if saved:
            saved.update({k: v for k, v in values.items() if v})
            values = saved
        if "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc: _cc.execute("UPDATE students SET nr_registru=?, data_contract=?, nr_unic_arr=?, serie_grupa=?, raw_json=? WHERE id=? AND school_id=?", (values.get("nr_registru",""), values.get("data_contract",""), values.get("nr_unic_arr",""), values.get("serie_grupa",""), json.dumps({k:v for k,v in values.items() if not isinstance(v,dict)}, ensure_ascii=False), _stid, _sid_c))
    else:
        parts_n = [values.get("nume","").strip(), values.get("prenume","").strip(), values.get("cnp","").strip()]; safe_name = re.sub(r"[A-Za-z0-9_-]+", "_", "_".join([x for x in parts_n if x])).strip("_") or "Elev"
        out_dir = Path.home() / "Desktop" / "Dosare_Elevi" / safe_name
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "3_Caiet_cursant_brosura.pdf"
    pdf_bytes = generate_caiet_brosura_pdf(values)
    pdf_path.write_bytes(pdf_bytes)
    return pdf_path, pdf_bytes            # ==================== FOAIA 1 - VERSO (Date cursant pe interiorul copertei stanga | Fisa examen dreapta) ====================
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10)
    c.rect(22, h - 165, half_w - 44, 140); c.setFont(bold_font, 9.5); c.drawString(32, h - 42, _wld.sd(values, "Scoala de conducatori auto: S.C. DOMA IMPORT-EXPORT S.R.L."))
    c.setFont(font, 8.2); c.drawString(32, h - 58, _wld.sd(values, "Autorizatia: seria AS, nr. 10426 / 04.11.2024")); c.drawString(32, h - 73, _wld.sd(values, "Adresa: Ramnicu Valcea, Str. Ferdinand nr. 62, Jud. Valcea")); c.drawString(32, h - 88, _wld.sd(values, "Telefon: 0350 407 582  /  E-mail: domaimportexport2007@yahoo.com"))
    c.setFont(font, 8.5); c.drawCentredString(half_w / 2, h - 122, "DIRECTOR,"); c.setFont(font, 8); c.drawCentredString(half_w / 2, h - 148, "Semnatura ..............................   L.S.")
    c.rect(22, h - 415, half_w - 44, 236); c.setFont(bold_font, 10); c.drawString(32, h - 196, "Cursant:"); cy = h - 222
    for lbl, val in (("Numele:", values.get("nume", "")), ("Prenumele:", values.get("prenume", "")), ("C.N.P.:", values.get("cnp", "")), ("Adresa:", values.get("adresa_completa", "")[:58]), ("Telefon:", values.get("telefon", "")), ("Categoria:", values.get("categorie", ""))):
        c.setFont(font, 8.8); c.drawString(32, cy, lbl); c.setFont(bold_font, 9.5); c.drawString(100, cy, val if val else "................................................."); cy -= 31
    c.rect(22, 32, half_w - 44, 136); c.setFont(bold_font, 9); c.drawString(32, 148, "Alte informatii:"); c.setFont(font, 8.2)
    c.drawString(32, 122, "Nr. din registrul de evidenta a cursantilor: " + (values.get("nr_unic_arr") or "......................................"))
    c.drawString(32, 92, "Nr. si data incheierii contractului de scolarizare: " + (f"{values.get('nr_registru','')} / {values.get('data_contract','')}".strip(" /") or "............................"))
    c.drawString(32, 62, "Seria: ............................   Grupa: " + (values.get("serie_grupa") or "............................"))
    c.drawCentredString(half_w / 2, 12, "- 2 -")
    ox = half_w; c.setFont(font, 8.5); c.drawCentredString(ox + half_w / 2, h - 24, "FISA EXAMEN PRACTIC SUSTINUT IN CADRUL SCOLII")
    ey = h - 36; c.setFont(bold_font, 6); c.rect(ox + 18, ey - 16, 315, 16); c.drawCentredString(ox + 175, ey - 11, "PENALIZAREA GRESELILOR COMISE DE CANDIDAT"); c.rect(ox + 333, ey - 16, 68, 16); c.drawCentredString(ox + 368, ey - 11, "Puncte"); ey -= 16
    for gt, gp in (("I. PREGATIREA SI VERIFICAREA TEHNICA", ""), (" - neverificarea oglinzilor, centurii, pozitiei", "3 / 5"), ("II. MANEVRAREA SI POZITIA IN MERS", ""), (" - manevrarea incorecta schimbator / directie", "5 / 6"), (" - oprirea motorului / mersul inapoi", "5 / 6"), ("III. SCHIMBAREA DIRECTIEI SI VIRAJELOR", ""), (" - neasigurarea / nesemnalizarea", "6 / 9"), ("IV. CIRCULATIA IN INTERSECTII", ""), (" - neincadrarea / nepastrarea distantei", "6 / 9"), ("V. DEPASIREA / PRIORITATEA / SEMNALIZAREA", ""), (" - depasirea neregulamentara / neacordare prioritate", "21"), (" - nerespectarea indicatoarelor si semafoarelor", "21"), ("VI. VITEZA / TIMP NEFAVORABIL", ""), (" - neadaptarea vitezei / depasirea vitezei", "9 / 21"), ("VII. SITUATII CALIFICATIV RESPINS", ""), (" - interventia examinatorului / pericol iminent", "21"), (" - accident sau nerespectare trecere C.F.", "21")):
        c.setFont(bold_font if not gp else font, 5.7); c.rect(ox + 18, ey - 15.5, 315, 15.5); c.drawString(ox + 22, ey - 11, gt); c.rect(ox + 333, ey - 15.5, 70, 15.5); c.drawCentredString(ox + 368, ey - 11, gp); ey -= 15.5
    c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "10"); ox = half_w
    c.setFont(bold_font, 9.5); c.drawCentredString(ox + half_w / 2, h - 26, "ORARUL pentru pregatirea teoretica")
    ocols = (58, 41, 41, 41, 41, 41, 41, 41, 41); oy = h - 36
    c.setFont(bold_font, 6); c.rect(ox + 18, oy - 36, 58, 36); c.drawCentredString(ox + 47, oy - 21, "Zilele")
    c.rect(ox + 76, oy - 11, 328, 11); c.drawCentredString(ox + 240, oy - 8.5, "Disciplina")
    for di, dname in enumerate(("Legislatie rutiera", "Conducere prev.", "Prim ajutor", "Control si intret.")):
        dx = ox + 76 + di * 82; c.rect(dx, oy - 24, 80, 13); c.drawCentredString(dx + 40, oy - 20, dname); c.setFont(font, 5.5)
        c.rect(dx, oy - 36, 40, 12); c.drawCentredString(dx + 20, oy - 32.5, "de la ora"); c.rect(dx + 40, oy - 36, 40, 12); c.drawCentredString(dx + 60, oy - 32.5, "la ora"); c.setFont(bold_font, 6)
    oy -= 36
    or_s = json.loads(values.get("orar_saptamanal_json", "") or "{}") if values.get("orar_saptamanal_json") else {}
    dk = ("leg", "prev", "prim", "ctrl")
    for zi_n in ("Luni", "Marti", "Miercuri", "Joi", "Vineri", "Sambata", "Duminica"):
        cx = ox + 18; zd = or_s.get(zi_n) or or_s.get(zi_n.replace("Marti","Marți").replace("Sambata","Sâmbătă").replace("Duminica","Duminică"), {})
        for ci, cw in enumerate(ocols):
            c.rect(cx, oy - 17, cw, 17)
            if ci == 0: c.setFont(font, 7); c.drawString(cx + 4, oy - 11.5, zi_n)
            else:
                vo = zd.get(dk[(ci-1)//2], {}).get("la" if (ci-1)%2==1 else "de", "")
                if vo: c.setFont(bold_font, 6.2); c.drawCentredString(cx + cw/2, oy - 11.5, str(vo))
            cx += cw
        oy -= 17
    ey2 = oy - 30; nume_complet = f"{values.get('nume','')} {values.get('prenume','')}".strip() or "........................................"
    c.setFont(bold_font, 9); c.drawCentredString(ox + half_w / 2, ey2, "EVALUARE FINALA LA PREGATIREA TEORETICA SI PRACTICA")
    c.rect(ox + 18, 42, 386, ey2 - 50); c.setFont(bold_font, 8); c.drawString(ox + 26, ey2 - 26, "Examenul teoretic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(ox + 26, ey2 - 42, f"D-ul(na) {nume_complet} a absolvit pregatirea teoretica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(ox + 26, ey2 - 74, "Examenul practic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(ox + 26, ey2 - 90, f"D-ul(na) {nume_complet} a absolvit pregatirea practica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(ox + 34, 96, "Director, ............................ L.S."); c.drawString(ox + 225, 96, "Manager, ............................")
    c.drawCentredString(ox + half_w / 2, 12, "- 3 -"); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "9"); draw_teorie_page(half_w, "4"); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_teorie_page(0, "5"); draw_practica_page(half_w, "8"); c.showPage()
    c.save(); return buf.getvalue()

def generate_fisa_scolarizare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Fisa de Scolarizare tipizata oficial DRPCIV (2 pagini A4 fata-verso)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4  # 595.27 x 841.89 pt

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 13.5, box_h: float = 15):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 10)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3.5, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 13.5, 15)
        c.drawString(x + 56, y + 3, "-")
        draw_boxes(x + 62, y, luna, 2, 13.5, 15)
        c.drawString(x + 91, y + 3, "-")
        draw_boxes(x + 97, y, zi, 2, 13.5, 15)
        c.setFont(font, 6.5)
        c.drawCentredString(x + 27, y - 7.5, "Anul")
        c.drawCentredString(x + 75, y - 7.5, "luna")
        c.drawCentredString(x + 110, y - 7.5, "ziua")

    def draw_check(x: float, y: float, checked: bool, label: str, size: float = 9.5):
        c.rect(x, y, 10.5, 10.5)
        if checked:
            c.setFont(font, 9.5)
            c.drawCentredString(x + 5.2, y + 1.5, "X")
        c.setFont(font, size)
        c.drawString(x + 15, y + 1.5, label)

    # ==================== PAGINA 1 (FATA) ====================
    c.setFont(font, 9)
    c.drawString(30, h - 30, "Instituția Prefectului județului ..............................")
    c.drawString(30, h - 42, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 54, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    # Tabelul cu 10 randuri (cu celule unite corect in antet)
    ty = h - 66
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]  # total = 535 pt (de la x=30 la x=565)
    hdr_h = 42
    cx = 30
    # Desenam antetul cu celule unite exact ca in original
    c.setFont(font, 6.8)
    # 0: Nr. crt.
    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 18, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 28, "crt.")
    cx += tcols[0]

    # 1: Data programarii
    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 24, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 34, "la examen")
    cx += tcols[1]

    # 2: Gradul profesional...
    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 11, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 20, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 29, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 38, "și verificat dosarul")
    cx += tcols[2]

    # 3..6: Rezultatul examenului (latime = 44+48+42+42 = 176)
    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 14, rez_w, 14)
    c.drawCentredString(cx + rez_w / 2, ty - 10, "Rezultatul examenului")
    # 3: Proba teoretica
    c.rect(cx, ty - hdr_h, tcols[3], 28)
    c.drawCentredString(cx + tcols[3] / 2, ty - 25, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 35, "teoretică")
    # 4: Semnatura lucrator
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 28)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 25, "Semnătură")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 35, "lucrător")
    # 5..6: Proba practica -> Poligon / Traseu
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 28, prac_w, 14)
    c.drawCentredString(prac_x + prac_w / 2, ty - 24, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 14)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 38, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 14)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 38, "Traseu")
    cx += rez_w

    # 7: Categoria obtinuta
    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 18, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 28, "obținută")
    cx += tcols[7]

    # 8: Data obtinerii categoriei
    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 24, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 34, "categoriei")
    cx += tcols[8]

    # 9: Semnatura examinator
    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 18, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 28, "examinator")

    ty -= hdr_h
    c.setFont(font, 7.5)
    for r in range(1, 11):
        rh = 14.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10.5, str(r))
            cx += cw
        ty -= rh

    # Date scoala + Titlu
    y = ty - 18
    c.setFont(font, 9.5)
    c.drawString(30, y, "Școala de conducători auto:")
    c.setFont(font, 10.5)
    c.drawString(155, y, _wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."))
    y -= 15
    c.setFont(font, 9)
    c.drawString(30, y, _wld.sd(values, "Autorizație:   AS 10426   emisă de   ARR   valabilă din   04.11.2024   până la ......................."))

    y -= 26
    c.setFont(font, 12.5)
    c.drawCentredString(w / 2, y, "FIȘA DE ȘCOLARIZARE PENTRU CONDUCEREA AUTOVEHICULELOR")
    y -= 16
    c.setFont(font, 10)
    c.drawCentredString(w / 2, y, f"Nr.  {values.get('nr_unic_arr') or '....................'}  din  {values.get('data_contract') or '..............................'}")

    # CNP & Motivul emiterii
    y -= 24
    c.setFont(font, 10)
    c.drawString(30, y + 3, "CNP")
    cnp_val = values.get("cnp", "")
    draw_boxes(62, y, cnp_val, 13, 14.5, 16)

    has_permis = bool((values.get("permis_serie_nr") or values.get("permis_categorii") or "").strip())
    y -= 16
    c.setFont(font, 9.5)
    c.drawString(30, y, "Motivul emiterii:")
    y -= 15
    draw_check(55, y, not has_permis, "EXAMEN PENTRU OBȚINERE PERMIS", 9.5)
    y -= 15
    draw_check(55, y, has_permis, "EXAMEN PENTRU ADĂUGARE CATEGORII PERMIS", 9.5)
    y -= 15
    draw_check(55, y, False, "EXAMEN PENTRU OBȚINEREA UNUI NOU PERMIS", 9.5)

    # Date personale (scris mai mare si aerisit)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Numele:  {values.get('nume', '')}      prenumele:  {values.get('prenume', '')}      Nume anterior: ...........................")
    y -= 16
    c.drawString(30, y, f"Prenumele părinților:  Tata:  {values.get('prenume_tata', '')}      Mama:  {values.get('prenume_mama', '')}      Cetățenie:  ROMANA")
    y -= 20
    sex_m = cnp_val.startswith(("1", "3", "5", "7"))
    sex_f = cnp_val.startswith(("2", "4", "6", "8"))
    c.drawString(30, y + 2, "Sex:")
    draw_check(58, y, sex_m, "M", 9.5)
    draw_check(88, y, sex_f, "F", 9.5)
    c.drawString(125, y + 2, "Data nașterii:")
    draw_date_boxes(188, y - 1, values.get("data_nasterii", ""))

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Locul nașterii:  Țara  ROMANIA   jud. (sect.)  {values.get('judet_nastere', '')}   localitatea  {values.get('loc_nasterii', '')}")
    y -= 16
    c.drawString(30, y, f"Domiciliu:  {values.get('adresa_completa', '')[:78]}")
    y -= 18
    c.drawString(30, y + 2, f"Act de identitate:  {values.get('tip_act', '')}   seria  {values.get('ci_serie', '')}   nr.  {values.get('ci_nr', '')}")
    y -= 20
    c.drawString(30, y + 2, f"Eliberat de:  {values.get('ci_eliberat_de', '')}   la data de:")
    draw_date_boxes(275, y - 1, values.get("ci_data_eliberare", ""))

    # Permis anterior
    y -= 24
    draw_check(30, y, not has_permis, "Nu am posedat permis de conducere", 9.5)
    y -= 15
    draw_check(30, y, False, "Am posedat permis de conducere categoria .............., care a fost anulat în anul  [   ][   ][   ][   ]", 9.5)
    y -= 15
    draw_check(30, y, has_permis, f"Posed permis de conducere categoria  {values.get('permis_categorii', '..........')}   numărul  {values.get('permis_serie_nr', '....................')}", 9.5)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, f"Eliberat de  {(values.get('permis_eliberat_de') or ('S.P.C.R.P.C.I.V. ' + values.get('judet', 'VÂLCEA').upper() if has_permis else '.................................'))}  la data de:")
    draw_date_boxes(245, y - 1, values.get("permis_data_eliberare", ""))

    y -= 26
    c.setFont(font, 10)
    c.drawRightString(w - 38, y, "Semnătura candidatului  ..............................")

    # Chenar gri jos DRPCIV (pozitionat jos pe pagina)
    box_y = 26
    c.setFillColorRGB(0.86, 0.86, 0.86)
    c.rect(30, box_y, w - 60, 82, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 9)
    c.drawString(36, box_y + 67, "Certific autenticitatea imaginii și corectitudinea datelor:")
    c.drawString(36, box_y + 50, "Lucrător serviciul public comunitar ...................................................... , Semnătura ..............................")
    c.drawString(36, box_y + 30, "Operator introducere date .................................................................. , Semnătura ..............................")
    c.drawString(36, box_y + 10, "Chitanța reprezentând contravaloarea permisului de conducere, cu seria ............... nr. .........................")

    c.showPage()

    # ==================== PAGINA 2 (VERSO - CERTIFICAT DE ABSOLVIRE) ====================
    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(w / 2 - 125, h - 98, 250, 28, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 88, "CERTIFICAT DE ABSOLVIRE")

    c.setFont(font, 10.5)
    cat_txt = values.get("categorie") or ".........."
    c.drawString(52, h - 140, "Se certifică absolvirea cursurilor de pregătire teoretică și practică în vederea susținerii examenului")
    c.drawString(40, h - 158, f"pentru obținerea permisului de conducere categoria   {cat_txt}   organizat de   {_wld.sd(values, "S.C. DOMA IMPORT-EXPORT")}")
    c.drawString(40, h - 176, "S.R.L.   în perioada   ..................................................")
    c.drawString(40, h - 205, "Data eliberării   ...................................")

    # Semnaturi stanga / dreapta (linii punctate libere)
    c.setFont(font, 10)
    _sch_f = values.get("_school_dict") or {}
    _dir_n = (values.get("director_name") or _sch_f.get("director_name") or "").strip()
    _sec_n = (values.get("secretary_name") or _sch_f.get("secretary_name") or "").strip()
    c.drawCentredString(155, h - 246, "Director școală,")
    if _dir_n:
        c.setFont(font, 8.8)
        c.drawCentredString(155, h - 259, _dir_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(155, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(155, h - 280, "(nume, prenume, semnătura și ștampila)")

    c.setFont(font, 10)
    c.drawCentredString(435, h - 246, "Secretar,")
    if _sec_n:
        c.setFont(font, 8.8)
        c.drawCentredString(435, h - 259, _sec_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(435, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(435, h - 280, "(nume, prenume și semnătura)")

    def _get_at(nm, role=""):
        if not nm: return ""
        try:
            import saas_db as _sba
            with _sba.conn() as _ca:
                rows_a = [dict(x) for x in _ca.execute("SELECT categories, car_plate FROM instructors WHERE school_id=? AND lower(name)=lower(?)", (int(values.get("_school_id",1) or 1), nm.strip())).fetchall()]
                for ra in rows_a:
                    cat_s = (ra.get("categories") or "").lower(); cp_s = (ra.get("car_plate") or "").strip()
                    if role == "prof" and ("prof" in cat_s or "apl" in cp_s.lower()): return cp_s
                    if role == "inst" and ("prof" not in cat_s or "aic" in cp_s.lower()): return cp_s
                return (rows_a.get("car_plate") or "").strip() if rows_a else ""
        except Exception: return ""
    _p_nm = (values.get("profesor_legislatie") or "").strip().upper()
    _p_at = (values.get("profesor_atestat") or _get_at(_p_nm, "prof")).strip()
    _i_nm = (values.get("instructor_auto") or "").strip().upper()
    _i_at = (values.get("instructor_atestat") or _get_at(_i_nm, "inst")).strip()
    c.setFont(font, 9)
    c.drawCentredString(135, h - 330, "PROFESOR DE")
    c.drawCentredString(135, h - 343, "LEGISLAȚIE")
    c.drawCentredString(135, h - 356, "RUTIERĂ")
    if _p_nm:
        c.setFont(font, 8.5); c.drawCentredString(135, h - 385, _p_nm)
    if _p_at:
        c.setFont(font, 8.0); c.drawCentredString(135, h - 397, _p_at)
    c.setFont(font, 9); c.drawCentredString(135, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(135, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(135, h - 429, "Nr. atestat/valabil până la data de")

    c.setFont(font, 9)
    c.drawCentredString(295, h - 330, "INSTRUCTOR AUTO DE")
    c.drawCentredString(295, h - 343, "PREGĂTIRE PRACTICĂ")
    if _i_nm:
        c.setFont(font, 8.5); c.drawCentredString(295, h - 385, _i_nm)
    if _i_at:
        c.setFont(font, 8.0); c.drawCentredString(295, h - 397, _i_at)
    c.setFont(font, 9); c.drawCentredString(295, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(295, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(295, h - 429, "Nr. atestat/valabil până la data de")

    # Bloc MEDIC (dreapta mijloc/jos)
    c.setFont(font, 10)
    c.drawCentredString(465, h - 318, "MEDIC")
    c.setFont(font, 9)
    c.drawCentredString(465, h - 333, "APT / INAPT")
    c.setFont(font, 7.5)
    c.drawCentredString(465, h - 346, "PENTRU CONDUCEREA AUTOVEHICULELOR")
    c.drawCentredString(465, h - 357, "DIN")
    c.drawCentredString(465, h - 368, "GRUPA:   I   /   II")
    c.drawCentredString(465, h - 379, "și restricții aplicate (după caz)")
    c.drawCentredString(465, h - 415, "..................................................")
    c.drawCentredString(465, h - 427, "(parafa, ștampila și semnătura)")

    c.setFont(font, 8.5)
    c.drawString(360, h - 490, "Fișa medicală nr. .............. din ...................")
    c.drawString(360, h - 506, "Unitatea medicală ....................................")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_cerere_examinare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Cererea de examinare DRPCIV Valcea (1 pagina A4, identica cu tipizatul oficial)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 12, box_h: float = 13.5):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 9)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 11, 13)
        c.drawString(x + 45, y + 2, "-")
        draw_boxes(x + 50, y, luna, 2, 11, 13)
        c.drawString(x + 73, y + 2, "-")
        draw_boxes(x + 78, y, zi, 2, 11, 13)

    def draw_chk(x: float, y: float, label: str, size: float = 7.8):
        c.rect(x, y, 8.5, 8.5)
        c.setFont(font, size)
        c.drawString(x + 12, y + 1, label)

    c.setFont(font, 8.5)
    c.drawString(30, h - 28, "Instituția Prefectului Județului  VÂLCEA")
    c.drawString(30, h - 39, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 50, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 68, "CERERE")
    c.setFont(font, 7)
    c.drawCentredString(w / 2, h - 79, "(Se completează de reprezentanții instituției prefectului numai în situațiile prevăzute la art. 116 din Ordonanța de urgență")
    c.drawCentredString(w / 2, h - 88, "a Guvernului nr. 195/2002 privind circulația pe drumurile publice, republicată, cu modificările și completările ulterioare.)")

    # Tabelul cu 9 randuri (total = 535 pt, x=30..565)
    ty = h - 98
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]
    hdr_h = 38
    cx = 30
    c.setFont(font, 6.5)

    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 16, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 26, "crt.")
    cx += tcols[0]

    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 22, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 31, "la examen")
    cx += tcols[1]

    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 10, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 19, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 28, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 36, "și verificat dosarul")
    cx += tcols[2]

    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 13, rez_w, 13)
    c.drawCentredString(cx + rez_w / 2, ty - 9.5, "Rezultatul examenului")
    c.rect(cx, ty - hdr_h, tcols[3], 25)
    c.drawCentredString(cx + tcols[3] / 2, ty - 23, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 32, "teoretică")
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 25)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 23, "Semnătura")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 32, "lucrătorului")
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 25, prac_w, 12)
    c.drawCentredString(prac_x + prac_w / 2, ty - 22, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 13)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 34, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 13)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 34, "Traseu")
    cx += rez_w

    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 16, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 26, "obținută")
    cx += tcols[7]

    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 22, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 31, "categoriei")
    cx += tcols[8]

    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 16, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 26, "examinatorului")

    ty -= hdr_h
    c.setFont(font, 7)
    for r in range(1, 10):
        rh = 13.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10, str(r))
            cx += cw
        ty -= rh

        bold_font = "Helvetica-Bold"
    for bp in [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"]:
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBold", bp))
                bold_font = "DocBold"
                break
            except Exception:
                pass

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 9.8):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = ty - 28
    c.setFont(bold_font, 10.5)
    c.drawCentredString(w / 2, y, "Domnule şef de serviciu,")

    y -= 26
    draw_mixed(42, y, [
        ("Subsemnatul/Subsemnata  ", False),
        (f"{values.get('nume', '')} {values.get('prenume', '')}", True),
        (",  cu domiciliul/reședința/adresa:", False),
    ])
    y -= 17
    c.setFont(bold_font, 9.8)
    c.drawString(30, y, f"{values.get('adresa_completa', '')[:82]}")
    y -= 18
    draw_mixed(30, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        ("  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  eliberat de  ", False),
        (f"{values.get('ci_eliberat_de', '')}", True),
    ])
    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, "la data de:")
    draw_date_boxes(85, y - 1, values.get("ci_data_eliberare", ""))
    c.drawString(196, y + 2, "valabil până la:")
    draw_date_boxes(265, y - 1, values.get("ci_data_expirare", ""))
    c.drawString(375, y + 2, "CNP")
    draw_boxes(400, y - 1, values.get("cnp", ""), 13, 12.5, 13.5)

    y -= 22
    cat_txt = values.get("categorie") or ".............."
    draw_mixed(30, y, [
        ("solicit prezentarea la examenul pentru obținerea permisului de conducere categoria   ", False),
        (f"{cat_txt}", True),
        (" .", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Menționez că pregătirea necesară susținerii acestui examen am efectuat-o în cadrul Școlii de conducători auto")
    y -= 17
    draw_mixed(30, y, [
        (_wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."), True),
        (f"   cu instructorul auto {values.get('instructor_auto') or '........................................................................'}", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Anexez dosarul de examinare.")
    y -= 16
    draw_chk(30, y, "[  ] Solicit / [  ] Nu solicit editarea permisului de conducere.", 8.8)
    y -= 16
    draw_chk(30, y, "Solicit examinarea teoretică în limba:  [  ] engleză   [  ] franceză   [  ] germană   [  ] maghiară", 8.8)
    y -= 18
    c.setFont(font, 9)
    c.drawString(42, y, "Declar pe propria răspundere, sub sancțiunea prevăzută de art. 326 din Codul penal, că:")
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit cel puțin 185 de zile într-un an calendaristic la adresa sus-menționată din România;", 8.3)
    y -= 15
    draw_chk(30, y, "revin periodic la adresa sus-menționată din România datorită unor legături personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit la adresa sus-menționată din România datorită legăturilor personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "mă aflu la studii în România de cel puțin 6 luni și locuiesc la adresa sus-menționată.", 8.3)

    c.setFont(font, 10)
    c.drawString(45, 82, "DATA  ...................................")
    c.drawRightString(w - 45, 82, "Semnătura  ...................................")

    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(30, 22, w - 60, 44, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 6.8)
    c.drawString(35, 55, "NOTĂ DE INFORMARE: Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor din cadrul Instituției Prefectului Județului VÂLCEA,")
    c.drawString(35, 45, "prelucrează datele cu caracter personal furnizate de dumneavoastră prin mijloace automatizate în scopul eliberării permisului de conducere,")
    c.drawString(35, 35, "în conformitate cu prevederile Regulamentului (UE) 2016/679 (GDPR). Informațiile înregistrate sunt destinate utilizării de către operator.")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_formular_cazier_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Formularul privind consimtamantul/depunerea certificatului de cazier judiciar (1 pagina A4)."""
    font = _register_font()
    bold_font = "Helvetica-Bold"
    for bp in (str(BASE_DIR / "arialbd.ttf"), r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"):
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBoldCaz", bp))
                bold_font = "DocBoldCaz"
                break
            except Exception:
                pass

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 10.2):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = h - 75
    c.setFont(bold_font, 13)
    c.drawCentredString(w / 2, y, "FORMULAR")
    y -= 18
    c.setFont(bold_font, 10.8)
    c.drawCentredString(w / 2, y, "privind exprimarea consimțământului/depunerea personală a certificatului de cazier")
    y -= 15
    c.drawCentredString(w / 2, y, "judiciar")

    y -= 38
    parts = re.findall(r"\d+", values.get("data_nasterii", ""))
    zi, luna, an = ("........", "........", "........")
    if len(parts) == 3:
        p0, p1, p2 = parts
        if len(p0) == 4:
            an, luna, zi = p0, p1.zfill(2), p2.zfill(2)
        else:
            zi, luna, an = p0.zfill(2), p1.zfill(2), p2

    draw_mixed(52, y, [
        ("Subsemnatul(a) numele de familie  ", False),
        (f"{values.get('nume', '....................')}", True),
        (",  prenumele  ", False),
        (f"{values.get('prenume', '....................')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("numele anterior  .......................,  fiul/fiica lui  ", False),
        (f"{values.get('prenume_tata', '................')}", True),
        ("  și  ", False),
        (f"{values.get('prenume_mama', '................')}", True),
        (",  născut(ă) în anul  ", False),
        (f"{an}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("luna  ", False),
        (f"{luna}", True),
        (",  ziua  ", False),
        (f"{zi}", True),
        (",  în  ", False),
        (f"{values.get('loc_nasterii', '....................')}", True),
        (",  județul (sectorul)  ", False),
        (f"{values.get('judet_nastere', '............')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("cu domiciliul în  ", False),
        (f"{values.get('adresa_completa', '')[:74]}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        (",  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  CNP  ", False),
        (f"{values.get('cnp', '')}", True),
    ])

    y -= 36
    c.rect(36, y - 2, 11, 11)
    c.setFont(font, 10)
    c.drawString(54, y, "Sunt de acord ca S.P.C.R.P.C.I.V. să îmi prelucreze datele pentru obținerea informațiilor din")
    y -= 15
    c.drawString(36, y, "cazierul judiciar necesare la dosarul de examinare pentru obținerea permisului de conducere.")
    y -= 15
    c.drawString(36, y, "Declar pe propria răspundere că nu am avut și nici nu am folosit alte nume și date de identificare")
    y -= 15
    c.drawString(36, y, "în afară de cele înscrise în prezenta cerere și îmi exprim acordul pentru prelucrarea datelor cu")
    y -= 15
    c.drawString(36, y, "caracter personal.")

    y -= 30
    c.rect(36, y - 2, 11, 11)
    c.drawString(54, y, "Depun personal certificatul de cazier judiciar necesar la dosarul de examinare pentru")
    y -= 15
    c.drawString(36, y, "obținerea permisului de conducere.")

    y -= 36
    c.setFont(font, 9.5)
    gdpr_lines = [
        "S.P.C.R.P.C.I.V. din cadrul Instituției Prefectului județul Vâlcea, înregistrat la Autoritatea Națională",
        "de Supraveghere a Prelucrării Datelor cu Caracter Personal cu nr. 4502, prelucrează datele cu caracter",
        "personal prin mijloace automatizate, cu privire la cazierul judiciar în scopul examinării pentru permisul",
        "de conducere. Informațiile înregistrate sunt destinate utilizării de către operator și sunt comunicate",
        "numai destinatarilor legali.",
        "Conform Regulamentului U.E. 679/2016 privind protecția persoanelor fizice în ceea ce privește",
        "prelucrarea datelor cu caracter personal și privind libera circulație a acestor date, beneficiați de dreptul",
        "de acces, de intervenție asupra datelor și de dreptul de a nu fi supus unei decizii individuale.",
    ]
    for gl in gdpr_lines:
        c.drawString(36, y, gl)
        y -= 15

    y -= 42
    c.setFont(font, 10.5)
    c.drawString(45, y, "Data  ...................................")
    c.drawRightString(w - 45, y, "Semnătura  ...................................")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_full_dosar(values: dict[str, str], orig_docs: list = None) -> tuple[Path, bytes]:

    """Genereaza toate cele 6 documente in folderul elevului de pe Desktop si returneaza si o arhiva ZIP."""
    _sid_a = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdba
    _sch_a = values.get("_school_dict") or _sdba.get_school(_sid_a)
    values = {k: (str(v).strip() if k == "email" else str(v).strip().upper()) for k, v in values.items() if not isinstance(v, dict)}
    values["_school_id"] = _sid_a; values["_school_dict"] = _sch_a
    DOSARE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{values.get('nume', 'ELEV')}_{values.get('prenume', '')}".strip()).strip("_")
    cnp = re.sub(r"\D+", "", values.get("cnp", ""))
    folder_name = f"{safe_name}_{cnp}" if cnp else safe_name
    sid_w = str(values.get("_school_id", 1))
    base_s = DOSARE_DIR if sid_w == "1" else (DOSARE_DIR / f"scoala_{sid_w}")
    elev_dir = base_s / folder_name
    elev_dir.mkdir(parents=True, exist_ok=True)

    docs_to_create = [
        ("1_Contract_scolarizare.docx", SABLON_DIR / "1_Contract_scolarizare.docx"),
        ("2_Cerere_inscriere.docx", SABLON_DIR / "2_Cerere_inscriere.docx"),
    ]

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for out_name, tpl_path in docs_to_create:
            import white_label_docs as _wld
            doc_bytes = _wld.brand_docx(render_docx(tpl_path, values), values.get("_school_dict"), values)
            (elev_dir / out_name).write_bytes(doc_bytes)
            zf.writestr(out_name, doc_bytes)

        caiet_bytes = generate_caiet_brosura_pdf(values)
        (elev_dir / "3_Caiet_cursant_brosura.pdf").write_bytes(caiet_bytes)
        (elev_dir / "date_elev.json").write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        zf.writestr("3_Caiet_cursant_brosura.pdf", caiet_bytes)

        fisa_bytes = generate_fisa_scolarizare_pdf(values)
        (elev_dir / "4_Fisa_scolarizare.pdf").write_bytes(fisa_bytes)
        zf.writestr("4_Fisa_scolarizare.pdf", fisa_bytes)

        cerere_ex_bytes = generate_cerere_examinare_pdf(values)
        (elev_dir / "5_Cerere_examinare_DRPCIV.pdf").write_bytes(cerere_ex_bytes)
        zf.writestr("5_Cerere_examinare_DRPCIV.pdf", cerere_ex_bytes)

        cazier_bytes = generate_formular_cazier_pdf(values)
        (elev_dir / "6_Formular_cazier_GDPR.pdf").write_bytes(cazier_bytes)
        zf.writestr("6_Formular_cazier_GDPR.pdf", cazier_bytes)
        for fn, fb in (orig_docs or []):
            zf.writestr(f"Acte_Originale/{fn}", fb)

    return elev_dir, zip_buf.getvalue()

def generate_only_caiet_pdf(values: dict, target_folder: str = "") -> tuple:
    _sid_c = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdbc
    _sch_c = values.get("_school_dict") or _sdbc.get_school(_sid_c)
    values["_school_id"] = _sid_c; values["_school_dict"] = _sch_c
    if target_folder:
        sid_w = str(values.get("_school_id", 1))
        base_s = (Path.home() / "Desktop" / "Dosare_Elevi") if sid_w == "1" else (Path.home() / "Desktop" / "Dosare_Elevi" / f"scoala_{sid_w}")
        out_dir = base_s / target_folder
        saved = {}
        if (out_dir / "date_elev.json").exists(): saved = json.loads((out_dir / "date_elev.json").read_text(encoding="utf-8"))
        elif "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc:
                _sr = _cc.execute("SELECT raw_json FROM students WHERE id=? AND school_id=?", (_stid, _sid_c)).fetchone()
                if _sr and _sr["raw_json"]: saved = json.loads(_sr["raw_json"])
        if saved:
            saved.update({k: v for k, v in values.items() if v})
            values = saved
        if "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc: _cc.execute("UPDATE students SET nr_registru=?, data_contract=?, nr_unic_arr=?, serie_grupa=?, raw_json=? WHERE id=? AND school_id=?", (values.get("nr_registru",""), values.get("data_contract",""), values.get("nr_unic_arr",""), values.get("serie_grupa",""), json.dumps({k:v for k,v in values.items() if not isinstance(v,dict)}, ensure_ascii=False), _stid, _sid_c))
    else:
        parts_n = [values.get("nume","").strip(), values.get("prenume","").strip(), values.get("cnp","").strip()]; safe_name = re.sub(r"[A-Za-z0-9_-]+", "_", "_".join([x for x in parts_n if x])).strip("_") or "Elev"
        out_dir = Path.home() / "Desktop" / "Dosare_Elevi" / safe_name
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "3_Caiet_cursant_brosura.pdf"
    pdf_bytes = generate_caiet_brosura_pdf(values)
    pdf_path.write_bytes(pdf_bytes)
    return pdf_path, pdf_bytes        # ==================== FOAIA 1 - VERSO (Orar stanga | Fisa examen dreapta) ====================
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10)
    c.setFont(bold_font, 9.5); c.drawCentredString(half_w / 2, h - 26, "ORARUL pentru pregatirea teoretica")
    ocols = (53, 40, 40, 40, 40, 40, 40, 40, 40); oy = h - 36
    c.setFont(bold_font, 6); c.rect(24, oy - 36, 53, 36); c.drawCentredString(50.5, oy - 21, "Zilele")
    c.rect(77, oy - 11, 320, 11); c.drawCentredString(237, oy - 8.5, "Disciplina")
    for di, dname in enumerate(("Legislatie rutiera", "Conducere prev.", "Prim ajutor", "Control si intret.")):
        dx = 77 + di * 80; c.rect(dx, oy - 24, 80, 13); c.drawCentredString(dx + 40, oy - 20, dname); c.setFont(font, 5.5)
        c.rect(dx, oy - 36, 40, 12); c.drawCentredString(dx + 20, oy - 32.5, "de la ora"); c.rect(dx + 40, oy - 36, 40, 12); c.drawCentredString(dx + 60, oy - 32.5, "la ora"); c.setFont(bold_font, 6)
    oy -= 36
    or_s = json.loads(values.get("orar_saptamanal_json", "") or "{}") if values.get("orar_saptamanal_json") else {}
    dk = ("leg", "prev", "prim", "ctrl")
    for zi_n in ("Luni", "Marti", "Miercuri", "Joi", "Vineri", "Sambata", "Duminica"):
        cx = 24; zd = or_s.get(zi_n) or or_s.get(zi_n.replace("Marti","Marți").replace("Sambata","Sâmbătă").replace("Duminica","Duminică"), {})
        for ci, cw in enumerate(ocols):
            c.rect(cx, oy - 17, cw, 17)
            if ci == 0: c.setFont(font, 7); c.drawString(cx + 4, oy - 11.5, zi_n)
            else:
                vo = zd.get(dk[(ci-1)//2], {}).get("la" if (ci-1)%2==1 else "de", "")
                if vo: c.setFont(bold_font, 6.2); c.drawCentredString(cx + cw/2, oy - 11.5, str(vo))
            cx += cw
        oy -= 17
    ey2 = oy - 30; nume_complet = f"{values.get('nume','')} {values.get('prenume','')}".strip() or "........................................"
    c.setFont(bold_font, 9); c.drawCentredString(half_w / 2, ey2, "EVALUARE FINALA LA PREGATIREA TEORETICA SI PRACTICA")
    c.rect(24, 42, 373, ey2 - 50); c.setFont(bold_font, 8); c.drawString(26, ey2 - 26, "Examenul teoretic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(26, ey2 - 42, f"D-ul(na) {nume_complet} a absolvit pregatirea teoretica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(26, ey2 - 74, "Examenul practic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(26, ey2 - 90, f"D-ul(na) {nume_complet} a absolvit pregatirea practica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(34, 96, "Director, ............................ L.S."); c.drawString(225, 96, "Manager, ............................")
    ox = half_w; c.setFont(font, 8.5); c.drawCentredString(ox + half_w / 2, h - 24, "FISA EXAMEN PRACTIC SUSTINUT IN CADRUL SCOLII")
    ey = h - 36; c.setFont(bold_font, 6); c.rect(ox + 18, ey - 16, 315, 16); c.drawCentredString(ox + 175, ey - 11, "PENALIZAREA GRESELILOR COMISE DE CANDIDAT"); c.rect(ox + 333, ey - 16, 68, 16); c.drawCentredString(ox + 368, ey - 11, "Puncte"); ey -= 16
    for gt, gp in (("I. PREGATIREA SI VERIFICAREA TEHNICA", ""), (" - neverificarea oglinzilor, centurii, pozitiei", "3 / 5"), ("II. MANEVRAREA SI POZITIA IN MERS", ""), (" - manevrarea incorecta schimbator / directie", "5 / 6"), (" - oprirea motorului / mersul inapoi", "5 / 6"), ("III. SCHIMBAREA DIRECTIEI SI VIRAJELOR", ""), (" - neasigurarea / nesemnalizarea", "6 / 9"), ("IV. CIRCULATIA IN INTERSECTII", ""), (" - neincadrarea / nepastrarea distantei", "6 / 9"), ("V. DEPASIREA / PRIORITATEA / SEMNALIZAREA", ""), (" - depasirea neregulamentara / neacordare prioritate", "21"), (" - nerespectarea indicatoarelor si semafoarelor", "21"), ("VI. VITEZA / TIMP NEFAVORABIL", ""), (" - neadaptarea vitezei / depasirea vitezei", "9 / 21"), ("VII. SITUATII CALIFICATIV RESPINS", ""), (" - interventia examinatorului / pericol iminent", "21"), (" - accident sau nerespectare trecere C.F.", "21")):
        c.setFont(bold_font if not gp else font, 5.7); c.rect(ox + 18, ey - 15.5, 315, 15.5); c.drawString(ox + 22, ey - 11, gt); c.rect(ox + 333, ey - 15.5, 70, 15.5); c.drawCentredString(ox + 368, ey - 11, gp); ey -= 15.5
    c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "10"); ox = half_w
    c.rect(ox + 24, h - 165, half_w - 48, 140); c.setFont(bold_font, 9.5); c.drawString(ox + 32, h - 42, _wld.sd(values, "Scoala de conducatori auto: S.C. DOMA IMPORT-EXPORT S.R.L."))
    c.setFont(font, 8.2); c.drawString(ox + 32, h - 58, _wld.sd(values, "Autorizatia: seria AS, nr. 10426 / 04.11.2024")); c.drawString(ox + 32, h - 73, _wld.sd(values, "Adresa: Ramnicu Valcea, Str. Ferdinand nr. 62, Jud. Valcea")); c.drawString(ox + 32, h - 88, _wld.sd(values, "Telefon: 0350 407 582  /  E-mail: domaimportexport2007@yahoo.com"))
    c.setFont(font, 8.5); c.drawCentredString(ox + half_w / 2, h - 118, "DIRECTOR,"); c.drawCentredString(ox + half_w / 2, h - 133, ((values.get("_school_dict") or {}).get("director_name") or "").upper()); c.setFont(font, 8); c.drawCentredString(ox + half_w / 2, h - 148, "Semnatura ..............................   L.S.")
    c.rect(ox + 24, h - 415, half_w - 48, 236); c.setFont(bold_font, 10); c.drawString(ox + 32, h - 196, "Cursant:"); cy = h - 222
    for lbl, val in (("Numele:", values.get("nume", "")), ("Prenumele:", values.get("prenume", "")), ("C.N.P.:", values.get("cnp", "")), ("Adresa:", values.get("adresa_completa", "")[:58]), ("Telefon:", values.get("telefon", "")), ("Categoria:", values.get("categorie", ""))):
        c.setFont(font, 8.8); c.drawString(ox + 32, cy, lbl); c.setFont(bold_font, 9.5); c.drawString(ox + 100, cy, val if val else "................................................."); cy -= 31
    c.rect(ox + 24, 32, half_w - 48, 136); c.setFont(bold_font, 9); c.drawString(ox + 32, 148, "Alte informatii:"); c.setFont(font, 8.2)
    c.drawString(ox + 32, 122, "Nr. din registrul de evidenta a cursantilor: " + (values.get("nr_unic_arr") or "......................................"))
    c.drawString(ox + 32, 92, "Nr. si data incheierii contractului de scolarizare: " + (f"{values.get('nr_registru','')} / {values.get('data_contract','')}".strip(" /") or "............................"))
    c.drawString(ox + 32, 62, "Seria: ............................   Grupa: " + (values.get("serie_grupa") or "............................"))
    c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_teorie_page(0, "4"); draw_practica_page(half_w, "9"); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_teorie_page(0, "5"); draw_practica_page(half_w, "8"); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "6"); draw_practica_page(half_w, "7"); c.showPage()
    c.save(); return buf.getvalue()

def generate_fisa_scolarizare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Fisa de Scolarizare tipizata oficial DRPCIV (2 pagini A4 fata-verso)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4  # 595.27 x 841.89 pt

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 13.5, box_h: float = 15):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 10)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3.5, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 13.5, 15)
        c.drawString(x + 56, y + 3, "-")
        draw_boxes(x + 62, y, luna, 2, 13.5, 15)
        c.drawString(x + 91, y + 3, "-")
        draw_boxes(x + 97, y, zi, 2, 13.5, 15)
        c.setFont(font, 6.5)
        c.drawCentredString(x + 27, y - 7.5, "Anul")
        c.drawCentredString(x + 75, y - 7.5, "luna")
        c.drawCentredString(x + 110, y - 7.5, "ziua")

    def draw_check(x: float, y: float, checked: bool, label: str, size: float = 9.5):
        c.rect(x, y, 10.5, 10.5)
        if checked:
            c.setFont(font, 9.5)
            c.drawCentredString(x + 5.2, y + 1.5, "X")
        c.setFont(font, size)
        c.drawString(x + 15, y + 1.5, label)

    # ==================== PAGINA 1 (FATA) ====================
    c.setFont(font, 9)
    c.drawString(30, h - 30, "Instituția Prefectului județului ..............................")
    c.drawString(30, h - 42, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 54, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    # Tabelul cu 10 randuri (cu celule unite corect in antet)
    ty = h - 66
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]  # total = 535 pt (de la x=30 la x=565)
    hdr_h = 42
    cx = 30
    # Desenam antetul cu celule unite exact ca in original
    c.setFont(font, 6.8)
    # 0: Nr. crt.
    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 18, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 28, "crt.")
    cx += tcols[0]

    # 1: Data programarii
    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 24, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 34, "la examen")
    cx += tcols[1]

    # 2: Gradul profesional...
    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 11, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 20, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 29, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 38, "și verificat dosarul")
    cx += tcols[2]

    # 3..6: Rezultatul examenului (latime = 44+48+42+42 = 176)
    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 14, rez_w, 14)
    c.drawCentredString(cx + rez_w / 2, ty - 10, "Rezultatul examenului")
    # 3: Proba teoretica
    c.rect(cx, ty - hdr_h, tcols[3], 28)
    c.drawCentredString(cx + tcols[3] / 2, ty - 25, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 35, "teoretică")
    # 4: Semnatura lucrator
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 28)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 25, "Semnătură")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 35, "lucrător")
    # 5..6: Proba practica -> Poligon / Traseu
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 28, prac_w, 14)
    c.drawCentredString(prac_x + prac_w / 2, ty - 24, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 14)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 38, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 14)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 38, "Traseu")
    cx += rez_w

    # 7: Categoria obtinuta
    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 18, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 28, "obținută")
    cx += tcols[7]

    # 8: Data obtinerii categoriei
    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 24, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 34, "categoriei")
    cx += tcols[8]

    # 9: Semnatura examinator
    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 18, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 28, "examinator")

    ty -= hdr_h
    c.setFont(font, 7.5)
    for r in range(1, 11):
        rh = 14.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10.5, str(r))
            cx += cw
        ty -= rh

    # Date scoala + Titlu
    y = ty - 18
    c.setFont(font, 9.5)
    c.drawString(30, y, "Școala de conducători auto:")
    c.setFont(font, 10.5)
    c.drawString(155, y, _wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."))
    y -= 15
    c.setFont(font, 9)
    c.drawString(30, y, _wld.sd(values, "Autorizație:   AS 10426   emisă de   ARR   valabilă din   04.11.2024   până la ......................."))

    y -= 26
    c.setFont(font, 12.5)
    c.drawCentredString(w / 2, y, "FIȘA DE ȘCOLARIZARE PENTRU CONDUCEREA AUTOVEHICULELOR")
    y -= 16
    c.setFont(font, 10)
    c.drawCentredString(w / 2, y, f"Nr.  {values.get('nr_unic_arr') or '....................'}  din  {values.get('data_contract') or '..............................'}")

    # CNP & Motivul emiterii
    y -= 24
    c.setFont(font, 10)
    c.drawString(30, y + 3, "CNP")
    cnp_val = values.get("cnp", "")
    draw_boxes(62, y, cnp_val, 13, 14.5, 16)

    has_permis = bool((values.get("permis_serie_nr") or values.get("permis_categorii") or "").strip())
    y -= 16
    c.setFont(font, 9.5)
    c.drawString(30, y, "Motivul emiterii:")
    y -= 15
    draw_check(55, y, not has_permis, "EXAMEN PENTRU OBȚINERE PERMIS", 9.5)
    y -= 15
    draw_check(55, y, has_permis, "EXAMEN PENTRU ADĂUGARE CATEGORII PERMIS", 9.5)
    y -= 15
    draw_check(55, y, False, "EXAMEN PENTRU OBȚINEREA UNUI NOU PERMIS", 9.5)

    # Date personale (scris mai mare si aerisit)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Numele:  {values.get('nume', '')}      prenumele:  {values.get('prenume', '')}      Nume anterior: ...........................")
    y -= 16
    c.drawString(30, y, f"Prenumele părinților:  Tata:  {values.get('prenume_tata', '')}      Mama:  {values.get('prenume_mama', '')}      Cetățenie:  ROMANA")
    y -= 20
    sex_m = cnp_val.startswith(("1", "3", "5", "7"))
    sex_f = cnp_val.startswith(("2", "4", "6", "8"))
    c.drawString(30, y + 2, "Sex:")
    draw_check(58, y, sex_m, "M", 9.5)
    draw_check(88, y, sex_f, "F", 9.5)
    c.drawString(125, y + 2, "Data nașterii:")
    draw_date_boxes(188, y - 1, values.get("data_nasterii", ""))

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Locul nașterii:  Țara  ROMANIA   jud. (sect.)  {values.get('judet_nastere', '')}   localitatea  {values.get('loc_nasterii', '')}")
    y -= 16
    c.drawString(30, y, f"Domiciliu:  {values.get('adresa_completa', '')[:78]}")
    y -= 18
    c.drawString(30, y + 2, f"Act de identitate:  {values.get('tip_act', '')}   seria  {values.get('ci_serie', '')}   nr.  {values.get('ci_nr', '')}")
    y -= 20
    c.drawString(30, y + 2, f"Eliberat de:  {values.get('ci_eliberat_de', '')}   la data de:")
    draw_date_boxes(275, y - 1, values.get("ci_data_eliberare", ""))

    # Permis anterior
    y -= 24
    draw_check(30, y, not has_permis, "Nu am posedat permis de conducere", 9.5)
    y -= 15
    draw_check(30, y, False, "Am posedat permis de conducere categoria .............., care a fost anulat în anul  [   ][   ][   ][   ]", 9.5)
    y -= 15
    draw_check(30, y, has_permis, f"Posed permis de conducere categoria  {values.get('permis_categorii', '..........')}   numărul  {values.get('permis_serie_nr', '....................')}", 9.5)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, f"Eliberat de  {(values.get('permis_eliberat_de') or ('S.P.C.R.P.C.I.V. ' + values.get('judet', 'VÂLCEA').upper() if has_permis else '.................................'))}  la data de:")
    draw_date_boxes(245, y - 1, values.get("permis_data_eliberare", ""))

    y -= 26
    c.setFont(font, 10)
    c.drawRightString(w - 38, y, "Semnătura candidatului  ..............................")

    # Chenar gri jos DRPCIV (pozitionat jos pe pagina)
    box_y = 26
    c.setFillColorRGB(0.86, 0.86, 0.86)
    c.rect(30, box_y, w - 60, 82, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 9)
    c.drawString(36, box_y + 67, "Certific autenticitatea imaginii și corectitudinea datelor:")
    c.drawString(36, box_y + 50, "Lucrător serviciul public comunitar ...................................................... , Semnătura ..............................")
    c.drawString(36, box_y + 30, "Operator introducere date .................................................................. , Semnătura ..............................")
    c.drawString(36, box_y + 10, "Chitanța reprezentând contravaloarea permisului de conducere, cu seria ............... nr. .........................")

    c.showPage()

    # ==================== PAGINA 2 (VERSO - CERTIFICAT DE ABSOLVIRE) ====================
    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(w / 2 - 125, h - 98, 250, 28, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 88, "CERTIFICAT DE ABSOLVIRE")

    c.setFont(font, 10.5)
    cat_txt = values.get("categorie") or ".........."
    c.drawString(52, h - 140, "Se certifică absolvirea cursurilor de pregătire teoretică și practică în vederea susținerii examenului")
    c.drawString(40, h - 158, f"pentru obținerea permisului de conducere categoria   {cat_txt}   organizat de   {_wld.sd(values, "S.C. DOMA IMPORT-EXPORT")}")
    c.drawString(40, h - 176, "S.R.L.   în perioada   ..................................................")
    c.drawString(40, h - 205, "Data eliberării   ...................................")

    # Semnaturi stanga / dreapta (linii punctate libere)
    c.setFont(font, 10)
    _sch_f = values.get("_school_dict") or {}
    _dir_n = (values.get("director_name") or _sch_f.get("director_name") or "").strip()
    _sec_n = (values.get("secretary_name") or _sch_f.get("secretary_name") or "").strip()
    c.drawCentredString(155, h - 246, "Director școală,")
    if _dir_n:
        c.setFont(font, 8.8)
        c.drawCentredString(155, h - 259, _dir_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(155, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(155, h - 280, "(nume, prenume, semnătura și ștampila)")

    c.setFont(font, 10)
    c.drawCentredString(435, h - 246, "Secretar,")
    if _sec_n:
        c.setFont(font, 8.8)
        c.drawCentredString(435, h - 259, _sec_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(435, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(435, h - 280, "(nume, prenume și semnătura)")

    def _get_at(nm, role=""):
        if not nm: return ""
        try:
            import saas_db as _sba
            with _sba.conn() as _ca:
                rows_a = [dict(x) for x in _ca.execute("SELECT categories, car_plate FROM instructors WHERE school_id=? AND lower(name)=lower(?)", (int(values.get("_school_id",1) or 1), nm.strip())).fetchall()]
                for ra in rows_a:
                    cat_s = (ra.get("categories") or "").lower(); cp_s = (ra.get("car_plate") or "").strip()
                    if role == "prof" and ("prof" in cat_s or "apl" in cp_s.lower()): return cp_s
                    if role == "inst" and ("prof" not in cat_s or "aic" in cp_s.lower()): return cp_s
                return (rows_a.get("car_plate") or "").strip() if rows_a else ""
        except Exception: return ""
    _p_nm = (values.get("profesor_legislatie") or "").strip().upper()
    _p_at = (values.get("profesor_atestat") or _get_at(_p_nm, "prof")).strip()
    _i_nm = (values.get("instructor_auto") or "").strip().upper()
    _i_at = (values.get("instructor_atestat") or _get_at(_i_nm, "inst")).strip()
    c.setFont(font, 9)
    c.drawCentredString(135, h - 330, "PROFESOR DE")
    c.drawCentredString(135, h - 343, "LEGISLAȚIE")
    c.drawCentredString(135, h - 356, "RUTIERĂ")
    if _p_nm:
        c.setFont(font, 8.5); c.drawCentredString(135, h - 385, _p_nm)
    if _p_at:
        c.setFont(font, 8.0); c.drawCentredString(135, h - 397, _p_at)
    c.setFont(font, 9); c.drawCentredString(135, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(135, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(135, h - 429, "Nr. atestat/valabil până la data de")

    c.setFont(font, 9)
    c.drawCentredString(295, h - 330, "INSTRUCTOR AUTO DE")
    c.drawCentredString(295, h - 343, "PREGĂTIRE PRACTICĂ")
    if _i_nm:
        c.setFont(font, 8.5); c.drawCentredString(295, h - 385, _i_nm)
    if _i_at:
        c.setFont(font, 8.0); c.drawCentredString(295, h - 397, _i_at)
    c.setFont(font, 9); c.drawCentredString(295, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(295, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(295, h - 429, "Nr. atestat/valabil până la data de")

    # Bloc MEDIC (dreapta mijloc/jos)
    c.setFont(font, 10)
    c.drawCentredString(465, h - 318, "MEDIC")
    c.setFont(font, 9)
    c.drawCentredString(465, h - 333, "APT / INAPT")
    c.setFont(font, 7.5)
    c.drawCentredString(465, h - 346, "PENTRU CONDUCEREA AUTOVEHICULELOR")
    c.drawCentredString(465, h - 357, "DIN")
    c.drawCentredString(465, h - 368, "GRUPA:   I   /   II")
    c.drawCentredString(465, h - 379, "și restricții aplicate (după caz)")
    c.drawCentredString(465, h - 415, "..................................................")
    c.drawCentredString(465, h - 427, "(parafa, ștampila și semnătura)")

    c.setFont(font, 8.5)
    c.drawString(360, h - 490, "Fișa medicală nr. .............. din ...................")
    c.drawString(360, h - 506, "Unitatea medicală ....................................")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_cerere_examinare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Cererea de examinare DRPCIV Valcea (1 pagina A4, identica cu tipizatul oficial)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 12, box_h: float = 13.5):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 9)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 11, 13)
        c.drawString(x + 45, y + 2, "-")
        draw_boxes(x + 50, y, luna, 2, 11, 13)
        c.drawString(x + 73, y + 2, "-")
        draw_boxes(x + 78, y, zi, 2, 11, 13)

    def draw_chk(x: float, y: float, label: str, size: float = 7.8):
        c.rect(x, y, 8.5, 8.5)
        c.setFont(font, size)
        c.drawString(x + 12, y + 1, label)

    c.setFont(font, 8.5)
    c.drawString(30, h - 28, "Instituția Prefectului Județului  VÂLCEA")
    c.drawString(30, h - 39, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 50, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 68, "CERERE")
    c.setFont(font, 7)
    c.drawCentredString(w / 2, h - 79, "(Se completează de reprezentanții instituției prefectului numai în situațiile prevăzute la art. 116 din Ordonanța de urgență")
    c.drawCentredString(w / 2, h - 88, "a Guvernului nr. 195/2002 privind circulația pe drumurile publice, republicată, cu modificările și completările ulterioare.)")

    # Tabelul cu 9 randuri (total = 535 pt, x=30..565)
    ty = h - 98
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]
    hdr_h = 38
    cx = 30
    c.setFont(font, 6.5)

    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 16, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 26, "crt.")
    cx += tcols[0]

    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 22, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 31, "la examen")
    cx += tcols[1]

    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 10, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 19, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 28, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 36, "și verificat dosarul")
    cx += tcols[2]

    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 13, rez_w, 13)
    c.drawCentredString(cx + rez_w / 2, ty - 9.5, "Rezultatul examenului")
    c.rect(cx, ty - hdr_h, tcols[3], 25)
    c.drawCentredString(cx + tcols[3] / 2, ty - 23, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 32, "teoretică")
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 25)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 23, "Semnătura")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 32, "lucrătorului")
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 25, prac_w, 12)
    c.drawCentredString(prac_x + prac_w / 2, ty - 22, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 13)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 34, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 13)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 34, "Traseu")
    cx += rez_w

    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 16, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 26, "obținută")
    cx += tcols[7]

    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 22, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 31, "categoriei")
    cx += tcols[8]

    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 16, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 26, "examinatorului")

    ty -= hdr_h
    c.setFont(font, 7)
    for r in range(1, 10):
        rh = 13.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10, str(r))
            cx += cw
        ty -= rh

        bold_font = "Helvetica-Bold"
    for bp in [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"]:
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBold", bp))
                bold_font = "DocBold"
                break
            except Exception:
                pass

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 9.8):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = ty - 28
    c.setFont(bold_font, 10.5)
    c.drawCentredString(w / 2, y, "Domnule şef de serviciu,")

    y -= 26
    draw_mixed(42, y, [
        ("Subsemnatul/Subsemnata  ", False),
        (f"{values.get('nume', '')} {values.get('prenume', '')}", True),
        (",  cu domiciliul/reședința/adresa:", False),
    ])
    y -= 17
    c.setFont(bold_font, 9.8)
    c.drawString(30, y, f"{values.get('adresa_completa', '')[:82]}")
    y -= 18
    draw_mixed(30, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        ("  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  eliberat de  ", False),
        (f"{values.get('ci_eliberat_de', '')}", True),
    ])
    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, "la data de:")
    draw_date_boxes(85, y - 1, values.get("ci_data_eliberare", ""))
    c.drawString(196, y + 2, "valabil până la:")
    draw_date_boxes(265, y - 1, values.get("ci_data_expirare", ""))
    c.drawString(375, y + 2, "CNP")
    draw_boxes(400, y - 1, values.get("cnp", ""), 13, 12.5, 13.5)

    y -= 22
    cat_txt = values.get("categorie") or ".............."
    draw_mixed(30, y, [
        ("solicit prezentarea la examenul pentru obținerea permisului de conducere categoria   ", False),
        (f"{cat_txt}", True),
        (" .", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Menționez că pregătirea necesară susținerii acestui examen am efectuat-o în cadrul Școlii de conducători auto")
    y -= 17
    draw_mixed(30, y, [
        (_wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."), True),
        (f"   cu instructorul auto {values.get('instructor_auto') or '........................................................................'}", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Anexez dosarul de examinare.")
    y -= 16
    draw_chk(30, y, "[  ] Solicit / [  ] Nu solicit editarea permisului de conducere.", 8.8)
    y -= 16
    draw_chk(30, y, "Solicit examinarea teoretică în limba:  [  ] engleză   [  ] franceză   [  ] germană   [  ] maghiară", 8.8)
    y -= 18
    c.setFont(font, 9)
    c.drawString(42, y, "Declar pe propria răspundere, sub sancțiunea prevăzută de art. 326 din Codul penal, că:")
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit cel puțin 185 de zile într-un an calendaristic la adresa sus-menționată din România;", 8.3)
    y -= 15
    draw_chk(30, y, "revin periodic la adresa sus-menționată din România datorită unor legături personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit la adresa sus-menționată din România datorită legăturilor personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "mă aflu la studii în România de cel puțin 6 luni și locuiesc la adresa sus-menționată.", 8.3)

    c.setFont(font, 10)
    c.drawString(45, 82, "DATA  ...................................")
    c.drawRightString(w - 45, 82, "Semnătura  ...................................")

    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(30, 22, w - 60, 44, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 6.8)
    c.drawString(35, 55, "NOTĂ DE INFORMARE: Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor din cadrul Instituției Prefectului Județului VÂLCEA,")
    c.drawString(35, 45, "prelucrează datele cu caracter personal furnizate de dumneavoastră prin mijloace automatizate în scopul eliberării permisului de conducere,")
    c.drawString(35, 35, "în conformitate cu prevederile Regulamentului (UE) 2016/679 (GDPR). Informațiile înregistrate sunt destinate utilizării de către operator.")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_formular_cazier_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Formularul privind consimtamantul/depunerea certificatului de cazier judiciar (1 pagina A4)."""
    font = _register_font()
    bold_font = "Helvetica-Bold"
    for bp in (str(BASE_DIR / "arialbd.ttf"), r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"):
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBoldCaz", bp))
                bold_font = "DocBoldCaz"
                break
            except Exception:
                pass

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 10.2):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = h - 75
    c.setFont(bold_font, 13)
    c.drawCentredString(w / 2, y, "FORMULAR")
    y -= 18
    c.setFont(bold_font, 10.8)
    c.drawCentredString(w / 2, y, "privind exprimarea consimțământului/depunerea personală a certificatului de cazier")
    y -= 15
    c.drawCentredString(w / 2, y, "judiciar")

    y -= 38
    parts = re.findall(r"\d+", values.get("data_nasterii", ""))
    zi, luna, an = ("........", "........", "........")
    if len(parts) == 3:
        p0, p1, p2 = parts
        if len(p0) == 4:
            an, luna, zi = p0, p1.zfill(2), p2.zfill(2)
        else:
            zi, luna, an = p0.zfill(2), p1.zfill(2), p2

    draw_mixed(52, y, [
        ("Subsemnatul(a) numele de familie  ", False),
        (f"{values.get('nume', '....................')}", True),
        (",  prenumele  ", False),
        (f"{values.get('prenume', '....................')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("numele anterior  .......................,  fiul/fiica lui  ", False),
        (f"{values.get('prenume_tata', '................')}", True),
        ("  și  ", False),
        (f"{values.get('prenume_mama', '................')}", True),
        (",  născut(ă) în anul  ", False),
        (f"{an}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("luna  ", False),
        (f"{luna}", True),
        (",  ziua  ", False),
        (f"{zi}", True),
        (",  în  ", False),
        (f"{values.get('loc_nasterii', '....................')}", True),
        (",  județul (sectorul)  ", False),
        (f"{values.get('judet_nastere', '............')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("cu domiciliul în  ", False),
        (f"{values.get('adresa_completa', '')[:74]}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        (",  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  CNP  ", False),
        (f"{values.get('cnp', '')}", True),
    ])

    y -= 36
    c.rect(36, y - 2, 11, 11)
    c.setFont(font, 10)
    c.drawString(54, y, "Sunt de acord ca S.P.C.R.P.C.I.V. să îmi prelucreze datele pentru obținerea informațiilor din")
    y -= 15
    c.drawString(36, y, "cazierul judiciar necesare la dosarul de examinare pentru obținerea permisului de conducere.")
    y -= 15
    c.drawString(36, y, "Declar pe propria răspundere că nu am avut și nici nu am folosit alte nume și date de identificare")
    y -= 15
    c.drawString(36, y, "în afară de cele înscrise în prezenta cerere și îmi exprim acordul pentru prelucrarea datelor cu")
    y -= 15
    c.drawString(36, y, "caracter personal.")

    y -= 30
    c.rect(36, y - 2, 11, 11)
    c.drawString(54, y, "Depun personal certificatul de cazier judiciar necesar la dosarul de examinare pentru")
    y -= 15
    c.drawString(36, y, "obținerea permisului de conducere.")

    y -= 36
    c.setFont(font, 9.5)
    gdpr_lines = [
        "S.P.C.R.P.C.I.V. din cadrul Instituției Prefectului județul Vâlcea, înregistrat la Autoritatea Națională",
        "de Supraveghere a Prelucrării Datelor cu Caracter Personal cu nr. 4502, prelucrează datele cu caracter",
        "personal prin mijloace automatizate, cu privire la cazierul judiciar în scopul examinării pentru permisul",
        "de conducere. Informațiile înregistrate sunt destinate utilizării de către operator și sunt comunicate",
        "numai destinatarilor legali.",
        "Conform Regulamentului U.E. 679/2016 privind protecția persoanelor fizice în ceea ce privește",
        "prelucrarea datelor cu caracter personal și privind libera circulație a acestor date, beneficiați de dreptul",
        "de acces, de intervenție asupra datelor și de dreptul de a nu fi supus unei decizii individuale.",
    ]
    for gl in gdpr_lines:
        c.drawString(36, y, gl)
        y -= 15

    y -= 42
    c.setFont(font, 10.5)
    c.drawString(45, y, "Data  ...................................")
    c.drawRightString(w - 45, y, "Semnătura  ...................................")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_full_dosar(values: dict[str, str], orig_docs: list = None) -> tuple[Path, bytes]:

    """Genereaza toate cele 6 documente in folderul elevului de pe Desktop si returneaza si o arhiva ZIP."""
    _sid_a = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdba
    _sch_a = values.get("_school_dict") or _sdba.get_school(_sid_a)
    values = {k: (str(v).strip() if k == "email" else str(v).strip().upper()) for k, v in values.items() if not isinstance(v, dict)}
    values["_school_id"] = _sid_a; values["_school_dict"] = _sch_a
    DOSARE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{values.get('nume', 'ELEV')}_{values.get('prenume', '')}".strip()).strip("_")
    cnp = re.sub(r"\D+", "", values.get("cnp", ""))
    folder_name = f"{safe_name}_{cnp}" if cnp else safe_name
    sid_w = str(values.get("_school_id", 1))
    base_s = DOSARE_DIR if sid_w == "1" else (DOSARE_DIR / f"scoala_{sid_w}")
    elev_dir = base_s / folder_name
    elev_dir.mkdir(parents=True, exist_ok=True)

    docs_to_create = [
        ("1_Contract_scolarizare.docx", SABLON_DIR / "1_Contract_scolarizare.docx"),
        ("2_Cerere_inscriere.docx", SABLON_DIR / "2_Cerere_inscriere.docx"),
    ]

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for out_name, tpl_path in docs_to_create:
            import white_label_docs as _wld
            doc_bytes = _wld.brand_docx(render_docx(tpl_path, values), values.get("_school_dict"), values)
            (elev_dir / out_name).write_bytes(doc_bytes)
            zf.writestr(out_name, doc_bytes)

        caiet_bytes = generate_caiet_brosura_pdf(values)
        (elev_dir / "3_Caiet_cursant_brosura.pdf").write_bytes(caiet_bytes)
        (elev_dir / "date_elev.json").write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        zf.writestr("3_Caiet_cursant_brosura.pdf", caiet_bytes)

        fisa_bytes = generate_fisa_scolarizare_pdf(values)
        (elev_dir / "4_Fisa_scolarizare.pdf").write_bytes(fisa_bytes)
        zf.writestr("4_Fisa_scolarizare.pdf", fisa_bytes)

        cerere_ex_bytes = generate_cerere_examinare_pdf(values)
        (elev_dir / "5_Cerere_examinare_DRPCIV.pdf").write_bytes(cerere_ex_bytes)
        zf.writestr("5_Cerere_examinare_DRPCIV.pdf", cerere_ex_bytes)

        cazier_bytes = generate_formular_cazier_pdf(values)
        (elev_dir / "6_Formular_cazier_GDPR.pdf").write_bytes(cazier_bytes)
        zf.writestr("6_Formular_cazier_GDPR.pdf", cazier_bytes)
        for fn, fb in (orig_docs or []):
            zf.writestr(f"Acte_Originale/{fn}", fb)

    return elev_dir, zip_buf.getvalue()

def generate_only_caiet_pdf(values: dict, target_folder: str = "") -> tuple:
    _sid_c = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdbc
    _sch_c = values.get("_school_dict") or _sdbc.get_school(_sid_c)
    values["_school_id"] = _sid_c; values["_school_dict"] = _sch_c
    if target_folder:
        sid_w = str(values.get("_school_id", 1))
        base_s = (Path.home() / "Desktop" / "Dosare_Elevi") if sid_w == "1" else (Path.home() / "Desktop" / "Dosare_Elevi" / f"scoala_{sid_w}")
        out_dir = base_s / target_folder
        saved = {}
        if (out_dir / "date_elev.json").exists(): saved = json.loads((out_dir / "date_elev.json").read_text(encoding="utf-8"))
        elif "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc:
                _sr = _cc.execute("SELECT raw_json FROM students WHERE id=? AND school_id=?", (_stid, _sid_c)).fetchone()
                if _sr and _sr["raw_json"]: saved = json.loads(_sr["raw_json"])
        if saved:
            saved.update({k: v for k, v in values.items() if v})
            values = saved
        if "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc: _cc.execute("UPDATE students SET nr_registru=?, data_contract=?, nr_unic_arr=?, serie_grupa=?, raw_json=? WHERE id=? AND school_id=?", (values.get("nr_registru",""), values.get("data_contract",""), values.get("nr_unic_arr",""), values.get("serie_grupa",""), json.dumps({k:v for k,v in values.items() if not isinstance(v,dict)}, ensure_ascii=False), _stid, _sid_c))
    else:
        parts_n = [values.get("nume","").strip(), values.get("prenume","").strip(), values.get("cnp","").strip()]; safe_name = re.sub(r"[A-Za-z0-9_-]+", "_", "_".join([x for x in parts_n if x])).strip("_") or "Elev"
        out_dir = Path.home() / "Desktop" / "Dosare_Elevi" / safe_name
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "3_Caiet_cursant_brosura.pdf"
    pdf_bytes = generate_caiet_brosura_pdf(values)
    pdf_path.write_bytes(pdf_bytes)
    return pdf_path, pdf_bytes    # ==================== FOAIA 1 - VERSO ====================
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10)
    c.rect(22, h - 165, half_w - 44, 140); c.setFont(bold_font, 9.5); c.drawString(32, h - 42, _wld.sd(values, "Scoala de conducatori auto: S.C. DOMA IMPORT-EXPORT S.R.L."))
    c.setFont(font, 8.2); c.drawString(32, h - 58, _wld.sd(values, "Autorizatia: seria AS, nr. 10426 / 04.11.2024")); c.drawString(32, h - 73, _wld.sd(values, "Adresa: Ramnicu Valcea, Str. Ferdinand nr. 62, Jud. Valcea")); c.drawString(32, h - 88, _wld.sd(values, "Telefon: 0350 407 582  /  E-mail: domaimportexport2007@yahoo.com"))
    c.setFont(font, 8.5); c.drawCentredString(half_w / 2, h - 122, "DIRECTOR,"); c.setFont(font, 8); c.drawCentredString(half_w / 2, h - 148, "Semnatura ..............................   L.S.")
    c.rect(22, h - 415, half_w - 44, 236); c.setFont(bold_font, 10); c.drawString(32, h - 196, "Cursant:"); cy = h - 222
    for lbl, val in (("Numele:", values.get("nume", "")), ("Prenumele:", values.get("prenume", "")), ("C.N.P.:", values.get("cnp", "")), ("Adresa:", values.get("adresa_completa", "")[:58]), ("Telefon:", values.get("telefon", "")), ("Categoria:", values.get("categorie", ""))):
        c.setFont(font, 8.8); c.drawString(32, cy, lbl); c.setFont(bold_font, 9.5); c.drawString(100, cy, val if val else "................................................."); cy -= 31
    c.rect(22, 32, half_w - 44, 136); c.setFont(bold_font, 9); c.drawString(32, 148, "Alte informatii:"); c.setFont(font, 8.2)
    c.drawString(32, 122, "Nr. din registrul de evidenta a cursantilor: " + (values.get("nr_unic_arr") or "......................................"))
    c.drawString(32, 92, "Nr. si data incheierii contractului de scolarizare: " + (f"{values.get('nr_registru','')} / {values.get('data_contract','')}".strip(" /") or "............................"))
    c.drawString(32, 62, "Seria: ............................   Grupa: " + (values.get("serie_grupa") or "............................"))
    ox = half_w; c.setFont(font, 8.5); c.drawCentredString(ox + half_w / 2, h - 24, "FISA EXAMEN PRACTIC SUSTINUT IN CADRUL SCOLII")
    ey = h - 36; c.setFont(bold_font, 6); c.rect(ox + 18, ey - 16, 315, 16); c.drawCentredString(ox + 175, ey - 11, "PENALIZAREA GRESELILOR COMISE DE CANDIDAT"); c.rect(ox + 333, ey - 16, 68, 16); c.drawCentredString(ox + 368, ey - 11, "Puncte"); ey -= 16
    for gt, gp in (("I. PREGATIREA SI VERIFICAREA TEHNICA", ""), (" - neverificarea oglinzilor, centurii, pozitiei", "3 / 5"), ("II. MANEVRAREA SI POZITIA IN MERS", ""), (" - manevrarea incorecta schimbator / directie", "5 / 6"), (" - oprirea motorului / mersul inapoi", "5 / 6"), ("III. SCHIMBAREA DIRECTIEI SI VIRAJELOR", ""), (" - neasigurarea / nesemnalizarea", "6 / 9"), ("IV. CIRCULATIA IN INTERSECTII", ""), (" - neincadrarea / nepastrarea distantei", "6 / 9"), ("V. DEPASIREA / PRIORITATEA / SEMNALIZAREA", ""), (" - depasirea neregulamentara / neacordare prioritate", "21"), (" - nerespectarea indicatoarelor si semafoarelor", "21"), ("VI. VITEZA / TIMP NEFAVORABIL", ""), (" - neadaptarea vitezei / depasirea vitezei", "9 / 21"), ("VII. SITUATII CALIFICATIV RESPINS", ""), (" - interventia examinatorului / pericol iminent", "21"), (" - accident sau nerespectare trecere C.F.", "21")):
        c.setFont(bold_font if not gp else font, 5.7); c.rect(ox + 18, ey - 15.5, 315, 15.5); c.drawString(ox + 22, ey - 11, gt); c.rect(ox + 333, ey - 15.5, 70, 15.5); c.drawCentredString(ox + 368, ey - 11, gp); ey -= 15.5
    c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "10"); ox = half_w
    c.setFont(bold_font, 9.5); c.drawCentredString(ox + half_w / 2, h - 26, "ORARUL pentru pregatirea teoretica")
    ocols = (58, 41, 41, 41, 41, 41, 41, 41, 41); oy = h - 36
    c.setFont(bold_font, 6); c.rect(ox + 18, oy - 36, 58, 36); c.drawCentredString(ox + 47, oy - 21, "Zilele")
    c.rect(ox + 76, oy - 11, 328, 11); c.drawCentredString(ox + 240, oy - 8.5, "Disciplina")
    for di, dname in enumerate(("Legislatie rutiera", "Conducere prev.", "Prim ajutor", "Control si intret.")):
        dx = ox + 76 + di * 82; c.rect(dx, oy - 24, 80, 13); c.drawCentredString(dx + 40, oy - 20, dname); c.setFont(font, 5.5)
        c.rect(dx, oy - 36, 40, 12); c.drawCentredString(dx + 20, oy - 32.5, "de la ora"); c.rect(dx + 40, oy - 36, 40, 12); c.drawCentredString(dx + 60, oy - 32.5, "la ora"); c.setFont(bold_font, 6)
    oy -= 36
    or_s = json.loads(values.get("orar_saptamanal_json", "") or "{}") if values.get("orar_saptamanal_json") else {}
    dk = ("leg", "prev", "prim", "ctrl")
    for zi_n in ("Luni", "Marti", "Miercuri", "Joi", "Vineri", "Sambata", "Duminica"):
        cx = ox + 18; zd = or_s.get(zi_n) or or_s.get(zi_n.replace("Marti","Marți").replace("Sambata","Sâmbătă").replace("Duminica","Duminică"), {})
        for ci, cw in enumerate(ocols):
            c.rect(cx, oy - 17, cw, 17)
            if ci == 0: c.setFont(font, 7); c.drawString(cx + 4, oy - 11.5, zi_n)
            else:
                vo = zd.get(dk[(ci-1)//2], {}).get("la" if (ci-1)%2==1 else "de", "")
                if vo: c.setFont(bold_font, 6.2); c.drawCentredString(cx + cw/2, oy - 11.5, str(vo))
            cx += cw
        oy -= 17
    ey2 = oy - 30; nume_complet = f"{values.get('nume','')} {values.get('prenume','')}".strip() or "........................................"
    c.setFont(bold_font, 9); c.drawCentredString(ox + half_w / 2, ey2, "EVALUARE FINALA LA PREGATIREA TEORETICA SI PRACTICA")
    c.rect(ox + 18, 42, 386, ey2 - 50); c.setFont(bold_font, 8); c.drawString(ox + 26, ey2 - 26, "Examenul teoretic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(ox + 26, ey2 - 42, f"D-ul(na) {nume_complet} a absolvit pregatirea teoretica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(ox + 26, ey2 - 74, "Examenul practic sustinut in cadrul scolii:")
    c.setFont(font, 8); c.drawString(ox + 26, ey2 - 90, f"D-ul(na) {nume_complet} a absolvit pregatirea practica - ........... pct.")
    c.setFont(bold_font, 8); c.drawString(ox + 34, 96, "Director, ............................ L.S."); c.drawString(ox + 225, 96, "Manager, ............................")
    c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_practica_page(0, "9"); draw_teorie_page(half_w, "4"); c.showPage()
    c.setLineWidth(0.4); c.line(half_w, h-10, half_w, h); c.line(half_w, 0, half_w, 10); draw_teorie_page(0, "5"); draw_practica_page(half_w, "8"); c.showPage()
    c.save(); return buf.getvalue()

def generate_fisa_scolarizare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Fisa de Scolarizare tipizata oficial DRPCIV (2 pagini A4 fata-verso)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4  # 595.27 x 841.89 pt

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 13.5, box_h: float = 15):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 10)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3.5, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 13.5, 15)
        c.drawString(x + 56, y + 3, "-")
        draw_boxes(x + 62, y, luna, 2, 13.5, 15)
        c.drawString(x + 91, y + 3, "-")
        draw_boxes(x + 97, y, zi, 2, 13.5, 15)
        c.setFont(font, 6.5)
        c.drawCentredString(x + 27, y - 7.5, "Anul")
        c.drawCentredString(x + 75, y - 7.5, "luna")
        c.drawCentredString(x + 110, y - 7.5, "ziua")

    def draw_check(x: float, y: float, checked: bool, label: str, size: float = 9.5):
        c.rect(x, y, 10.5, 10.5)
        if checked:
            c.setFont(font, 9.5)
            c.drawCentredString(x + 5.2, y + 1.5, "X")
        c.setFont(font, size)
        c.drawString(x + 15, y + 1.5, label)

    # ==================== PAGINA 1 (FATA) ====================
    c.setFont(font, 9)
    c.drawString(30, h - 30, "Instituția Prefectului județului ..............................")
    c.drawString(30, h - 42, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 54, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    # Tabelul cu 10 randuri (cu celule unite corect in antet)
    ty = h - 66
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]  # total = 535 pt (de la x=30 la x=565)
    hdr_h = 42
    cx = 30
    # Desenam antetul cu celule unite exact ca in original
    c.setFont(font, 6.8)
    # 0: Nr. crt.
    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 18, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 28, "crt.")
    cx += tcols[0]

    # 1: Data programarii
    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 24, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 34, "la examen")
    cx += tcols[1]

    # 2: Gradul profesional...
    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 11, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 20, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 29, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 38, "și verificat dosarul")
    cx += tcols[2]

    # 3..6: Rezultatul examenului (latime = 44+48+42+42 = 176)
    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 14, rez_w, 14)
    c.drawCentredString(cx + rez_w / 2, ty - 10, "Rezultatul examenului")
    # 3: Proba teoretica
    c.rect(cx, ty - hdr_h, tcols[3], 28)
    c.drawCentredString(cx + tcols[3] / 2, ty - 25, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 35, "teoretică")
    # 4: Semnatura lucrator
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 28)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 25, "Semnătură")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 35, "lucrător")
    # 5..6: Proba practica -> Poligon / Traseu
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 28, prac_w, 14)
    c.drawCentredString(prac_x + prac_w / 2, ty - 24, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 14)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 38, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 14)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 38, "Traseu")
    cx += rez_w

    # 7: Categoria obtinuta
    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 18, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 28, "obținută")
    cx += tcols[7]

    # 8: Data obtinerii categoriei
    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 14, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 24, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 34, "categoriei")
    cx += tcols[8]

    # 9: Semnatura examinator
    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 18, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 28, "examinator")

    ty -= hdr_h
    c.setFont(font, 7.5)
    for r in range(1, 11):
        rh = 14.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10.5, str(r))
            cx += cw
        ty -= rh

    # Date scoala + Titlu
    y = ty - 18
    c.setFont(font, 9.5)
    c.drawString(30, y, "Școala de conducători auto:")
    c.setFont(font, 10.5)
    c.drawString(155, y, _wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."))
    y -= 15
    c.setFont(font, 9)
    c.drawString(30, y, _wld.sd(values, "Autorizație:   AS 10426   emisă de   ARR   valabilă din   04.11.2024   până la ......................."))

    y -= 26
    c.setFont(font, 12.5)
    c.drawCentredString(w / 2, y, "FIȘA DE ȘCOLARIZARE PENTRU CONDUCEREA AUTOVEHICULELOR")
    y -= 16
    c.setFont(font, 10)
    c.drawCentredString(w / 2, y, f"Nr.  {values.get('nr_unic_arr') or '....................'}  din  {values.get('data_contract') or '..............................'}")

    # CNP & Motivul emiterii
    y -= 24
    c.setFont(font, 10)
    c.drawString(30, y + 3, "CNP")
    cnp_val = values.get("cnp", "")
    draw_boxes(62, y, cnp_val, 13, 14.5, 16)

    has_permis = bool((values.get("permis_serie_nr") or values.get("permis_categorii") or "").strip())
    y -= 16
    c.setFont(font, 9.5)
    c.drawString(30, y, "Motivul emiterii:")
    y -= 15
    draw_check(55, y, not has_permis, "EXAMEN PENTRU OBȚINERE PERMIS", 9.5)
    y -= 15
    draw_check(55, y, has_permis, "EXAMEN PENTRU ADĂUGARE CATEGORII PERMIS", 9.5)
    y -= 15
    draw_check(55, y, False, "EXAMEN PENTRU OBȚINEREA UNUI NOU PERMIS", 9.5)

    # Date personale (scris mai mare si aerisit)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Numele:  {values.get('nume', '')}      prenumele:  {values.get('prenume', '')}      Nume anterior: ...........................")
    y -= 16
    c.drawString(30, y, f"Prenumele părinților:  Tata:  {values.get('prenume_tata', '')}      Mama:  {values.get('prenume_mama', '')}      Cetățenie:  ROMANA")
    y -= 20
    sex_m = cnp_val.startswith(("1", "3", "5", "7"))
    sex_f = cnp_val.startswith(("2", "4", "6", "8"))
    c.drawString(30, y + 2, "Sex:")
    draw_check(58, y, sex_m, "M", 9.5)
    draw_check(88, y, sex_f, "F", 9.5)
    c.drawString(125, y + 2, "Data nașterii:")
    draw_date_boxes(188, y - 1, values.get("data_nasterii", ""))

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y, f"Locul nașterii:  Țara  ROMANIA   jud. (sect.)  {values.get('judet_nastere', '')}   localitatea  {values.get('loc_nasterii', '')}")
    y -= 16
    c.drawString(30, y, f"Domiciliu:  {values.get('adresa_completa', '')[:78]}")
    y -= 18
    c.drawString(30, y + 2, f"Act de identitate:  {values.get('tip_act', '')}   seria  {values.get('ci_serie', '')}   nr.  {values.get('ci_nr', '')}")
    y -= 20
    c.drawString(30, y + 2, f"Eliberat de:  {values.get('ci_eliberat_de', '')}   la data de:")
    draw_date_boxes(275, y - 1, values.get("ci_data_eliberare", ""))

    # Permis anterior
    y -= 24
    draw_check(30, y, not has_permis, "Nu am posedat permis de conducere", 9.5)
    y -= 15
    draw_check(30, y, False, "Am posedat permis de conducere categoria .............., care a fost anulat în anul  [   ][   ][   ][   ]", 9.5)
    y -= 15
    draw_check(30, y, has_permis, f"Posed permis de conducere categoria  {values.get('permis_categorii', '..........')}   numărul  {values.get('permis_serie_nr', '....................')}", 9.5)
    y -= 20
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, f"Eliberat de  {(values.get('permis_eliberat_de') or ('S.P.C.R.P.C.I.V. ' + values.get('judet', 'VÂLCEA').upper() if has_permis else '.................................'))}  la data de:")
    draw_date_boxes(245, y - 1, values.get("permis_data_eliberare", ""))

    y -= 26
    c.setFont(font, 10)
    c.drawRightString(w - 38, y, "Semnătura candidatului  ..............................")

    # Chenar gri jos DRPCIV (pozitionat jos pe pagina)
    box_y = 26
    c.setFillColorRGB(0.86, 0.86, 0.86)
    c.rect(30, box_y, w - 60, 82, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 9)
    c.drawString(36, box_y + 67, "Certific autenticitatea imaginii și corectitudinea datelor:")
    c.drawString(36, box_y + 50, "Lucrător serviciul public comunitar ...................................................... , Semnătura ..............................")
    c.drawString(36, box_y + 30, "Operator introducere date .................................................................. , Semnătura ..............................")
    c.drawString(36, box_y + 10, "Chitanța reprezentând contravaloarea permisului de conducere, cu seria ............... nr. .........................")

    c.showPage()

    # ==================== PAGINA 2 (VERSO - CERTIFICAT DE ABSOLVIRE) ====================
    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(w / 2 - 125, h - 98, 250, 28, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 88, "CERTIFICAT DE ABSOLVIRE")

    c.setFont(font, 10.5)
    cat_txt = values.get("categorie") or ".........."
    c.drawString(52, h - 140, "Se certifică absolvirea cursurilor de pregătire teoretică și practică în vederea susținerii examenului")
    c.drawString(40, h - 158, f"pentru obținerea permisului de conducere categoria   {cat_txt}   organizat de   {_wld.sd(values, "S.C. DOMA IMPORT-EXPORT")}")
    c.drawString(40, h - 176, "S.R.L.   în perioada   ..................................................")
    c.drawString(40, h - 205, "Data eliberării   ...................................")

    # Semnaturi stanga / dreapta (linii punctate libere)
    c.setFont(font, 10)
    _sch_f = values.get("_school_dict") or {}
    _dir_n = (values.get("director_name") or _sch_f.get("director_name") or "").strip()
    _sec_n = (values.get("secretary_name") or _sch_f.get("secretary_name") or "").strip()
    c.drawCentredString(155, h - 246, "Director școală,")
    if _dir_n:
        c.setFont(font, 8.8)
        c.drawCentredString(155, h - 259, _dir_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(155, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(155, h - 280, "(nume, prenume, semnătura și ștampila)")

    c.setFont(font, 10)
    c.drawCentredString(435, h - 246, "Secretar,")
    if _sec_n:
        c.setFont(font, 8.8)
        c.drawCentredString(435, h - 259, _sec_n.upper())
        c.setFont(font, 10)
    c.drawCentredString(435, h - 268, "..................................................")
    c.setFont(font, 7.5)
    c.drawCentredString(435, h - 280, "(nume, prenume și semnătura)")

    def _get_at(nm, role=""):
        if not nm: return ""
        try:
            import saas_db as _sba
            with _sba.conn() as _ca:
                rows_a = [dict(x) for x in _ca.execute("SELECT categories, car_plate FROM instructors WHERE school_id=? AND lower(name)=lower(?)", (int(values.get("_school_id",1) or 1), nm.strip())).fetchall()]
                for ra in rows_a:
                    cat_s = (ra.get("categories") or "").lower(); cp_s = (ra.get("car_plate") or "").strip()
                    if role == "prof" and ("prof" in cat_s or "apl" in cp_s.lower()): return cp_s
                    if role == "inst" and ("prof" not in cat_s or "aic" in cp_s.lower()): return cp_s
                return (rows_a.get("car_plate") or "").strip() if rows_a else ""
        except Exception: return ""
    _p_nm = (values.get("profesor_legislatie") or "").strip().upper()
    _p_at = (values.get("profesor_atestat") or _get_at(_p_nm, "prof")).strip()
    _i_nm = (values.get("instructor_auto") or "").strip().upper()
    _i_at = (values.get("instructor_atestat") or _get_at(_i_nm, "inst")).strip()
    c.setFont(font, 9)
    c.drawCentredString(135, h - 330, "PROFESOR DE")
    c.drawCentredString(135, h - 343, "LEGISLAȚIE")
    c.drawCentredString(135, h - 356, "RUTIERĂ")
    if _p_nm:
        c.setFont(font, 8.5); c.drawCentredString(135, h - 385, _p_nm)
    if _p_at:
        c.setFont(font, 8.0); c.drawCentredString(135, h - 397, _p_at)
    c.setFont(font, 9); c.drawCentredString(135, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(135, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(135, h - 429, "Nr. atestat/valabil până la data de")

    c.setFont(font, 9)
    c.drawCentredString(295, h - 330, "INSTRUCTOR AUTO DE")
    c.drawCentredString(295, h - 343, "PREGĂTIRE PRACTICĂ")
    if _i_nm:
        c.setFont(font, 8.5); c.drawCentredString(295, h - 385, _i_nm)
    if _i_at:
        c.setFont(font, 8.0); c.drawCentredString(295, h - 397, _i_at)
    c.setFont(font, 9); c.drawCentredString(295, h - 405, "............................................")
    c.setFont(font, 7)
    c.drawCentredString(295, h - 418, "(nume, prenume, semnătura, ștampila)")
    c.drawCentredString(295, h - 429, "Nr. atestat/valabil până la data de")

    # Bloc MEDIC (dreapta mijloc/jos)
    c.setFont(font, 10)
    c.drawCentredString(465, h - 318, "MEDIC")
    c.setFont(font, 9)
    c.drawCentredString(465, h - 333, "APT / INAPT")
    c.setFont(font, 7.5)
    c.drawCentredString(465, h - 346, "PENTRU CONDUCEREA AUTOVEHICULELOR")
    c.drawCentredString(465, h - 357, "DIN")
    c.drawCentredString(465, h - 368, "GRUPA:   I   /   II")
    c.drawCentredString(465, h - 379, "și restricții aplicate (după caz)")
    c.drawCentredString(465, h - 415, "..................................................")
    c.drawCentredString(465, h - 427, "(parafa, ștampila și semnătura)")

    c.setFont(font, 8.5)
    c.drawString(360, h - 490, "Fișa medicală nr. .............. din ...................")
    c.drawString(360, h - 506, "Unitatea medicală ....................................")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_cerere_examinare_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Cererea de examinare DRPCIV Valcea (1 pagina A4, identica cu tipizatul oficial)."""
    font = _register_font()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_boxes(x: float, y: float, text_val: str, count: int, box_w: float = 12, box_h: float = 13.5):
        clean = re.sub(r"[^A-Za-z0-9]", "", text_val or "")
        for i in range(count):
            c.rect(x + i * box_w, y, box_w, box_h)
            if i < len(clean):
                c.setFont(font, 9)
                c.drawCentredString(x + i * box_w + box_w / 2, y + 3, clean[i])

    def draw_date_boxes(x: float, y: float, date_str: str):
        parts = re.findall(r"\d+", date_str or "")
        zi, luna, an = ("", "", "")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                an, luna, zi = parts[0], parts[1].zfill(2), parts[2].zfill(2)
            else:
                zi, luna, an = parts[0].zfill(2), parts[1].zfill(2), parts[2]
        draw_boxes(x, y, an, 4, 11, 13)
        c.drawString(x + 45, y + 2, "-")
        draw_boxes(x + 50, y, luna, 2, 11, 13)
        c.drawString(x + 73, y + 2, "-")
        draw_boxes(x + 78, y, zi, 2, 11, 13)

    def draw_chk(x: float, y: float, label: str, size: float = 7.8):
        c.rect(x, y, 8.5, 8.5)
        c.setFont(font, size)
        c.drawString(x + 12, y + 1, label)

    c.setFont(font, 8.5)
    c.drawString(30, h - 28, "Instituția Prefectului Județului  VÂLCEA")
    c.drawString(30, h - 39, "Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor")
    c.drawString(30, h - 50, f"Nr.  {values.get('nr_unic_arr') or '..................'}  din  {values.get('data_contract') or '..........................'}")

    c.setFont(font, 12)
    c.drawCentredString(w / 2, h - 68, "CERERE")
    c.setFont(font, 7)
    c.drawCentredString(w / 2, h - 79, "(Se completează de reprezentanții instituției prefectului numai în situațiile prevăzute la art. 116 din Ordonanța de urgență")
    c.drawCentredString(w / 2, h - 88, "a Guvernului nr. 195/2002 privind circulația pe drumurile publice, republicată, cu modificările și completările ulterioare.)")

    # Tabelul cu 9 randuri (total = 535 pt, x=30..565)
    ty = h - 98
    tcols = [22, 52, 134, 44, 48, 42, 42, 48, 52, 51]
    hdr_h = 38
    cx = 30
    c.setFont(font, 6.5)

    c.rect(cx, ty - hdr_h, tcols[0], hdr_h)
    c.drawCentredString(cx + tcols[0] / 2, ty - 16, "Nr.")
    c.drawCentredString(cx + tcols[0] / 2, ty - 26, "crt.")
    cx += tcols[0]

    c.rect(cx, ty - hdr_h, tcols[1], hdr_h)
    c.drawCentredString(cx + tcols[1] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[1] / 2, ty - 22, "programării")
    c.drawCentredString(cx + tcols[1] / 2, ty - 31, "la examen")
    cx += tcols[1]

    c.rect(cx, ty - hdr_h, tcols[2], hdr_h)
    c.drawCentredString(cx + tcols[2] / 2, ty - 10, "Gradul profesional,")
    c.drawCentredString(cx + tcols[2] / 2, ty - 19, "numele și prenumele")
    c.drawCentredString(cx + tcols[2] / 2, ty - 28, "lucrătorului care a primit")
    c.drawCentredString(cx + tcols[2] / 2, ty - 36, "și verificat dosarul")
    cx += tcols[2]

    rez_w = sum(tcols[3:7])
    c.rect(cx, ty - 13, rez_w, 13)
    c.drawCentredString(cx + rez_w / 2, ty - 9.5, "Rezultatul examenului")
    c.rect(cx, ty - hdr_h, tcols[3], 25)
    c.drawCentredString(cx + tcols[3] / 2, ty - 23, "Probă")
    c.drawCentredString(cx + tcols[3] / 2, ty - 32, "teoretică")
    c.rect(cx + tcols[3], ty - hdr_h, tcols[4], 25)
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 23, "Semnătura")
    c.drawCentredString(cx + tcols[3] + tcols[4] / 2, ty - 32, "lucrătorului")
    prac_x = cx + tcols[3] + tcols[4]
    prac_w = tcols[5] + tcols[6]
    c.rect(prac_x, ty - 25, prac_w, 12)
    c.drawCentredString(prac_x + prac_w / 2, ty - 22, "Probă practică")
    c.rect(prac_x, ty - hdr_h, tcols[5], 13)
    c.drawCentredString(prac_x + tcols[5] / 2, ty - 34, "Poligon")
    c.rect(prac_x + tcols[5], ty - hdr_h, tcols[6], 13)
    c.drawCentredString(prac_x + tcols[5] + tcols[6] / 2, ty - 34, "Traseu")
    cx += rez_w

    c.rect(cx, ty - hdr_h, tcols[7], hdr_h)
    c.drawCentredString(cx + tcols[7] / 2, ty - 16, "Categoria")
    c.drawCentredString(cx + tcols[7] / 2, ty - 26, "obținută")
    cx += tcols[7]

    c.rect(cx, ty - hdr_h, tcols[8], hdr_h)
    c.drawCentredString(cx + tcols[8] / 2, ty - 13, "Data")
    c.drawCentredString(cx + tcols[8] / 2, ty - 22, "obținerii")
    c.drawCentredString(cx + tcols[8] / 2, ty - 31, "categoriei")
    cx += tcols[8]

    c.rect(cx, ty - hdr_h, tcols[9], hdr_h)
    c.drawCentredString(cx + tcols[9] / 2, ty - 16, "Semnătura")
    c.drawCentredString(cx + tcols[9] / 2, ty - 26, "examinatorului")

    ty -= hdr_h
    c.setFont(font, 7)
    for r in range(1, 10):
        rh = 13.5
        cx = 30
        for ci, cw in enumerate(tcols):
            c.rect(cx, ty - rh, cw, rh)
            if ci == 0:
                c.drawCentredString(cx + cw / 2, ty - 10, str(r))
            cx += cw
        ty -= rh

        bold_font = "Helvetica-Bold"
    for bp in [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"]:
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBold", bp))
                bold_font = "DocBold"
                break
            except Exception:
                pass

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 9.8):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = ty - 28
    c.setFont(bold_font, 10.5)
    c.drawCentredString(w / 2, y, "Domnule şef de serviciu,")

    y -= 26
    draw_mixed(42, y, [
        ("Subsemnatul/Subsemnata  ", False),
        (f"{values.get('nume', '')} {values.get('prenume', '')}", True),
        (",  cu domiciliul/reședința/adresa:", False),
    ])
    y -= 17
    c.setFont(bold_font, 9.8)
    c.drawString(30, y, f"{values.get('adresa_completa', '')[:82]}")
    y -= 18
    draw_mixed(30, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        ("  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  eliberat de  ", False),
        (f"{values.get('ci_eliberat_de', '')}", True),
    ])
    y -= 22
    c.setFont(font, 9.8)
    c.drawString(30, y + 2, "la data de:")
    draw_date_boxes(85, y - 1, values.get("ci_data_eliberare", ""))
    c.drawString(196, y + 2, "valabil până la:")
    draw_date_boxes(265, y - 1, values.get("ci_data_expirare", ""))
    c.drawString(375, y + 2, "CNP")
    draw_boxes(400, y - 1, values.get("cnp", ""), 13, 12.5, 13.5)

    y -= 22
    cat_txt = values.get("categorie") or ".............."
    draw_mixed(30, y, [
        ("solicit prezentarea la examenul pentru obținerea permisului de conducere categoria   ", False),
        (f"{cat_txt}", True),
        (" .", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Menționez că pregătirea necesară susținerii acestui examen am efectuat-o în cadrul Școlii de conducători auto")
    y -= 17
    draw_mixed(30, y, [
        (_wld.sd(values, "S.C. DOMA IMPORT-EXPORT S.R.L."), True),
        (f"   cu instructorul auto {values.get('instructor_auto') or '........................................................................'}", False),
    ])

    y -= 22
    c.setFont(font, 9.8)
    c.drawString(42, y, "Anexez dosarul de examinare.")
    y -= 16
    draw_chk(30, y, "[  ] Solicit / [  ] Nu solicit editarea permisului de conducere.", 8.8)
    y -= 16
    draw_chk(30, y, "Solicit examinarea teoretică în limba:  [  ] engleză   [  ] franceză   [  ] germană   [  ] maghiară", 8.8)
    y -= 18
    c.setFont(font, 9)
    c.drawString(42, y, "Declar pe propria răspundere, sub sancțiunea prevăzută de art. 326 din Codul penal, că:")
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit cel puțin 185 de zile într-un an calendaristic la adresa sus-menționată din România;", 8.3)
    y -= 15
    draw_chk(30, y, "revin periodic la adresa sus-menționată din România datorită unor legături personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "locuiesc în mod obișnuit la adresa sus-menționată din România datorită legăturilor personale cu adresa respectivă;", 8.3)
    y -= 15
    draw_chk(30, y, "mă aflu la studii în România de cel puțin 6 luni și locuiesc la adresa sus-menționată.", 8.3)

    c.setFont(font, 10)
    c.drawString(45, 82, "DATA  ...................................")
    c.drawRightString(w - 45, 82, "Semnătura  ...................................")

    c.setFillColorRGB(0.88, 0.88, 0.88)
    c.rect(30, 22, w - 60, 44, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont(font, 6.8)
    c.drawString(35, 55, "NOTĂ DE INFORMARE: Serviciul public comunitar regim permise de conducere și înmatriculare a vehiculelor din cadrul Instituției Prefectului Județului VÂLCEA,")
    c.drawString(35, 45, "prelucrează datele cu caracter personal furnizate de dumneavoastră prin mijloace automatizate în scopul eliberării permisului de conducere,")
    c.drawString(35, 35, "în conformitate cu prevederile Regulamentului (UE) 2016/679 (GDPR). Informațiile înregistrate sunt destinate utilizării de către operator.")

    c.showPage()
    c.save()
    return buf.getvalue()
def generate_formular_cazier_pdf(values: dict[str, str]) -> bytes:
    """Genereaza Formularul privind consimtamantul/depunerea certificatului de cazier judiciar (1 pagina A4)."""
    font = _register_font()
    bold_font = "Helvetica-Bold"
    for bp in (str(BASE_DIR / "arialbd.ttf"), r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\timesbd.ttf"):
        if os.path.exists(bp):
            try:
                pdfmetrics.registerFont(TTFont("DocBoldCaz", bp))
                bold_font = "DocBoldCaz"
                break
            except Exception:
                pass

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    def draw_mixed(x: float, y_pos: float, parts: list[tuple[str, bool]], size: float = 10.2):
        cx_pos = x
        for txt, is_b in parts:
            f_use = bold_font if is_b else font
            c.setFont(f_use, size)
            c.drawString(cx_pos, y_pos, txt)
            cx_pos += pdfmetrics.stringWidth(txt, f_use, size)

    y = h - 75
    c.setFont(bold_font, 13)
    c.drawCentredString(w / 2, y, "FORMULAR")
    y -= 18
    c.setFont(bold_font, 10.8)
    c.drawCentredString(w / 2, y, "privind exprimarea consimțământului/depunerea personală a certificatului de cazier")
    y -= 15
    c.drawCentredString(w / 2, y, "judiciar")

    y -= 38
    parts = re.findall(r"\d+", values.get("data_nasterii", ""))
    zi, luna, an = ("........", "........", "........")
    if len(parts) == 3:
        p0, p1, p2 = parts
        if len(p0) == 4:
            an, luna, zi = p0, p1.zfill(2), p2.zfill(2)
        else:
            zi, luna, an = p0.zfill(2), p1.zfill(2), p2

    draw_mixed(52, y, [
        ("Subsemnatul(a) numele de familie  ", False),
        (f"{values.get('nume', '....................')}", True),
        (",  prenumele  ", False),
        (f"{values.get('prenume', '....................')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("numele anterior  .......................,  fiul/fiica lui  ", False),
        (f"{values.get('prenume_tata', '................')}", True),
        ("  și  ", False),
        (f"{values.get('prenume_mama', '................')}", True),
        (",  născut(ă) în anul  ", False),
        (f"{an}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("luna  ", False),
        (f"{luna}", True),
        (",  ziua  ", False),
        (f"{zi}", True),
        (",  în  ", False),
        (f"{values.get('loc_nasterii', '....................')}", True),
        (",  județul (sectorul)  ", False),
        (f"{values.get('judet_nastere', '............')}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("cu domiciliul în  ", False),
        (f"{values.get('adresa_completa', '')[:74]}", True),
        (",", False),
    ])
    y -= 19
    draw_mixed(36, y, [
        ("posesor/posesoare al/a actului de identitate  ", False),
        (f"{values.get('tip_act', '')}", True),
        ("  seria  ", False),
        (f"{values.get('ci_serie', '')}", True),
        (",  nr.  ", False),
        (f"{values.get('ci_nr', '')}", True),
        (",  CNP  ", False),
        (f"{values.get('cnp', '')}", True),
    ])

    y -= 36
    c.rect(36, y - 2, 11, 11)
    c.setFont(font, 10)
    c.drawString(54, y, "Sunt de acord ca S.P.C.R.P.C.I.V. să îmi prelucreze datele pentru obținerea informațiilor din")
    y -= 15
    c.drawString(36, y, "cazierul judiciar necesare la dosarul de examinare pentru obținerea permisului de conducere.")
    y -= 15
    c.drawString(36, y, "Declar pe propria răspundere că nu am avut și nici nu am folosit alte nume și date de identificare")
    y -= 15
    c.drawString(36, y, "în afară de cele înscrise în prezenta cerere și îmi exprim acordul pentru prelucrarea datelor cu")
    y -= 15
    c.drawString(36, y, "caracter personal.")

    y -= 30
    c.rect(36, y - 2, 11, 11)
    c.drawString(54, y, "Depun personal certificatul de cazier judiciar necesar la dosarul de examinare pentru")
    y -= 15
    c.drawString(36, y, "obținerea permisului de conducere.")

    y -= 36
    c.setFont(font, 9.5)
    gdpr_lines = [
        "S.P.C.R.P.C.I.V. din cadrul Instituției Prefectului județul Vâlcea, înregistrat la Autoritatea Națională",
        "de Supraveghere a Prelucrării Datelor cu Caracter Personal cu nr. 4502, prelucrează datele cu caracter",
        "personal prin mijloace automatizate, cu privire la cazierul judiciar în scopul examinării pentru permisul",
        "de conducere. Informațiile înregistrate sunt destinate utilizării de către operator și sunt comunicate",
        "numai destinatarilor legali.",
        "Conform Regulamentului U.E. 679/2016 privind protecția persoanelor fizice în ceea ce privește",
        "prelucrarea datelor cu caracter personal și privind libera circulație a acestor date, beneficiați de dreptul",
        "de acces, de intervenție asupra datelor și de dreptul de a nu fi supus unei decizii individuale.",
    ]
    for gl in gdpr_lines:
        c.drawString(36, y, gl)
        y -= 15

    y -= 42
    c.setFont(font, 10.5)
    c.drawString(45, y, "Data  ...................................")
    c.drawRightString(w - 45, y, "Semnătura  ...................................")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_full_dosar(values: dict[str, str], orig_docs: list = None) -> tuple[Path, bytes]:

    """Genereaza toate cele 6 documente in folderul elevului de pe Desktop si returneaza si o arhiva ZIP."""
    _sid_a = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdba
    _sch_a = values.get("_school_dict") or _sdba.get_school(_sid_a)
    values = {k: (str(v).strip() if k == "email" else str(v).strip().upper()) for k, v in values.items() if not isinstance(v, dict)}
    values["_school_id"] = _sid_a; values["_school_dict"] = _sch_a
    DOSARE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{values.get('nume', 'ELEV')}_{values.get('prenume', '')}".strip()).strip("_")
    cnp = re.sub(r"\D+", "", values.get("cnp", ""))
    folder_name = f"{safe_name}_{cnp}" if cnp else safe_name
    sid_w = str(values.get("_school_id", 1))
    base_s = DOSARE_DIR if sid_w == "1" else (DOSARE_DIR / f"scoala_{sid_w}")
    elev_dir = base_s / folder_name
    elev_dir.mkdir(parents=True, exist_ok=True)

    docs_to_create = [
        ("1_Contract_scolarizare.docx", SABLON_DIR / "1_Contract_scolarizare.docx"),
        ("2_Cerere_inscriere.docx", SABLON_DIR / "2_Cerere_inscriere.docx"),
    ]

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for out_name, tpl_path in docs_to_create:
            import white_label_docs as _wld
            doc_bytes = _wld.brand_docx(render_docx(tpl_path, values), values.get("_school_dict"), values)
            (elev_dir / out_name).write_bytes(doc_bytes)
            zf.writestr(out_name, doc_bytes)

        caiet_bytes = generate_caiet_brosura_pdf(values)
        (elev_dir / "3_Caiet_cursant_brosura.pdf").write_bytes(caiet_bytes)
        (elev_dir / "date_elev.json").write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
        zf.writestr("3_Caiet_cursant_brosura.pdf", caiet_bytes)

        fisa_bytes = generate_fisa_scolarizare_pdf(values)
        (elev_dir / "4_Fisa_scolarizare.pdf").write_bytes(fisa_bytes)
        zf.writestr("4_Fisa_scolarizare.pdf", fisa_bytes)

        cerere_ex_bytes = generate_cerere_examinare_pdf(values)
        (elev_dir / "5_Cerere_examinare_DRPCIV.pdf").write_bytes(cerere_ex_bytes)
        zf.writestr("5_Cerere_examinare_DRPCIV.pdf", cerere_ex_bytes)

        cazier_bytes = generate_formular_cazier_pdf(values)
        (elev_dir / "6_Formular_cazier_GDPR.pdf").write_bytes(cazier_bytes)
        zf.writestr("6_Formular_cazier_GDPR.pdf", cazier_bytes)
        for fn, fb in (orig_docs or []):
            zf.writestr(f"Acte_Originale/{fn}", fb)

    return elev_dir, zip_buf.getvalue()

def generate_only_caiet_pdf(values: dict, target_folder: str = "") -> tuple:
    _sid_c = int(values.get("_school_id", 1) or 1)
    import saas_db as _sdbc
    _sch_c = values.get("_school_dict") or _sdbc.get_school(_sid_c)
    values["_school_id"] = _sid_c; values["_school_dict"] = _sch_c
    if target_folder:
        sid_w = str(values.get("_school_id", 1))
        base_s = (Path.home() / "Desktop" / "Dosare_Elevi") if sid_w == "1" else (Path.home() / "Desktop" / "Dosare_Elevi" / f"scoala_{sid_w}")
        out_dir = base_s / target_folder
        saved = {}
        if (out_dir / "date_elev.json").exists(): saved = json.loads((out_dir / "date_elev.json").read_text(encoding="utf-8"))
        elif "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc:
                _sr = _cc.execute("SELECT raw_json FROM students WHERE id=? AND school_id=?", (_stid, _sid_c)).fetchone()
                if _sr and _sr["raw_json"]: saved = json.loads(_sr["raw_json"])
        if saved:
            saved.update({k: v for k, v in values.items() if v})
            values = saved
        if "_stu_id_" in str(target_folder):
            _stid = int(str(target_folder).split("_stu_id_").pop(1))
            with _sdbc.conn() as _cc: _cc.execute("UPDATE students SET nr_registru=?, data_contract=?, nr_unic_arr=?, serie_grupa=?, raw_json=? WHERE id=? AND school_id=?", (values.get("nr_registru",""), values.get("data_contract",""), values.get("nr_unic_arr",""), values.get("serie_grupa",""), json.dumps({k:v for k,v in values.items() if not isinstance(v,dict)}, ensure_ascii=False), _stid, _sid_c))
    else:
        parts_n = [values.get("nume","").strip(), values.get("prenume","").strip(), values.get("cnp","").strip()]; safe_name = re.sub(r"[A-Za-z0-9_-]+", "_", "_".join([x for x in parts_n if x])).strip("_") or "Elev"
        out_dir = Path.home() / "Desktop" / "Dosare_Elevi" / safe_name
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / "3_Caiet_cursant_brosura.pdf"
    pdf_bytes = generate_caiet_brosura_pdf(values)
    pdf_path.write_bytes(pdf_bytes)
    return pdf_path, pdf_bytes
