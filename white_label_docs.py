import io, re, base64, zipfile
from pathlib import Path
from docx import Document

def _extract_judet(sch, vals=None):
    vals = vals or {}; sch = sch or {}
    if int(sch.get("id", 1)) == 1: return "VÂLCEA"
    adr = (sch.get("address") or "").strip()
    for pat in (r"jud\.\s*([^,;\n]+)", r"judetul\s+([^,;\n]+)", r"județul\s+([^,;\n]+)"):
        m = re.search(pat, adr, flags=re.IGNORECASE)
        if m: return m.group(1).strip().upper()
    if "BUCURESTI" in adr.upper() or "BUCUREȘTI" in adr.upper(): return "BUCUREȘTI"
    j_el = (vals.get("judet") or "").strip().upper()
    return j_el if j_el else "................"

def _rep_pairs(sch, vals=None):
    vals = vals or {}; sch = sch or {}; out = []
    inst = (vals.get("instructor_auto") or "").strip()
    prof = (vals.get("profesor_legislatie") or "").strip()
    dirc = (vals.get("director_name") or sch.get("director_name") or "").strip()
    secr = (vals.get("secretary_name") or sch.get("secretary_name") or "").strip()
    if inst:
        out.extend([(r"Instructor\s*:\s*\.{4,}", f"Instructor: {inst}"), (r"instructorul auto\s*\.{4,}", f"instructorul auto {inst}"), (r"INSTRUCTOR AUTO DE\s*\.{4,}", f"INSTRUCTOR AUTO DE {inst}")])
    if prof: out.extend([(r"Profesor\s*:\s*\.{4,}", f"Profesor: {prof}"), (r"PROFESOR DE\s*\.{4,}", f"PROFESOR DE {prof}")])
    if dirc:
        out.extend([(r"Director\s*:\s*\.{4,}", f"Director: {dirc}"), (r"reprezentat[aÄ]\s+prin\s*\.{4,}", f"reprezentatÄ prin {dirc}")])
    if secr: out.append((r"Secretar\s*:\s*\.{4,}", f"Secretar: {secr}"))
    if int(sch.get("id", 1)) == 1:
        out.extend([(r"S\.?C\.?\s*DOMA\s+IMPORT[\s\-]*EXPORT\s+S\.?R\.?L\.?", "S.C. DOMA IMPORT-EXPORT S.R.L."), (r"4607359", "4607359"), (r"J38/868/1993", "J38/868/1993"), (r"seria\s+AS,?\s*nr\.?\s*10426", "seria AS, nr. 10426"), (r"04\.11\.2024", "04.11.2024"), (r"MATEI\s+GHEORGHE", "MATEI GHEORGHE")])
        return out
    out.append((r"MATEI\s+GHEORGHE", dirc.upper() if dirc else "............................"))
    nm = (sch.get("name") or "ÈCOALA DE ÈOFERI").strip()
    cui = (sch.get("cui") or "................").strip()
    rc = (sch.get("reg_com") or "................").strip()
    arr = (sch.get("auth_arr") or "................").strip()
    adt = (sch.get("arr_date") or "................").strip()
    em = (sch.get("email") or "................").strip()
    adr = (sch.get("address") or "................").strip()
    tel = (sch.get("phone") or "................").strip()
    cats = (sch.get("categories") or "AM, A1, A2, A, B, BE, C, CE").strip()
    jud = _extract_judet(sch, vals)
    out.extend([
        (r"S\.?C\.?\s*DOMA\s+IMPORT[\s\-]*EXPORT\s+S\.?R\.?L\.?", nm),
        (r"S\.?C\.?\s*DOMA\s+IMPORT[\s\-]*EXPORT", nm),
        (r"DOMA\s+IMPORT[\s\-]*EXPORT", nm),
        (r"S\.?C\.?\s*DOMA", nm),
        (r"4607359", cui),
        (r"J38/868/1993", rc),
        (r"seria\s+AS,?\s*nr\.?\s*10426\s*emis[aÄ]\s+de\s+ARR,?\s*valabil[aÄ]\s+din\s+04\.11\.2024", f"{arr} emisÄ de ARR, valabilÄ din {adt}"),
        (r"seria\s+AS,?\s*nr\.?\s*10426\s+valabil[aÄ]\s+din\s+04\.11\.2024", f"{arr} valabilÄ din {adt}"),
        (r"seria\s+AS,?\s*nr\.?\s*10426\s*/\s*04\.11\.2024", f"{arr} / {adt}"),
        (r"seria\s+AS,?\s*nr\.?\s*10426", arr),
        (r"AS\s+10426", arr),
        (r"04\.11\.2024", adt),
        (r"domaimportexport2007@yahoo\.com", em),
        (r"AM,\s*A1,\s*A2,\s*A,\s*B,\s*BE,\s*C,\s*CE", cats),
        (r"Ramnicu\s+Valcea,?\s*Str\.?\s*Ferdinand\s+nr\.?\s*62,?\s*Jud\.?\s*Valcea", adr),
        (r"RÃ¢mnicu\s+VÃ¢lcea,?\s*Str\.?\s*Ferdinand\s+nr\.?\s*62,?\s*Jud\.?\s*VÃ¢lcea", adr),
        (r"Str\.?\s*Ferdinand,?\s*nr\.?\s*62,?\s*RÃ¢mnicu\s+VÃ¢lcea,?\s*Jud\.?\s*VÃ¢lcea", adr),
        (r"Str\.?\s*Ferdinand,?\s*nr\.?\s*62", adr),
        (r"0350\s*407\s*582", tel),
        (r"Jude[tÈ]ului\s+V[ÃA]LCEA", f"JudeÈului {jud}"),
        (r"jude[tÈ]ul\s+V[Ã¢a]lcea", f"judeÈul {jud.title()}"),
    ])
    return out
