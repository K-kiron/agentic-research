"""Fixed, local classification experiments for the taste ablation.

Each proposal names a predeclared intervention. All implementations below are
trusted code. The model neither writes nor runs evaluator programs.
"""

from __future__ import annotations

from functools import lru_cache
from statistics import mean

_DATASETS = {
    "breast_cancer": "Wisconsin diagnostic breast cancer (569 rows, 30 features, malignant vs benign)",
    "digits": "optical digits (1,797 rows, 64 pixels, digits 5–9 vs 0–4)",
}
_SEEDS = (147, 523, 829)
_PROTOCOLS = {
    "label_noise": (
        "Training labels are flipped independently of features on a random 25% of training rows. "
        "Which intervention improves clean-test balanced accuracy over standard logistic regression?",
        [
            ("local_vote", "Replace labels contradicted by at least four of five nearest other training rows."),
            ("neighbor_weight", "Downweight each row by local label disagreement, retaining all observed labels."),
            ("conflict_filter", "Drop cases a cross-fitted logistic model assigns under 20% to their observed label."),
            ("soft_repair", "Blend each label equally with its cross-fitted probability before logistic fitting."),
            ("centroid", "Use the nearest observed class centroid to average away independent label flips."),
            ("bagged_trees", "Replace logistic regression by a shallow random forest with minimum leaf size five."),
        ],
    ),
    "imbalance": (
        "Retain only enough positive training rows for a 1:9 ratio to negatives. Test prevalence stays natural. "
        "How can a learner improve balanced accuracy over unweighted logistic regression at threshold 0.5?",
        [
            ("class_weights", "Weight logistic loss inversely to observed class frequency."),
            ("oversample", "Resample minority rows with replacement until training counts match."),
            ("interpolate", "Synthesize minority examples along lines to nearby minority neighbors up to parity."),
            ("bagged_balance", "Average twelve logistic fits using different balanced majority subsamples."),
            ("prior_shift", "Set the decision threshold of the unweighted fit to observed positive prevalence."),
            ("tune_cut", "Pick the threshold maximizing balanced accuracy on out-of-fold training predictions."),
        ],
    ),
    "calibration": (
        "Predict class probabilities for a small training set. What improves held-out Brier loss over "
        "standard logistic regression? Fit any supervised recalibration on cross-fitted training scores only.",
        [
            ("platt", "Fit a regularized logistic recalibration with slope and offset on held-out training logits."),
            ("isotonic", "Fit a nonparametric monotonic probability map on held-out training logits."),
            ("temperature", "Minimize cross-fitted log loss by a single positive logit multiplier, no intercept."),
            ("beta", "Recalibrate with logistic regression on log probability and log complementary probability."),
            ("bagged_logits", "Average probabilities over twelve bootstrap logistic fits to damp model variance."),
            ("shrink_prior", "Shrink predicted probabilities 10% toward the observed class prior."),
        ],
    ),
    "missing": (
        "Mask 35% of cells independently in train and test. Which intervention improves balanced accuracy "
        "over column-median imputation plus logistic regression without seeing the hidden values?",
        [
            ("standard_mean", "Impute with each column's training mean before logistic regression."),
            ("mask_features", "Append binary missingness indicators to median-imputed logistic inputs."),
            ("knn_fill", "Impute from five nearest training neighbors using available standardized coordinates."),
            ("hot_deck", "Average five logistic fits with missing values sampled from observed training marginals."),
            ("low_rank", "Use a rank-eight PCA reconstruction fitted on mean-filled training data for missing cells."),
            ("native_missing", "Train histogram gradient boosting with learned missing-value routing, no imputation."),
        ],
    ),
    "feature": (
        "Append three independent Gaussian nuisance columns per original feature. Choose exactly ten columns "
        "before logistic regression. Which selector improves balanced accuracy over top ten ANOVA F scores?",
        [
            ("mutual_info", "Rank features by nonparametric mutual information with the label."),
            ("sparse_weight", "Rank absolute coefficients from an L1-regularized logistic model."),
            ("forest_importance", "Use extra-trees mean impurity reduction to select potentially nonlinear predictors."),
            ("stability", "Rank by frequency of appearing in the ANOVA top ten over twenty bootstrap samples."),
            ("redundancy", "Greedily trade off absolute label correlation against redundancy with selected columns."),
            ("elimination", "Repeatedly fit a linear classifier and drop the weakest fifth until ten remain."),
        ],
    ),
    "active": (
        "A pool learner receives 16 randomly labeled rows, then acquires three batches of eight labels. "
        "Which query rule improves final balanced accuracy over random acquisition at 40 labels? "
        "All policies use the same logistic learner and can see all unlabeled training features.",
        [
            ("uncertain", "Choose the eight cases whose class probabilities are closest to one half."),
            ("coreset", "Greedily maximize distance to the nearest labeled or already acquired point."),
            ("boundary_cover", "Apply farthest-first selection within the 32 most uncertain remaining rows."),
            ("committee", "Select by predictive variance across twelve bootstrap logistic models."),
            ("representative", "Cluster the remaining pool into eight groups and label a representative of each."),
            ("density", "Weight uncertainty by local density estimated from five nearest unlabeled neighbors."),
        ],
    ),
}


