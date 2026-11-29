"""Adaptive skill assessment.

* Questions: Gemini generates 4 easy / 4 medium / 4 hard MCQs per skill (cached in SQLite).
  The small built-in bank below is only an offline fallback.
* Adaptive: an Elo/IRT-style ability estimate (0-1) moves after every answer and decides the
  difficulty of the next question. Hard questions answered correctly count for more.
* Stops after 5-8 questions, earlier once the estimate has stabilised.
"""
import math
import random
import uuid
from typing import Any, Dict, List, Optional, cast

from recommendation_engine import gemini_available, gemini_json

DIFF_VALUE = {1: 0.2, 2: 0.5, 3: 0.8}     # difficulty on the same 0-1 scale as ability
MIN_Q, MAX_Q = 5, 8
SESSIONS: Dict[str, dict] = {}              # in-memory; a test is lost if the server restarts

# Offline fallback: (skill, question, options, index_of_correct_option)
_BANK = [
    ("Python", "What does len({1, 2, 2, 3}) return?", ["2", "3", "4", "Error"], 1),
    ("Python", "Which keyword turns a function into a generator?", ["return", "yield", "lambda", "async"], 1),
    ("Python", "Which of these types is immutable?", ["list", "dict", "set", "tuple"], 3),
    ("Python", "Which statement is used to handle exceptions?", ["try", "catch", "except", "finally"], 2),
    ("Python", "What does *args collect in a function definition?", ["Keyword arguments", "Positional arguments", "A tuple of globals", "A dictionary"], 1),
    ("SQL", "Which clause filters rows AFTER grouping?", ["WHERE", "HAVING", "GROUP BY", "ORDER BY"], 1),
    ("SQL", "Which join keeps every row from the left table?", ["INNER JOIN", "LEFT JOIN", "CROSS JOIN", "NATURAL JOIN"], 1),
    ("SQL", "Which constraint uniquely identifies each row and disallows NULL?", ["FOREIGN KEY", "PRIMARY KEY", "CHECK", "DEFAULT"], 1),
    ("SQL", "Which keyword removes duplicate rows from query results?", ["UNIQUE", "DISTINCT", "GROUP", "LIMIT"], 1),
    ("SQL", "Which function counts non-NULL values in a column?", ["SUM", "COUNT", "MAX", "AVG"], 1),
    ("JavaScript", "What does typeof null return?", ["'null'", "'object'", "'undefined'", "'number'"], 1),
    ("JavaScript", "Which declaration is block-scoped?", ["var", "let", "function", "implicit global"], 1),
    ("JavaScript", "Promise.all resolves when...", ["any promise resolves", "all promises resolve", "the first one rejects", "a timeout passes"], 1),
    ("JavaScript", "Which operator checks both value and type?", ["=", "==", "===", "!="], 2),
    ("JavaScript", "Which method adds an item to the end of an array?", ["push()", "pop()", "shift()", "unshift()"], 0),
    ("Machine Learning", "Which task is regression?", ["Spam detection", "Predicting house prices", "Labeling images", "Grouping customers"], 1),
    ("Machine Learning", "Which pattern signals overfitting?", ["High train, low test accuracy", "Low train and test accuracy", "Low train, high test accuracy", "Equal train and test accuracy"], 0),
    ("Machine Learning", "Which technique helps reduce overfitting?", ["Regularization", "Dropping the validation set", "Raising learning rate", "Adding noise labels"], 0),
    ("Machine Learning", "What is the purpose of a training and test split?", ["To tune CSS", "To evaluate generalization", "To increase labels", "To reduce RAM usage"], 1),
    ("Machine Learning", "Which metric is often used for binary classification?", ["F1 score", "Timezone", "Page count", "RGB value"], 0),
    ("Statistics", "Which measure is most robust to outliers?", ["Mean", "Median", "Range", "Variance"], 1),
    ("Statistics", "A p-value below 0.05 typically means...", ["The null is true", "Reject the null at the 5% level", "The effect is large", "The data is normal"], 1),
    ("Statistics", "Standard deviation measures...", ["Central tendency", "Spread", "Skewness direction", "Sample count"], 1),
    ("Statistics", "Which distribution is commonly used for binary outcomes?", ["Normal", "Bernoulli", "Poisson", "Uniform"], 1),
    ("Statistics", "What does a confidence interval estimate?", ["A fixed population parameter", "A range of plausible parameter values", "Every sample value", "A probability of data errors"], 1),
    ("React", "Which hook runs side effects?", ["useState", "useEffect", "useRef", "useContext"], 1),
    ("React", "Props are...", ["Mutable component state", "Read-only inputs to a component", "A global store", "CSS rules"], 1),
    ("React", "Why give list items a key?", ["Styling", "Efficient reconciliation", "Event handling", "Routing"], 1),
    ("React", "What does useState return?", ["Only a setter", "A state value and setter", "A DOM element", "An API response"], 1),
    ("React", "Which syntax passes a JavaScript expression in JSX?", ["[[...]]", "{{...}}", "{...}", "(...:)"], 2),
    ("HTML", "Which element is semantic for navigation links?", ["<div>", "<nav>", "<span>", "<b>"], 1),
    ("HTML", "Which attribute provides image alt text for accessibility?", ["title", "alt", "src", "name"], 1),
    ("HTML", "Which element holds page metadata?", ["<body>", "<head>", "<footer>", "<main>"], 1),
    ("HTML", "Which element creates a clickable hyperlink?", ["<link>", "<a>", "<href>", "<button>"], 1),
    ("HTML", "Which attribute associates a label with a form control?", ["for", "name", "class", "href"], 0),
    ("Git", "Which command creates and switches to a new branch?", ["git branch -d x", "git checkout -b x", "git merge x", "git stash x"], 1),
    ("Git", "What does git clone do?", ["Copies a remote repo locally", "Deletes a branch", "Rewrites history", "Creates a tag"], 0),
    ("Git", "Which command replays commits on top of another base?", ["git rebase", "git init", "git add", "git log"], 0),
    ("Git", "Which command stages changes for the next commit?", ["git status", "git add", "git log", "git fetch"], 1),
    ("Git", "Which command combines changes from another branch?", ["git merge", "git clean", "git reset --hard", "git blame"], 0),
    ("Agile", "What is the primary purpose of a daily Scrum?", ["To report status to a manager", "To inspect progress and adapt the plan", "To assign every task for the sprint", "To approve completed releases"], 1),
    ("Agile", "Who is responsible for ordering the Product Backlog to maximize value?", ["Scrum Master", "Developers", "Product Owner", "Project sponsor"], 2),
    ("Agile", "What should a team do when it learns that a sprint goal is at risk?", ["Hide the issue until the sprint review", "Collaborate and adapt the work while keeping the goal in view", "Extend the sprint automatically", "Add more work without discussing it"], 1),
    ("Agile", "What is the purpose of a sprint retrospective?", ["Demonstrate the increment to stakeholders", "Inspect how the team worked and identify improvements", "Reorder the Product Backlog", "Estimate the next release date"], 1),
    ("Agile", "Which statement best describes an increment in Scrum?", ["A list of tasks planned for the next sprint", "A usable step toward the product goal that meets the Definition of Done", "A report of individual team performance", "A set of unreviewed features"], 1),
]


