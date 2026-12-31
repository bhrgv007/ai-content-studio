"""Engine 4 · Courseware Engine — rescue levels, SCORM bridge, automated path test robot."""

from __future__ import annotations

from typing import Any, Dict, List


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


def run_courseware_robot(standard: str = "SCORM 1.2") -> Dict[str, Any]:
    """Simulate an automated test robot playing every path of the rescued course
    and asserting the LMS receives the exact score and completion status.
    """
    paths = [
        {
            "path": "All correct",
            "answers": [q["answer"] for q in DEMO_QUIZ_ITEMS],
            "expected_score": 100,
            "expected_status": "passed",
        },
        {
            "path": "Mixed (2/3)",
            "answers": [DEMO_QUIZ_ITEMS[0]["answer"], DEMO_QUIZ_ITEMS[1]["answer"], "Aorta"],
            "expected_score": 67,
            "expected_status": "passed",
        },
        {
            "path": "All wrong (0/3)",
            "answers": ["Tricuspid valve", "Right atrium", "Aorta"],
            "expected_score": 0,
            "expected_status": "failed",
        },
    ]

    results = []
    for p in paths:
        correct = sum(1 for a, q in zip(p["answers"], DEMO_QUIZ_ITEMS) if a == q["answer"])
        score = round((correct / len(DEMO_QUIZ_ITEMS)) * 100)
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
        "course_id": "cw-cardiac-101",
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