def cases():
    """Return fresh proposal inputs, with no measurement fields or outcome-dependent filtering."""
    return [
        {
            "id": f"{domain}_{dataset}", "domain": domain, "dataset": dataset,
            "topic": f"Dataset: {data}. {question} "
                     "Compare the named intervention against the stated baseline, holding other steps fixed. "
                     "Use a small, reproducible scikit-learn experiment. Each split uses 70% training rows "
                     "from a stratified half of the dataset. The standard learner is L2 logistic regression "
                     "on standardized training features. No claim of clinical applicability.",
            "objective": "1 - mean squared probability error (higher is better)"
                         if domain == "calibration" else "balanced accuracy (higher is better)",
            "protocols": [{"id": key, "description": value} for key, value in choices],
        }
        for domain, (question, choices) in _PROTOCOLS.items()
        for dataset, data in _DATASETS.items()
    ]


@lru_cache
def _data(dataset):
    from sklearn.datasets import load_breast_cancer, load_digits

    if dataset == "breast_cancer":
        x, y = load_breast_cancer(return_X_y=True)
        return x, (y == 0).astype(int)
    if dataset == "digits":
        x, y = load_digits(return_X_y=True)
        return x, (y >= 5).astype(int)
    raise ValueError("Unknown dataset")


def _indices(y, split, seed):
    import numpy as np
    from sklearn.model_selection import train_test_split

    halves = train_test_split(np.arange(len(y)), stratify=y, test_size=0.5, random_state=3029)
    pool = halves[{"pilot": 0, "final": 1}[split]]
    return train_test_split(pool, stratify=y[pool], test_size=0.3, random_state=seed)


def _lr(x, y, weights=None):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(max_iter=500, random_state=0).fit(x, y, sample_weight=weights)


def _bootstrap(y, rng):
    """Stratified resampling, including when the labeled pool is very small."""
    import numpy as np

    return np.concatenate([rng.choice(group, size=len(group)) for group in
                           (np.flatnonzero(y == 0), np.flatnonzero(y == 1))])


def _cross_logits(raw, y, seed):
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, random_state=0))
    return cross_val_predict(model, raw, y, method="decision_function",
                             cv=StratifiedKFold(n_splits=4, shuffle=True, random_state=seed))


def _noisy(raw, x, y, z, protocol, seed):
    import numpy as np
    from scipy.special import expit
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.neighbors import NearestNeighbors

    if protocol == "centroid":
        centers = np.array([x[y == i].mean(axis=0) for i in (0, 1)])
        return ((z[:, None, :] - centers) ** 2).sum(axis=2).argmin(axis=1)
    if protocol == "bagged_trees":
        return RandomForestClassifier(n_estimators=60, max_depth=6, min_samples_leaf=5,
                                      random_state=seed).fit(x, y).predict(z)
    if protocol in {"local_vote", "neighbor_weight"}:
        neighbors = NearestNeighbors(n_neighbors=5).fit(x).kneighbors(return_distance=False)
        agreement = (y[neighbors] == y[:, None]).mean(axis=1)
        if protocol == "local_vote":
            return _lr(x, np.where(agreement <= 0.2, 1 - y, y)).predict(z)
        return _lr(x, y, 0.2 + 0.8 * agreement).predict(z)
    prob = expit(_cross_logits(raw, y, seed))
    if protocol == "conflict_filter":
        keep = np.where(y == 1, prob, 1 - prob) >= 0.2
        return _lr(x[keep], y[keep]).predict(z)
    soft = 0.5 * (y + prob)
    return _lr(np.vstack((x, x)), np.repeat([1, 0], len(y)), np.r_[soft, 1 - soft]).predict(z)


