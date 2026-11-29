import io, re, base64
from pathlib import Path
from docx import Document

def _rep_map(sch):
    if not sch or int(sch.get("id", 1)) == 1: return {}
    nm = (sch.get("name") or "").strip()
    cui = (sch.get("cui") or "").strip()
    arr = (sch.get("auth_arr") or "").strip()
    adr = (sch.get("address") or "").strip()
    tel = (sch.get("phone") or "").strip()
    m = {}
    if nm:
        m["S.C. DOMA IMPORT-EXPORT S.R.L."] = nm
        m["S.C. DOMA IMPORT EXPORT S.R.L."] = nm
        m["DOMA IMPORT-EXPORT S.R.L."] = nm
        m["DOMA IMPORT-EXPORT"] = nm
    if cui: m["4607359"] = cui
    if arr:
        m["Seria AS nr. 10426 / 04.11.2024"] = arr
        m["AS nr. 10426 / 04.11.2024"] = arr
        m["10426 / 04.11.2024"] = arr
    if adr:
        m["Str. Ferdinand nr. 62, Râmnicu Vâlcea, Jud. Vâlcea"] = adr
        m["Str. Ferdinand nr. 62, Ramnicu Valcea, Jud. Valcea"] = adr
        m["Str. Ferdinand nr. 62, Rm. Valcea"] = adr
        m["Str. Ferdinand nr. 62"] = adr
    if tel:
        m["0350 407 582"] = tel
        m["0350407582"] = tel
    return m

def brand_docx(docx_bytes, sch):
    mp = _rep_map(sch)
    if not mp: return docx_bytes
    doc = Document(io.BytesIO(docx_bytes))
    def _rp(p):
        for k, v in mp.items():
            if k in p.text:
                for r in p.runs:
                    if k in r.text: r.text = r.text.replace(k, v)
                if k in p.text: p.text = p.text.replace(k, v)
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
    if not sch or int(sch.get("id", 1)) == 1: return default_txt
    mp = _rep_map(sch)
    res = default_txt
    for k, v in mp.items(): res = res.replace(k, v)
    return res
