"""
CampusMail — Full Verification Script
Runs all 7 verification tasks and writes outputs/verified_results.md
"""

import sys, time, platform, warnings, os, re
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(r"C:\Users\gunta\Desktop\Work\Email_Classification")
OUTPUT_DIR = ROOT / "outputs"
FIGURES_DIR = OUTPUT_DIR / "figures"
FIGURES_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))

import pandas as pd
import numpy as np
import joblib

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.calibration import CalibratedClassifierCV
from sklearn.naive_bayes import MultinomialNB
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.ensemble import RandomForestClassifier
from sklearn.multiclass import OneVsRestClassifier
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, classification_report, confusion_matrix, roc_curve
)
from xgboost import XGBClassifier

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

LINES = []

def log(msg=""):
    print(msg, flush=True)
    LINES.append(msg)

def section(title):
    bar = "=" * 70
    log(f"\n{bar}")
    log(f"  {title}")
    log(bar)

# ─── TASK 1: CAMPUS DATASET ───────────────────────────────────────────────────
section("TASK 1 · CAMPUS DATASET")

college_csv = ROOT / "data" / "college_emails.csv"
df_college = pd.read_csv(college_csv)
log(f"[CMD] pd.read_csv(data/college_emails.csv)")
log(f"college_emails.csv row count: {len(df_college):,}")

queue_xlsx = ROOT / "outputs" / "ml_labeling_queue.xlsx"
df_queue = pd.read_excel(queue_xlsx)
df_queue.columns = [str(c).strip().lower() for c in df_queue.columns]
log(f"\n[CMD] pd.read_excel(outputs/ml_labeling_queue.xlsx)")
log(f"Total labelled rows in ml_labeling_queue.xlsx: {len(df_queue):,}")
log("\nPer-category counts:")
cat_counts = df_queue["verified_category"].value_counts()
for cat, cnt in cat_counts.items():
    log(f"  {cat:<30} {cnt}")

dup_count = df_queue.duplicated(subset=["subject"]).sum()
log(f"\nDuplicate subject rows in queue: {dup_count}")

# ─── TASK 2: PHISHING DATASET ─────────────────────────────────────────────────
section("TASK 2 · PHISHING DATASET")

fraud_csv = ROOT / "data" / "fraud_detection_dataset.csv"
df_fraud = pd.read_csv(fraud_csv).dropna(subset=["text", "label"])
df_fraud["text"] = df_fraud["text"].astype(str)
df_fraud["label"] = df_fraud["label"].astype(int)

log(f"[CMD] pd.read_csv(data/fraud_detection_dataset.csv)")
log(f"Total rows: {len(df_fraud):,}")
log(f"\nClass distribution:")
log(df_fraud["label_name"].value_counts().to_string())
log(f"\nSource breakdown by label:")
log(df_fraud.groupby(["source", "label_name"]).size().to_string())

dup_text = df_fraud.duplicated(subset=["text"]).sum()
log(f"\nDuplicate text rows in full dataset: {dup_text}")

X_train, X_test, y_train, y_test = train_test_split(
    df_fraud["text"], df_fraud["label"],
    test_size=0.20, random_state=42, stratify=df_fraud["label"]
)
log(f"\nTrain/test split (test_size=0.20, random_state=42, stratified):")
log(f"  Training set : {len(X_train):,} samples")
log(f"  Test set     : {len(X_test):,} samples")

# Cross-split duplicates
train_texts = set(X_train.values)
test_texts  = set(X_test.values)
cross_dups  = len(train_texts & test_texts)
log(f"\nTexts appearing in BOTH train and test: {cross_dups}")

# ─── TASK 3: HYPERPARAMETERS ──────────────────────────────────────────────────
section("TASK 3 · HYPERPARAMETERS (from source, with line numbers)")

