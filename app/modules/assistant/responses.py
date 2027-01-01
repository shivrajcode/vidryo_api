"""Localize verified summaries without giving a model access to family records."""


def summary(card, lang):
    index = ("en", "ne", "roman").index(lang)
    m, rows = card["metrics"], card["rows"]
    if card["type"] == "results":
        return (
            "Exam marks are unavailable in the family assistant. Contact the school for released results.",
            "सहायकमा परीक्षाको अंक उपलब्ध छैन। प्रकाशित नतिजाका लागि विद्यालयमा सम्पर्क गर्नुहोस्।",
            "Sahayakma parikshako anka upalabdha chhaina. Prakashit natijaka lagi vidyalayama samparka garnuhos.",
        )[index]
    if not rows:
        return (
            "No matching records.",
            "मिल्दो विवरण भेटिएन।",
            "Mildo bibaran bhetiyena.",
        )[index]
    if card["type"] == "attendance":
        present, absent, marked = m["Present"], m["Absent"], m["Marked days"]
        return (
            f"Of {marked} marked days, {present} were present and {absent} absent.",
            f"हाजिरी भएका {marked} दिनमध्ये {present} दिन उपस्थित र {absent} दिन अनुपस्थित।",
            f"{marked} din ko hajirima {present} din upasthit ra {absent} din anupasthit.",
        )[index]
    if card["type"] == "fees":
        balance = m["Outstanding"]
        return (
            f"The outstanding balance is {balance}.",
            f"बाँकी शुल्क {balance} छ।",
            f"Baki shulka {balance} cha.",
        )[index]
    if card["type"] == "exams":
        name, day = rows[0]["Exam"], rows[0]["Starts"]
        if day:
            return (
                f"{name} starts on {day}.",
                f"{name} सुरु हुने मिति {day} हो।",
                f"{name} suru hune miti {day} ho.",
            )[index]
    count = len(rows)
    return (
        f"{count} matching records.",
        f"{count} वटा मिल्दो विवरण।",
        f"{count} ota milda bibaran.",
    )[index]
