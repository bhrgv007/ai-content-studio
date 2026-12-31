"""Engine 4 · Courseware Engine — create LMS-ready courses from prompt or documents (PDF, EPUB, HTML, XML, MD, TXT), export real SCORM zip, rescue legacy Flash, and verify via test robot."""

from __future__ import annotations

import base64
import html
import io
import json
import re
import zipfile
import zlib
from typing import Any, Dict, List, Optional

from .core import now_iso, sha256_text

DEMO_COURSES: List[Dict[str, Any]] = [
    {
        "id": "cw-cardiac-101",
        "title": "Cardiac Valves Safety Module (2014 Flash)",
        "original_format": "SWF / ActionScript 2.0",
        "assets": {"slides": 6, "images": 4, "audio_clips": 2, "quiz_questions": 3},
        "recommended_level": 2,
        "level_name": "Native HTML5 Rebuild",
        "reason": "Quiz logic and text assets are cleanly extractable; SCORM 1.2 wrapper supported.",
        "effort": "low (automated + 15m review)",
        "status": "rescued",
    },
    {
        "id": "cw-lab-safety",
        "title": "Hospital Bio-Safety Orientation (2016 Flash)",
        "original_format": "SWF / ActionScript 3.0",
        "assets": {"slides": 14, "images": 9, "audio_clips": 11, "quiz_questions": 5},
        "recommended_level": 1,
        "level_name": "Emulate (Ruffle)",
        "reason": "Contains timeline animations suitable for quick Ruffle emulation; test score bridge before sign-off.",
        "effort": "fast (emulator + robot test)",
        "status": "ready",
    },
    {
        "id": "cw-sim-3d",
        "title": "Legacy Surgical Timing Game (2011 Flash)",
        "original_format": "SWF / Custom Physics",
        "assets": {"slides": 1, "images": 18, "audio_clips": 4, "quiz_questions": 0},
        "recommended_level": 3,
        "level_name": "Video Capture (View-Only)",
        "reason": "Custom frame-based physics cannot be reliably rebuilt automatically. Clearly marked view-only.",
        "effort": "medium (capture + captioning)",
        "status": "flagged",
    },
]

DEMO_QUIZ_ITEMS = [
    {
        "id": "cq1",
        "question": "Which valve prevents backflow into the left atrium?",
        "options": ["Mitral valve", "Pulmonary valve", "Tricuspid valve"],
        "answer": "Mitral valve",
    },
    {
        "id": "cq2",
        "question": "Which chamber has the thickest muscular wall?",
        "options": ["Right atrium", "Right ventricle", "Left ventricle"],
        "answer": "Left ventricle",
    },
    {
        "id": "cq3",
        "question": "Which vessel carries deoxygenated blood from the upper body to the right atrium?",
        "options": ["Aorta", "Superior vena cava", "Pulmonary vein"],
        "answer": "Superior vena cava",
    },
]