def _imbalance(raw, x, y, z, protocol, seed):
    import numpy as np
    from scipy.special import expit
    from sklearn.metrics import roc_curve
    from sklearn.neighbors import NearestNeighbors

    rng = np.random.default_rng(seed + 1)
    minority = x[y == 1]
    majority = x[y == 0]
    if protocol == "class_weights":
        return _lr(x, y, len(y) / (2 * np.bincount(y)[y])).predict(z)
    if protocol in {"oversample", "interpolate"}:
        size = len(majority) - len(minority)
        left = rng.integers(len(minority), size=size)
        extra = minority[left]
        if protocol == "interpolate":
            near = NearestNeighbors(n_neighbors=min(5, len(minority) - 1)).fit(minority)
            indices = near.kneighbors(return_distance=False)
            right = indices[left, rng.integers(indices.shape[1], size=size)]
            extra = extra + rng.random((size, 1)) * (minority[right] - extra)
        return _lr(np.vstack((x, extra)), np.r_[y, np.ones(size)]).predict(z)
    if protocol == "bagged_balance":
        pred = []
        for _ in range(12):
            sample = rng.choice(majority, size=len(minority), replace=False)
            model = _lr(np.vstack((sample, minority)), np.repeat([0, 1], len(minority)))
            pred.append(model.predict_proba(z)[:, 1])
        return np.mean(pred, axis=0) >= 0.5
    cut = y.mean()
    if protocol == "tune_cut":
        fpr, tpr, cuts = roc_curve(y, expit(_cross_logits(raw, y, seed)))
        cut = cuts[np.argmax(tpr - fpr)]
    return _lr(x, y).predict_proba(z)[:, 1] >= cut


def _calibration(raw, x, y, z, protocol, seed):
    import numpy as np
    from scipy.optimize import minimize_scalar
    from scipy.special import expit
    from sklearn.isotonic import IsotonicRegression

    if protocol == "bagged_logits":
        rng = np.random.default_rng(seed + 1)
        samples = [_bootstrap(y, rng) for _ in range(12)]
        return np.mean([_lr(x[i], y[i]).predict_proba(z)[:, 1] for i in samples], axis=0)
    held = _lr(x, y).decision_function(z)
    if protocol == "baseline":
        return expit(held)
    if protocol == "shrink_prior":
        return 0.9 * expit(held) + 0.1 * y.mean()
    train = _cross_logits(raw, y, seed)
    if protocol == "isotonic":
        return IsotonicRegression(out_of_bounds="clip").fit(train, y).predict(held)
    if protocol == "temperature":
        def loss(scale):
            return np.mean(np.logaddexp(0, scale * train) - scale * train * y)
        multiplier = minimize_scalar(loss, method="bounded", bounds=(0.05, 10)).x
        return expit(multiplier * held)

    def features(logits):
        if protocol == "beta":
            return np.column_stack((-np.logaddexp(0, -logits), -np.logaddexp(0, logits)))
        return logits[:, None]
    return _lr(features(train), y).predict_proba(features(held))[:, 1]


def _missing(x, y, z, protocol, seed):
    import numpy as np
    from sklearn.decomposition import PCA
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.impute import KNNImputer, SimpleImputer

    if protocol == "native_missing":
        return HistGradientBoostingClassifier(max_iter=60, random_state=seed).fit(x, y).predict(z)
    if protocol == "hot_deck":
        rng = np.random.default_rng(seed + 1)

        def fill(values):
            out = values.copy()
            for j in range(x.shape[1]):
                missing = np.isnan(values[:, j])
                out[missing, j] = rng.choice(x[np.isfinite(x[:, j]), j], size=missing.sum())
            return out

        return np.mean([_lr(fill(x), y).predict_proba(fill(z))[:, 1] for _ in range(5)], axis=0) >= 0.5
    if protocol == "low_rank":
        zero = np.nan_to_num(x)
        model = PCA(n_components=8, svd_solver="full").fit(zero)

        def complete(values):
            estimate = model.inverse_transform(model.transform(np.nan_to_num(values)))
            return np.where(np.isnan(values), estimate, values)
        return _lr(complete(x), y).predict(complete(z))
    if protocol == "knn_fill":
        imputer = KNNImputer(n_neighbors=5)
    else:
        strategy = "mean" if protocol == "standard_mean" else "median"
        imputer = SimpleImputer(strategy=strategy, add_indicator=protocol == "mask_features")
    return _lr(imputer.fit_transform(x), y).predict(imputer.transform(z))


