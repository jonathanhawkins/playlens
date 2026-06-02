# PlayLens — training the small affect model (implemented)

This is the offline model step, now **implemented** as a small, dependency-light Python package.
The data-collection flywheel that feeds it ships in the live server (feature capture + labeling
UI + JSONL export); training runs offline, separately, against that exported data.

**Pure numpy + stdlib — no new dependencies.** No sklearn, pandas, torch, or scipy. The trained
artifact is plain JSON, so on-device inference (`predict.py`) needs no ML deps. sklearn-grade
models and temporal (GRU/TCN) variants are a future upgrade once data volume justifies them.

## Package layout

Run everything as `python -m training.<mod>` **from the `services` directory**.

| Module | Role |
| --- | --- |
| `dataset.py` | Single source of truth for feature engineering. `load_rows`, `build_vocab`, `vectorize`, `flatten_feat`; canonical `AXES` / `STATE_TAGS`. |
| `synth.py` | Latent-generative synthetic data so the whole pipeline runs NOW while real `feat` data is still sparse. |
| `model.py` | `AffectModel`: weighted-ridge axis regressor + per-tag logistic state classifier; `to_dict`/`from_dict`, `save`/`load`. |
| `evaluate.py` | `split_train_eval` (leak-free, check-in-preferring) + `evaluate` (model-vs-gold MAE, teacher baseline, lift, state F1). |
| `train.py` | The CLI that ties it all together (see below). |
| `predict.py` | Single-row, no-ML-dep inference: `score_row(model, feat_dict)`. |

## Quick start

### (a) Generate synthetic data

```
python -m training.synth --out data.jsonl --rows 400 --seed 0
```

### (b) Train

```
# straight from freshly generated synthetic rows (no file needed):
python -m training.train --synth 400 --seed 0

# or from a JSONL file (synthetic or real export):
python -m training.train --data data.jsonl
```

Writes the model artifact to `training/model.json` and eval metrics to `training/metrics.json`
(override with `--out` / `--metrics`). Tunables: `--distill-weight`, `--gold-weight`, `--l2`,
`--seed`. It prints a concise summary — row counts, the eval split type, model-vs-teacher MAE
per axis, the **lift** over the Claude teacher, and the state F1.

### (c) Predict (single `feat` dict, no ML deps)

```
python -m training.predict --model training/model.json --feat-json some_feat.json
# omit --feat-json to score a zero vector
```

`some_feat.json` is one row's `feat` block (flattened numerics + `gesture` + `blend_live`).
Returns `{"eng":.., "frust":.., "joy":.., "states":[..]}`.

### (d) Train directly on real exported data

The live server exposes the consented dataset (one row per label × covered sample):

```
GET /training/export.jsonl              # every consented session that has ≥1 label
GET /sessions/{sid}/training.jsonl      # one session
```

Pull it, then train on it exactly like a synthetic file:

```
curl -s http://localhost:PORT/training/export.jsonl -o export.jsonl
python -m training.train --data export.jsonl
```

`train.py` handles sparse/empty data gracefully (it warns instead of crashing when there are no
rows or no gold labels).

## Where the data comes from

Every recorded session stores, per ~1 Hz affect sample, the feature vector the Claude "teacher"
scored on (MediaPipe blendshape summary + head pose + prosody + the teacher's own
`conf`/`face_visible`). In `/review`, a player or designer corrects/labels the real emotion three
ways — confirming/correcting highlights, free-marking the chart, and periodic check-ins. Labels
live in a per-session `labels.jsonl` sidecar; `consent.json` gates training use.

One row = one (label × covered sample):

```jsonc
{
  "session_id", "schema_version", "t_ms",
  "label_id", "label_type",            // highlight_correction | span | point | checkin
  "source",                            // player | designer
  "gold":   { "eng":.., "frust":.., "joy":.., "states":[..] },   // the human label (target)
  "teacher":{ "eng":.., "frust":.., "joy":.., "conf":.., "face_visible":.. }, // Claude (weak target)
  "feat":   { "face_<name>_mean/_peak":.., "head_yaw/pitch/roll":.., "blinks","hands","gesture","body",
              "pro_loudness/dynamics/...":.., "blend_live":{..} },  // model inputs
  "presence":{ "signals":bool, "prosody":bool, "blend_live":bool },
  "disagreement": <L1 |gold-teacher| over rated axes>             // active-learning signal
}
```

## How it learns (distillation + gold weighting)

Features (in `dataset.py`): the flat numeric `feat.*` columns plus `blend_live` flattened with a
`blend_` prefix (standardized in the model), followed by a one-hot of `gesture`. `body` is carried
in the rows but not yet vectorized.

Targets: `gold.eng/frust/joy` (regression) + multilabel `gold.states`
(`confusion/boredom/surprise/delight`).

**Distillation + gold up-weighting** is baked into `AffectModel.fit`:

- For each axis, the per-row target is `gold` when present, else the `teacher` value. Gold rows
  get weight `gold_weight × source_w × teacher.conf`; teacher-only rows get the smaller
  `distill_weight`. So the abundant-but-weak Claude labels shape the model, while the scarce-but-
  strong human labels dominate where they exist.
- `source_w` trusts player labels over designer labels (1.0 vs 0.6) for the *felt* axes.
- States are per-tag logistic regressions trained on gold/state-labelled rows.

The systematic teacher bias the synthetic generator injects is exactly what the gold-weighted fit
learns to correct — which is why the reported **lift** (teacher MAE − model MAE) is positive.

## Check-in evaluation (unbiased holdout)

`split_train_eval` holds out `label_type == "checkin"` rows that carry gold — they're sampled
independently of the model's output, so they're an unbiased test set (corrections/marks are
error-biased). With fewer than 8 such rows it falls back to a deterministic random 20% holdout of
gold rows. Eval indices are always disjoint from train (leak-free). `evaluate` reports MAE per
axis for the model **and** the teacher baseline, the overall lift, and state micro-F1 @ 0.5.

## Active learning (intake hooks already in the data)

Prioritize what to label next by `disagreement` (gold vs teacher), low `teacher.conf`, or
`face_visible == false`. A future `GET /sessions/{sid}/suggest_labels` can rank unlabeled samples
this way and have `/review` pulse those timeline regions ("label here — uncertain"), so each label
a user gives is maximally informative.

## Privacy

Rows are derived numeric features, never imagery; the recorded video never enters the JSONL.
Export is gated on `consent.features_for_training`. Prefer per-device/federated personalization so
raw faces never leave the player's machine.

## Future upgrades

- Per-user affine calibration (bias+scale) on each player's labels.
- Prosody-only late-fusion head for face-absent rows.
- sklearn gradient-boosting / a small MLP, then a temporal GRU/TCN over the sample window.
- Active-learning suggestion endpoint driven by the `disagreement` signal.
- Only relevant once the model grows large AND is trained online or pushed to a fleet of devices: [delta weight sync](https://huggingface.co/blog/delta-weight-sync) — ship only the changed weights via shared storage. N/A at today's KB-sized numpy artifact (the whole model is smaller than one delta), but the right pattern for large-model online training / edge updates.