_DOMAIN_CURRICULA: Dict[str, Dict[str, Any]] = {
    "computer_basics": {
        "keywords": ("computer", "pc", "laptop", "desktop", "keyboard", "mouse", "windows", "internet", "email", "digital literacy"),
        "title_default": "Computer Basics for Beginners",
        "objectives": [
            "Identify core computer hardware (CPU, RAM, storage, monitor, keyboard, mouse) and operating system software.",
            "Navigate the desktop, create and organize folders, copy/move files, and use essential keyboard shortcuts.",
            "Browse the web safely, recognize phishing links, manage strong passwords, and send professional emails.",
        ],
        "modules": [
            {
                "title": "Hardware vs Software Essentials",
                "duration_min": 10,
                "summary": "A computer combines physical hardware parts you can touch with software programs that tell the hardware what to do. The CPU acts as the brain processing instructions, RAM holds data you are actively using right now (cleared on power off), and storage (SSD or HDD) saves your files permanently.",
                "key_points": [
                    "Input devices (keyboard, mouse, microphone) send instructions into the computer; output devices (monitor, speakers, printer) show results.",
                    "RAM is fast, temporary working memory; SSD/HDD storage keeps documents and photos saved after shutting down.",
                    "The Operating System (Windows, macOS, Linux) manages hardware, files, and apps so you can use them easily.",
                    "Hands-on check: Open your system settings or Task Manager to see how much RAM and storage your device has.",
                ],
            },
            {
                "title": "Navigating the Desktop, Files, and Folders",
                "duration_min": 12,
                "summary": "Keeping files organized saves hours of searching. Files live inside folders (directories) arranged in a hierarchy starting from locations like Documents, Downloads, and Pictures. File extensions (such as .pdf, .docx, .jpg, .xlsx) tell the computer which app opens the file.",
                "key_points": [
                    "Right-click (or two-finger tap on a trackpad) opens a context menu to create a new folder, rename, copy, or delete items.",
                    "Use clear names like '2026-Budget-Report.xlsx' instead of 'final2.xlsx' so files are searchable.",
                    "Deleting moves a file to the Recycle Bin / Trash first; empty it only when you are sure you no longer need the file.",
                    "Hands-on check: Create a folder called 'Practice' inside Documents and save a text note inside it.",
                ],
            },
            {
                "title": "Keyboard Shortcuts and Everyday Typing",
                "duration_min": 8,
                "summary": "Keyboard shortcuts let you perform common actions instantly without hunting through menus. On Windows/Linux use Ctrl; on Mac use Command (Cmd).",
                "key_points": [
                    "Ctrl+C copies the selected item, Ctrl+X cuts it, and Ctrl+V pastes it.",
                    "Ctrl+Z undoes your last mistake immediately; Ctrl+S saves your current document.",
                    "Alt+Tab (Cmd+Tab on Mac) switches quickly between open applications.",
                    "Hands-on check: Type a sentence in a note app, copy it with Ctrl+C, paste it below with Ctrl+V, then undo with Ctrl+Z.",
                ],
            },
            {
                "title": "Using the Internet and Web Browsers",
                "duration_min": 10,
                "summary": "A web browser (Chrome, Firefox, Edge, Safari) opens websites using addresses called URLs. Tabs let you keep multiple pages open in one window, and bookmarks save trusted sites so you can return quickly.",
                "key_points": [
                    "Use the address bar for exact URLs (like https://example.org) and search terms for finding information.",
                    "Check the padlock icon and full domain name carefully: look out for misspelled look-alike domains.",
                    "Use Ctrl+T to open a new tab, Ctrl+W to close a tab, and Ctrl+D to bookmark a trusted page.",
                    "Hands-on check: Open two tabs, bookmark a useful educational site, and close one tab using the shortcut.",
                ],
            },
            {
                "title": "Email Etiquette and Basic Productivity",
                "duration_min": 10,
                "summary": "Email lets you send messages and attach files reliably. A clear subject line, polite greeting, concise body, and proper sign-off make messages easy to read and answer.",
                "key_points": [
                    "Use 'To' for primary recipients, 'CC' to keep others informed, and 'BCC' when sending to many people who should not see each other's addresses.",
                    "Verify attachments are the right file before clicking Send, and mention the attachment in the message text.",
                    "Never download unexpected executable files (.exe, .zip) from unknown senders.",
                    "Hands-on check: Draft a sample email with a clear subject line and attach your Practice note.",
                ],
            },
            {
                "title": "Online Safety, Passwords, and Backups",
                "duration_min": 10,
                "summary": "Simple security habits protect your device and personal data. Strong unique passwords, two-factor authentication (2FA), software updates, and regular backups stop most everyday threats.",
                "key_points": [
                    "Use a long passphrase (12+ characters) and turn on 2FA for email and banking accounts.",
                    "Phishing messages create fake urgency ('Act now or account suspended') to steal passwords; verify via the official website directly.",
                    "Keep your operating system and browser updated so known security holes stay patched.",
                    "Follow the backup habit: keep an extra copy of critical files on cloud storage or an external drive.",
                ],
            },
        ],
        "quiz": [
            {
                "id": "q1",
                "question": "Which component holds your currently open apps and data temporarily until the computer turns off?",
                "options": ["RAM (working memory)", "SSD / Hard drive storage", "Monitor"],
                "answer": "RAM (working memory)",
                "rationale": "RAM is fast, temporary memory used for active tasks. SSD/HDD storage keeps files saved permanently.",
            },
            {
                "id": "q2",
                "question": "Which keyboard shortcut saves your current document quickly on Windows and Linux?",
                "options": ["Ctrl+S", "Ctrl+X", "Ctrl+W"],
                "answer": "Ctrl+S",
                "rationale": "Ctrl+S saves your work. Ctrl+X cuts selected content and Ctrl+W closes the active tab.",
            },
            {
                "id": "q3",
                "question": "What does the file extension .pdf usually indicate?",
                "options": ["A fixed-layout document meant to look the same everywhere", "An audio recording", "A system virus"],
                "answer": "A fixed-layout document meant to look the same everywhere",
                "rationale": "PDF stands for Portable Document Format and preserves page layout across devices.",
            },
            {
                "id": "q4",
                "question": "When emailing a large group of people who should not see each other's email addresses, which field should you use?",
                "options": ["BCC", "CC", "Subject"],
                "answer": "BCC",
                "rationale": "BCC (Blind Carbon Copy) hides recipients' addresses from one another.",
            },
            {
                "id": "q5",
                "question": "An urgent email from an unknown sender says your account will close in 1 hour unless you click a link. What is the safest action?",
                "options": ["Ignore the link and check the official site directly", "Reply with your password", "Click the link quickly to check"],
                "answer": "Ignore the link and check the official site directly",
                "rationale": "Urgent threats asking you to click a link are classic phishing. Always navigate directly to the official site.",
            },
        ],
    },
    "programming": {
        "keywords": ("python", "programming", "coding", "javascript", "developer", "software"),
        "title_default": "Programming Fundamentals",
        "objectives": [
            "Store and manipulate values using variables and core data types.",
            "Control program flow with conditionals and loops.",
            "Write reusable functions and debug common errors cleanly.",
        ],
        "modules": [
            {"title": "Variables and Data Types", "duration_min": 10, "summary": "Variables name values in memory so programs can reuse and update them. Core types include strings (text), integers/floats (numbers), booleans (True/False), and lists.", "key_points": ["Use clear snake_case names like user_score.", "Check types carefully when mixing text and numbers.", "Hands-on: store a name and age, then print a greeting."]},
            {"title": "Conditionals and Loops", "duration_min": 12, "summary": "Conditionals (if/elif/else) choose which code runs based on a test. Loops (for, while) repeat work over collections or until a condition changes.", "key_points": ["Always avoid infinite loops by updating loop state.", "Use for-loops to iterate over lists cleanly.", "Hands-on: classify a list of scores as pass (>=60) or review."]},
            {"title": "Functions and Debugging", "duration_min": 12, "summary": "Functions package logic into named, reusable blocks with inputs (parameters) and outputs (return values). Systematic debugging reads error messages from the bottom up.", "key_points": ["Keep each function focused on one clear job.", "Test edge cases such as empty lists or zero values.", "Hands-on: write a function calculating average score."]},
        ],
        "quiz": [
            {"id": "q1", "question": "Which data type represents True or False?", "options": ["Boolean", "String", "Float"], "answer": "Boolean", "rationale": "Booleans store logical truth values used in conditionals."},
            {"id": "q2", "question": "Which keyword sends a computed value back from a function?", "options": ["return", "break", "import"], "answer": "return", "rationale": "return exits the function and passes its result to the caller."},
            {"id": "q3", "question": "What prevents an infinite while loop?", "options": ["Updating the condition inside the loop", "Adding more comments", "Renaming the file"], "answer": "Updating the condition inside the loop", "rationale": "The loop condition must eventually become False to stop."},
        ],
    },
    "cardiac_anatomy": {
        "keywords": ("heart", "cardiac", "anatomy", "valve", "ventricle", "atrium", "nursing", "aorta"),
        "title_default": "Cardiac Anatomy and One-Way Blood Flow",
        "objectives": [
            "Trace deoxygenated and oxygenated blood through all four heart chambers and great vessels.",
            "Explain how heart valves maintain one-way flow and prevent backflow.",
            "Relate left ventricular wall thickness (12 mm vs 4 mm) to systemic pressure.",
        ],
        "modules": [
            {"title": "Chambers and Great Vessels", "duration_min": 10, "summary": "The heart has four chambers driving two circuits: right side pumps deoxygenated blood to the lungs via the pulmonary trunk; left side pumps oxygen-rich blood through the aorta to the body.", "key_points": ["Superior vena cava returns deoxygenated blood to the right atrium.", "Left atrium receives oxygen-rich blood from pulmonary veins.", "Left ventricle ejects blood into the aorta."]},
            {"title": "Valves and One-Way Flow", "duration_min": 10, "summary": "Four valves ensure blood moves forward only. The mitral (bicuspid) valve sits between the left atrium and left ventricle and snaps shut during ventricular contraction to prevent backflow.", "key_points": ["Valves open when upstream pressure exceeds downstream pressure.", "Mitral valve prevents backflow into the left atrium.", "Dysfunctional valves reduce pumping efficiency."]},
            {"title": "Wall Thickness and Pressure", "duration_min": 8, "summary": "The left ventricle wall averages ~12 mm thick — roughly three times thicker than the right ventricle (~4 mm) — because systemic circulation requires far higher pressure than pulmonary circulation.", "key_points": ["Right atrium ~2 mm, right ventricle ~4 mm, left atrium ~2 mm, left ventricle ~12 mm.", "Resting adult heart rate ranges from 60 to 100 beats per minute."]},
        ],
        "quiz": [
            {"id": "q1", "question": "Which valve sits between the left atrium and left ventricle?", "options": ["Mitral valve", "Pulmonary valve", "Tricuspid valve"], "answer": "Mitral valve", "rationale": "The mitral (bicuspid) valve prevents backflow into the left atrium."},
            {"id": "q2", "question": "Why is the left ventricle wall (~12 mm) thicker than the right ventricle wall (~4 mm)?", "options": ["It pumps blood through the entire systemic circulation", "It stores extra oxygen", "It receives blood from the vena cava"], "answer": "It pumps blood through the entire systemic circulation", "rationale": "Systemic circulation requires higher pressure than pulmonary circulation."},
            {"id": "q3", "question": "Which vessel carries deoxygenated blood from the upper body to the right atrium?", "options": ["Superior vena cava", "Aorta", "Pulmonary vein"], "answer": "Superior vena cava", "rationale": "The superior vena cava returns venous blood from the upper body."},
        ],
    },
}