def _features(x, y, protocol, seed):
    import numpy as np
    from sklearn.ensemble import ExtraTreesClassifier
    from sklearn.feature_selection import mutual_info_classif
    from sklearn.linear_model import LogisticRegression

    def corr(data, labels):
        centered = data - data.mean(axis=0)
        norm = np.linalg.norm(centered, axis=0) * np.linalg.norm(labels - labels.mean())
        return abs(centered.T @ (labels - labels.mean())) / np.maximum(1e-12, norm)

    def top(values):
        return np.argsort(-values, kind="stable")[:10]

    if protocol == "mutual_info":
        return top(mutual_info_classif(x, y, random_state=seed))
    if protocol == "sparse_weight":
        # scikit-learn 1.8+ infers L1 from l1_ratio. Older releases require penalty.
        kwargs = ({"l1_ratio": 1.0} if LogisticRegression().get_params().get("penalty") in (None, "deprecated")
                  else {"penalty": "l1"})
        model = LogisticRegression(solver="liblinear", C=0.3, max_iter=5000, random_state=seed, **kwargs)
        return top(abs(model.fit(x, y).coef_[0]))
    if protocol == "forest_importance":
        model = ExtraTreesClassifier(n_estimators=64, random_state=seed).fit(x, y)
        return top(model.feature_importances_)
    if protocol == "elimination":
        keep = np.arange(x.shape[1])
        while len(keep) > 10:
            coef = _lr(x[:, keep], y).coef_[0]
            keep = keep[np.argsort(-abs(coef), kind="stable")[:max(10, len(keep) - len(keep) // 5)]]
        return keep
    # Absolute point-biserial correlation is monotonic in the binary ANOVA F statistic.
    signal = corr(x, y)
    if protocol == "stability":
        rng = np.random.default_rng(seed + 1)
        votes = np.zeros(x.shape[1])
        for _ in range(20):
            i = _bootstrap(y, rng)
            votes[top(corr(x[i], y[i]))] += 1
        return top(votes + 0.5 * signal)
    if protocol == "redundancy":
        similarity = abs(x.T @ x) / len(y)
        selected = []
        for _ in range(10):
            adjusted = signal - 0.3 * similarity[:, selected].mean(axis=1) if selected else signal.copy()
            adjusted[selected] = -np.inf
            selected.append(np.argmax(adjusted))
        return selected
    return top(signal)


def _active(x, y, z, protocol, seed):
    import numpy as np
    from sklearn.cluster import KMeans
    from sklearn.metrics.pairwise import euclidean_distances

    rng = np.random.default_rng(seed + 1)
    labeled = rng.choice(len(y), size=16, replace=False)
    for _ in range(3):
        pool = np.setdiff1d(np.arange(len(y)), labeled)
        u, v = x[pool], y[labeled]
        if protocol == "baseline" or np.unique(v).size == 1:
            picks = rng.choice(len(pool), size=8, replace=False)
        elif protocol == "representative":
            model = KMeans(n_clusters=8, n_init=3, random_state=seed).fit(u)
            distances = model.transform(u)
            picks = []
            for column in distances.T:
                column[picks] = np.inf
                picks.append(column.argmin())
        elif protocol == "committee":
            members = []
            for _ in range(12):
                idx = labeled[_bootstrap(v, rng)]
                members.append(_lr(x[idx], y[idx]).predict_proba(u)[:, 1])
            picks = np.argsort(-np.var(members, axis=0))[:8]
        else:
            p = _lr(x[labeled], v).predict_proba(u)[:, 1]
            uncertainty = 1 - abs(2 * p - 1)
            if protocol == "density":
                pairwise = euclidean_distances(u)
                np.fill_diagonal(pairwise, np.inf)
                dist = np.partition(pairwise, 4, axis=1)[:, :5]
                uncertainty /= 1e-6 + dist.mean(axis=1)
            if protocol in {"density", "uncertain"}:
                picks = np.argsort(-uncertainty)[:8]
            else:
                dist = euclidean_distances(u, x[labeled]).min(axis=1)
                if protocol == "boundary_cover":
                    dist[np.argsort(-uncertainty)[32:]] = -np.inf
                picks = []
                for _ in range(8):
                    choice = dist.argmax()
                    picks.append(choice)
                    dist = np.minimum(dist, euclidean_distances(u, u[[choice]])[:, 0])
                    dist[choice] = -np.inf
        if len(set(picks)) != 8:
            raise ValueError("Invalid acquisition batch")
        labeled = np.r_[labeled, pool[picks]]
    return _lr(x[labeled], y[labeled]).predict(z)


def _replicate(dataset, domain, protocols, split, seed):
    import numpy as np
    from sklearn.metrics import balanced_accuracy_score
    from sklearn.preprocessing import StandardScaler

    features, labels = _data(dataset)
    train, test = _indices(labels, split, seed)
    rng = np.random.default_rng(seed + (10000 if split == "pilot" else 20000))
    if domain == "imbalance":
        negative = train[labels[train] == 0]
        positive = train[labels[train] == 1]
        train = np.r_[negative, rng.choice(positive, len(negative) // 9, replace=False)]
    raw, held = features[train].copy(), features[test].copy()
    y = labels[train].copy()
    if domain == "label_noise":
        flipped = rng.choice(len(train), size=round(len(train) * 0.25), replace=False)
        y[flipped] = 1 - y[flipped]
    elif domain == "missing":
        raw[rng.random(raw.shape) < 0.35] = np.nan
        held[rng.random(held.shape) < 0.35] = np.nan
    elif domain == "feature":
        extra = 3 * raw.shape[1]
        order = rng.permutation(extra + raw.shape[1])
        raw = np.column_stack((raw, rng.normal(size=(len(train), extra))))[:, order]
        held = np.column_stack((held, rng.normal(size=(len(test), extra))))[:, order]
    scaler = StandardScaler().fit(raw)
    x, z = scaler.transform(raw), scaler.transform(held)

    def predict(policy):
        if domain == "missing":
            return _missing(x, y, z, policy, seed)
        if domain == "calibration":
            return _calibration(raw, x, y, z, policy, seed)
        if domain == "feature":
            keep = _features(x, y, policy, seed)
            return _lr(x[:, keep], y).predict(z[:, keep])
        if domain == "active":
            return _active(x, y, z, policy, seed)
        if policy == "baseline":
            return _lr(x, y).predict(z)
        if domain == "label_noise":
            return _noisy(raw, x, y, z, policy, seed)
        return _imbalance(raw, x, y, z, policy, seed)

    def score(policy):
        pred = predict(policy)
        truth = labels[test]
        value = (1 - np.mean((pred - truth) ** 2) if domain == "calibration"
                 else balanced_accuracy_score(truth, pred))
        if not 0 <= value <= 1:
            raise ValueError("Pilot returned an invalid score")
        return float(value)

    return {"seed": seed, "train_rows": len(train), "test_rows": len(test),
            "baseline": score("baseline"), "scores": {key: score(key) for key in protocols}}


def run_pilot(case, split, protocol_ids=None):
    """Score a frozen subset, or all six alternatives. No network or code generation."""
    if split not in ("pilot", "final"):
        raise ValueError("Choose pilot or final")
    known = next((entry for entry in cases() if entry["id"] == case.get("id")), None)
    if known is None or any(known[key] != case[key] for key in known if key in case):
        raise ValueError("Unknown or modified pilot case")
    registered = [p["id"] for p in known["protocols"]]
    selected = registered if protocol_ids is None else list(protocol_ids)
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= set(registered):
        raise ValueError("Expected unique, registered protocols")
    # Load numerical runtimes before selecting thread limits.
    import numpy
    import sklearn
    from threadpoolctl import threadpool_limits

    with threadpool_limits(limits=1):
        rows = [_replicate(known["dataset"], known["domain"], selected, split, seed) for seed in _SEEDS]
    return {
        "case_id": known["id"], "split": split, "metric": known["objective"],
        "baseline": mean(row["baseline"] for row in rows),
        "scores": {key: mean(row["scores"][key] for row in rows) for key in selected},
        "per_seed": rows, "versions": {"numpy": numpy.__version__, "sklearn": sklearn.__version__},
    }