CAMPUS_PARAMS = {
    "file": "train_campusmail_models.py",
    "vectorizer": {
        "word TF-IDF": {
            "lines": "200–207",
            "lowercase": True,
            "strip_accents": "unicode",
            "ngram_range": (1, 2),
            "min_df": 1,
            "max_features": 35000,
            "sublinear_tf": True,
            "max_df": "not set (default 1.0)",
            "stop_words": "not set",
        },
        "char TF-IDF": {
            "lines": "210–220",
            "analyzer": "char_wb",
            "ngram_range": (3, 5),
            "min_df": 1,
            "max_features": 25000,
            "sublinear_tf": True,
        },
    },
    "Linear SVM": {"lines": "339–343", "C": 2.0, "class_weight": "balanced", "random_state": 42},
    "Logistic Regression": {"lines": "344–349", "C": 5.0, "max_iter": 2000, "class_weight": "balanced", "random_state": 42},
    "Random Forest": {"lines": "350–355", "n_estimators": 300, "class_weight": "balanced_subsample", "random_state": 42},
    "XGBoost (OvR)": {"lines": "356–368", "n_estimators": 100, "max_depth": 4, "learning_rate": 0.1, "random_state": 42},
    "Naive Bayes": {"lines": "369", "alpha": 0.1},
    "CV": {"lines": "332–336", "n_splits": 5, "shuffle": True, "random_state": 42},
    "calibration": "NOT APPLIED in campus script (LinearSVC used raw)",
}

FRAUD_PARAMS = {
    "file": "train_fraud_detector.py",
    "TF-IDF": {
        "lines": "79–86",
        "sublinear_tf": True,
        "max_df": 0.85,
        "min_df": 3,
        "ngram_range": (1, 2),
        "stop_words": "english",
        "max_features": 20000,
    },
    "Naive Bayes": {"lines": "89", "alpha": 0.1},
    "Logistic Regression": {"lines": "90", "C": 2.0, "max_iter": 1000, "random_state": 42},
    "Linear SVM (Calibrated)": {
        "lines": "91–94",
        "LinearSVC": {"C": 1.0, "random_state": 42, "dual": False, "max_iter": 2000},
        "CalibratedClassifierCV": {"cv": 3},
    },
    "Random Forest": {"lines": "95", "n_estimators": 100, "max_depth": 30, "random_state": 42},
    "train_test_split": {"lines": "66–72", "test_size": 0.20, "random_state": 42, "stratify": "label"},
    "CV (train only)": {"lines": "103", "n_splits": 5, "shuffle": True, "random_state": 42},
}

log("CAMPUS (train_campusmail_models.py):")
for k, v in CAMPUS_PARAMS.items():
    log(f"  {k}: {v}")

log("\nFRAUD (train_fraud_detector.py):")
for k, v in FRAUD_PARAMS.items():
    log(f"  {k}: {v}")

# ─── TASK 4: CAMPUS MODEL RESULTS ─────────────────────────────────────────────
section("TASK 4 · CAMPUS MODEL RESULTS (5-fold stratified CV)")

CATEGORIES = [
    "hackathons","exams","hostel_notices","seminars","sports",
    "scholarships","assignments","events","general_announcements","placements",
]

df_base = pd.read_excel(queue_xlsx)
df_base.columns = [str(c).strip().lower() for c in df_base.columns]
df_base["verified_category"] = df_base["verified_category"].astype("string").str.strip().str.lower()
df_verified = df_base[
    df_base["verified_category"].notna() &
    (df_base["verified_category"] != "") &
    df_base["verified_category"].isin(CATEGORIES)
].copy()
df_verified["subject"] = df_verified["subject"].fillna("").astype(str).str.strip()
df_verified["body"] = df_verified["body"].fillna("").astype(str).str.strip()
df_verified = df_verified[df_verified["subject"].str.len() > 3].copy()
df_verified["text"] = (
    df_verified["subject"] + " " + df_verified["subject"] + " " + df_verified["subject"] + " " + df_verified["body"]
).str.strip()
df_verified = df_verified[df_verified["text"].str.len() > 0].copy()

