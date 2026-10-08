# Agent Instructions

These rules apply to the entire repository. Keep the workflow rules in this
file and `.github/copilot-instructions.md` consistent.

## Project workflow

- Never make changes directly on `master`.
- Before editing files, check the current branch and working-tree status.
- For each coherent batch of related steps, create and switch to a dedicated
  branch from the latest `master` before modifying files. Keep the batch's
  related commits on that branch.
- Use a descriptive branch prefix such as `feature/`, `fix/`, `chore/`, or
  `docs/`, followed by a short kebab-case name.
- Keep unrelated work out of the branch and commit only the change being made.
- Commit after each completed step, once its relevant validation passes. Include
  the step's code, tests, documentation, and checklist updates in that commit.
  Do not combine multiple completed steps into one commit or mark unfinished
  steps complete.
- After a few related commits, push the feature branch and open a pull request
  without waiting for a separate user request. Use agent judgment to choose a
  coherent, reviewable batch; there is no fixed commit count. Include the covered
  steps, validation results, and any remaining limitations in the PR description.
- Do not merge, delete branches, or push directly to `master` unless the user
  explicitly requests it.