STATIC: List[Dict] = [
    {"id": f"s{i}", "skill": sk, "difficulty": 1 + (i % 3), "question": q, "options": o, "answer": a, "explanation": ""}
    for i, (sk, q, o, a) in enumerate(_BANK)
]
STATIC_SKILLS = {q["skill"] for q in STATIC}


def generic_questions(skill: str) -> List[Dict]:
    """Offline fallback for skills that do not have a dedicated bank."""
    templates = [
        ("What is a fundamental responsibility of working with {}?", ["Ignoring requirements", "Understanding core concepts and using them correctly", "Avoiding validation", "Working only from memory"], 1),
        ("Which approach best shows practical knowledge of {}?", ["Using it without testing", "Applying it to a small real-world problem", "Copying solutions unchanged", "Skipping documentation"], 1),
        ("How should a beginner validate work in {}?", ["By assuming it is correct", "Through tests, examples, and review", "By removing error messages", "By changing requirements"], 1),
        ("What improves reliability when building with {}?", ["Unchecked inputs", "Clear structure, testing, and review", "Duplicated code", "Avoiding edge cases"], 1),
        ("How should an experienced candidate approach a difficult {} problem?", ["Guess until it works", "Break it down, measure, debug, and document trade-offs", "Ignore constraints", "Skip the solution rationale"], 1),
    ]
    return [
        {
            "id": f"u{skill.lower().replace(' ', '-')}-{i}",
            "skill": skill,
            "difficulty": 1 + (i // 2),
            "question": q.format(skill),
            "options": options,
            "answer": answer,
            "explanation": "",
        }
        for i, (q, options, answer) in enumerate(templates)
    ]


# ---------------------------------------------------------------- question bank
def generate_questions(skill: str) -> List[Dict]:
    prompt = f"""Write 12 multiple-choice questions that assess practical knowledge of "{skill}" for a job candidate.
Exactly 4 questions at each difficulty:
 1 = fundamentals every beginner should know
 2 = applied, typical interview questions
 3 = advanced: tricky edge cases, debugging, performance or design trade-offs
Return ONLY a JSON array. Each item: {{"difficulty": 1|2|3, "question": string, "options": [4 strings],
"answer": index 0-3 of the single correct option, "explanation": one sentence on why it is correct}}.
Rules: self-contained questions, short code snippets only when needed, plausible distractors,
no "all of the above" / "none of the above", vary the position of the correct option, no duplicates."""
    out = []
    items = gemini_json(prompt, temperature=0.7, timeout=90)
    if not isinstance(items, list):
        raise RuntimeError("Gemini returned invalid question JSON")
    for item in cast(List[Dict[str, Any]], items):
        try:
            opts = [str(o).strip() for o in item["options"]]
            ans, diff = int(item["answer"]), int(item["difficulty"])
            if len(opts) != 4 or len(set(opts)) != 4 or not 0 <= ans <= 3 or diff not in DIFF_VALUE:
                continue
            correct = opts[ans]
            random.shuffle(opts)                     # remove any positional bias
            out.append({"difficulty": diff, "question": str(item["question"]).strip(), "options": opts,
                        "answer": opts.index(correct), "explanation": str(item.get("explanation", "")).strip()})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def load_pool(db, skill: str) -> List[Dict]:
    import models
    pool = [dict(q) for q in STATIC if q["skill"] == skill]
    for r in db.query(models.GeneratedQuestion).filter_by(skill=skill).all():
        pool.append({"id": f"g{r.id}", "skill": skill, "difficulty": r.difficulty, "question": r.question,
                     "options": r.options, "answer": r.answer, "explanation": r.explanation or ""})
    if not pool:
        pool = generic_questions(skill)
    return pool


def ensure_pool(db, skill: str) -> List[Dict]:
    import models
    pool = load_pool(db, skill)
    if sum(q["id"].startswith("g") for q in pool) < 9 and gemini_available():
        try:
            for q in generate_questions(skill):
                db.add(models.GeneratedQuestion(skill=skill, **q))
            db.commit()
            pool = load_pool(db, skill)
        except Exception as exc:
            db.rollback()
            print(f"[assessment] question generation failed for {skill}: {exc}")
    if not pool:
        raise ValueError(f"No questions available for {skill}. Set GEMINI_API_KEY to generate them.")
    return pool


def is_testable(db, skill: str) -> bool:
    import models
    return bool(load_pool(db, skill))


# ---------------------------------------------------------------- adaptive engine (pure logic)
def next_question(s: dict) -> Optional[dict]:
    a = s["ability"]
    target = 1 if a < 0.35 else 2 if a < 0.65 else 3
    left = [q for q in s["pool"].values() if q["id"] not in s["asked"]]
    if not left:
        return None
    q = min(left, key=lambda q: (abs(q["difficulty"] - target), random.random()))
    s["asked"].add(q["id"])
    return q


def new_session(candidate_id: int, skill: str, pool: List[Dict]) -> dict:
    s = {"candidate_id": candidate_id, "skill": skill, "ability": 0.5, "trace": [0.5], "history": [],
         "pool": {q["id"]: q for q in pool}, "asked": set(), "current": None}
    s["current"] = next_question(s)
    return s


def apply_answer(s: dict, q: dict, correct: bool) -> None:
    n = len(s["history"])
    expected = 1 / (1 + math.exp(-(s["ability"] - DIFF_VALUE[q["difficulty"]]) * 6))
    step = 0.4 / (1 + 0.2 * n)                       # big moves early, fine-tuning later
    s["ability"] = min(0.98, max(0.02, s["ability"] + step * ((1 if correct else 0) - expected)))
    s["trace"].append(s["ability"])
    s["history"].append({"id": q["id"], "difficulty": q["difficulty"], "correct": correct})


def is_done(s: dict) -> bool:
    n = len(s["history"])
    if n >= min(MAX_Q, len(s["pool"])):
        return True
    last = s["trace"][-3:]
    return n >= MIN_Q and max(last) - min(last) < 0.08


def summarize(s: dict) -> dict:
    n = len(s["history"])
    score = round(s["ability"] * 100, 1)
    by_diff = {d: {"correct": 0, "total": 0} for d in DIFF_VALUE}
    for h in s["history"]:
        by_diff[h["difficulty"]]["total"] += 1
        by_diff[h["difficulty"]]["correct"] += int(h["correct"])
    return {"skill": s["skill"], "score": score,
            "level": "Beginner" if score < 35 else "Intermediate" if score < 65 else "Advanced",
            "confidence": "high" if n >= 7 else "medium" if n >= 5 else "low",
            "correct": sum(h["correct"] for h in s["history"]), "total": n,
            "by_difficulty": {["easy", "medium", "hard"][d - 1]: v for d, v in by_diff.items()}}


# ---------------------------------------------------------------- API-facing functions
def _public(q: dict) -> dict:
    return {"id": q["id"], "skill": q["skill"], "question": q["question"], "options": q["options"]}


def _progress(s: dict) -> dict:
    return {"answered": len(s["history"]), "max": min(MAX_Q, len(s["pool"]))}


def start_session(db, candidate_id: int, skill: str) -> dict:
    s = new_session(candidate_id, skill, ensure_pool(db, skill))
    sid = uuid.uuid4().hex
    SESSIONS[sid] = s
    return {"session_id": sid, "question": _public(s["current"]), "progress": _progress(s)}


def submit_answer(db, session_id: str, question_id: str, answer: int) -> dict:
    import models
    s = SESSIONS.get(session_id)
    if not s:
        raise KeyError("Test session expired. Start the test again.")
    q = s["current"]
    if not q or q["id"] != question_id:
        raise ValueError("That is not the current question.")
    if isinstance(answer, bool) or not isinstance(answer, int):
        raise ValueError("Answer must be an option index.")
    if answer < 0 or answer >= len(q["options"]):
        raise ValueError("Answer is outside the available options.")
    correct = answer == q["answer"]
    apply_answer(s, q, correct)
    resp = {"correct": correct, "correct_answer": q["answer"], "explanation": q["explanation"]}
    nxt = None if is_done(s) else next_question(s)
    if nxt is None:
        result = summarize(s)
        db.add(models.AssessmentResult(candidate_id=s["candidate_id"], skill=s["skill"], correct=result["correct"],
                                       total=result["total"], score=result["score"], level=result["level"],
                                       confidence=result["confidence"]))
        db.commit()
        del SESSIONS[session_id]
        return {**resp, "done": True, "result": result, "progress": {"answered": result["total"], "max": result["total"]}}
    s["current"] = nxt
    return {**resp, "done": False, "next_question": _public(nxt), "progress": _progress(s)}
