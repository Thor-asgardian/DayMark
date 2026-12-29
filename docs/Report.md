# Before the first deadline | Predicting delays at assignment

A supervised learning experiment in a Django workflow application

Prepared for Bhuvan R · 29 December 2026

### Abstract

An overdue flag tells a manager that a deadline has already passed. This study asks whether a scheduling application can flag potential delays when work is first assigned. Daymark extends a Django employee workflow and leave management system with a supervised classification experiment. Each plan records the original deadline, estimated effort, working days, priority and number of other open tasks. The system preserves the first completion date to distinguish on-time work from later completion. It compares logistic regression and a random forest with a majority-class baseline. Because earlier records lack reliable original estimates, the experiment uses 3,000 simulated assignments. The training set contains 2,362 tasks whose deadlines precede a fixed cutoff. A further 38 tasks cross that boundary and are excluded. The final 600 assignments form the test set. Logistic regression correctly classified 519 tasks, the forest classified 507 and the baseline classified 339. Logistic regression raised 38 false alarms and missed 43 delays. An interactive page lets users compare scores across possible deadlines without changing the actual task. The experiment demonstrates reproducible training, chronological evaluation and integration with a working application. Its results depend on assumptions about capacity and workload. Validation against representative workplace records remains necessary.

**What the evidence supports**

The models learned patterns in a controlled simulation. The reported scores cannot establish accuracy for an employer or justify decisions about individual employees.

## A prediction before work begins

The question is whether a plan can be assessed using only information visible at the moment of assignment.

### 1. Introduction

A manager assigning work knows the due date and an effort estimate. The eventual completion date is unknown. Using information from after that decision would introduce data leakage [1]. Daymark therefore saves the original plan and records the outcome separately. The two classifiers are logistic regression [2] and a random forest [3].

### 2. Background and existing work

| Approach | Role in this study |
| --- | --- |
| Majority baseline | Always predict the most frequent training outcome. It shows how much accuracy is available without any task inputs. |
| Logistic regression [2] | Learn a weight for each input and an intercept. Convert the weighted sum to a delay score with the logistic function. |
| Random forest [3] | Combine multiple trees. Different splits can represent interactions between workload, time and estimated effort. |
| Time ordering [4] | Evaluate later assignments using earlier examples. This study uses a single custom split with a deadline check. |

### 3. Project gap

The previous database stored the latest due date and status. A manager could move the deadline and an employee could reopen completed work. A later snapshot could therefore misrepresent both the original plan and the first completion. Text in activity logs cannot recover missing effort estimates.

### 4. Proposed approach

For plans with an effort estimate, freeze the four inputs and original due date at creation. Define a missed deadline as no recorded completion by the end of that date. After the deadline passes, the first completion determines the label. A later reopening or rescheduling leaves that label intact.

**Hypothesis**

On a later sample of simulated tasks, the four assignment inputs improve classification accuracy over the majority baseline. The comparison uses one fixed threshold of 0.50.

## How the experiment works

The training script and both screens use one shared function to place the four assignment inputs in a fixed order.

### 5. Input variables

| Feature | Range | Definition |
| --- | --- | --- |
| Workdays | 1 to 15 | Inclusive working days to the original deadline. Daymark excludes weekends and registered holidays. |
| Effort | 1 to 60 | Estimated hours supplied by the manager. |
| Other open tasks | 0 to 12 | Current unfinished assignments, excluding the new one. |
| Priority | 0, 1 or 2 | Low, medium and high respectively. The linear model treats these as equally spaced. |

### 6. Synthetic data generation

A seeded generator creates five tasks per weekday for 600 weekdays starting on 1 January 2024. Input values are drawn uniformly and independently. The simulator counts weekdays only. It assumes that more open tasks reduce available daily capacity and that higher priority increases it.

Daily capacity follows a normal draw with mean 6.8 − 0.27 × open tasks + priority adjustment, standard deviation 1 and floor 0.8 hours. The adjustment is −0.55, 0 or +0.55. Actual effort equals estimated hours times a lognormal draw with log mean 0 and log standard deviation 0.39. A blocker removes one to three days with probability 0.16. A delay occurs if actual effort exceeds the remaining capacity.

### 7. Training and implementation

The script uses Python 3.12, scikit-learn 1.8.0 and seed 42. The forest uses 80 trees, depth at most seven and a minimum of eight samples per leaf. Logistic regression uses default regularisation and a 1,000-iteration limit. Test assignments start on 3 November 2025. Training includes only tasks due before then. This removes 38 earlier assignments with unresolved deadlines.

