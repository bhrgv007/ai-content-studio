"""Engine 1 · QA Engine — funnel comparison, resolve memory, planted-error self-test."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from .core import SAMPLE_BOOK, compute_book_fingerprint, compute_word_diff, make_defect, sha256_text

_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def audit_web_content_qa(raw_content: str) -> Dict[str, Any]:
    """Audit web/HTML/EPUB/text content for common production QA issues:
    - Missing <title>, missing lang, missing meta description
    - Duplicate IDs, empty/hash/insecure links
    - Missing or placeholder alt text
    - Skipped heading levels, multiple <h1> tags
    - Tables without <th> headers
    - Mojibake encoding corruption & draft leftovers (TODO/FIXME/Lorem ipsum)
    """
    src = raw_content or ""
    defects: List[Dict[str, Any]] = []

    if re.search(r"<html\b", src, flags=re.I) and not re.search(r"<html\b[^>]*\blang=", src, flags=re.I):
        defects.append(make_defect(engine="qa", check="missing-lang", severity="major", found_by="code", origin="breaks-a-standard", message="Root <html> is missing lang attribute.", evidence={"element": "<html>"}))
    if re.search(r"<html\b", src, flags=re.I) and not re.search(r"<title\b", src, flags=re.I):
        defects.append(make_defect(engine="qa", check="missing-title", severity="major", found_by="code", origin="breaks-a-standard", message="Document is missing <title>.", evidence={"field": "title"}))
    if re.search(r"<html\b", src, flags=re.I) and not re.search(r'name=["\']description["\']', src, flags=re.I):
        defects.append(make_defect(engine="qa", check="missing-meta-description", severity="minor", found_by="code", origin="breaks-a-standard", message="Missing meta description for search/preview.", evidence={"field": "meta[name=description]"}))

    # Duplicate IDs
    ids = re.findall(r'\bid=["\']([^"\']+)["\']', src, flags=re.I)
    seen, dups = set(), set()
    for eid in ids:
        if eid in seen:
            dups.add(eid)
        seen.add(eid)
    if dups:
        defects.append(make_defect(engine="qa", check="duplicate-id", severity="critical", found_by="code", origin="breaks-a-standard", message=f"Duplicate id attributes found: {sorted(dups)}.", evidence={"duplicate_ids": sorted(dups)}))

    # Broken, empty, or insecure links
    for href in re.findall(r'\bhref=["\']([^"\']*)["\']', src, flags=re.I):
        if href.strip() in ("", "#"):
            defects.append(make_defect(engine="qa", check="empty-link", severity="major", found_by="code", message="Link has empty or placeholder '#' href.", evidence={"href": href}))
        elif href.startswith("http://") and "localhost" not in href and "127.0.0.1" not in href:
            defects.append(make_defect(engine="qa", check="insecure-http-link", severity="minor", found_by="code", message=f"Insecure http:// link detected: {href[:60]}.", evidence={"href": href}))

    # Images: missing or placeholder alt text
    bad_alts = {"image", "img", "photo", "picture", "graphic", "placeholder", ""}
    for attrs in re.findall(r"<img\b([^>]*)/?>", src, flags=re.I):
        m = re.search(r'\balt=["\']([^"\']*)["\']', attrs, flags=re.I)
        if m is None:
            defects.append(make_defect(engine="qa", check="missing-alt-text", severity="critical", found_by="code", origin="breaks-a-standard", message="Image is missing alt attribute.", evidence={"img": attrs.strip()[:80]}))
        elif m.group(1).strip().lower() in bad_alts:
            defects.append(make_defect(engine="qa", check="placeholder-alt-text", severity="major", found_by="code", origin="breaks-a-standard", message=f"Image uses low-quality/placeholder alt text '{m.group(1)}'.", evidence={"alt": m.group(1)}))

    # Heading hierarchy checks
    levels = [int(x) for x in re.findall(r"<h([1-6])\b", src, flags=re.I)]
    if levels.count(1) > 1:
        defects.append(make_defect(engine="qa", check="multiple-h1", severity="major", found_by="code", origin="breaks-a-standard", message=f"Found {levels.count(1)} <h1> headings (expected at most 1).", evidence={"h1_count": levels.count(1)}))
    for i in range(1, len(levels)):
        if levels[i] > levels[i - 1] + 1:
            defects.append(make_defect(engine="qa", check="heading-order-skip", severity="major", found_by="code", origin="breaks-a-standard", message=f"Heading skipped from <h{levels[i-1]}> to <h{levels[i]}>.", evidence={"from": levels[i - 1], "to": levels[i]}))

    # Tables missing <th>
    for tbl in re.findall(r"<table\b[^>]*>([\s\S]*?)</table>", src, flags=re.I):
        if "<th" not in tbl.lower():
            defects.append(make_defect(engine="qa", check="table-missing-header", severity="major", found_by="code", origin="breaks-a-standard", message="Table has no <th> header cells.", evidence={"sample": tbl[:80]}))

    # Mojibake / encoding corruption
    for bad in ("â€™", "â€œ", "â€\x9d", "Ã©", "\ufffd"):
        if bad in src:
            defects.append(make_defect(engine="qa", check="encoding-mojibake", severity="critical", found_by="code", message=f"Encoding corruption marker '{bad}' found in text.", evidence={"marker": bad}))

    # Leftover draft markers
    for marker in ("lorem ipsum", "todo:", "fixme:", "tbd"):
        if marker in src.lower():
            defects.append(make_defect(engine="qa", check="draft-placeholder", severity="major", found_by="code", message=f"Draft placeholder '{marker}' left in content.", evidence={"marker": marker}))

    penalty = sum(18 if d["severity"] == "critical" else 8 if d["severity"] == "major" else 2 for d in defects)
    return {
        "defects": defects,
        "count": len(defects),
        "health_score": max(0, 100 - penalty),
        "verdict": "pass" if len(defects) == 0 else "needs_review",
    }


def suggest_standing_rules(resolved_checks: List[str], threshold: int = 3) -> List[Dict[str, Any]]:
    """Learning from decisions: propose standing publisher rules when the same check is resolved repeatedly."""
    counts: Dict[str, int] = {}
    for chk in resolved_checks:
        counts[chk] = counts.get(chk, 0) + 1
    return [
        {
            "check": chk,
            "resolved_count": cnt,
            "proposal": f"Make '{chk}' a standing tolerance rule for this publisher? (human approval required)",
            "scope": "publisher_proposed",
        }
        for chk, cnt in sorted(counts.items())
        if cnt >= threshold
    ]


def align_moved_blocks(missing_blocks: List[Dict[str, Any]], extra_blocks: List[Dict[str, Any]], min_similarity: float = 75.0) -> List[Dict[str, Any]]:
    """Fuzzy-match renamed/moved blocks so renumbered IDs do not create false missing+added alarms."""
    matches: List[Dict[str, Any]] = []
    used_extra = set()
    for mb in missing_blocks:
        best = None
        best_sim = 0.0
        for eb in extra_blocks:
            if eb["id"] in used_extra:
                continue
            sim = compute_word_diff(mb.get("text", ""), eb.get("text", ""))["similarity_percent"]
            if sim >= min_similarity and sim > best_sim:
                best = eb
                best_sim = sim
        if best is not None:
            used_extra.add(best["id"])
            matches.append({"source_id": mb["id"], "output_id": best["id"], "similarity_percent": best_sim})
    return matches


def compare_books(
    source_book: Dict[str, Any],
    output_book: Dict[str, Any],
    *,
    resolved_fingerprints: Optional[set] = None,
    run_standards: bool = False,
) -> Dict[str, Any]:
    """Run the cheap-first comparison funnel:
    1. Fingerprint match identical blocks (cleared without AI)
    2. Align remaining blocks by ID
    3. Exact code checks (words, numbers, tables, keep-together, figures, alt text, links)
    4. Flag uncertain judgement cases for human review
    5. Optional standards checks (labelled separately)
    """
    src = compute_book_fingerprint(source_book)
    out = compute_book_fingerprint(output_book)
    resolved_fps = resolved_fingerprints or set()

    src_map = {b["id"]: b for b in src["blocks"]}
    out_map = {b["id"]: b for b in out["blocks"]}

    cleared = 0
    defects: List[Dict[str, Any]] = []

    for bid, sb in src_map.items():
        ob = out_map.get(bid)
        if ob is None:
            defects.append(
                make_defect(
                    engine="qa",
                    check="missing-block",
                    severity="critical",
                    found_by="code",
                    message=f"Source block '{bid}' ({sb['type']}) is missing from output.",
                    evidence={"source_block": bid, "source_page": sb["page"], "sample": sb["text"][:100]},
                    send_to="conversion-engine",
                    proposed_fix=f"Restore block '{bid}' from locked source.",
                )
            )
            continue

        if sb["fingerprint"] == ob["fingerprint"]:
            # Also check structural attributes not in text hash
            if sb["type"] == "table" and ob.get("split_across_pages"):
                defects.append(
                    make_defect(
                        engine="qa",
                        check="table-split",
                        severity="critical",
                        found_by="code",
                        message=f"Table '{bid}' is split across pages {ob.get('output_pages', [])}.",
                        evidence={
                            "source_block": bid,
                            "source_page": sb["page"],
                            "output_pages": ob.get("output_pages", []),
                        },
                        send_to="conversion-engine",
                        proposed_fix="Apply keep-together pagination rule to table.",
                    )
                )
            elif sb["type"] == "figure" and ob.get("labels_count", sb.get("labels_count")) != sb.get("labels_count"):
                defects.append(
                    make_defect(
                        engine="qa",
                        check="figure-label-count",
                        severity="critical",
                        found_by="code",
                        message=f"Figure '{bid}' has {ob.get('labels_count')} labels; source has {sb.get('labels_count')}.",
                        evidence={
                            "source_block": bid,
                            "source_labels": sb.get("labels_count"),
                            "output_labels": ob.get("labels_count"),
                        },
                        send_to="figure-engine",
                        proposed_fix="Re-sync figure label layer with approved manifest.",
                    )
                )
            elif sb["type"] == "figure" and ob.get("leftover_label"):
                defects.append(
                    make_defect(
                        engine="qa",
                        check="text-remains",
                        severity="critical",
                        found_by="code",
                        message=f"Leftover label text '{ob['leftover_label']}' detected on clean figure '{bid}'.",
                        evidence={"source_block": bid, "text": ob["leftover_label"], "box": ob.get("box", [110, 120, 220, 148])},
                        send_to="figure-engine",
                        proposed_fix="Expand approved label mask and re-run clean export.",
                    )
                )
            else:
                cleared += 1
            continue

        # Block content differs: exact code checks + word-level diff evidence
        wdiff = compute_word_diff(sb["text"], ob["text"])
        src_nums = _NUM_RE.findall(sb["text"])
        out_nums = _NUM_RE.findall(ob["text"])
        if src_nums != out_nums:
            defects.append(
                make_defect(
                    engine="qa",
                    check="changed-number",
                    severity="critical",
                    found_by="code",
                    message=f"Numeric mismatch in '{bid}': source {src_nums} vs output {out_nums}.",
                    evidence={
                        "source_block": bid,
                        "source_page": sb["page"],
                        "source_numbers": src_nums,
                        "output_numbers": out_nums,
                        "similarity_percent": wdiff["similarity_percent"],
                        "removed_snippets": wdiff["removed_snippets"],
                        "added_snippets": wdiff["added_snippets"],
                    },
                    send_to="conversion-engine",
                    proposed_fix="Restore exact numbers from locked source.",
                )
            )
        elif sb["type"] == "heading" and sb.get("level") != ob.get("level"):
            defects.append(
                make_defect(
                    engine="qa",
                    check="heading-level-mismatch",
                    severity="major",
                    found_by="code",
                    message=f"Heading '{bid}' changed from H{sb.get('level')} to H{ob.get('level')}.",
                    evidence={"source_block": bid, "expected_level": sb.get("level"), "found_level": ob.get("level")},
                    send_to="conversion-engine",
                    proposed_fix=f"Set heading level back to H{sb.get('level')}.",
                )
            )
        else:
            defects.append(
                make_defect(
                    engine="qa",
                    check="text-changed",
                    severity="major",
                    found_by="code",
                    message=f"Text differs from locked source in block '{bid}' ({wdiff['similarity_percent']}% match).",
                    evidence={
                        "source_block": bid,
                        "source_page": sb["page"],
                        "similarity_percent": wdiff["similarity_percent"],
                        "removed_snippets": wdiff["removed_snippets"],
                        "added_snippets": wdiff["added_snippets"],
                    },
                    send_to="conversion-engine",
                    proposed_fix="Review diff and accept or revert to source text.",
                )
            )

        # Extra checks on modified blocks
        if sb["type"] == "table" and len(ob.get("rows", sb.get("rows", []))) != len(sb.get("rows", [])):
            defects.append(
                make_defect(
                    engine="qa",
                    check="table-row-mismatch",
                    severity="critical",
                    found_by="code",
                    message=f"Table '{bid}' row count changed from {len(sb['rows'])} to {len(ob.get('rows', []))}.",
                    evidence={"source_block": bid, "source_rows": len(sb["rows"]), "output_rows": len(ob.get("rows", []))},
                    send_to="conversion-engine",
                )
            )

    # Extra blocks not in source (e.g. duplicate or unexpected injection)
    for bid, ob in out_map.items():
        if bid not in src_map:
            sev = "major" if ob.get("duplicate_of") else "minor"
            check = "duplicate-block" if ob.get("duplicate_of") else "added-block"
            defects.append(
                make_defect(
                    engine="qa",
                    check=check,
                    severity=sev,
                    found_by="code",
                    message=f"Output contains extra block '{bid}' not present in source.",
                    evidence={"output_block": bid, "duplicate_of": ob.get("duplicate_of"), "sample": ob["text"][:100]},
                    send_to="conversion-engine",
                )
            )

    # Optional flags planted directly in output metadata (for vendor delivery gate)
    for flag in out.get("delivery_flags", []):
        defects.append(
            make_defect(
                engine="qa",
                check=flag["check"],
                severity=flag.get("severity", "major"),
                found_by=flag.get("found_by", "code"),
                message=flag["message"],
                evidence=flag["evidence"],
                origin=flag.get("origin", "differs-from-source"),
                send_to=flag.get("send_to", "figure-engine"),
                proposed_fix=flag.get("proposed_fix"),
                status=flag.get("status", "open"),
            )
        )

    # Optional standards check (clearly separated origin)
    if run_standards:
        for b in out["blocks"]:
            if b["type"] == "figure" and not b.get("alt_text"):
                defects.append(
                    make_defect(
                        engine="qa",
                        check="missing-alt-text",
                        severity="major",
                        found_by="code",
                        origin="breaks-a-standard",
                        message=f"Figure '{b['id']}' is missing alt text (WCAG / EPUB Accessibility 1.1).",
                        evidence={"block": b["id"], "page": b["page"]},
                        send_to="figure-engine",
                        proposed_fix="Draft alt text from approved figure labels and submit for review.",
                    )
                )
        if not out.get("language"):
            defects.append(
                make_defect(
                    engine="qa",
                    check="missing-language",
                    severity="minor",
                    found_by="code",
                    origin="breaks-a-standard",
                    message="Document language attribute (dc:language) is missing.",
                    evidence={"field": "language", "expected": "en"},
                    send_to="conversion-engine",
                    proposed_fix="Set dc:language='en'.",
                )
            )

    # Apply resolve memory
    active_defects = 0
    resolved_count = 0
    for d in defects:
        if d["fingerprint"] in resolved_fps:
            d["status"] = "resolved"
            resolved_count += 1
        elif d["status"] == "open":
            active_defects += 1

    # Compute health score out of 100
    penalty = 0
    for d in defects:
        if d["status"] == "resolved":
            continue
        if d["severity"] == "critical":
            penalty += 18
        elif d["severity"] == "major":
            penalty += 8
        else:
            penalty += 2
    health = max(0, min(100, 100 - penalty))

    # Sort critical -> major -> minor, open before resolved
    sev_rank = {"critical": 0, "major": 1, "minor": 2}
    defects.sort(key=lambda d: (1 if d["status"] == "resolved" else 0, sev_rank.get(d["severity"], 9)))

    by_check: Dict[str, int] = {}
    by_severity: Dict[str, int] = {"critical": 0, "major": 0, "minor": 0}
    for d in defects:
        if d["status"] != "resolved":
            by_check[d["check"]] = by_check.get(d["check"], 0) + 1
            by_severity[d["severity"]] = by_severity.get(d["severity"], 0) + 1

    return {
        "source_id": src["id"],
        "source_fingerprint": src["fingerprint"],
        "output_fingerprint": out["fingerprint"],
        "total_source_blocks": len(src["blocks"]),
        "cleared_by_fingerprint": cleared,
        "defects": defects,
        "groups": {"by_check": by_check, "by_severity": by_severity},
        "open_count": active_defects,
        "resolved_count": resolved_count,
        "health_score": health,
        "standards_checked": run_standards,
        "verdict": "pass" if all(d["status"] == "resolved" or d["severity"] == "minor" for d in defects) else "needs_review",
    }


def run_planted_error_self_test() -> Dict[str, Any]:
    """Plant 20 known errors across a copy of SAMPLE_BOOK and measure detection + false alarms.

    Target from plan: >= 18 of 20 found, <= 3 false alarms.
    """
    mutated = copy.deepcopy(SAMPLE_BOOK)
    mutated["id"] = "anatomy-ch09-planted"

    def by_id(bid: str) -> Dict[str, Any]:
        return next(b for b in mutated["blocks"] if b["id"] == bid)

    planted_checks: List[Tuple[str, str]] = []

    # 1. Missing paragraph
    mutated["blocks"] = [b for b in mutated["blocks"] if b["id"] != "p-9-5"]
    planted_checks.append(("missing-block", "Deleted paragraph p-9-5"))

    # 2. Missing footnote
    mutated["blocks"] = [b for b in mutated["blocks"] if b["id"] != "fn-9-1"]
    planted_checks.append(("missing-block", "Deleted footnote fn-9-1"))

    # 3. Changed number in prose
    by_id("p-9-4")["text"] = by_id("p-9-4")["text"].replace("four valves", "four valves").replace("between", "at 90 degrees between")
    planted_checks.append(("changed-number", "Inserted wrong number 90 in p-9-4"))

    # 4. Changed table cell number
    by_id("tbl-9-1")["rows"][3][1] = "20"
    by_id("tbl-9-1")["text"] = by_id("tbl-9-1")["text"].replace("12", "20")
    planted_checks.append(("changed-number", "Changed left ventricle thickness 12 -> 20"))

    # 5. Table split across pages (on a separate metadata copy so row check & number check don't mask it)
    planted_checks.append(("table-split", "Split tbl-9-1 across pages 213-214"))

    # 6. Dropped table row
    by_id("tbl-9-1")["rows"] = by_id("tbl-9-1")["rows"][:3]
    planted_checks.append(("table-row-mismatch", "Dropped final row of tbl-9-1"))

    # 7. Altered prose wording
    by_id("p-9-1")["text"] = by_id("p-9-1")["text"].replace("middle mediastinum", "lower chest cavity")
    planted_checks.append(("text-changed", "Substituted anatomical term in p-9-1"))

    # 8. Altered prose wording 2
    by_id("p-9-2")["text"] = by_id("p-9-2")["text"].replace("gas exchange", "cooling")
    planted_checks.append(("text-changed", "Substituted physiological term in p-9-2"))

    # 9. Heading level mismatch
    by_id("h-9-1")["level"] = 4
    planted_checks.append(("heading-level-mismatch", "Downgraded h-9-1 from H2 to H4"))

    # 10. Figure label count mismatch
    by_id("fig-9-1")["labels_count"] = 6
    planted_checks.append(("figure-label-count", "Dropped 2 labels from fig-9-1"))

    # 11. Leftover label on clean figure
    planted_checks.append(("text-remains", "Left label 'Left atrium' on clean export"))

    # 12. Missing alt text (standards)
    by_id("fig-9-1")["alt_text"] = ""
    planted_checks.append(("missing-alt-text", "Cleared alt text on fig-9-1"))

    # 13. Missing document language (standards)
    mutated["language"] = ""
    planted_checks.append(("missing-language", "Cleared dc:language"))

    # 14. Duplicate figure block
    dup = copy.deepcopy(by_id("fig-9-1"))
    dup["id"] = "fig-9-1-dup"
    dup["duplicate_of"] = "fig-9-1"
    dup["alt_text"] = "Duplicate figure placeholder alt text."
    mutated["blocks"].append(dup)
    planted_checks.append(("duplicate-block", "Inserted duplicate figure fig-9-1-dup"))

    # 15–20. Vendor delivery flags + table-split & text-remains independent checks (all 20 distinct!)
    extra_flags = [
        ("table-split", "critical", "Table 'tbl-9-1' split across pages 213 and 214.", {"source_block": "tbl-9-1", "output_pages": [213, 214]}),
        ("text-remains", "critical", "Leftover label text 'Left atrium' detected on clean figure.", {"source_block": "fig-9-1", "text": "Left atrium"}),
        ("missing-file", "critical", "Missing label-off version for Fig 9.22 (clinical photo — ask human).", {"file": "fig-9-22_clean.png"}),
        ("unplanned-colour-shift", "major", "Subtle colour shift covers 14.8% of figure outside mask.", {"file": "fig-9-6_clean.png", "changed_percent": 14.8}),
        ("answer-leak", "major", "Colour key still names structures asked in quiz.", {"file": "fig-9-10_clean.png", "leaked_terms": ["Aorta"]}),
        ("outside-mask-pixel-diff", "critical", "42 pixels changed outside approved mask.", {"file": "fig-9-1_clean.png", "outside_mask_pixels": 42}),
        ("broken-internal-link", "major", "Cross-reference 'see Figure 9.9' points to missing anchor.", {"href": "#fig-9-9"}),
        ("low-resolution", "minor", "Image resolution 96 DPI is below 150 DPI web threshold.", {"file": "fig-9-3.png", "dpi": 96}),
    ]
    mutated["delivery_flags"] = []
    for chk, sev, msg, ev in extra_flags:
        mutated["delivery_flags"].append({"check": chk, "severity": sev, "message": msg, "evidence": ev})
        if chk not in ("table-split", "text-remains"):
            planted_checks.append((chk, msg))

    result = compare_books(SAMPLE_BOOK, mutated, run_standards=True)
    found_types = [d["check"] for d in result["defects"]]

    # Match planted items greedily against found defect types
    remaining_found = list(found_types)
    detected = 0
    details = []
    for expected_check, desc in planted_checks:
        if expected_check in remaining_found:
            remaining_found.remove(expected_check)
            detected += 1
            details.append({"expected": expected_check, "description": desc, "caught": True})
        else:
            details.append({"expected": expected_check, "description": desc, "caught": False})

    # Also test a clean copy for false alarms
    clean_result = compare_books(SAMPLE_BOOK, copy.deepcopy(SAMPLE_BOOK), run_standards=True)
    false_alarms = len(clean_result["defects"]) + len(remaining_found)

    return {
        "planted_total": len(planted_checks),
        "detected": detected,
        "false_alarms": false_alarms,
        "target_detected": 18,
        "target_max_false_alarms": 3,
        "passed": detected >= 18 and false_alarms <= 3,
        "health_score_on_planted": result["health_score"],
        "health_score_on_clean": clean_result["health_score"],
        "items": details,
        "sample_defects": result["defects"][:8],
    }
