import io, re, base64
from pathlib import Path
from docx import Document

def _rep_pairs(sch, vals=None):
    vals = vals or {}
    out = []
    inst = (vals.get("instructor_auto") or "").strip()
    prof = (vals.get("profesor_legislatie") or "").strip()
    if inst:
        out.append((r"Instructor\s*:\s*\.{4,}", f"Instructor: {inst}"))
        out.append((r"instructorul auto\s*\.{4,}", f"instructorul auto {inst}"))
        out.append((r"INSTRUCTOR AUTO DE\s*\.{4,}", f"INSTRUCTOR AUTO DE {inst}"))
    if prof:
        out.append((r"Profesor\s*:\s*\.{4,}", f"Profesor: {prof}"))
        out.append((r"PROFESOR DE\s*\.{4,}", f"PROFESOR DE {prof}"))
    if not sch or int(sch.get("id", 1)) == 1: return out
    nm = (sch.get("name") or "").strip()
    cui = (sch.get("cui") or "").strip()
    arr = (sch.get("auth_arr") or "").strip()
    adr = (sch.get("address") or "").strip()
    tel = (sch.get("phone") or "").strip()
    if nm:
        out.append((r"S\.?C\.?\s*DOMA\s+IMPORT[\s\-]*EXPORT\s+S\.?R\.?L\.?", nm))
        out.append((r"DOMA\s+IMPORT[\s\-]*EXPORT", nm))
    if cui: out.append((r"4607359", cui))
    if arr:
        out.append((r"seria\s+AS\s+nr\.?\s*10426\s*/\s*04\.11\.2024", arr))
        out.append((r"AS\s+10426", arr))
    if adr:
        out.append((r"(?:Ramnicu|Râmnicu)\s+V(?:a|â)lcea,?\s*Str\.?\s*Ferdinand\s+nr\.?\s*62(?:,?\s*Jud\.?\s*V(?:a|â)lcea)?", adr))
        out.append((r"Str\.?\s*Ferdinand,?\s*nr\.?\s*62(?:,?\s*R(?:a|â)mnicu\s+V(?:a|â)lcea)?", adr))
    if tel: out.append((r"0350\s*407\s*582", tel))
    return out

def _apply_re(txt, pairs):
    for pat, rep in pairs:
        txt = re.sub(pat, rep, txt, flags=re.IGNORECASE)
    return txt

def brand_docx(docx_bytes, sch, vals=None):
    pairs = _rep_pairs(sch, vals)
    if not pairs: return docx_bytes
    doc = Document(io.BytesIO(docx_bytes))
    def _rp(p):
        new_t = _apply_re(p.text, pairs)
        if new_t != p.text:
            if p.runs:
                p.runs[0].text = new_t
                for r in p.runs[1:]: r.text = ""
            else:
                p.text = new_t
    for p in doc.paragraphs: _rp(p)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs: _rp(p)
    for sec in doc.sections:
        for p in sec.header.paragraphs: _rp(p)
        for p in sec.footer.paragraphs: _rp(p)
    out = io.BytesIO(); doc.save(out); return out.getvalue()

def get_logo_for_values(values, default_path):
    sch = values.get("_school_dict") or {}
    if not sch or int(sch.get("id", 1)) == 1: return default_path
    if sch.get("logo_b64"):
        tmp = Path("/tmp" if Path("/tmp").exists() else ".") / f"logo_sch_{sch['id']}.png"
        tmp.write_bytes(base64.b64decode(sch["logo_b64"]))
        return tmp
    lp = Path(sch.get("logo_path") or "")
    return lp if lp.exists() else default_path

def sd(values, default_txt):
    sch = values.get("_school_dict") or {}
    return _apply_re(default_txt, _rep_pairs(sch, values))
