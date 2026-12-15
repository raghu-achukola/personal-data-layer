# Owner's working rules

## 1. Fog-of-future planning
- Break the quarter-long project into phases (e.g. ~8).
- Elaborate only the next phases: phase 1 down to individual tasks, phase 2
  down one level, later phases as one line each at most.
- By phase 3, intent will almost certainly have drifted. Don't plan
  prematurely.

## 2. Get hands dirty with data early
- For data projects, query real data as soon as possible.
- Real queries catch semantic issues unit tests miss. Data projects are easily
  **subtly wrong**.
- Practical implication: each phase should end with real queries over real data
  and an expected-vs-actual check (e.g. a list of real questions with known
  answers, written before building).

## 3. Track work in a project management tool
- Phases get translated into epics, stories, and tasks in a Jira-like tool,
  tracked across all of the owner's projects. Tool is not chosen yet (see
  `05-open-decisions.md`).
