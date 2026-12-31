# AI Content Studio

Six headless publishing engines sharing one locked Book Model, one defect format with evidence, and one human approval trail. Built from the December 2026 product plan and Figure Studio draft plan using pure Python 3 serverless functions on Vercel and a Hallmark Wayfind frontend.

## Engines

1. **QA Engine** (`engines/qa_engine.py`): Cheap-first comparison funnel (SHA-256 fingerprint match, alignment, exact code checks, resolve memory with smart re-appearance, undo) plus a 20-error planted self-test benchmark.
2. **Figure Engine** (`engines/figure_engine.py`): Layered anatomical heart diagram (original art untouched, leader lines, labels, optional grey part mask), `2 + 2N` version manifest, answer-leak detection, alt text draft, and interactive click/keyboard hotspot quiz.
3. **Conversion & EPUB Engine** (`engines/conversion_engine.py`): Pre-flight risk report, Book Model writers (`EPUB`, `HTML`, `XML`, `MD`, `TXT`), and EPUB find-and-fix (5 common errors) with SHA-256 zero book-text change proof.
4. **Courseware Engine** (`engines/courseware_engine.py`): Legacy Flash rescue-level scanner (Emulate, Native HTML5 Rebuild, Video Capture) and automated SCORM 1.2 / 2004 test robot.
5. **Audio Engine** (`engines/audio_engine.py`): Six tracks across five languages (English exact, English AI explanation, Hindi, Kannada, Tamil, Telugu) with pronunciation glossary and source claim checks.
6. **Ask-the-book Engine** (`engines/ask_engine.py`): Strictly grounded cited Q&A with figure highlight links, honest refusal when out of book or medical-advice policy triggered, and publisher insight question log.

## Run locally

```bash
python3 tests/test_engines.py
python3 server.py
```

Open `http://127.0.0.1:8765`.

## Architecture note (Python vs Rust)

The product plan proposes Rust for the core comparison/fingerprinting engine and Python for layout, OCR, and media helpers. This environment has Python 3.14 (no `cargo`/`rustc`) and targets Vercel serverless deployment, so the core and all six engines are implemented in pure Python 3 standard library with clean module boundaries ready for a future Rust/PyO3 swap on hot paths.

## UI quality checks

- Hallmark `sloplint --scope app --genre modern-minimal`: `0 FAIL, 0 REFLEX, 0 WARN`
- Impeccable `detect`: `0 anti-patterns found`