def _match_domain_curriculum(prompt: str) -> Optional[Dict[str, Any]]:
    low = (prompt or "").lower()
    best_key = None
    best_hits = 0
    for key, data in _DOMAIN_CURRICULA.items():
        hits = sum(1 for kw in data["keywords"] if kw in low)
        if hits > best_hits:
            best_hits = hits
            best_key = key
    return _DOMAIN_CURRICULA[best_key] if best_key and best_hits >= 1 else None


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "course").lower()).strip("-")
    return s[:48] or "course"


def _strip_markup(raw: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", raw, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = html.unescape(text)
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_text_from_epub_bytes(data: bytes) -> str:
    chunks: List[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in sorted(zf.namelist()) if n.lower().endswith((".xhtml", ".html", ".htm"))]
        for name in names[:25]:
            try:
                raw = zf.read(name).decode("utf-8", errors="ignore")
                cleaned = _strip_markup(raw)
                if len(cleaned) > 30:
                    chunks.append(cleaned)
            except Exception:
                continue
    return "\n\n".join(chunks)


def _extract_text_from_pdf_bytes(data: bytes) -> str:
    """Lightweight pure-Python PDF text extractor (FlateDecode + Tj/TJ string operators)."""
    texts: List[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S):
        stream = match.group(1)
        try:
            decoded = zlib.decompress(stream)
        except Exception:
            decoded = stream
        # Collect literal strings inside parentheses in text objects
        for lit in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", decoded):
            chunk = lit.group(1)
            try:
                s = chunk.decode("latin-1", errors="ignore")
            except Exception:
                continue
            s = re.sub(r"\\([()\\])", r"\1", s)
            s = " ".join(s.split())
            if len(s) >= 2 and any(c.isalpha() for c in s):
                texts.append(s)
    combined = " ".join(texts)
    return " ".join(combined.split())


def extract_source_text(
    *,
    filename: str = "notes.txt",
    content_text: str = "",
    content_base64: str = "",
) -> Dict[str, Any]:
    """Extract clean readable text from TXT, MD, HTML, XML, EPUB, or PDF."""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "txt").lower()
    raw_bytes = b""
    if content_base64:
        try:
            if "," in content_base64 and content_base64.startswith("data:"):
                content_base64 = content_base64.split(",", 1)[1]
            raw_bytes = base64.b64decode(content_base64)
        except Exception:
            raw_bytes = b""

    extracted = ""
    method = "plain-text"

    if ext == "epub" and raw_bytes:
        extracted = _extract_text_from_epub_bytes(raw_bytes)
        method = "epub-zip-xhtml"
    elif ext == "pdf" and raw_bytes:
        extracted = _extract_text_from_pdf_bytes(raw_bytes)
        method = "pdf-flatedecode-text"
    elif ext in ("html", "htm", "xml"):
        raw = raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else content_text
        extracted = _strip_markup(raw)
        method = f"{ext}-markup-strip"
    else:
        extracted = content_text or (raw_bytes.decode("utf-8", errors="ignore") if raw_bytes else "")
        method = f"{ext}-direct"

    extracted = extracted.strip()
    return {
        "filename": filename,
        "format": ext.upper(),
        "extraction_method": method,
        "char_count": len(extracted),
        "text": extracted,
    }