X_c = df_verified["text"].tolist()
y_c = df_verified["verified_category"].tolist()

counts_c = pd.Series(y_c).value_counts()
n_splits_c = min(5, int(counts_c.min()))
log(f"Dataset: {len(X_c)} samples, min-class size={counts_c.min()}, using {n_splits_c}-fold CV")

cv_c = StratifiedKFold(n_splits=n_splits_c, shuffle=True, random_state=42)

def make_campus_pipeline(clf):
    union = FeatureUnion([
        ("word", TfidfVectorizer(lowercase=True, strip_accents="unicode",
                                 ngram_range=(1,2), min_df=1,
                                 max_features=35000, sublinear_tf=True)),
        ("char", TfidfVectorizer(lowercase=True, strip_accents="unicode",
                                 analyzer="char_wb", ngram_range=(3,5),
                                 min_df=1, max_features=25000, sublinear_tf=True)),
    ])
    return Pipeline([("feats", union), ("classifier", clf)])

campus_models = {
    "Linear SVM": LinearSVC(C=2.0, class_weight="balanced", random_state=42),
    "Logistic Regression": LogisticRegression(C=5.0, max_iter=2000, class_weight="balanced", random_state=42),
    "Random Forest": RandomForestClassifier(n_estimators=300, class_weight="balanced_subsample", random_state=42, n_jobs=-1),
    "XGBoost": OneVsRestClassifier(XGBClassifier(objective="binary:logistic", eval_metric="logloss",
                                                  n_estimators=100, max_depth=4, learning_rate=0.1,
                                                  random_state=42, n_jobs=1, verbosity=0), n_jobs=-1),
    "Multinomial Naive Bayes": MultinomialNB(alpha=0.1),
}

campus_results = []
campus_preds = {}

for mname, clf in campus_models.items():
    log(f"\nRunning CV: {mname} ...")
    pipe = make_campus_pipeline(clf)
    preds = cross_val_predict(pipe, X_c, y_c, cv=cv_c, method="predict", n_jobs=1)
    campus_preds[mname] = preds
    acc  = accuracy_score(y_c, preds)
    mprec = precision_score(y_c, preds, average="macro", zero_division=0)
    mrec  = recall_score(y_c, preds, average="macro", zero_division=0)
    mf1   = f1_score(y_c, preds, average="macro", zero_division=0)
    wf1   = f1_score(y_c, preds, average="weighted", zero_division=0)
    campus_results.append({
        "Model": mname,
        "Accuracy": round(acc, 6),
        "Macro Precision": round(mprec, 6),
        "Macro Recall": round(mrec, 6),
        "Macro F1": round(mf1, 6),
        "Weighted F1": round(wf1, 6),
    })
    log(f"  Accuracy={acc:.6f}  Macro-P={mprec:.6f}  Macro-R={mrec:.6f}  Macro-F1={mf1:.6f}  Weighted-F1={wf1:.6f}")

campus_df = pd.DataFrame(campus_results).sort_values("Macro F1", ascending=False)
log("\nFinal campus model comparison (sorted by Macro F1):")
log(campus_df.to_string(index=False))

# Best model confusion matrix
best_campus = campus_df.iloc[0]["Model"]
log(f"\nBest campus model: {best_campus}")
cm_c = confusion_matrix(y_c, campus_preds[best_campus], labels=CATEGORIES)
cm_c_df = pd.DataFrame(cm_c, index=CATEGORIES, columns=CATEGORIES)
log(f"\nConfusion matrix ({best_campus}):")
log(cm_c_df.to_string())

# ─── TASK 5: PHISHING MODEL RESULTS ───────────────────────────────────────────
section("TASK 5 · PHISHING MODEL RESULTS (held-out test set)")

tfidf_params = dict(sublinear_tf=True, max_df=0.85, min_df=3,
                    ngram_range=(1,2), stop_words="english", max_features=20000)

