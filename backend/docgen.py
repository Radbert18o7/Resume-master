import os
import re
import shutil
from datetime import datetime
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

def sanitize_filename(name: str) -> str:
    return re.sub(r'[^a-zA-Z0-9]', '', name)

def generate_documents(master_profile: dict, final_result: dict, user_id: str):
    import supabase_store
    
    jid = final_result["job_id"]
    company_slug = sanitize_filename(final_result.get("company", "Company"))
    out_dir = f"outputs/{jid}_{company_slug}"
    os.makedirs(out_dir, exist_ok=True)
    
    # 1. Generate DOCX
    first_last = sanitize_filename(master_profile.get("personal_info", {}).get("full_name", "FirstLast").replace(" ", ""))
    
    version = 1
    while True:
        v_str = f"_v{version}" if version > 1 else ""
        docx_filename = f"{first_last}_{company_slug}_Resume{v_str}.docx"
        docx_path = os.path.join(out_dir, docx_filename)
        if not os.path.exists(docx_path):
            break
        version += 1
    
    doc = Document()

    # ── Page setup: narrow margins to maximise usable area ──────────────────
    for section in doc.sections:
        section.top_margin    = Inches(0.5)
        section.bottom_margin = Inches(0.5)
        section.left_margin   = Inches(0.6)
        section.right_margin  = Inches(0.6)

    # ── Helper: set paragraph spacing to near-zero ──────────────────────────
    def tight(para, space_before=0, space_after=2):
        from docx.shared import Pt
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        pf = para.paragraph_format
        pf.space_before = Pt(space_before)
        pf.space_after  = Pt(space_after)
        pf.line_spacing = Pt(12)         # single tight line spacing

    # ── Base font: Calibri 10pt ──────────────────────────────────────────────
    style_normal = doc.styles['Normal']
    style_normal.font.name = 'Calibri'
    style_normal.font.size = Pt(10)

    # ── Name Header ─────────────────────────────────────────────────────────
    name_para = doc.add_paragraph()
    name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name_run = name_para.add_run(master_profile.get("personal_info", {}).get("full_name", ""))
    name_run.bold = True
    name_run.font.size = Pt(15)
    tight(name_para, space_before=0, space_after=1)

    # ── Contact Info ─────────────────────────────────────────────────────────
    pi = master_profile.get("personal_info", {})
    contacts = [c for c in [pi.get("location"), pi.get("phone"), pi.get("email"),
                             pi.get("linkedin_url"), pi.get("portfolio_url")] if c]
    contact_para = doc.add_paragraph()
    contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    contact_run = contact_para.add_run(" | ".join(contacts))
    contact_run.font.size = Pt(9)
    tight(contact_para, space_before=0, space_after=3)

    # ── Section heading helper ───────────────────────────────────────────────
    def add_section_heading(text):
        h = doc.add_paragraph()
        run = h.add_run(text.upper())
        run.bold = True
        run.font.size = Pt(10)
        run.font.name = 'Calibri'
        # Horizontal rule effect via bottom border
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        pPr = h.paragraph_format.element.get_or_add_pPr()
        pBdr = OxmlElement('w:pBdr')
        bottom = OxmlElement('w:bottom')
        bottom.set(qn('w:val'), 'single')
        bottom.set(qn('w:sz'), '4')
        bottom.set(qn('w:space'), '1')
        bottom.set(qn('w:color'), '000000')
        pBdr.append(bottom)
        pPr.append(pBdr)
        tight(h, space_before=4, space_after=1)
        return h

    # ── Professional Summary ─────────────────────────────────────────────────
    add_section_heading("Professional Summary")
    summary_para = doc.add_paragraph(final_result["tailored_content"].get("tailored_summary", ""))
    summary_para.runs[0].font.size = Pt(10) if summary_para.runs else None
    tight(summary_para, space_after=2)

    # ── Core Skills ──────────────────────────────────────────────────────────
    add_section_heading("Core Skills")
    skills_text = ", ".join(final_result["tailored_content"].get("tailored_skills_order", []))
    skills_para = doc.add_paragraph(skills_text)
    tight(skills_para, space_after=2)

    # ── Professional Experience ───────────────────────────────────────────────
    add_section_heading("Professional Experience")
    for exp in final_result["tailored_content"].get("tailored_work_experience", []):
        # Role title line
        p = doc.add_paragraph()
        r1 = p.add_run(exp.get("title", ""))
        r1.bold = True
        r1.font.size = Pt(10)
        p.add_run("  |  ")
        r2 = p.add_run(exp.get("company", ""))
        r2.bold = True
        r2.font.size = Pt(10)
        loc = exp.get("location", "")
        if loc:
            p.add_run(f"  |  {loc}").font.size = Pt(10)
        tight(p, space_before=3, space_after=0)

        # Dates
        date_para = doc.add_paragraph()
        dr = date_para.add_run(f"{exp.get('start_date', '')} – {exp.get('end_date', '')}")
        dr.italic = True
        dr.font.size = Pt(9)
        tight(date_para, space_before=0, space_after=1)

        # Bullets
        for bullet in exp.get("bullets", []):
            bp = doc.add_paragraph(style='List Bullet')
            br = bp.add_run(bullet)
            br.font.size = Pt(10)
            tight(bp, space_before=0, space_after=1)

    # ── Education ────────────────────────────────────────────────────────────
    add_section_heading("Education")
    for edu in master_profile.get("education", []):
        p = doc.add_paragraph()
        er = p.add_run(f"{edu.get('degree')} in {edu.get('field')}")
        er.bold = True
        er.font.size = Pt(10)
        p.add_run(f", {edu.get('institution')} ({edu.get('start_date')} – {edu.get('end_date')})")
        tight(p, space_before=2, space_after=1)

    doc.save(docx_path)
    
    # Upload to Supabase Storage
    supabase_store.upload_file(user_id, jid, docx_path, docx_filename)
    final_result["docx_path"] = f"{jid}/{docx_filename}"

    # 2. Convert to PDF
    pdf_path = docx_path.replace(".docx", ".pdf")
    pdf_filename = docx_filename.replace(".docx", ".pdf")
    
    def convert_to_pdf(d_path, p_path, o_dir):
        try:
            from docx2pdf import convert
            convert(d_path, p_path)
        except Exception as e:
            print(f"docx2pdf failed for {d_path}: {e}. Trying LibreOffice...")
            try:
                import subprocess
                subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", o_dir, d_path], check=True)
            except Exception as e2:
                print(f"LibreOffice conversion failed for {d_path}: {e2}")

    convert_to_pdf(docx_path, pdf_path, out_dir)
    
    # Upload PDF
    if os.path.exists(pdf_path):
        supabase_store.upload_file(user_id, jid, pdf_path, pdf_filename)
        final_result["pdf_path"] = f"{jid}/{pdf_filename}"
    
    # --- Generate Cover Letter ---
    if final_result.get("cover_letter_text"):
        cl_version = 1
        while True:
            cl_v_str = f"_v{cl_version}" if cl_version > 1 else ""
            cl_filename = f"{first_last}_{company_slug}_CoverLetter{cl_v_str}.docx"
            cl_docx_path = os.path.join(out_dir, cl_filename)
            if not os.path.exists(cl_docx_path):
                break
            cl_version += 1
        
        cl_doc = Document()
        for section in cl_doc.sections:
            section.top_margin = Inches(1)
            section.bottom_margin = Inches(1)
            section.left_margin = Inches(1)
            section.right_margin = Inches(1)
            
        cl_style = cl_doc.styles['Normal']
        cl_font = cl_style.font
        cl_font.name = 'Calibri'
        cl_font.size = Pt(11)

        # Name Header
        cl_name_para = cl_doc.add_paragraph()
        cl_name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cl_name_run = cl_name_para.add_run(master_profile.get("personal_info", {}).get("full_name", ""))
        cl_name_run.bold = True
        cl_name_run.font.size = Pt(16)
        
        # Contact Info
        cl_contact_para = cl_doc.add_paragraph()
        cl_contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cl_contact_para.add_run(" | ".join(contacts))
        
        cl_doc.add_paragraph("") # empty line
        cl_doc.add_paragraph(datetime.now().strftime("%B %d, %Y"))
        cl_doc.add_paragraph("") # empty line
        
        for paragraph in final_result["cover_letter_text"].split("\n\n"):
            if paragraph.strip():
                cl_doc.add_paragraph(paragraph.strip())

        cl_doc.save(cl_docx_path)
        supabase_store.upload_file(user_id, jid, cl_docx_path, cl_filename)
        final_result["cl_docx_path"] = f"{jid}/{cl_filename}"
        
        cl_pdf_path = cl_docx_path.replace(".docx", ".pdf")
        cl_pdf_filename = cl_filename.replace(".docx", ".pdf")
        convert_to_pdf(cl_docx_path, cl_pdf_path, out_dir)
        if os.path.exists(cl_pdf_path):
            supabase_store.upload_file(user_id, jid, cl_pdf_path, cl_pdf_filename)
            final_result["cl_pdf_path"] = f"{jid}/{cl_pdf_filename}"

    # --- Generate Easy Apply Answers ---
    if final_result.get("easy_apply_text"):
        ea_filename = f"{company_slug}_EasyApply_Answers.txt"
        ea_path = os.path.join(out_dir, ea_filename)
        with open(ea_path, "w", encoding="utf-8") as f:
            f.write(final_result["easy_apply_text"])
        supabase_store.upload_file(user_id, jid, ea_path, ea_filename)
        final_result["ea_txt_path"] = f"{jid}/{ea_filename}"

    # 3. Save report
    import json
    report_path = os.path.join(out_dir, "match_report.json")
    with open(report_path, "w") as f:
        json.dump(final_result, f, indent=2)
    supabase_store.upload_file(user_id, jid, report_path, "match_report.json")
    
    # Cleanup local temporary directory
    try:
        shutil.rmtree(out_dir)
    except Exception as e:
        print(f"Failed to cleanup temp dir {out_dir}: {e}")