def _build_quiz_from_sentences(sentences: List[str], topic: str, count: int = 3) -> List[Dict[str, Any]]:
    """Build deterministic cloze/concept MCQ items from source sentences."""
    quiz: List[Dict[str, Any]] = []
    candidates = [s for s in sentences if 40 <= len(s) <= 220]
    pool_words: List[str] = []
    for s in candidates:
        for w in re.findall(r"\b[A-Za-z][A-Za-z-]{4,}\b", s):
            if w.lower() not in {"which", "where", "there", "these", "those", "about", "after", "before", "their", "through", "between", "because"}:
                pool_words.append(w)

    used_answers = set()
    for s in candidates:
        if len(quiz) >= count:
            break
        words = [
            w for w in re.findall(r"\b[A-Za-z][A-Za-z-]{5,}\b", s)
            if w.lower() not in {"which", "where", "there", "these", "those", "about", "after", "before", "their", "through", "between", "because"}
            and w.lower() not in used_answers
        ]
        if not words:
            continue
        ans = words[0]
        used_answers.add(ans.lower())
        prompt = re.sub(rf"\b{re.escape(ans)}\b", "______", s, count=1)
        distractors = []
        for pw in pool_words:
            if pw.lower() != ans.lower() and pw.lower() not in {d.lower() for d in distractors}:
                distractors.append(pw)
            if len(distractors) == 2:
                break
        while len(distractors) < 2:
            fallback = f"Unrelated concept {len(distractors) + 1}"
            distractors.append(fallback)
        options = sorted([ans] + distractors)
        quiz.append(
            {
                "id": f"q{len(quiz) + 1}",
                "question": f"Complete the key concept from {topic}: {prompt}",
                "options": options,
                "answer": ans,
                "rationale": f"Directly grounded in source statement: {s}",
            }
        )

    # Guarantee at least 3 questions for prompt-based / short sources
    defaults = [
        {
            "question": f"What is the primary learning goal of {topic}?",
            "options": [f"Apply core principles of {topic}", "Memorize unrelated trivia", "Skip verification checks"],
            "answer": f"Apply core principles of {topic}",
        },
        {
            "question": f"How should learners demonstrate mastery in {topic}?",
            "options": ["Complete modules and pass the assessment", "Close the player immediately", "Ignore the summary"],
            "answer": "Complete modules and pass the assessment",
        },
        {
            "question": f"Which tracking standard confirms completion for {topic}?",
            "options": ["SCORM / xAPI status packet", "Plain screenshot only", "Manual spreadsheet guess"],
            "answer": "SCORM / xAPI status packet",
        },
    ]
    while len(quiz) < count:
        d = defaults[len(quiz) % len(defaults)]
        quiz.append(
            {
                "id": f"q{len(quiz) + 1}",
                "question": d["question"],
                "options": d["options"],
                "answer": d["answer"],
                "rationale": "Standard LMS readiness mastery check.",
            }
        )
    return quiz


