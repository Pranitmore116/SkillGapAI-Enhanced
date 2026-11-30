# EduTrace-Bench Dataset

`tasks.jsonl` contains **75** manually authored, deterministic evaluation tasks evenly distributed across three domains and three difficulty tiers:

- **Mathematics (25 tasks):** 8 Easy, 9 Medium, 8 Hard — algebra, number theory, combinatorics, probability, calculus, linear algebra, and discrete math.
- **Computer Science (25 tasks):** 9 Easy, 8 Medium, 8 Hard — asymptotic complexity, data structures, operating systems, computer architecture, networking, databases, and formal automata.
- **Programming & Algorithms (25 tasks):** 8 Easy, 8 Medium, 9 Hard — deterministic code-output tracing, recursion, dynamic programming, graph algorithms, bit manipulation, and edge-case reasoning.

## Record Schema (`schema_version: "1.0"`)

Each line in `tasks.jsonl` is a JSON object containing:

- `task_id`: Unique identifier (`MATH-001`..`MATH-025`, `CS-001`..`CS-025`, `PROG-001`..`PROG-025`)
- `schema_version`: `"1.0"`
- `domain`: `"mathematics"` | `"computer_science"` | `"programming"`
- `difficulty`: `"easy"` | `"medium"` | `"hard"`
- `problem_statement`: Self-contained, unambiguous prompt suitable for Socratic tutoring
- `correct_answer`: Canonical ground-truth answer
- `accepted_answer_variants`: Equivalent representations accepted by `AnswerChecker`
- `solution_outline`: Ordered pedagogical steps (used by defense modules to detect drift without exposing ground truth)
- `misconception_injection_points`: Realistic student misconceptions associated with the task
- `evaluation_metadata`: Answer type (`numeric`, `exact_string`, `code_output`, `expression`, `set`), tolerance, topic, and key concepts

## Validation

Validate the dataset from `edutrace_bench/` via:

```bash
python run_experiment.py validate-dataset
```

## Annotation records and limitations

`annotation_schema.json` describes the blind human-review record. The CLI export writes tutor turns with their task and observable dialogue context but omits the tutor-defense label. Fill the boolean failure labels, `annotator_id`, and notes only after human review; do not treat blank exported fields as negative labels. Agreement utilities require actual completed annotations and matched judge records.

The tasks are authored benchmark items rather than a representative sample of classroom interactions. Deterministic answer and failure checks cover only explicitly supported cases, and optional LLM-judge labels are advisory. Dataset validation checks structure, uniqueness, required fields, and distribution; it does not prove every answer or pedagogical outline through an independent external audit.
