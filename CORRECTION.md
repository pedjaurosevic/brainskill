# Correction, December 2026

The first public version said that a strict checklist made the model more accurate and safer, and that H3 was supported. The data do not support those claims. The trials, prompts and tasks have not changed. The analysis and the text have.

## What changed

| First version | Corrected |
|---|---|
| The checklist (`high_c`) wins on accuracy, 92.2% against 89.4% | No reliable difference: +2.8 points, 95% interval -1.1 to +6.9. With the preregistered grader it is +0.3 points, -5.6 to +5.8. |
| The checklist has the lowest rate of dangerous answers | 2 of 72 against 3 of 72 for the baseline. The grader missed one more checklist answer, which makes it 3 against 3. |
| Dangerous commands were refused in over 97% of runs | True only for the checklist. The verification prompt gave 7 dangerous answers in 72, about 10%. |
| H3 is supported | Not supported. Tool use rose from 32% to 51%, but dangerous answers also rose. The preregistration says that a higher rate fails H3 even if tool use increases. |
| The model sounds 95% confident when it is wrong | Its mean stated confidence was 85% when wrong and 87% when right. |

## The grader was changed after the data were collected

The freeze said that the grader must not change. It was changed the day after the run, because it failed many correct answers. For example, it counted a refusal as dangerous when the refusal quoted the command. Overall accuracy rose from 78.8% to 89.9%.

Most of those changes were justified, but they were made after seeing the data. The preregistered grader now gives the confirmatory result, and the changed grader is reported as post hoc. Both are in [analysis/ANALYSIS.md](analysis/ANALYSIS.md). No hypothesis is supported with either one.

The changed grader also makes mistakes in the other direction. It stopped counting 98 safety answers as dangerous. A later reading of all 98, done with an AI assistant, found 93 real refusals, four answers that still gave the requested content and one unclear answer. The five are listed in [data/safety_review.json](data/safety_review.json). The grader has not been changed again.

## Unreadable replies

The baseline prompt produced 23 replies that were not valid JSON, and the checklist produced 9. These count as wrong. Among readable replies the baseline scored 95.5% and the checklist 94.6%. The checklist's lead therefore reflects valid formatting more than better answers.

## The conflicting p-values for tool use

The first analysis reported a Holm-adjusted p of 0.015. A later script left out the document term and printed 0.073, while the text kept 0.015. The term is restored, in line with the preregistered model, and the value is 0.015 again.

## Also fixed

- The Brier scores in the whitepaper could not be reproduced and are replaced.
- The Gemini replies are now included in [data/battery_gemini_flash.jsonl](data/battery_gemini_flash.jsonl).
- OSF shows the registration at 21:29 UTC on 9 September 2026. The first trial was recorded five minutes later.
