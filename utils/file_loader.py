import os
import json
import zipfile
import tempfile
from pathlib import Path

import pandas as pd
from pypdf import PdfReader
from docx import Document
from pptx import Presentation

from tkinter import Tk
from tkinter.filedialog import askopenfilenames


def select_files_gui():
    """
    Opens native file picker (Finder / Explorer)
    Returns list of selected file paths
    """

    root = Tk()
    root.withdraw()  # hide main window

    file_paths = askopenfilenames(
        title="Select Files for QA Analysis",
        filetypes=[
            ("All Files", "*.*"),
            ("PDF", "*.pdf"),
            ("Word", "*.docx"),
            ("Excel", "*.xlsx"),
            ("CSV", "*.csv"),
            ("Text", "*.txt"),
            ("ZIP", "*.zip"),
        ]
    )

    return list(file_paths)

def read_txt(path):
    return Path(path).read_text(errors="ignore")


def read_pdf(path):
    reader = PdfReader(path)
    return "\n".join(
        page.extract_text() or ""
        for page in reader.pages
    )


def read_docx(path):
    doc = Document(path)
    return "\n".join(p.text for p in doc.paragraphs)


def read_pptx(path):
    prs = Presentation(path)
    text = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                text.append(shape.text)
    return "\n".join(text)


def read_csv(path):
    return pd.read_csv(path).to_string()


def read_excel(path):
    xls = pd.ExcelFile(path)
    output = []
    for sheet in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name=sheet)
        output.append(f"\n# SHEET: {sheet}\n{df.to_string()}")
    return "\n".join(output)


def load_file(path):
    ext = Path(path).suffix.lower()

    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".docx":
        return read_docx(path)
    if ext == ".pptx":
        return read_pptx(path)
    if ext == ".csv":
        return read_csv(path)
    if ext in [".xls", ".xlsx"]:
        return read_excel(path)
    if ext == ".json":
        return json.dumps(json.loads(read_txt(path)), indent=2)
    if ext in [".txt", ".log", ".yaml", ".yml", ".xml"]:
        return read_txt(path)

    return f"[Unsupported file: {path}]"


def load_uploaded_documents():
    print("\n📁 Upload files (enter path, blank to finish)")
    files = []

    while True:
        p = input("File: ").strip()
        if not p:
            break
        files.append(p)

    content = ""

    for f in files:
        if f.endswith(".zip"):
            with zipfile.ZipFile(f, 'r') as z:
                extract_dir = "extracted_files"
                z.extractall(extract_dir)

                for root, _, fs in os.walk(extract_dir):
                    for file in fs:
                        content += load_file(os.path.join(root, file)) + "\n"
        else:
            content += load_file(f) + "\n"

    return content


def extract_text_from_uploaded_file(uploaded_file):
    """
    Extract text from a Streamlit uploaded file object using existing parser logic.

    Supports the same formats as load_file().
    """
    suffix = Path(uploaded_file.name).suffix.lower()

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        temp_path = tmp.name

    try:
        return load_file(temp_path)
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass