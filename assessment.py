"""Adaptive skill assessment.

* Questions: Gemini generates 4 easy / 4 medium / 4 hard MCQs per skill (cached in SQLite).
  The small built-in bank below is only an offline fallback.
* Adaptive: an Elo/IRT-style ability estimate (0-1) moves after every answer and decides the
  difficulty of the next question. Hard questions answered correctly count for more.
* Stops after 5-8 questions, earlier once the estimate has stabilised.
"""
import math
import random
import time
import uuid
from typing import Any, Dict, List, Optional, cast

from recommendation_engine import gemini_available, gemini_json

DIFF_VALUE = {1: 0.2, 2: 0.5, 3: 0.8}     # difficulty on the same 0-1 scale as ability
MIN_Q, MAX_Q = 5, 8
TIME_LIMIT_SECONDS = 15 * 60
SESSIONS: Dict[str, dict] = {}              # in-memory; a test is lost if the server restarts

# Offline fallback: (skill, question, options, index_of_correct_option)
_BANK = [
    ("Python", "A data pipeline receives IDs [1, 2, 2, 3] and deduplicates them with a set. How many IDs remain?", ["2", "3", "4", "Error"], 1),
    ("Python", "A service processes a very large log file one row at a time. Which keyword lets a helper produce rows without building a full list?", ["return", "yield", "lambda", "async"], 1),
    ("Python", "You need to use a coordinate pair as a dictionary key in a caching helper. Which option is suitable?", ["list", "dict", "set", "tuple"], 3),
    ("Python", "An API call may fail, and your job must handle that exception and continue. Which Python clause contains the handler?", ["try", "catch", "except", "finally"], 2),
    ("Python", "A utility should accept any number of positional filter values. What does *args collect?", ["Keyword arguments", "Positional arguments", "A tuple of globals", "A dictionary"], 1),
    ("SQL", "A sales report groups orders by region and must show only regions with at least 100 orders. Which clause filters the grouped results?", ["WHERE", "HAVING", "GROUP BY", "ORDER BY"], 1),
    ("SQL", "A report must list every customer, including those with no orders. Which join keeps every row from the customers table?", ["INNER JOIN", "LEFT JOIN", "CROSS JOIN", "NATURAL JOIN"], 1),
    ("SQL", "You are designing an orders table and need each row to have a unique, non-NULL identifier. Which constraint fits?", ["FOREIGN KEY", "PRIMARY KEY", "CHECK", "DEFAULT"], 1),
    ("SQL", "A dashboard query repeats the same customer because of joined records. Which keyword returns each result row only once?", ["UNIQUE", "DISTINCT", "GROUP", "LIMIT"], 1),
    ("SQL", "A data-quality report should count only rows where email is present. Which aggregate ignores NULL values in that column?", ["SUM", "COUNT", "MAX", "AVG"], 1),
    ("JavaScript", "A bug report shows typeof null in a diagnostic log. What value will the log contain?", ["'null'", "'object'", "'undefined'", "'number'"], 1),
    ("JavaScript", "A loop creates a callback for each item, and each callback must retain its own block-local index. Which declaration should you use?", ["var", "let", "function", "implicit global"], 1),
    ("JavaScript", "A page loads three independent resources and should continue only when all have loaded. Which promise utility fits?", ["any promise resolves", "all promises resolve", "the first one rejects", "a timeout passes"], 1),
    ("JavaScript", "An API returns the string \"5\", but your validation requires the number 5. Which operator checks both value and type?", ["=", "==", "===", "!="], 2),
    ("JavaScript", "A task queue stores pending jobs in an array. Which method adds a new job at the end?", ["push()", "pop()", "shift()", "unshift()"], 0),
    ("Machine Learning", "A housing team wants to estimate sale prices from property features. Which task should its model solve?", ["Spam detection", "Predicting house prices", "Labeling images", "Grouping customers"], 1),
    ("Machine Learning", "A model scores 99% on training data but 62% on unseen customer data. What is the most likely issue?", ["High train, low test accuracy", "Low train and test accuracy", "Low train, high test accuracy", "Equal train and test accuracy"], 0),
    ("Machine Learning", "A model performs well on training examples but poorly on validation examples. Which technique can help reduce overfitting?", ["Regularization", "Dropping the validation set", "Raising learning rate", "Adding noise labels"], 0),
    ("Machine Learning", "Before deploying a classifier, a team holds out data it did not use for fitting. What does this split help evaluate?", ["To tune CSS", "To evaluate generalization", "To increase labels", "To reduce RAM usage"], 1),
    ("Machine Learning", "A fraud team needs one metric that balances precision and recall when classes are imbalanced. Which is a reasonable choice?", ["F1 score", "Timezone", "Page count", "RGB value"], 0),
    ("Statistics", "A sensor dataset contains a few extreme readings. Which measure better represents its typical value?", ["Mean", "Median", "Range", "Variance"], 1),
    ("Statistics", "An experiment reports p = 0.03 with a 5% significance threshold. What is the usual decision about the null hypothesis?", ["The null is true", "Reject the null at the 5% level", "The effect is large", "The data is normal"], 1),
    ("Statistics", "A quality report needs to describe how much measurements typically vary around their mean. Which measure should it use?", ["Central tendency", "Spread", "Skewness direction", "Sample count"], 1),
    ("Statistics", "A service succeeds or fails on each independent request. Which distribution models one binary outcome?", ["Normal", "Bernoulli", "Poisson", "Uniform"], 1),
    ("Statistics", "A poll estimates average customer satisfaction from a sample. What does its confidence interval communicate?", ["A fixed population parameter", "A range of plausible parameter values", "Every sample value", "A probability of data errors"], 1),
    ("React", "A dashboard component must fetch updated metrics after its inputs change. Which hook is designed for side effects?", ["useState", "useEffect", "useRef", "useContext"], 1),
    ("React", "A reusable profile card receives a user's name from its parent. How should the card treat that input?", ["Mutable component state", "Read-only inputs to a component", "A global store", "CSS rules"], 1),
    ("React", "A task list reorders after updates, and React must preserve each task's identity. Why give list items stable keys?", ["Styling", "Efficient reconciliation", "Event handling", "Routing"], 1),
    ("React", "A quantity control needs to display a value and update it after a click. What does useState return?", ["Only a setter", "A state value and setter", "A DOM element", "An API response"], 1),
    ("React", "A component needs to show a user's name inside JSX markup. Which syntax embeds the JavaScript expression?", ["[[...]]", "{{...}}", "{...}", "(...:)"], 2),
    ("HTML", "A page has a group of primary navigation links. Which semantic element best describes that region?", ["<div>", "<nav>", "<span>", "<b>"], 1),
    ("HTML", "A product image conveys information to screen-reader users. Which attribute should contain its text alternative?", ["title", "alt", "src", "name"], 1),
    ("HTML", "You are adding a page title and metadata that should not appear in the visible content. Which element contains them?", ["<body>", "<head>", "<footer>", "<main>"], 1),
    ("HTML", "A user should be able to follow a link to a related help page. Which element creates that hyperlink?", ["<link>", "<a>", "<href>", "<button>"], 1),
    ("HTML", "Clicking a form label should focus its email input. Which attribute links the label to the input's id?", ["for", "name", "class", "href"], 0),
    ("Git", "You are starting an isolated feature and want to create and switch to its branch in one command. Which command fits?", ["git branch -d x", "git checkout -b x", "git merge x", "git stash x"], 1),
    ("Git", "A new teammate needs a local copy of the team's remote repository. Which command should they run?", ["Copies a remote repo locally", "Deletes a branch", "Rewrites history", "Creates a tag"], 0),
    ("Git", "Your feature branch should replay its commits on top of the latest main branch. Which command does that?", ["git rebase", "git init", "git add", "git log"], 0),
    ("Git", "You have edited a file and want that change included in the next commit. Which command stages it?", ["git status", "git add", "git log", "git fetch"], 1),
    ("Git", "A reviewed feature branch is ready, and you want to combine it with the current branch. Which command fits?", ["git merge", "git clean", "git reset --hard", "git blame"], 0),
    ("Agile", "During a daily Scrum, the team finds its plan no longer reflects a blocker. What is the meeting primarily meant to help them do?", ["To report status to a manager", "To inspect progress and adapt the plan", "To assign every task for the sprint", "To approve completed releases"], 1),
    ("Agile", "A team needs to order upcoming backlog work to maximize product value. Who is accountable for that ordering?", ["Scrum Master", "Developers", "Product Owner", "Project sponsor"], 2),
    ("Agile", "Midway through a sprint, new information puts the sprint goal at risk. What should the team do?", ["Hide the issue until the sprint review", "Collaborate and adapt the work while keeping the goal in view", "Extend the sprint automatically", "Add more work without discussing it"], 1),
    ("Agile", "After a sprint, the team wants to improve how it collaborates. Which event is intended for inspecting its way of working?", ["Demonstrate the increment to stakeholders", "Inspect how the team worked and identify improvements", "Reorder the Product Backlog", "Estimate the next release date"], 1),
    ("Agile", "A team has completed work that meets its Definition of Done. Which description best fits the increment?", ["A list of tasks planned for the next sprint", "A usable step toward the product goal that meets the Definition of Done", "A report of individual team performance", "A set of unreviewed features"], 1),
]


STATIC: List[Dict] = [
    {"id": f"s{i}", "skill": sk, "difficulty": 1 + (i % 3), "question": q, "options": o, "answer": a, "explanation": ""}
    for i, (sk, q, o, a) in enumerate(_BANK)
]
STATIC_SKILLS = {q["skill"] for q in STATIC}


def generic_questions(skill: str) -> List[Dict]:
    """Scenario-style offline fallback for skills without a dedicated bank."""
    templates = [
        ("A production task depends on {} and a requirement is unclear. What is the best first step?", ["Ignore the requirement", "Clarify the need and apply the relevant core concepts", "Avoid validating the result", "Rely only on memory"], 1),
        ("Your team needs to use {} to solve a new customer problem. Which approach best demonstrates practical skill?", ["Use it without testing", "Apply it to a small realistic example", "Copy an unrelated solution unchanged", "Skip documenting decisions"], 1),
        ("A change involving {} passes on your machine, but teammates need confidence before release. How should you validate it?", ["Assume it is correct", "Use tests, representative examples, and review", "Remove error messages", "Change the requirements"], 1),
        ("A {} feature must handle varied user input reliably. What should you prioritize?", ["Unchecked inputs", "Clear structure, testing, and review", "Duplicated code", "Avoiding edge cases"], 1),
        ("A difficult production issue involving {} has no obvious cause. What is the strongest response?", ["Guess until it works", "Break it down, measure, debug, and document trade-offs", "Ignore constraints", "Skip explaining the solution"], 1),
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
    prompt = f"""Write 12 multiple-choice questions that assess real-world job readiness in "{skill}".
Exactly 4 questions at each difficulty:
 1 = realistic everyday tasks using core concepts
 2 = workplace scenarios involving implementation, debugging, or trade-offs
 3 = complex production scenarios involving edge cases, performance, or design decisions
Return ONLY a JSON array. Each item: {{"difficulty": 1|2|3, "question": string, "options": [4 strings],
"answer": index 0-3 of the single correct option, "explanation": one sentence on why it is correct}}.
Rules: describe a concrete workplace situation and ask what action or diagnosis is best; avoid definition-only
or trivia questions. Keep scenarios self-contained, use short code snippets only when useful, include plausible
distractors, avoid "all of the above" / "none of the above", vary the correct option, and do not duplicate questions."""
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
         "pool": {q["id"]: q for q in pool}, "asked": set(), "current": None,
         "deadline": time.monotonic() + TIME_LIMIT_SECONDS,
         "expires_at": time.time() + TIME_LIMIT_SECONDS}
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
    return {"session_id": sid, "question": _public(s["current"]), "progress": _progress(s),
            "expires_at": s["expires_at"]}


