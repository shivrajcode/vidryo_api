"""Rule-based language detection, topic detection and privacy guard."""

import re
import unicodedata

DEVANAGARI = re.compile(r"[ऀ-ॿ]")

ROMAN_NEPALI_MARKERS = {
    "mero",
    "mera",
    "meri",
    "hamro",
    "kati",
    "cha",
    "chha",
    "chaina",
    "kasto",
    "kahile",
    "baki",
    "baaki",
    "bhayo",
    "bhaye",
    "aaja",
    "aja",
    "bholi",
    "gareko",
    "garnu",
    "parne",
    "dekhau",
    "dekhaunus",
    "bhana",
    "bhannus",
    "suchana",
    "soochana",
    "pariksha",
    "parikshya",
    "hajiri",
    "gayal",
    "tirna",
    "kun",
    "chu",
    "chhu",
    "thiyo",
    "malai",
}

# Latin keywords match whole words; Devanagari keywords match anywhere (suffixes attach).
TOPIC_KEYWORDS = {
    "attendance": [
        r"attendance",
        r"attendence",
        r"miss(ed)? (any )?(class(es)?|school)",
        r"in school",
        r"school (gaina|gayo|gako|aayo|aaina)",
        "विद्यालय आ",
        "स्कुल आ",
        r"absent",
        r"absences?",
        r"present",
        r"attend(ed)?",
        r"hajiri",
        r"haajiri",
        r"upasthit[i]?",
        r"anupasthit[i]?",
        r"gayal",
        "हाजिर",
        "उपस्थित",
        "अनुपस्थित",
        "गयल",
        "एटेन्डेन्स",
        "अटेन्डेन्स",
    ],
    "fees": [
        r"fees?",
        r"tuition",
        r"payments?",
        r"dues",
        r"balance",
        r"bills?",
        r"receipts?",
        r"payment history",
        r"shulka?",
        r"sulka",
        r"paisa",
        r"tirna",
        r"tirnu",
        r"owe[ds]?",
        r"money",
        "रकम",
        "शुल्क",
        "फी",
        "फिस",
        "बक्यौता",
        "तिर्न",
        "पैसा",
    ],
    "homework": [
        r"home ?works?",
        r"assignments?",
        r"gri?haka+rya\w*",
        "गृहकार्य",
        "होमवर्क",
        "गृह कार्य",
    ],
    "exams": [
        r"exams?",
        r"examinations?",
        r"tests?",
        r"pariksha",
        r"parikshya",
        r"pareeksha",
        r"ja?anch",
        "परीक्षा",
        "परिक्षा",
        "जाँच",
        "एक्जाम",
    ],
    "results": [
        r"results?",
        r"marks?",
        r"scores?",
        r"grades?",
        r"report cards?",
        "नतिजा",
        "परिणाम",
        "प्राप्ताङ्क",
        "अंक",
        "अङ्क",
        "नम्बर",
        r"natija",
        r"anka",
    ],
    "timetable": [
        r"timetable",
        r"class schedule",
        r"class times?",
        r"period schedule",
        "समय तालिका",
        "कक्षाको समय",
    ],
    "feedback": [
        r"feedback",
        r"teacher comments?",
        r"teacher review",
        "शिक्षकको प्रतिक्रिया",
        "सुझाव",
    ],
    "progress": [
        r"progress",
        r"performance",
        r"academic report",
        r"learning gaps?",
        "प्रगति",
        "कार्यसम्पादन",
    ],
    "notices": [
        r"notices?",
        r"closed",
        r"announcements?",
        r"news",
        r"holidays?",
        r"meetings?",
        r"suchana",
        r"soochana",
        r"bida",
        r"chh?utti",
        "सूचना",
        "नोटिस",
        "बिदा",
        "छुट्टी",
    ],
    "notifications": [r"notifications?", r"alerts?", r"reminders?", "सूचनाहरू", "अलर्ट"],
}

CHILD_TERMS = [
    r"child(?:ren)?",
    r"kid",
    r"son",
    r"daughter",
    r"student",
    r"learner",
    r"bachcha",
    r"bachha",
    r"chhora",
    r"chhori",
    r"santan",
    "बच्चा",
    "बच्ची",
    "छोरा",
    "छोरी",
    "सन्तान",
    "विद्यार्थी",
]
NAME_TERMS = [r"name", r"naam", r"nam", "नाम", "नाउँ"]
SELF_TERMS = [
    r"i",
    r"me",
    r"my",
    r"myself",
    r"mero",
    r"merai",
    r"malai",
    r"maile",
    r"ma",
    "मेरो",
    "मलाई",
    "म",
]

OTHER_STUDENT_PHRASES = [
    r"(?:other|another|second|third) child",
    r"other students?",
    r"another student",
    r"classmates?",
    r"my friend'?s?",
    r"all students",
    r"every ?one'?s",
    r"somebody else",
    r"someone else",
    r"aru (student|bidyarthi|ko)",
    r"sathi ?ko",
    r"arko (student|bidyarthi)",
    "अरू",
    "अरु विद्यार्थी",
    "अरुको",
    "साथीको",
    "अर्को विद्यार्थी",
    "सबै विद्यार्थी",
]

TODAY_WORDS = [r"today", r"aaja", r"aja", "आज"]


