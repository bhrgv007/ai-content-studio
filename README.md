# AI Content Studio

Modular publishing production & QA studio deployed live at **https://ai-content-studio-two-woad.vercel.app**.

## Pages (14 Segregated Tools)

### Impelsys Publisher Core
- `/` — Studio Home, shared active source uploader (13 formats), KAI/MCP contract, OpenAPI 3.1 link, measured telemetry, activity log
- `/qa.html` — QA Gate (`20/20` planted-error benchmark, pair word diff, 13-check Web/HTML audit, QA JSON export)
- `/figure.html` — Figure Studio (4-step Find → Approve → Build → Check pipeline, OCR + heuristic classifier, PNG/JSON export)
- `/convert.html` — Universal 13-format bidirectional converter (`DOCX ↔ PDF ↔ PPTX ↔ EPUB 3.3 ↔ HTML ↔ JATS XML ↔ MD ↔ TXT ↔ JSON ↔ CSV ↔ RST ↔ TeX ↔ RTF`) + EPUB repair
- `/jats.html` — Drag-and-drop DOCX → JATS 1.3 XML tagger & structural validator (`ElementTree`, not full NISO XSD)
- `/regulatory.html` — Regulatory amendment impact tracker & side-by-side redline drafter

### Studio Labs
- `/courseware.html` — Dynamic LLM / document course creator, SCORM 1.2/2004/xAPI & QTI 2.1 export, automated test robot
- `/simulator.html` — PDF/PPTX/EPUB → micro-lessons + playable branching scenario simulator
- `/widget.html` — Static diagram PNG + explanation → downloadable interactive hover/quiz `widget.html`
- `/audio.html` — 6-track multilingual audio studio, claim checker, WPM timings, LLM explanation generator
- `/ask.html` — IDF-weighted cited RAG Q&A, honest refusal, Quiz-Me generator, question log
- `/canon.html` — Canon Knowledge Graph builder & draft continuity contradiction checker
- `/narrator.html` — Novel character voice sheet, IPA/phonetic guide & TTS reference audio
- `/comic.html` — Comic speech-bubble OCR translator with character-length fit & canvas lettering

## Security & Quality
- HTTPS-only SSRF host allowlist in `engines/llm_adapter.py`
- Origin-scoped CORS, `4 MB` payload guard (`HTTP 413`), and security headers on `GET`/`POST`/`HEAD`
- Global browser-only **Model key** modal in `public/shared.js` (never committed to server/Git)
- GitHub Actions CI (`.github/workflows/ci.yml`), live smoke suite (`tests/e2e_smoke.py`), and Hallmark `sloplint` (`0 FAIL, 0 REFLEX, 0 WARN`)

## Local Verification
```bash
python3 tests/test_engines.py
python3 ml/unseen_figures_eval.py
python3 tests/e2e_smoke.py https://ai-content-studio-two-woad.vercel.app
```
