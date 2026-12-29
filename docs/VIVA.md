# Daymark ML | Six-minute viva demonstration

## Live sequence

1. **0:00–0:40.** Ask whether an assignment will meet the first deadline. An overdue badge only becomes useful after time has run out. Explain why the earlier Daymark database cannot reliably reconstruct historical deadlines or estimated hours.
2. **0:40–1:40.** Open Predictions. With the default values the forest gives 69.7% and logistic regression gives 61.9%. Click day 8 on the chart. The scores change to 3.8% and 15.7%. Explain that these differences reflect model behaviour on simulated data. They cannot prove that an extension will change an actual outcome.
3. **1:40–2:40.** Sign in as a manager. Assign an 18-hour task due within a few working days to an employee with fewer than 13 existing open tasks. Show the saved scores and inputs. Use another browser profile to sign in as the assignee. Complete it. Afterwards, change the deadline as the manager and explain why the original record remains in the database.
4. **2:40–3:40.** Open learning/train.py and learning/simulated_tasks.csv. Show the four inputs, label, training rows, excluded rows and test rows. Explain why an outcome after the split cannot be used for training.
5. **3:40–5:00.** Open the evaluation table in Predictions. Logistic regression correctly classified 519 cases, compared with 507 for Random Forest and 339 for the majority baseline. It missed 43 delays and raised 38 false alarms. Describe why a majority classifier misses every delay in this sample.
6. **5:00–6:00.** Show the 71 test results, including 10 account tests, and the model training output. Finish with the limitation that outcomes are simulated. Explain how the local retraining command would test the approach on authorised task data.

## Questions to prepare

- **What makes this ML?** Scikit-learn fits coefficients and tree splits to labelled task examples. A rule only sets the review threshold after a model produces a score.
- **What is the target?** A missed original deadline. The first completion date must be on or before the original due date. Today’s still-open tasks remain unlabelled until their due date passes.
- **Why two algorithms?** Logistic regression produces a linear score in log-odds. A forest can represent nonlinear interactions. The simulation gives both a common test set.
- **Why did the simpler model score higher?** It made 12 fewer errors at this threshold on this one test. The experiment does not isolate the cause. Both models had ROC AUC of 0.937 to three decimal places.
- **What is leakage?** Using future information to predict an earlier outcome. Dates for splitting and future completion records for labelling never enter the input vector.
- **What does 86.5% mean?** The classifier got 519 of 600 simulated cases right. It gives no guarantee of accuracy for a company.
- **Does a score decide anything?** No. The app leaves all assignment, leave and employment decisions to people. This is a synthetic planning demonstration.
- **What would improve the project?** Collect representative, permissioned outcomes, compare several future periods and measure calibration and error costs before deployment.