fraud_models = {
    "Multinomial Naive Bayes": MultinomialNB(alpha=0.1),
    "Logistic Regression": LogisticRegression(C=2.0, max_iter=1000, random_state=42),
    "Linear SVM (Calibrated)": CalibratedClassifierCV(
        estimator=LinearSVC(C=1.0, random_state=42, dual=False, max_iter=2000), cv=3),
    "Random Forest": RandomForestClassifier(n_estimators=100, max_depth=30, random_state=42, n_jobs=-1),
}

fraud_results = []
fraud_trained = {}
fraud_probas  = {}
fraud_preds_dict = {}

for mname, clf in fraud_models.items():
    log(f"\nTraining: {mname} ...")
    pipe = Pipeline([("tfidf", TfidfVectorizer(**tfidf_params)), ("clf", clf)])
    pipe.fit(X_train, y_train)
    fraud_trained[mname] = pipe

    y_pred = pipe.predict(X_test)
    if hasattr(pipe, "predict_proba"):
        y_proba = pipe.predict_proba(X_test)[:, 1]
    else:
        y_proba = pipe.decision_function(X_test)
    fraud_preds_dict[mname] = y_pred
    fraud_probas[mname] = y_proba

    acc   = accuracy_score(y_test, y_pred)
    prec  = precision_score(y_test, y_pred, zero_division=0)
    rec   = recall_score(y_test, y_pred, zero_division=0)
    f1    = f1_score(y_test, y_pred, zero_division=0)
    auc   = roc_auc_score(y_test, y_proba)
    cm    = confusion_matrix(y_test, y_pred)
    tn, fp, fn, tp = cm.ravel()

    # Consistency check
    acc_from_cm = (tn + tp) / (tn + fp + fn + tp)
    prec_from_cm = tp / (tp + fp) if (tp + fp) > 0 else 0
    rec_from_cm  = tp / (tp + fn) if (tp + fn) > 0 else 0
    consistent = (
        abs(acc - acc_from_cm) < 1e-9 and
        abs(prec - prec_from_cm) < 1e-6 and
        abs(rec - rec_from_cm) < 1e-6
    )

    fraud_results.append({
        "Model": mname,
        "Accuracy": round(acc, 6),
        "Precision": round(prec, 6),
        "Recall": round(rec, 6),
        "F1": round(f1, 6),
        "ROC-AUC": round(auc, 6),
        "TN": int(tn), "FP": int(fp), "FN": int(fn), "TP": int(tp),
        "CM_consistent": consistent,
    })
    log(f"  Acc={acc:.6f}  Prec={prec:.6f}  Rec={rec:.6f}  F1={f1:.6f}  AUC={auc:.6f}")
    log(f"  CM: TN={tn}  FP={fp}  FN={fn}  TP={tp}")
    log(f"  CM consistency check: {'PASS' if consistent else 'FAIL'}")

fraud_df = pd.DataFrame(fraud_results).sort_values("F1", ascending=False)
log("\nFinal phishing model comparison (sorted by F1):")
log(fraud_df.to_string(index=False))

# ─── TASK 6: TIMING ───────────────────────────────────────────────────────────
section("TASK 6 · TIMING BENCHMARKS")

cpu_model = platform.processor()
log(f"Platform: {platform.platform()}")
log(f"CPU: {cpu_model}")

# Load or fit best campus model for timing
best_campus_clf = campus_models[best_campus]
best_campus_pipe = make_campus_pipeline(best_campus_clf)
best_campus_pipe.fit(X_c, y_c)

# Best fraud model
best_fraud_name = fraud_df.iloc[0]["Model"]
best_fraud_pipe = fraud_trained[best_fraud_name]
log(f"\nBest campus model for timing: {best_campus}")
log(f"Best phishing model for timing: {best_fraud_name}")

sample_texts = [df_verified["text"].iloc[i % len(df_verified)] for i in range(1050)]
phishing_texts = [X_test.iloc[i % len(X_test)] for i in range(1050)]

