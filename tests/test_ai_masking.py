from app.modules.ai_layer.masking import PiiMasker
from app.modules.ai_layer.schemas import PiiKind, PiiTerm

TERMS = [
    PiiTerm(PiiKind.STUDENT, "Ram Sharma"),
    PiiTerm(PiiKind.STUDENT, "Ram"),
    PiiTerm(PiiKind.STUDENT, "Sita Rai"),
    PiiTerm(PiiKind.ID, "STU-001"),
]


def test_masks_names_and_ids():
    m = PiiMasker(TERMS)
    out = m.mask("Ram Sharma (STU-001) scored 85 in Math.")
    assert "Ram" not in out and "STU-001" not in out
    assert out == "[STUDENT_1] ([ID_1]) scored 85 in Math."


def test_longest_match_wins_and_whole_words_only():
    m = PiiMasker(TERMS)
    out = m.mask("Ram Sharma and Ram met Ramesh.")
    assert out == "[STUDENT_1] and [STUDENT_2] met Ramesh."


def test_case_insensitive_and_consistent_tokens():
    m = PiiMasker(TERMS)
    out = m.mask("sita rai helped SITA RAI. Sita  Rai again.")
    assert out == "[STUDENT_1] helped [STUDENT_1]. [STUDENT_1] again."


def test_masks_phone_and_email_without_terms():
    m = PiiMasker()
    out = m.mask("Call 9812345678 or +977-9801234567, mail parent@example.com")
    assert out == "Call [PHONE_1] or [PHONE_2], mail [EMAIL_1]"


def test_unmask_round_trip_including_missing_brackets():
    m = PiiMasker(TERMS)
    masked = m.mask("Ram Sharma and Sita Rai")
    assert m.unmask(masked) == "Ram Sharma and Sita Rai"
    assert m.unmask("Well done STUDENT_1!") == "Well done Ram Sharma!"


def test_unmask_does_not_confuse_similar_tokens():
    m = PiiMasker([PiiTerm(PiiKind.STUDENT, f"Student Name{i}") for i in range(1, 12)])
    masked = m.mask("Student Name1 and Student Name10")
    assert m.unmask(masked) == "Student Name1 and Student Name10"


def test_unknown_tokens_left_alone():
    m = PiiMasker(TERMS)
    m.mask("Ram Sharma")
    assert m.unmask("[STUDENT_9] is unknown") == "[STUDENT_9] is unknown"
