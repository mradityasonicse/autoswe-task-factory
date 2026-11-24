# 🎬 AutoSWE: Official 3-Minute Hackathon Demo Video Script
**Hackathon:** Innodata AI Hackathon 2026 (Powered by Hack2skill)  
**Track:** Track 1 — Coding Task Factory  
**Duration Target:** Exactly 2 minutes 50 seconds (under 3:00 limit)  
**Deliverable Link:** Public YouTube / Google Drive Video Link

---

## ⏱️ Video Timeline & Screen Recording Breakdown

| Timestamp | Visual on Screen | Speaker Script / Voiceover (English / Hinglish) |
| :--- | :--- | :--- |
| **0:00 - 0:25** | Title slide on PPT / Streamlit UI header banner (`http://localhost:8501`) | *"Hello judges and the Innodata team! Today, we are presenting **AutoSWE** — an Autonomous Coding Task Factory designed to solve the growing crisis of **Benchmark Contamination** in LLM evaluations."* |
| **0:25 - 0:50** | Slide showing Clint's 3-Step Matrix & Flipkart/Car analogy | *"Evaluating modern frontier models like GPT-4, Claude, or Gemini on LeetCode or public repos fails because models have memorized those answers. Clint laid out the challenge: Build a reusable factory that takes any arbitrary codebase and synthesizes novel, verified SWE-bench coding benchmarks with mathematical ground truth."* |
| **0:50 - 1:25** | Terminal screen: Running `python -m autoswe run --repo ./target_repos/data_pipeline_engine --count 2` | *"Let's see AutoSWE in action on the terminal. With a single command, AutoSWE's AST Scanner ingests the codebase at compile time. It calculates cyclomatic complexity, picks viable symbols, and synthesizes two distinct tasks: A Feature Extension and an Edge-Case Bug Fix. Look at the live table: Step 1 Pre-Check PASS, Step 2 Post-Check PASS, and Step 3 Revert Check MUST FAIL! Both tasks are 100% verified."* |
| **1:25 - 2:05** | Streamlit Browser UI: Clicking tabs (AST Explorer, Skills Audit, Package Inspector) | *"Now let's switch to our interactive web dashboard at localhost:8501. AutoSWE is 100% universal. You can select any pre-bundled repository or paste ANY remote GitHub URL. In the AST Explorer tab, we visualize classes and methods. In the Software Engineering Skills tab, our 16 enterprise SDE tools run real-time static audits: OWASP security scanning, Big-O complexity profiling, Clean Architecture linting, and PEP 484 type coverage."* |
| **2:05 - 2:35** | Inspecting `output_tasks/` folder and `instruction.md`, `patch.diff`, `test_solution.py` | *"Every verified task is packaged to official SWE-bench standards: `instruction.md` gives the natural language problem statement, `solution/patch.diff` contains the reference unified diff, `tests/test_solution.py` contains the automated grading suite, and `metadata.json` records benchmark telemetry. If an AI model proposes a wrong fix, our automated harness catches it immediately."* |
| **2:35 - 2:50** | Summary slide with 100% test pass badge and GitHub repo link | *"With 30/30 unit tests passing, zero hardcoding, multi-repo generalization, and Clint's 3-step proof, AutoSWE is a production-ready benchmark engine ready for Innodata's enterprise evaluation pipelines. Thank you!"* |

---

## 🎯 Tips for Recording Your Demo Video
1. Use **OBS Studio** or **Loom** / **Clipchamp** to record your screen at 1080p 60fps.
2. Keep the Streamlit dashboard open in one browser tab (`http://localhost:8501`) and PowerShell terminal in another window.
3. Speak clearly, following the timestamp cues above.
4. Upload to YouTube as **Unlisted** or Google Drive with **"Anyone with the link can view"** permission.