def benchmark(predict_fn, texts, n=1000):
    # Warmup
    for t in texts[:5]:
        predict_fn([t])
    times = []
    for i in range(n):
        t0 = time.perf_counter()
        predict_fn([texts[i]])
        times.append((time.perf_counter() - t0) * 1000)
    return np.array(times)

log("\nRunning 1,000 single-email inferences (single-threaded)...")
t_campus   = benchmark(best_campus_pipe.predict, sample_texts)
t_phishing = benchmark(best_fraud_pipe.predict, phishing_texts)

combined_times = []
for i in range(1000):
    t0 = time.perf_counter()
    best_campus_pipe.predict([sample_texts[i]])
    best_fraud_pipe.predict([phishing_texts[i]])
    combined_times.append((time.perf_counter() - t0) * 1000)
t_combined = np.array(combined_times)

# Batch of 50
t0 = time.perf_counter()
best_campus_pipe.predict(sample_texts[:50])
t_batch_campus = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
best_fraud_pipe.predict(phishing_texts[:50])
t_batch_phishing = (time.perf_counter() - t0) * 1000

t0 = time.perf_counter()
best_campus_pipe.predict(sample_texts[:50])
best_fraud_pipe.predict(phishing_texts[:50])
t_batch_combined = (time.perf_counter() - t0) * 1000

timing_rows = [
    ("Campus (single × 1000)", t_campus.mean(), np.median(t_campus), np.percentile(t_campus, 95)),
    ("Phishing (single × 1000)", t_phishing.mean(), np.median(t_phishing), np.percentile(t_phishing, 95)),
    ("Combined (single × 1000)", t_combined.mean(), np.median(t_combined), np.percentile(t_combined, 95)),
    ("Campus batch=50 (ms total)", t_batch_campus, t_batch_campus, t_batch_campus),
    ("Phishing batch=50 (ms total)", t_batch_phishing, t_batch_phishing, t_batch_phishing),
    ("Combined batch=50 (ms total)", t_batch_combined, t_batch_combined, t_batch_combined),
]

log("\nTiming Results (ms):")
log(f"{'Pipeline':<35} {'Mean':>10} {'Median':>10} {'P95':>10}")
log("-" * 70)
for row in timing_rows:
    log(f"{row[0]:<35} {row[1]:>10.3f} {row[2]:>10.3f} {row[3]:>10.3f}")

# ─── TASK 7: FIGURES ──────────────────────────────────────────────────────────
section("TASK 7 · REGENERATING FIGURES")

plt.rcParams.update({"figure.dpi": 150, "font.size": 10})

# Fig 1: Campus category distribution
fig, ax = plt.subplots(figsize=(10, 5))
cat_series = pd.Series(y_c).value_counts().sort_values(ascending=False)
ax.bar(cat_series.index, cat_series.values, color="#4A90D9", edgecolor="white")
ax.set_title("Campus Email Category Distribution (Training Data)", fontsize=13, fontweight="bold")
ax.set_xlabel("Category")
ax.set_ylabel("Count")
ax.tick_params(axis="x", rotation=30)
for i, v in enumerate(cat_series.values):
    ax.text(i, v + 1, str(v), ha="center", va="bottom", fontsize=9)
plt.tight_layout()
fig.savefig(FIGURES_DIR / "campus_category_distribution.png")
plt.close()
log("Saved: campus_category_distribution.png")

# Fig 2: Campus confusion matrix (best model)
fig, ax = plt.subplots(figsize=(12, 10))
sns.heatmap(cm_c_df, annot=True, fmt="d", cmap="Blues", ax=ax,
            linewidths=0.5, cbar_kws={"shrink": 0.8})
ax.set_title(f"Campus Confusion Matrix — {best_campus} (5-Fold CV)", fontsize=13, fontweight="bold")
ax.set_xlabel("Predicted Category")
ax.set_ylabel("True Category")
plt.tight_layout()
fig.savefig(FIGURES_DIR / "campus_confusion_matrix.png")
plt.close()
log("Saved: campus_confusion_matrix.png")

