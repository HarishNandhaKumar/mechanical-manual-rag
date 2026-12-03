# CLAUDE.md

Engineering Manuals Copilot is a RAG assistant over equipment manuals that gives document + page citations and refuses with "Not found in the manuals" when the answer isn't there.
Stack: Python 3.12, uv, FastAPI, Postgres + pgvector, fastembed (bge-small + MiniLM re-ranker), Claude API, Streamlit, Docker, AWS free tier.
Full design: `docs/System_Design_and_Build_Plan.pdf`.

## Progress tracking (do this every session)
1. **At session start:** read the progress file below. The "Current position" section says exactly where to resume. Briefly tell the user where we left off before continuing.
2. **After every completed step:** update `PROGRESS.md`:
   - tick the checkbox (`[~]` if waiting on the user's check, `[x]` once they confirm it works);
   - rewrite "Current position" (Last done / Next step / Blockers);
   - add a line to the Session log, plus the Decisions log if anything changed.
3. If we deviate from the plan, record it in the Decisions log rather than silently changing course.

@PROGRESS.md

## How to work with this user (teaching mode)
- The user is a fresher learning while building. Build **one file at a time**.
- For each file, in order:
  - **Why:** the problem it solves and where it sits in the architecture;
  - **Concepts:** a short table or bullets, with analogies;
  - **How:** a walkthrough of the code;
  - then create the file (the user approves each write manually);
  - then give the user a check command to run **themselves**, plus a one-line self-check question.
- Wait for the user to confirm the check passed before moving to the next file.
- Let the user run git/uv/docker commands themselves where it helps them learn.
- Production-grade code: type hints, small functions, config from env, no secrets in code.