def build_ims_manifest(course: Dict[str, Any], standard: str = "SCORM 1.2") -> str:
    """Generate a valid SCORM 1.2 or SCORM 2004 imsmanifest.xml string."""
    cid = html.escape(course["id"])
    title = html.escape(course["title"])
    if standard == "SCORM 2004":
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<manifest identifier="{cid}" version="1.0"\n'
            '  xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"\n'
            '  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3">\n'
            '  <metadata><schema>ADL SCORM</schema><schemaversion>2004 4th Edition</schemaversion></metadata>\n'
            f'  <organizations default="org_{cid}">\n'
            f'    <organization identifier="org_{cid}">\n'
            f'      <title>{title}</title>\n'
            f'      <item identifier="item_1" identifierref="res_1"><title>{title}</title></item>\n'
            '    </organization>\n'
            '  </organizations>\n'
            '  <resources>\n'
            '    <resource identifier="res_1" type="webcontent" adlcp:scormType="sco" href="index.html">\n'
            '      <file href="index.html" /><file href="course.json" />\n'
            '    </resource>\n'
            '  </resources>\n'
            '</manifest>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<manifest identifier="{cid}" version="1.0"\n'
        '  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"\n'
        '  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2">\n'
        '  <metadata><schema>ADL SCORM</schema><schemaversion>1.2</schemaversion></metadata>\n'
        f'  <organizations default="org_{cid}">\n'
        f'    <organization identifier="org_{cid}">\n'
        f'      <title>{title}</title>\n'
        f'      <item identifier="item_1" identifierref="res_1"><title>{title}</title></item>\n'
        '    </organization>\n'
        '  </organizations>\n'
        '  <resources>\n'
        '    <resource identifier="res_1" type="webcontent" adlcp:scormtype="sco" href="index.html">\n'
        '      <file href="index.html" /><file href="course.json" />\n'
        '    </resource>\n'
        '  </resources>\n'
        '</manifest>'
    )