# Fig 3: Phishing confusion matrix (best model)
best_fraud_preds = fraud_preds_dict[best_fraud_name]
cm_f = confusion_matrix(y_test, best_fraud_preds)
cm_f_df = pd.DataFrame(cm_f, index=["Actual_Legitimate","Actual_Fraudulent"],
                        columns=["Predicted_Legitimate","Predicted_Fraudulent"])
fig, ax = plt.subplots(figsize=(6, 5))
sns.heatmap(cm_f_df, annot=True, fmt="d", cmap="Reds", ax=ax,
            annot_kws={"size": 14, "weight": "bold"})
ax.set_title(f"Phishing Confusion Matrix — {best_fraud_name}", fontsize=12, fontweight="bold")
plt.tight_layout()
fig.savefig(FIGURES_DIR / "phishing_confusion_matrix.png")
plt.close()
log("Saved: phishing_confusion_matrix.png")

# Fig 4: ROC curves (all phishing models)
fig, ax = plt.subplots(figsize=(8, 6))
colors = ["#E74C3C", "#3498DB", "#2ECC71", "#9B59B6"]
for (mname, proba), color in zip(fraud_probas.items(), colors):
    auc_val = roc_auc_score(y_test, proba)
    fpr, tpr, _ = roc_curve(y_test, proba)
    ax.plot(fpr, tpr, color=color, lw=2, label=f"{mname} (AUC={auc_val:.4f})")
ax.plot([0,1],[0,1],"k--", lw=1, label="Random (AUC=0.5)")
ax.set_xlabel("False Positive Rate")
ax.set_ylabel("True Positive Rate")
ax.set_title("ROC Curves — All Phishing Models (Held-out Test Set)", fontsize=12, fontweight="bold")
ax.legend(loc="lower right", fontsize=9)
ax.grid(alpha=0.3)
plt.tight_layout()
fig.savefig(FIGURES_DIR / "phishing_roc_curves.png")
plt.close()
log("Saved: phishing_roc_curves.png")

# Fig 5: Top feature weights (Logistic Regression phishing)
lr_pipe = fraud_trained["Logistic Regression"]
vec = lr_pipe.named_steps["tfidf"]
clf_lr = lr_pipe.named_steps["clf"]
feature_names = np.array(vec.get_feature_names_out())
coefs = clf_lr.coef_[0]
n_top = 20
top_fraud_idx = np.argsort(coefs)[-n_top:][::-1]
top_legit_idx = np.argsort(coefs)[:n_top]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 7))
# Fraud indicators
ax1.barh(range(n_top), coefs[top_fraud_idx], color="#E74C3C", edgecolor="white")
ax1.set_yticks(range(n_top))
ax1.set_yticklabels(feature_names[top_fraud_idx], fontsize=9)
ax1.set_title(f"Top {n_top} Phishing Indicators\n(Logistic Regression Weights)", fontweight="bold")
ax1.set_xlabel("Coefficient Weight")
ax1.invert_yaxis()

# Legitimate indicators
ax2.barh(range(n_top), -coefs[top_legit_idx], color="#2ECC71", edgecolor="white")
ax2.set_yticks(range(n_top))
ax2.set_yticklabels(feature_names[top_legit_idx], fontsize=9)
ax2.set_title(f"Top {n_top} Legitimate Indicators\n(Logistic Regression Weights)", fontweight="bold")
ax2.set_xlabel("Coefficient Weight (negated)")
ax2.invert_yaxis()

plt.tight_layout()
fig.savefig(FIGURES_DIR / "phishing_top_features.png")
plt.close()
log("Saved: phishing_top_features.png")

# ─── WRITE verified_results.md ────────────────────────────────────────────────
section("WRITING outputs/verified_results.md")

md = []
def mline(s=""): md.append(s)

mline("# CampusMail — Verified Results")
mline(f"> Generated: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')} | CPU: {cpu_model}")
mline()