def _apply_re(txt, pairs):
    for pat, rep in pairs: txt = re.sub(pat, rep, txt, flags=re.IGNORECASE)
    return txt

def brand_docx(docx_bytes, sch, vals=None):
    pairs = _rep_pairs(sch, vals)
    if not pairs: return docx_bytes
    doc = Document(io.BytesIO(docx_bytes))
    def _rp(p):
        orig = p.text
        new_t = _apply_re(orig, pairs)
        if new_t != orig:
            prev_b = [r.text for r in p.runs if r.bold and len(r.text.strip()) >= 2]
            bold_vals = prev_b + [rep for _, rep in pairs if rep and len(rep) >= 3 and rep in new_t]
            parts = [new_t]
            for bv in sorted(set(bold_vals), key=len, reverse=True):
                nxt = []
                for seg in parts:
                    if seg in bold_vals: nxt.append(seg); continue
                    sp = seg.split(bv)
                    for k, chunk in enumerate(sp):
                        if chunk: nxt.append(chunk)
                        if k < len(sp) - 1: nxt.append(bv)
                parts = nxt
            fn = p.runs[0].font.name if p.runs else "Times New Roman"
            fs = p.runs[0].font.size if p.runs else None
            for r in p.runs: r.text = ""
            for seg in parts:
                nr = p.add_run(seg)
                if fn: nr.font.name = fn
                if fs: nr.font.size = fs
                if seg in bold_vals: nr.bold = True
    for p in doc.paragraphs: _rp(p)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs: _rp(p)
    for sec in doc.sections:
        for p in sec.header.paragraphs: _rp(p)
        for p in sec.footer.paragraphs: _rp(p)
    out = io.BytesIO(); doc.save(out); raw = out.getvalue()
    if int((sch or {}).get("id", 1)) != 1 and (sch or {}).get("logo_b64"):
        logo_raw = base64.b64decode(sch["logo_b64"].split(",",1)[-1])
        zin = zipfile.ZipFile(io.BytesIO(raw), "r")
        zout_buf = io.BytesIO()
        with zipfile.ZipFile(zout_buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename.startswith("word/media/"): zout.writestr(item, logo_raw)
                else: zout.writestr(item, zin.read(item.filename))
        raw = zout_buf.getvalue()
    return raw
def get_logo_for_values(values, default_path):
    sch = values.get("_school_dict") or {}
    if not sch or int(sch.get("id", 1)) == 1: return default_path
    default_path = Path("__none__")
    if sch.get("logo_b64"):
        tmp = Path("/tmp" if Path("/tmp").exists() else ".") / f"logo_sch_{sch['id']}.png"
        tmp.write_bytes(base64.b64decode(sch["logo_b64"].split(",",1)[-1]))
        return tmp
    lp = Path(sch.get("logo_path") or "")
    return lp if lp.exists() else default_path

def sd(values, default_txt):
    sch = values.get("_school_dict") or {}
    return _apply_re(default_txt, _rep_pairs(sch, values))