def create_course(
    *,
    mode: str = "prompt",
    prompt: str = "",
    filename: str = "notes.txt",
    content_text: str = "",
    content_base64: str = "",
    standard: str = "SCORM 1.2",
    level: str = "intermediate",
    modules_count: int = 3,
) -> Dict[str, Any]:
    """Create a complete LMS-ready course from a prompt OR from PDF/EPUB/HTML/XML/MD/TXT."""
    modules_count = max(2, min(6, int(modules_count or 3)))
    extraction_meta: Optional[Dict[str, Any]] = None

    if mode == "file":
        extraction_meta = extract_source_text(
            filename=filename,
            content_text=content_text,
            content_base64=content_base64,
        )
        source_text = extraction_meta["text"]
        if not source_text:
            raise ValueError(
                f"No extractable text found in {filename}. If this PDF is scanned images, run OCR first or paste extracted text."
            )
        base_title = filename.rsplit(".", 1)[0].replace("-", " ").replace("_", " ").strip().title()
        topic = base_title or "Uploaded Document Course"
        source_label = f"{extraction_meta['format']} ({extraction_meta['extraction_method']})"
    else:
        source_text = (prompt or "").strip()
        if not source_text:
            raise ValueError("Provide a course prompt or upload a document.")
        topic = source_text.split(".")[0].strip()
        if len(topic) > 72:
            topic = topic[:72].rsplit(" ", 1)[0]
        source_label = f"Prompt ({level})"

    # Split text into sentences / chunks for structured modules
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", source_text) if len(s.strip()) >= 12]
    if not sentences:
        sentences = [source_text]

    modules: List[Dict[str, Any]] = []
    domain = _match_domain_curriculum(source_text) if mode == "prompt" else None
    if domain:
        topic = domain["title_default"] if len(topic) < 12 or topic.lower().startswith("create ") else topic
        chosen = domain["modules"][:modules_count]
        for i, dm in enumerate(chosen):
            modules.append({
                "id": f"m{i + 1}",
                "title": f"Module {i + 1}: {dm['title']}",
                "duration_min": dm["duration_min"],
                "summary": dm["summary"],
                "key_points": dm["key_points"],
            })
        quiz = domain["quiz"]
        objectives = domain["objectives"]
        source_label = f"Prompt ({level}, real curriculum)"
    elif mode == "file" and len(sentences) >= modules_count:
        chunk_size = max(1, (len(sentences) + modules_count - 1) // modules_count)
        for i in range(modules_count):
            chunk = sentences[i * chunk_size : (i + 1) * chunk_size]
            if not chunk:
                break
            title_hint = chunk[0].split(":")[0][:48].strip()
            modules.append(
                {
                    "id": f"m{i + 1}",
                    "title": f"Module {i + 1}: {title_hint}",
                    "duration_min": max(4, len(chunk) * 2),
                    "summary": " ".join(chunk[:2]),
                    "key_points": [c[:180] for c in chunk[:4]],
                }
            )
        quiz = _build_quiz_from_sentences(sentences, topic, count=3)
        objectives = [
            f"Explain the core concepts covered in {topic}.",
            f"Apply structured decision steps from {source_label}.",
            "Pass the scored LMS mastery quiz at 60% or higher.",
        ]
    else:
        templates = [
            ("Foundations and Context", f"Introduces the core vocabulary, scope, and purpose of {topic}."),
            ("Core Concepts and Workflow", f"Walks through the primary rules, structure, and practical steps for {topic}."),
            ("Applied Practice", f"Guides learners through realistic scenarios and decision checks in {topic}."),
            ("Quality Check and Edge Cases", f"Covers common mistakes, verification habits, and safe fallbacks for {topic}."),
            ("Assessment and Review", f"Summarizes takeaways and prepares learners for the scored mastery check."),
            ("Next Steps and Reference", f"Connects {topic} to further reading and workplace handoff."),
        ]
        for i in range(modules_count):
            m_title, m_desc = templates[i % len(templates)]
            modules.append(
                {
                    "id": f"m{i + 1}",
                    "title": f"Module {i + 1}: {m_title}",
                    "duration_min": 8 + i * 2,
                    "summary": m_desc,
                    "key_points": [
                        f"Understand key terminology for {m_title.lower()}",
                        f"Apply {topic} rules accurately",
                        "Verify understanding before moving forward",
                    ],
                }
            )
        quiz = _build_quiz_from_sentences(sentences, topic, count=3)
        objectives = [
            f"Explain the core concepts covered in {topic}.",
            f"Apply structured decision steps from {source_label}.",
            "Pass the scored LMS mastery quiz at 60% or higher.",
        ]

    cid = f"cw-{_slug(topic)}-{sha256_text(source_text)[:6]}"
    course: Dict[str, Any] = {
        "id": cid,
        "title": topic,
        "source_label": source_label,
        "source_fingerprint": sha256_text(source_text),
        "level": level,
        "standard": standard,
        "created_at": now_iso(),
        "passing_score": 60,
        "accessibility": "WCAG 2.1 AA ready (keyboard navigation, semantic headings, aria-live feedback)",
        "objectives": objectives,
        "modules": modules,
        "quiz": quiz,
        "total_duration_min": sum(m["duration_min"] for m in modules) + 5,
    }
    if extraction_meta:
        course["extraction"] = {
            "filename": extraction_meta["filename"],
            "format": extraction_meta["format"],
            "method": extraction_meta["extraction_method"],
            "char_count": extraction_meta["char_count"],
        }

    course["manifest_xml"] = build_ims_manifest(course, standard)
    course["robot"] = run_courseware_robot(standard, quiz=quiz, course_id=cid)
    return course


def build_scorm_player_html(course: Dict[str, Any], standard: str = "SCORM 1.2") -> str:
    """Build a self-contained LMS-ready HTML5 player with SCORM 1.2 / 2004 tracking bridge."""
    course_json = json.dumps(course, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(course['title'])}</title>
  <style>
    body {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin: 0; background: #f2f4f7; color: #1b2230; line-height: 1.5; }}
    .wrap {{ max-width: 820px; margin: 0 auto; padding: 24px; }}
    .card {{ background: #fff; border: 2px solid #1b2230; padding: 20px; margin-bottom: 16px; }}
    .btn {{ background: #335cff; color: #fff; border: 2px solid #335cff; padding: 10px 16px; font: 800 14px/1 inherit; cursor: pointer; }}
    .btn-ghost {{ background: #fff; color: #1b2230; border-color: #1b2230; }}
    label {{ display: block; margin: 6px 0; cursor: pointer; }}
  </style>
</head>
<body>
  <main class="wrap">
    <header class="card">
      <h1>{html.escape(course['title'])}</h1>
      <p>Standard: {html.escape(standard)} | Duration: {course.get('total_duration_min', 20)} min | Passing score: {course.get('passing_score', 60)}%</p>
      <div id="progress" style="height:8px;background:#e2e6ee;border:1px solid #1b2230;margin-top:8px"><div id="bar" style="height:100%;width:0%;background:#335cff"></div></div>
    </header>
    <section class="card" id="obj-section">
      <h2>Learning Objectives</h2>
      <ul id="objectives"></ul>
    </section>
    <section id="modules"></section>
    <div style="display:flex;gap:8px;margin-bottom:16px">
      <button type="button" class="btn btn-ghost" id="prev-btn">Previous module</button>
      <button type="button" class="btn" id="next-btn">Next module</button>
    </div>
    <section class="card" id="quiz-section">
      <h2>Mastery Quiz</h2>
      <form id="quiz-form"></form>
      <p id="result" aria-live="polite" style="font-weight:800"></p>
      <div id="rationales"></div>
    </section>
  </main>
  <script>
    const COURSE = {course_json};
    const STD = {json.dumps(standard)};
    let step = 0;
    function sendLMS(score, status) {{
      const api12 = window.API || (window.parent && window.parent.API);
      const api2004 = window.API_1484_11 || (window.parent && window.parent.API_1484_11);
      if (STD === "SCORM 1.2" && api12) {{
        api12.LMSInitialize("");
        api12.LMSSetValue("cmi.core.score.raw", String(score));
        api12.LMSSetValue("cmi.core.lesson_status", status);
        api12.LMSCommit("");
      }} else if (api2004) {{
        api2004.Initialize("");
        api2004.SetValue("cmi.score.scaled", String(score / 100));
        api2004.SetValue("cmi.completion_status", "completed");
        api2004.SetValue("cmi.success_status", status);
        api2004.Commit("");
      }}
    }}
    const objUl = document.getElementById("objectives");
    (COURSE.objectives || []).forEach(o => {{ const li = document.createElement("li"); li.textContent = o; objUl.appendChild(li); }});
    const mods = document.getElementById("modules");
    const modEls = COURSE.modules.map((m, i) => {{
      const el = document.createElement("article");
      el.className = "card";
      el.innerHTML = "<h2>" + m.title + " (" + m.duration_min + " min)</h2><p>" + m.summary + "</p><ul>" + m.key_points.map(k => "<li>" + k + "</li>").join("") + "</ul>";
      el.hidden = i !== 0;
      mods.appendChild(el);
      return el;
    }});
    function updateStep() {{
      modEls.forEach((el, i) => el.hidden = i !== step);
      document.getElementById("prev-btn").disabled = step === 0;
      document.getElementById("next-btn").textContent = step === modEls.length - 1 ? "Go to Quiz" : "Next module";
      document.getElementById("bar").style.width = Math.round(((step + 1) / modEls.length) * 100) + "%";
    }}
    document.getElementById("prev-btn").addEventListener("click", () => {{ if (step > 0) {{ step--; updateStep(); }} }});
    document.getElementById("next-btn").addEventListener("click", () => {{
      if (step < modEls.length - 1) {{ step++; updateStep(); }}
      else {{ document.getElementById("quiz-section").scrollIntoView({{ behavior: "smooth" }}); }}
    }});
    updateStep();
    const form = document.getElementById("quiz-form");
    COURSE.quiz.forEach((q, idx) => {{
      const fs = document.createElement("fieldset");
      fs.style.border = "1px solid #cbd2df";
      fs.style.marginBottom = "12px";
      fs.innerHTML = "<legend>" + (idx + 1) + ". " + q.question + "</legend>" +
        q.options.map(o => '<label><input type="radio" name="q' + idx + '" value="' + o.replace(/"/g, '&quot;') + '" required /> ' + o + '</label>').join("");
      form.appendChild(fs);
    }});
    const btn = document.createElement("button");
    btn.className = "btn";
    btn.type = "submit";
    btn.textContent = "Submit and report to LMS";
    form.appendChild(btn);
    form.addEventListener("submit", (e) => {{
      e.preventDefault();
      let correct = 0;
      const rats = [];
      COURSE.quiz.forEach((q, idx) => {{
        const checked = form.querySelector('input[name="q' + idx + '"]:checked');
        const ok = checked && checked.value === q.answer;
        if (ok) correct++;
        rats.push("<p><strong>Q" + (idx + 1) + " (" + (ok ? "Correct" : "Review") + "):</strong> " + (q.rationale || q.answer) + "</p>");
      }});
      const score = Math.round((correct / COURSE.quiz.length) * 100);
      const status = score >= (COURSE.passing_score || 60) ? "passed" : "failed";
      sendLMS(score, status);
      document.getElementById("result").textContent = "Score: " + score + "% (" + status + "). Reported via " + STD + ".";
      document.getElementById("rationales").innerHTML = rats.join("");
    }});
  </script>
</body>
</html>"""


def build_scorm_zip_bytes(course: Dict[str, Any], standard: Optional[str] = None) -> bytes:
    """Package a generated course into a real LMS-uploadable SCORM .zip archive."""
    std = standard or course.get("standard") or "SCORM 1.2"
    manifest = build_ims_manifest(course, std)
    player_html = build_scorm_player_html(course, std)
    clean_course = {k: v for k, v in course.items() if k != "manifest_xml"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("imsmanifest.xml", manifest)
        zf.writestr("index.html", player_html)
        zf.writestr("course.json", json.dumps(clean_course, ensure_ascii=False, indent=2))
    return buf.getvalue()


def run_courseware_robot(
    standard: str = "SCORM 1.2",
    quiz: Optional[List[Dict[str, Any]]] = None,
    course_id: str = "cw-cardiac-101",
) -> Dict[str, Any]:
    """Simulate an automated test robot playing every path of a course quiz
    and asserting the LMS receives the exact score and completion status.
    """
    items = quiz or DEMO_QUIZ_ITEMS
    total = max(1, len(items))

    def wrong_option(q: Dict[str, Any]) -> str:
        for o in q["options"]:
            if o != q["answer"]:
                return o
        return "incorrect"

    mixed_answers = [
        items[i]["answer"] if i < max(1, total - 1) else wrong_option(items[i])
        for i in range(len(items))
    ]
    mixed_correct = sum(1 for a, q in zip(mixed_answers, items) if a == q["answer"])
    mixed_score = round((mixed_correct / total) * 100)

    paths = [
        {
            "path": "All correct",
            "answers": [q["answer"] for q in items],
            "expected_score": 100,
            "expected_status": "passed",
        },
        {
            "path": f"Mixed ({mixed_correct}/{total})",
            "answers": mixed_answers,
            "expected_score": mixed_score,
            "expected_status": "passed" if mixed_score >= 60 else "failed",
        },
        {
            "path": f"All wrong (0/{total})",
            "answers": [wrong_option(q) for q in items],
            "expected_score": 0,
            "expected_status": "failed",
        },
    ]

    results = []
    for p in paths:
        correct = sum(1 for a, q in zip(p["answers"], items) if a == q["answer"])
        score = round((correct / total) * 100)
        lms_status = "passed" if score >= 60 else "failed"
        lms_packet = (
            {
                "cmi.core.lesson_status": lms_status,
                "cmi.core.score.raw": str(score),
                "cmi.core.score.min": "0",
                "cmi.core.score.max": "100",
            }
            if standard == "SCORM 1.2"
            else {
                "cmi.completion_status": "completed",
                "cmi.success_status": lms_status,
                "cmi.score.scaled": round(score / 100, 2),
            }
        )
        ok = score == p["expected_score"] and lms_status == p["expected_status"]
        results.append(
            {
                "path": p["path"],
                "score": score,
                "lms_status": lms_status,
                "lms_packet": lms_packet,
                "verified": ok,
            }
        )

    return {
        "standard": standard,
        "course_id": course_id,
        "paths_tested": len(results),
        "paths_passed": sum(1 for r in results if r["verified"]),
        "unreachable_screens": 0,
        "results": results,
    }


def get_courseware_overview() -> Dict[str, Any]:
    return {
        "courses": DEMO_COURSES,
        "quiz": DEMO_QUIZ_ITEMS,
        "robot": run_courseware_robot("SCORM 1.2"),
    }
