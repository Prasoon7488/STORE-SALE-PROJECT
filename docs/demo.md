# Trainer demonstration

1. Member 1 opens data-profile.json and the EDA figure. Identify the prediction grain. Explain how the oil publication cutoff and store-specific holiday applicability work. Show one raw file checksum and Silver quarantine.
2. Member 2 opens artifacts/metrics.json. Show fit, validation and holdout boundaries, the selected estimator and both baseline MAEs. Run `python -m retail.ml.verify artifacts`. Show the submission has the same IDs in the same order as sample_submission.csv.
3. Member 3 opens Swagger at the container port /docs, logs in as viewer, and posts a request for BEVERAGES, store 1, 2017-08-16 with onpromotion 0. Repeat after clearing authorization. Explain 200 and 401 and show the automated 403 and 422 cases.
4. Show `docker compose ps`, the mapped port and the health status. Run the HTTP smoke command from your handover. Point out where the model digest is checked and how the app reads the Cosmos version and store partition.
5. Open [integration PR 1](https://github.com/Prasoon7488/STORE-SALE-PROJECT/pull/1). Show the missing-column commit, failed preparation step, skipped Docker build and failed required check. Open the repair and show both successful jobs and merge-gate when completed.
6. Explain the 16-day coverage, sales-as-demand assumption, and the absence of calibrated uncertainty. The 10% stock buffer is a demonstration policy. A store manager needs service levels, shelf life, lead times and stock on hand for an order decision.

## Viva

**Why split by distinct dates?** Every store and family on a date must belong to the same time window. A random row split mixes contemporaneous information.

**What happens to lag 7 on horizon 12?** Its source date falls after the origin, so the feature is missing. The most recent observed same weekday still provides a seasonal reference.

**How do promotion counts reach the model?** Offline rows carry the planned count. The API loads the published feature snapshot and substitutes the caller’s planned count for a scenario.

**What does negative R² mean?** Mean squared error exceeds that of the constant holdout mean. MAE in sales units governs release.

**Why save a pipeline?** Imputation, categorical encoding, feature order and the estimator travel together.

**Why keep SQLite?** It lets an API developer run the same point-read contract without a live service. Cosmos integration uses the same versioned IDs.

**Does red CI itself prevent merging?** GitHub branch protection requires the final check and applies it to administrators. The check examines both mandatory jobs even if one was skipped.

**How are identities protected?** The local client owns the demo password. The server verifies a salted scrypt hash, signs a time-limited JWT and checks its audience, issuer and current role.

## Troubleshooting

- For an unknown forecast key inspect the release dates and family spelling. Families containing a slash work in the query-string forecast endpoint.
- For a checksum or version startup error obtain the matching trusted model, metadata, projection and pinned environment. Generate demo credentials for this release in a fresh folder.
- For an occupied port inspect `docker ps`. Reuse the named Day 2 emulators. Host clients use localhost and containers on Docker Desktop use host.docker.internal.
- For a blocked PR inspect the earliest failed step in Actions. Repair the cause and push to the same branch.
- When Git reports a missing local member branch, use `git fetch origin` then `git switch --track origin/feature/serving-ci` with the appropriate member branch.