mline("---")
mline("## Task 1 · Campus Dataset")
mline()
mline(f"**`data/college_emails.csv` row count:** {len(df_college):,}")
mline()
mline(f"**`outputs/ml_labeling_queue.xlsx` total labelled rows:** {len(df_queue):,}")
mline()
mline("**Per-category counts:**")
mline()
mline("| Category | Count |")
mline("| :--- | ---: |")
for cat, cnt in cat_counts.items():
    mline(f"| {cat} | {cnt} |")
mline()
mline(f"**Duplicate subject rows in queue:** {dup_count}")
mline()

mline("---")
mline("## Task 2 · Phishing Dataset")
mline()
mline(f"**Total rows:** {len(df_fraud):,}")
mline()
mline("**Class distribution:**")
mline()
mline("| Label | Count |")
mline("| :--- | ---: |")
for lbl, cnt in df_fraud["label_name"].value_counts().items():
    mline(f"| {lbl} | {cnt} |")
mline()
mline("**Source × Label breakdown:**")
mline()
grp = df_fraud.groupby(["source", "label_name"]).size().reset_index(name="count")
mline("| Source | Label | Count |")
mline("| :--- | :--- | ---: |")
for _, row in grp.iterrows():
    mline(f"| {row['source']} | {row['label_name']} | {row['count']} |")
mline()
mline(f"**Duplicate text rows (full dataset):** {dup_text}")
mline(f"**Texts in BOTH train and test splits:** {cross_dups}")
mline(f"**Train size:** {len(X_train):,}  |  **Test size:** {len(X_test):,}")
mline()

mline("---")
mline("## Task 3 · Hyperparameters")
mline()
mline("### Campus (`train_campusmail_models.py`)")
mline()
mline("**Word TF-IDF** (lines 200–207): `ngram_range=(1,2)`, `max_features=35000`, `min_df=1`, `max_df=default(1.0)`, `sublinear_tf=True`, `stop_words=None`, `analyzer=word`")
mline()
mline("**Char TF-IDF** (lines 210–220): `analyzer=char_wb`, `ngram_range=(3,5)`, `max_features=25000`, `min_df=1`, `sublinear_tf=True`")
mline()
mline("| Model | Key Params | Lines |")
mline("| :--- | :--- | :--- |")
mline("| Linear SVM | C=2.0, class_weight=balanced, random_state=42 | 339–343 |")
mline("| Logistic Regression | C=5.0, max_iter=2000, class_weight=balanced, random_state=42 | 344–349 |")
mline("| Random Forest | n_estimators=300, class_weight=balanced_subsample, random_state=42 | 350–355 |")
mline("| XGBoost (OvR) | n_estimators=100, max_depth=4, lr=0.1, random_state=42 | 356–368 |")
mline("| Naive Bayes | alpha=0.1 | 369 |")
mline("| CV | StratifiedKFold, n_splits=5, shuffle=True, random_state=42 | 332–336 |")
mline("| Calibration | **NOT applied** in campus script | — |")
mline()
mline("### Phishing (`train_fraud_detector.py`)")
mline()
mline("**TF-IDF** (lines 79–86): `ngram_range=(1,2)`, `max_features=20000`, `min_df=3`, `max_df=0.85`, `sublinear_tf=True`, `stop_words=english`")
mline()
mline("| Model | Key Params | Lines |")
mline("| :--- | :--- | :--- |")
mline("| Naive Bayes | alpha=0.1 | 89 |")
mline("| Logistic Regression | C=2.0, max_iter=1000, random_state=42 | 90 |")
mline("| Linear SVM (Calibrated) | LinearSVC: C=1.0, dual=False, max_iter=2000; CalibratedClassifierCV: cv=3 | 91–94 |")
mline("| Random Forest | n_estimators=100, max_depth=30, random_state=42 | 95 |")
mline("| Train/Test Split | test_size=0.20, random_state=42, stratified | 66–72 |")
mline("| CV (train only) | StratifiedKFold, n_splits=5, shuffle=True, random_state=42 | 103 |")
mline()