Django reads fitted trees and coefficients from JSON. The trainer checks both exported scores against scikit-learn on all 3,000 rows within an absolute tolerance of 0.000000000001. Neither model receives employee identifiers, attendance, leave reasons or task text.

**From estimate to outcome**

A new task with an effort estimate creates a linked plan in SQLite. The service records the first completion date during the same transaction as the status update. Local retraining reads eligible plans after their original deadline has passed.

## How often did the models get it right?

Among the 600 later simulated tasks, 261 missed the original deadline and 339 met it. Each model saw the same cases.

### 8. Classification results

| Model | Accuracy | Precision | Recall | F1 | ROC AUC |
| --- | --- | --- | --- | --- | --- |
| Majority baseline | 56.5% | 0.0% | 0.0% | 0.0% | 0.500 |
| Logistic regression | 86.5% | 85.2% | 83.5% | 84.3% | 0.937 |
| Random forest | 84.5% | 82.3% | 82.0% | 82.1% | 0.937 |

A missed deadline is the positive class. Precision is the fraction of alerts that were correct. Recall is the share of delays detected. F1 is their harmonic mean [5]. The baseline issued no alerts. Undefined precision is shown as zero.

### 9. Correct classifications out of 600

Correct classifications out of 600 were 339 for the majority baseline, 519 for logistic regression and 507 for the forest.

### 10. Errors at the 50% threshold

| Model | Correct alerts | False alarms | Missed delays | True negatives |
| --- | --- | --- | --- | --- |
| Majority baseline | 0 | 0 | 261 | 339 |
| Logistic regression | 218 | 38 | 43 | 301 |
| Random forest | 214 | 46 | 47 | 293 |

Logistic regression raised eight fewer false alarms and missed four fewer delays than the forest. Both rounded ROC AUC values were 0.937. A single split cannot establish that either model is consistently superior.

**A scenario for the demonstration**

For 24 estimated hours, five other tasks and medium priority, changing the plan from four to eight working days moves the logistic score from 61.9% to 15.7%. The forest moves from 69.7% to 3.8%. These differences do not prove causation.

## What remains to be tested

The workflow is reproducible on a laptop. Its accuracy on workplace tasks is still an open question.

### 11. Application verification

All 61 automated tests passed on Linux. Chromium checks covered scenario selection, a narrow screen, manager assignment and employee completion. Two sample databases upgraded without changes to the sources. A separate fixture of 200 fictional records exercised local retraining. The Windows launchers were not executed on a Windows machine.

### 12. Limitations and next study

The simulator assigns work independently and encodes assumptions about priority and capacity. Real schedules have dependencies, uneven skill requirements and changing workloads. Completion timestamps also record when a person updates the app. This can differ from when the work finishes. Plans with no estimate are missing from training.

A follow-up study should use authorised records over several later periods. Freeze the scoring method before final testing. Measure error costs and check whether tasks scored near 70% actually miss deadlines at a similar rate. Monitor changes after managers start acting on scores.

### 13. Conclusion and reproduction

Both learned classifiers beat the majority baseline in this simulation. The main contribution is a complete path from the first task plan to a testable prediction. To reproduce it, follow README.md, install requirements-ml.txt in the training environment and run python -m learning.train. The ZIP includes the CSV, the fitted parameters and the verification record.

### References

[1] Scikit-learn developers, “Common pitfalls and recommended practices,” section on data leakage. [Data leakage and evaluation](https://scikit-learn.org/stable/common_pitfalls.html)

[2] Scikit-learn developers, “LogisticRegression,” scikit-learn 1.8.0 API reference. [Logistic regression reference](https://scikit-learn.org/1.8/modules/generated/sklearn.linear_model.LogisticRegression.html)

[3] L. Breiman, “Random Forests,” Machine Learning, vol. 45, pp. 5–32, 2001. DOI 10.1023/A:1010933404324. [Springer publication record](https://link.springer.com/article/10.1023/A:1010933404324)

[4] Scikit-learn developers, “TimeSeriesSplit,” rationale for time-ordered evaluation. [Time-ordered splitting](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)

[5] Scikit-learn developers, “f1_score,” classification metrics API reference. [F1 definition](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.f1_score.html)

Online references accessed 29 December 2026. Green labels link to the source.
