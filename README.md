# AI Content Studio

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/bhrgv007/ai-content-studio/blob/main/ml/train_image_bank_colab.ipynb)

Modular publishing production & QA studio deployed live at **https://ai-content-studio-two-woad.vercel.app**.

## Pages (16 Segregated Tools)

### Publisher Core
- `/` — Studio Home, single & multi-file batch router (18 extensions), OpenAPI 3.1, MCP manifest, live telemetry & infra strip
- `/orchestrator.html` — Agentic Orchestrator linking 6 live tools in a goal-driven DAG with step trace & unified EPUB/WebVTT/JSON deliverables
- `/qa.html` — QA Gate (`20/20` planted-error benchmark, pair word diff, 13-check Web/HTML audit, QA JSON export)
- `/figure.html` — Figure Studio (4-step Find → Approve → Build → Check pipeline, OCR + heuristic classifier, PNG/JSON export)
- `/imagebank.html` — 4-Layer Interactive Image Bank (lossless SVG stripping, **in-browser `leader_net.onnx`**, **Uberon `ontology.sqlite`**, **132-term 8-language `termbase.tsv`**, **PAV layout solver**, **8 strict QA gates**, optional Nano Banana / FLUX / Qwen AI Restore, `.iab` / SVG / PNG / PPTX export)
- `/convert.html` — Universal 13-format bidirectional converter with orientation-aware PDF/EPUB extraction (`MediaBox` + `Rotate` + embedded images) & EPUB repair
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

## Security, Hardening & Cloud Adapters
- HTTPS-only SSRF host allowlist, URL port/userinfo checks, 2 MB response cap, key redaction (`engines/llm_adapter.py`)
- Zip-bomb limits (EPUB/DOCX/PPTX), PDF stream cap (`engines/core.py`), XXE/DTD blocking (`engines/jats_engine.py`)
- Origin-scoped CORS, sanitized `Content-Disposition` filenames, `X-Request-Id`, per-IP LLM rate limiting, security headers on `GET`/`POST`/`HEAD`
- Opt-in cloud adapters reported at `GET /api/infra/status`: Upstash Redis (`engines/storage.py`), Bearer RBAC (`engines/auth.py`), Blob/S3 & external worker (`engines/uploads.py`, `worker/docker-compose.yml`)
- Procedural multilingual synthetic diagram generator: `ml/synthetic_diagram_generator.py`
- GitHub Actions CI (`.github/workflows/ci.yml`), live smoke suite (`tests/e2e_smoke.py`), and Hallmark `sloplint` (`0 FAIL, 0 REFLEX, 0 WARN`)

## Local Verification
```bash
python3 tests/test_engines.py
python3 tests/validate_exports.py
python3 ml/unseen_figures_eval.py
python3 tests/e2e_smoke.py https://ai-content-studio-two-woad.vercel.app
```