def create_batch_zip(job_ids: list, results: list):
    import zipfile
    import csv
    
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"outputs/batch_{stamp}.zip"
    
    # Create summary CSV in a temp file
    summary_path = f"outputs/summary_{stamp}.csv"
    with open(summary_path, "w", newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["Company", "Title", "Match Score", "Missing Keywords"])
        for r in results:
            writer.writerow([r.get("company"), r.get("title"), r.get("match_score_percent"), ", ".join(r.get("ats_report", {}).get("missing_keywords", []))])
            
    with zipfile.ZipFile(zip_filename, 'w') as zf:
        zf.write(summary_path, arcname="summary.csv")
        for r in results:
            jid = r["job_id"]
            company_slug = sanitize_filename(r.get("company", "Company"))
            out_dir = f"outputs/{jid}_{company_slug}"
            for root, dirs, files in os.walk(out_dir):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = f"{company_slug}/{file}"
                    zf.write(file_path, arcname=arcname)
                    
    os.remove(summary_path)
    # Save the batch filename in the results so the frontend can link it
    for r in results:
        r["batch_zip"] = f"batch_{stamp}.zip"

def generate_interview_prep_doc(text: str, out_dir: str, filename: str, user_id: str, job_id: str) -> str:
    path = os.path.join(out_dir, filename)
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)
        
    doc.add_heading("STAR Method Interview Prep", level=1)
    
    for paragraph in text.split("\n"):
        if paragraph.strip():
            doc.add_paragraph(paragraph.strip())

    doc.save(path)
    
    import supabase_store
    supabase_store.upload_file(user_id, job_id, path, filename)
    
    try:
        shutil.rmtree(out_dir)
    except Exception:
        pass
        
    return path
