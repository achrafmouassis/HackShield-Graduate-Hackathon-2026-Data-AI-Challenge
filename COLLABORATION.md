# Team collaboration and submission

The organizers' delivery clarification of 9 December 2026 specifies one GitHub fork per team. The reviewers identify each group from its branch in that fork. Teams do not need write access to the central repository.

## Create the team branch

Fork the [challenge repository](https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge) on GitHub. The fork owner can invite their teammate as a collaborator.

Name the branch `BRANCH_<Squad Name>` using the exact registered team name. Replace spaces in the name with hyphens. For team `orbit`, the branch is `BRANCH_orbit`.

To clone the existing orbit branch:

```powershell
git clone --branch BRANCH_orbit --single-branch https://github.com/achrafmouassis/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git VeriClaim
Set-Location VeriClaim
```

Push the reviewed code and relevant files to the team branch in the fork. Keep passwords, API keys, personal data, and unauthorized datasets out of GitHub.

## Review checklist

- The team branch is accessible in the fork.
- The README explains how to install and run the prototype.
- The [expected test outputs](RESULTS_EXPECTATIONS.md) can be reviewed.
- The [submission checklist](SUBMISSION.md) covers the report and demonstration.