mline("---")
mline("## Task 4 · Campus Model Results (5-Fold Stratified CV)")
mline()
mline(f"Dataset: {len(X_c)} samples across {len(CATEGORIES)} classes | {n_splits_c}-fold CV | random_state=42")
mline()
mline("| Model | Accuracy | Macro Precision | Macro Recall | Macro F1 | Weighted F1 |")
mline("| :--- | ---: | ---: | ---: | ---: | ---: |")
for _, row in campus_df.iterrows():
    mline(f"| {row['Model']} | {row['Accuracy']:.6f} | {row['Macro Precision']:.6f} | {row['Macro Recall']:.6f} | {row['Macro F1']:.6f} | {row['Weighted F1']:.6f} |")
mline()
mline(f"**Best model: {best_campus}**")
mline()
mline(f"### Confusion Matrix — {best_campus}")
mline()
mline("| | " + " | ".join(CATEGORIES) + " |")
mline("| :--- | " + " | ".join(["---:"] * len(CATEGORIES)) + " |")
for idx in CATEGORIES:
    if idx in cm_c_df.index:
        vals = " | ".join(str(int(cm_c_df.loc[idx, c])) if c in cm_c_df.columns else "0" for c in CATEGORIES)
        mline(f"| **{idx}** | {vals} |")
mline()

mline("---")
mline("## Task 5 · Phishing Model Results (Held-out Test Set)")
mline()
mline(f"Test set: {len(X_test):,} samples | 80/20 stratified split | random_state=42")
mline()
mline("| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | TN | FP | FN | TP | CM Consistent? |")
mline("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |")
for _, row in fraud_df.iterrows():
    mline(f"| {row['Model']} | {row['Accuracy']:.6f} | {row['Precision']:.6f} | {row['Recall']:.6f} | {row['F1']:.6f} | {row['ROC-AUC']:.6f} | {row['TN']} | {row['FP']} | {row['FN']} | {row['TP']} | {'✅' if row['CM_consistent'] else '❌'} |")
mline()

mline("---")
mline("## Task 6 · Timing Benchmarks")
mline()
mline(f"**CPU:** {cpu_model}")
mline()
mline("| Pipeline | Mean (ms) | Median (ms) | P95 (ms) |")
mline("| :--- | ---: | ---: | ---: |")
for row in timing_rows:
    mline(f"| {row[0]} | {row[1]:.3f} | {row[2]:.3f} | {row[3]:.3f} |")
mline()

mline("---")
mline("## Task 7 · Figures Generated")
mline()
mline("All saved to `outputs/figures/`:")
mline()
for fname in ["campus_category_distribution.png", "campus_confusion_matrix.png",
              "phishing_confusion_matrix.png", "phishing_roc_curves.png", "phishing_top_features.png"]:
    mline(f"- `{fname}`")
mline()

mline("---")
mline("## Consistency Checks & Issues")
mline()
issues = []
for _, row in fraud_df.iterrows():
    if not row["CM_consistent"]:
        issues.append(f"❌ {row['Model']}: CM-derived metrics do not match reported metrics.")
if dup_text > 0:
    issues.append(f"⚠️  {dup_text} duplicate texts found in fraud_detection_dataset.csv (may cause minor test leakage).")
if cross_dups > 0:
    issues.append(f"⚠️  {cross_dups} texts appear in BOTH train and test splits — potential leakage.")
if not issues:
    mline("✅ All confusion-matrix consistency checks PASSED. No cross-split leakage detected.")
else:
    for issue in issues:
        mline(issue)
mline()

out_path = OUTPUT_DIR / "verified_results.md"
with open(out_path, "w", encoding="utf-8") as f:
    f.write("\n".join(md))
log(f"\nSaved: {out_path}")

section("ALL TASKS COMPLETE")
log("See outputs/verified_results.md for the full structured report.")
log("See outputs/figures/ for all 5 PNG charts.")