def _finish_session(db, session_id: str, s: dict, expired: bool) -> dict:
    import models
    result = summarize(s)
    if result["total"] == 0:
        result.update(score=0.0, level="Beginner")
    db.add(models.AssessmentResult(candidate_id=s["candidate_id"], skill=s["skill"], correct=result["correct"],
                                   total=result["total"], score=result["score"], level=result["level"],
                                   confidence=result["confidence"]))
    db.commit()
    del SESSIONS[session_id]
    return {"done": True, "expired": expired, "result": result,
            "progress": {"answered": result["total"], "max": result["total"]}}


def finish_session(db, session_id: str) -> dict:
    s = SESSIONS.get(session_id)
    if not s:
        raise KeyError("Test session expired. Start the test again.")
    if time.monotonic() < s["deadline"]:
        raise ValueError("The assessment time limit has not expired.")
    return _finish_session(db, session_id, s, expired=True)


def submit_answer(db, session_id: str, question_id: str, answer: int) -> dict:
    s = SESSIONS.get(session_id)
    if not s:
        raise KeyError("Test session expired. Start the test again.")
    if time.monotonic() >= s["deadline"]:
        return _finish_session(db, session_id, s, expired=True)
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
        return {**resp, **_finish_session(db, session_id, s, expired=False)}
    s["current"] = nxt
    return {**resp, "done": False, "next_question": _public(nxt), "progress": _progress(s)}
