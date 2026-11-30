r"""Search words: normalising Arabic/Latin text, the Qur'an's ordinary spelling, light Arabic stems
.

WHY (quran_words). Our Qur'an file is in the Mushaf's Uthmani spelling: الربوا، قومين، الصدقت، يسـٔلونك.
Books, hadith and our own typing use the ordinary spelling: الربا، قوامين، الصدقات، يسألونك.
The verse text shown to the reader stays the Mushaf text, untouched; only the SEARCH words get the ordinary
spelling as well.

  standard_forms(verse) -> (ordinary-spelling words, extra forms)
  stem(word) -> the word without its joined particles (و ف، then ب ك ل before ال، then ال)
  search_text(source, heading, text) -> (exact words, stems) for the word index.
Latin text (English KBs) only gets lower case: the same functions serve every KB.
"""
import re

TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")


def norm(s):
    """Arabic: drop vowel marks and tatweel, unify alef/ya/ta marbuta/hamza seats; Latin: lower case."""
    s = TASHKEEL.sub("", s)
    s = re.sub("[\u0622\u0623\u0625\u0671]", "\u0627", s)  # آ أ إ ٱ -> ا
    s = s.replace("\u0649", "\u064A").replace("\u0629", "\u0647")  # ى -> ي, ة -> ه
    s = s.replace("\u0624", "\u0648").replace("\u0626", "\u064A")  # ؤ -> و, ئ -> ي
    return s.lower()


DAG, HAM, TAT = "ٰ", "ٔ", "ـ"
V = "ً-ْ"                                   # vowel marks, tanween, shadda, sukun
DROP = re.compile("[ٓۖ-ۜ۞ۣ۠ۢۨ-ۭ]")   # maddah, pause and reading marks
LET = "ء-غف-يٱ"
SPECIAL = [  # ordinary spelling of words the rules cannot reach (after marks are removed)
    (re.compile("^([وفب]{0,2})اليل"), r"\1الليل"),
    (re.compile("^([وف]?)الاتي$"), r"\1اللاتي"),
    (re.compile("^([وف]?)الايي$"), r"\1اللايي"),
    (re.compile("^هانتم$"), "ها انتم"),
    (re.compile("^([وف]?)ابرهم$"), r"\1ابراهيم"),
]


KEEP = re.compile("^[وفبكل]{0,2}(ذلك(م|ما|ن)?|لكن(ا|ي|كم|هم|ه)?|هذا|هذه|هذان|هذين|هولاء|اوليك(م)?|الرحمن|"
                  "اله(ا|كم|نا|ك|ه|هم|ين|ي)?)$")


def _word(w, seat_ya):
    w = DROP.sub("", w)
    w = re.sub(DAG + "ؤ[" + V + "]?ا۟$", "اء", w)                 # الضعفٰٓؤا -> الضعفاء
    w = re.sub("ؤ[" + V + "]?ا۟$", "أ", w)                        # الملؤا -> الملأ
    w = w.replace("۟", "")
    w = re.sub("^([وف][" + V + "]?)?يَ" + DAG, lambda m: (m.group(1) or "") + "يا ", w)   # يٰأيها -> يا أيها
    w = re.sub("و" + DAG + "ا", "ا", w)                                # الربوٰا -> الربا
    w = re.sub("و" + DAG, "ا", w)                                      # الصلوٰة -> الصلاة
    w = re.sub("ى" + DAG + "(?=[" + LET + "])", "ا", w)                # التورىٰة -> التوراة
    w = w.replace("ى" + DAG, "ى")                                      # علىٰ -> على

    w = re.sub(TAT + "[" + V + "]*" + DAG + HAM, "آ", w)                  # ٱلْـَٰٔنَ -> الآن

    def seat(m):
        v = (m.group(1) or "") + (m.group(2) or "")
        alef = m.group(3) or ""
        if seat_ya:
            return "ئ" + v + alef
        if "ُ" in v:
            return "ؤ" + alef
        if "ِ" in v:
            return "ئ" + alef
        return "آ" if alef else "أ" + v
    w = re.sub(TAT + "([" + V + "]*)" + HAM + "([" + V + "]*)(ا?)", seat, w)   # يسـٔلونك، ـٔاخرة، سيـٔات
    w = w.replace(HAM, "ء")
    w = re.sub(TAT + "?ۧ", "ي", w)                                # النبيـۧن -> النبيين
    w = re.sub("(ه[" + V + "]*)[ۥۦ]$", r"\1", w)             # بهۦ، لهۥ : the pronoun's long vowel
    w = w.replace("ۦ", "ي").replace("ۥ", "و")                # يحيۦ -> يحيي، داوۥد -> داوود
    w = w.replace(DAG, "ا")                                            # الكتٰب -> الكتاب
    w = re.sub("ءَ?ا", "آ", w)                                    # ءامنوا -> آمنوا، قرءان -> قرآن
    w = re.sub("^ء(?=[" + V + "]*[أإ])", "أ", w)                       # ءأنذرتهم -> أأنذرتهم
    if not seat_ya:                                                    # a hamza on the line inside a word
        w = re.sub("^(أ\u064E)ء(?=\u0650)", lambda m: m.group(1) + "إ", w)                # أءذا -> أإذا
        w = re.sub("(?<=[" + LET + V + "])ء(?=\u0650[" + LET + "])", "ئ", w)             # إسراءيل -> إسرائيل
        w = re.sub("(?<=\u0650)ء(?=[" + V + "]*[" + LET + "])", "ئ", w)                  # يستهزءون -> يستهزئون
        w = re.sub("(?<=\u064E)ء(?=\u064E[" + LET + "])", "أ", w)                        # أرءيتم -> أرأيتم
    out = []
    for t in norm(w).split():
        for rx, to in SPECIAL:
            t = rx.sub(to, t)
        out += t.split()
    return out


def standard_forms(verse):
    """(text in ordinary spelling, list of extra word forms worth indexing as well)."""
    main, extra = [], []
    for w in verse.split():
        b = _word(w, False)
        if not b:
            continue
        plain = norm(w).split()
        if len(plain) == 1 and KEEP.match(plain[0]):
            b, plain = plain, b
        main += b
        seen = set(b)
        for t in _word(w, True) + plain:                 # the other hamza seat; the plain Mushaf letters
            if t and t not in seen:
                seen.add(t)
                extra.append(t)
    return " ".join(main), extra


def stem(t):
    """Light stem: joined particles off the front only. Consistent, not linguistic: the same rule is applied
    to the books and to the question, so both sides meet."""
    if len(t) >= 4 and t[0] in "وف":
        t = t[1:]
    for p in ("بال", "كال", "فال", "وال"):
        if t.startswith(p) and len(t) >= len(p) + 3:
            return t[len(p):]
    if t.startswith("لل") and len(t) >= 5:
        return t[2:]
    if t.startswith("ال") and len(t) >= 5:
        return t[2:]
    return t


WORD = re.compile("[ء-يٱ-ۓa-z0-9]+")


def stems(normed):
    return " ".join(stem(t) for t in WORD.findall(normed))


def search_text(source, heading, text):
    """The two columns of the word index for one passage: exact words, light stems."""
    if source == "quran":
        ar, _, en = text.partition("\n")
        main, extra = standard_forms(ar)
        exact = norm(heading) + "\n" + main + "\n" + " ".join(extra) + "\n" + norm(en)
    else:
        exact = norm(heading + "\n" + text)
    return exact, stems(exact)
