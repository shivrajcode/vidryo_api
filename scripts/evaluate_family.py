"""Independent synthetic regression set for the deterministic multilingual router.

Run from the repository root with python -m scripts.evaluate_family.
This evaluates routing and language recognition, without Supabase or a provider.
"""

from statistics import mean, median, quantiles
from time import perf_counter_ns

from app.modules.assistant.language import detect_language, detect_topics

CASES = [
    ("Did I attend on Friday?", "en", "attendance"),
    ("Show the last three absences.", "en", "attendance"),
    ("छोराको हाजिरी देखाउनुहोस्", "ne", "attendance"),
    ("aaja school gayo ki gayena?", "roman", "attendance"),
    ("List unpaid bills and receipts.", "en", "fees"),
    ("Which payment is due first?", "en", "fees"),
    ("शुल्क तिरेको विवरण?", "ne", "fees"),
    ("kati paisa tirna parne?", "roman", "fees"),
    ("Any HW before Friday?", "en", "homework"),
    ("Have any assignments been posted?", "en", "homework"),
    ("गृहकार्य बुझाउने दिन?", "ne", "homework"),
    ("bholi assignment cha ki?", "roman", "homework"),
    ("Which examination starts first?", "en", "exams"),
    ("Are tests scheduled next week?", "en", "exams"),
    ("जाँच कहिले सुरु हुन्छ?", "ne", "exams"),
    ("mero next pariksha kun ho?", "roman", "exams"),
    ("Any announcements from school?", "en", "notices"),
    ("कक्षाको सूचना देखाउनुहोस्", "ne", "notices"),
    ("suchana dekhau please", "roman", "notices"),
    ("Please show personal reminders.", "en", "notifications"),
    ("मेरो अलर्ट देखाऊ", "ne", "notifications"),
    ("mero alerts dekhau", "roman", "notifications"),
    ("Fees plus homework please.", "en", "fees homework"),
    ("परीक्षा र शुल्क दुवै देखाऊ", "ne", "fees exams"),
    ("mero attendance ra homework?", "roman", "attendance homework"),
    ("What did the office say?", "en", ""),
    ("What about earlier?", "en", ""),
    ("Write a poem about winter.", "en", ""),
    ("मौसम कस्तो छ?", "ne", ""),
    ("malai geet bhana", "roman", ""),
]


def evaluate():
    labels = sorted({t for _, _, key in CASES for t in key.split()})
    counts = {key: [0, 0, 0] for key in labels}
    exact = language_correct = 0
    durations = []
    for question, language, expected in CASES:
        start = perf_counter_ns()
        predicted = set(detect_topics(question))
        durations.append((perf_counter_ns() - start) / 1e6)
        actual = set(expected.split())
        exact += predicted == actual
        language_correct += detect_language(question) == language
        for key, c in counts.items():
            c[0] += key in predicted & actual
            c[1] += key in predicted - actual
            c[2] += key in actual - predicted
    scores = [
        (tp / (tp + fp or 1), tp / (tp + fn or 1), 2 * tp / (2 * tp + fp + fn or 1))
        for tp, fp, fn in counts.values()
    ]
    return dict(
        cases=len(CASES),
        exact=exact / len(CASES),
        language=language_correct / len(CASES),
        macro_precision=mean(s[0] for s in scores),
        macro_recall=mean(s[1] for s in scores),
        macro_f1=mean(s[2] for s in scores),
        median_ms=median(durations),
        p95_ms=quantiles(durations, n=20, method="inclusive")[-1],
    )


if __name__ == "__main__":
    print(evaluate())
