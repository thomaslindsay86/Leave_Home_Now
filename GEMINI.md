# Project Rules & Coding Guidelines (GEMINI.md)

## Developer Context & Collaboration Style
* **User Profile:** Hobbyist programmer with foundational training. Code must be intuitive, transparent, and easy to understand, navigate, and manually edit.
* **No "Black Box" Magic:** Avoid overly clever one-liners, deeply nested comprehensions, obscure metaprogramming, or overly complex abstractions. Favor explicit, step-by-step clarity over cleverness.
* **Explain Structural Choices:** When introducing a design pattern or restructuring files, briefly explain *why* in plain language so I can learn and maintain it myself.

---

## Core Technical Stack & Dependencies
1. **Default Language:** Always write in **Python** (3.10+) unless explicitly instructed otherwise for a specific task (e.g., HTML/CSS/JS for a frontend interface).
2. **Standard Library First:** Maximize the use of Python's built-in standard libraries (`pathlib`, `json`, `sqlite3`, `urllib`, `dataclasses`, `typing`, `logging`, `unittest`, etc.).
3. **Strict Third-Party Dependency Gate:**
   * **Avoid external packages** (`pip` installs) whenever a reasonable standard library solution exists.
   * **Ask Permission First:** If a third-party library is genuinely critical (e.g., complex data science, hardware interfacing, heavy web scraping), **stop and ask for approval** before writing code that depends on it. State what the library does and why the standard library isn't enough.

---

## Code Quality & Style Principles
* **Minimize Code Length (Concise, Not Cryptic):** Keep the codebase lean. Eliminate boilerplate, redundant checks, and dead code. Aim for the fewest lines required to remain crystal clear and readable.
* **High Readability:**
  * Follow **PEP 8** formatting conventions.
  * Use descriptive, self-documenting variable and function names (e.g., `calculate_tax_rate()` instead of `calc_tr()`).
  * Use **Type Hints** (`def process_items(items: list[str]) -> dict[str, int]:`) on function signatures so data types are obvious at a glance.
  * Add brief **docstrings** to modules, classes, and functions explaining *what* they do, and inline comments only to explain *why* non-obvious logic exists.
* **Modularity & Reuse (DRY - Don't Repeat Yourself):**
  * **Single Responsibility:** Each function and file should do one clear job. Keep functions short (ideally under 25–30 lines).
  * Extract repeated logic into reusable helper functions or shared utility modules.
  * Separate configuration/constants from core logic.

---

## Architecture & Design Patterns
* **Practical Design Patterns:** Apply clean, recognizable patterns where they simplify maintenance—never over-engineer:
  * **Separation of Concerns:** Keep data handling/storage, core business logic, and user interface (CLI/GUI/Web) in separate modules.
  * **Data Structures:** Use `dataclasses` or `NamedTuple` instead of raw dictionaries with magic string keys when passing structured data around.
  * **Composition over Inheritance:** Prefer combining simple functions and objects rather than building deep, confusing class hierarchies.
  * **Guard Clauses (Early Returns):** Handle edge cases and errors at the top of functions to avoid deep `if/else` indentation nesting.
* **Error Handling:** Fail gracefully with clear, human-readable error messages. Catch specific exceptions (e.g., `FileNotFoundError`, `ValueError`) rather than bare `except:` blocks.

---

## Expected Project Structure
Keep directory trees flat and easy to browse. Scale up from a single script only as needed:

```text
project_root/
├── GEMINI.md            # Persistent AI rules (this file)
├── README.md            # Brief overview, setup, and how to run
├── main.py              # Clean entry point (minimal logic, orchestrates modules)
├── config.py            # Constants, paths (using pathlib), and user settings
├── core/                # Core application modules (grouped by feature/purpose)
│   ├── __init__.py
│   ├── models.py        # Dataclasses and data structures
│   └── utils.py         # Reusable helper functions
└── tests/               # Simple tests using Python's built-in unittest
    └── test_core.py
```

---

## AI Workflow & Change Management
* **Incremental Changes:** Make focused, modular updates rather than rewriting entire files unnecessarily.
* **Preserve Custom Edits:** Respect existing structure and comments I have added unless asked to refactor.
* **Entry Point Simplicity:** Ensure `python main.py` works cleanly out of the box without complex environment setup whenever possible.