def _contains(text: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if DEVANAGARI.search(pattern):
            if pattern in text:
                return True
        elif re.search(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", text):
            return True
    return False


def detect_language(text: str) -> str:
    """Return 'ne' (Nepali), 'roman' (Roman Nepali) or 'en' (English)."""
    if DEVANAGARI.search(text):
        return "ne"
    words = set(re.findall(r"[a-z]+", text.lower()))
    return "roman" if words & ROMAN_NEPALI_MARKERS else "en"


# Precompile the fixed vocabulary. No user text enters a process-wide cache.
TOPIC_PATTERNS = {
    topic: re.compile(
        "|".join(
            (
                re.escape(w)
                if DEVANAGARI.search(w)
                else rf"(?<![a-z0-9])(?:{w})(?![a-z0-9])"
            )
            for w in words
        )
    )
    for topic, words in TOPIC_KEYWORDS.items()
}


def detect_topics(text: str) -> list[str]:
    lowered = unicodedata.normalize("NFKC", text).casefold()
    lowered = re.sub(r"\bhw\b", "homework", lowered)
    topics = [
        topic for topic, pattern in TOPIC_PATTERNS.items() if pattern.search(lowered)
    ]
    if (
        "results" in topics
        and "exams" in topics
        and not _contains(lowered, [r"upcoming", r"next", r"schedule", r"when", "कहिले"])
    ):
        topics.remove("exams")
    return topics


def asks_about_child_name(text: str) -> bool:
    lowered = text.lower()
    return _contains(lowered, CHILD_TERMS) and _contains(lowered, NAME_TERMS)


def asks_about_self_name(text: str) -> bool:
    lowered = text.lower()
    return _contains(lowered, NAME_TERMS) and _contains(lowered, SELF_TERMS)


def asks_about_today(text: str) -> bool:
    return _contains(text.lower(), TODAY_WORDS)


def _student_references(student: dict) -> set[str]:
    name = (student.get("full_name") or "").strip()
    first = name.split()[0] if name else ""
    return {
        unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
        for value in (name, first, student.get("student_code")) if value
    }


def _reference_pattern(value: str) -> str:
    return rf"(?<![\w\u0900-\u0963]){re.escape(value)}(?=को|[^\w\u0900-\u0963]|$)"


# Only interpret a word as a possible name in a person-specific position.
# Free-form wording elsewhere (including greetings) is unrestricted.
GENERIC_REFERENCES = frozenset("""
i me my mine our us you your he him his she her hers they them their it its
child children son daughter kid student school class teacher family parents students teachers staff
transport transportation bus tuition books uniform lunch hostel library sports canteen admission
today yesterday tomorrow week month year term day this last next current
what when how who where there that here please show check list tell give can could would any
explain display get view see find provide send calculate compare review cumulative recent
a an the all any each every both first second third full entire previous earlier later
january february march april may june july august september october november december
sunday monday tuesday wednesday thursday friday saturday outstanding unpaid pending due
math maths science english nepali social studies attendance homework fees exam
monthly weekly daily recent latest upcoming available total remaining overdue personal detailed
mero meri mera hamro chhora chhori bachcha bachha santan school aaja aja hijo bholi mahina hapta saptaha din barsa barsha kaksha bidyalaya
मेरो मेरी हाम्रो छोरी छोरा बच्चा विद्यार्थी विद्यालय स्कुल कक्षा आज हिजो भोलि महिना हप्ता साता दिन वर्ष
""".split())


def asks_about_someone_else(text: str, me: dict, everyone: list[dict]) -> bool:
    """Check explicit identity cues using only the caller's linked students."""
    lowered = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    if _contains(lowered, OTHER_STUDENT_PHRASES):
        return True

    own = _student_references(me)
    for row in everyone:
        if row["id"] != me["id"] and any(
            re.search(_reference_pattern(value), lowered)
            for value in _student_references(row) - own
        ):
            return True

    # Match full names before first names so a different surname stays visible.
    for value in sorted(own, key=len, reverse=True):
        lowered = re.sub(_reference_pattern(value), "my", lowered)
    if re.search(r"\b(?:s\d{3,}|stu[-_]?\d+)\b", lowered):
        return True

    for match in re.finditer(r"([a-z]+)(?:'s\b|\s+ko\b)|([\u0900-\u0963]+)को", lowered):
        candidate = match[1] or match[2]
        if candidate not in GENERIC_REFERENCES and not detect_topics(candidate):
            return True

    # Bare names before a record type need a stronger signal than an unfamiliar
    # adjective ("show cumulative attendance"). Preserve capitalization here.
    for match in re.finditer(
        r"(?:\b(?i:show|check|list)\s+|^\s*)([A-Z][a-z]+)(?:\s+[A-Z][a-z]+)?\s+"
        r"(?i:attendance|fees?|homework|marks|results)\b", text,
    ):
        candidate = match[1].casefold()
        if candidate not in own and candidate not in GENERIC_REFERENCES and not detect_topics(candidate):
            return True

    # Examples: "fees for sita rai", "Was Sita absent?".
    for match in re.finditer(
        r"\b(?:for|of|about|student named)\s+([a-z]+)\b(?=\s+[a-z]+\b|[?.!]*$)"
        r"|\b(?:was|is|did|has)\s+([a-z]+)\s+(?=present|absent|late|attend|pay|submit)",
        lowered,
    ):
        candidate = match[1] or match[2]
        if candidate not in GENERIC_REFERENCES and not detect_topics(candidate):
            return True
    return False
