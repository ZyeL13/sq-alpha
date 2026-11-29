# posts.csv header migration — VPS deploy step (Bug 2)

## Why

The live `logs/posts.csv` still has the OLD 10-column header
(`time_wib,symbol,angle,card_type,word_count,model,provider,
prompt_version,views_1h,replies_1h`) while rows written since the
experiment carry the extra values positionally (`format` at index
10, `mode` at index 11, ...). Two fixes landed with this bug:

- (a) `schedulers/experiment.py:experiment_post_count()` falls
  back to the positional mode index when the header has no `mode`
  column — the rotation already reads 2 (TFUEL 28 Nov, SOPH
  29 Nov) and the next plan is Day 3 / contrarian even before
  this migration runs.
- (b) `storage/posts_csv.py:append_post_row()` migrates an
  old-header file on the next append (header rewritten to the
  full 17 columns, rows padded, backup written first).

This step migrates the header NOW instead of waiting for the
next append, so the file is self-describing again.

## Commands (run on the VPS, from the sq-alpha checkout)

Deploy the fix first — `migrate_header()` only exists in the
new code:

```bash
cd <VPS_REPO_DIR>   # the sq-alpha checkout on the VPS
git pull            # must include the Bug 2 commits (c47034f, 4b9b769)
```

`<VENV_PYTHON>` below is the repo's venv python (the one that
runs the scheduler on the VPS).

```bash
# 1. Migrate the header. Backs up first to
#    logs/posts.csv.bak-<timestamp> in the same dir.
<VENV_PYTHON> -c "import storage.posts_csv as p; print(p.migrate_header('logs/posts.csv'))"
# Expected output: (True, 'logs/posts.csv.bak-YYYYMMDD-HHMMSS')
# (False, None) means the header was already current — nothing to do.

# 2. Verify the header and the row count.
head -1 logs/posts.csv
# Expected: time_wib,symbol,angle,card_type,word_count,model,provider,prompt_version,views_1h,replies_1h,format,mode,hypothesis,variable_tested,views_6h,age_h,replies_24h
wc -l logs/posts.csv
# Expected: 92  (1 header + 91 rows — no row lost or gained)

# 3. Verify the rotation reads the migrated file.
<VENV_PYTHON> -c "import schedulers.experiment as e; print('count=', e.experiment_post_count('logs/posts.csv'))"
# Expected: count= 2
<VENV_PYTHON> -c "import schedulers.experiment as e; p = e.current_day_plan('logs/posts.csv'); print('plan=', p['mode'] if p else None)"
# Expected: plan= contrarian  (needs the VPS EXPERIMENT_POST_WINDOW
# set, as in normal operation; None means the window flag is off)
```

## Rollback

```bash
cp logs/posts.csv.bak-<timestamp> logs/posts.csv
```

The backup is byte-identical to the pre-migration file. The
rotation stays correct even on the un-migrated file (fix (a)),
so a rollback loses nothing but the new header.

## Tested

These exact commands were run against a scratch copy of the
live file (`/tmp/sqalpha-fix/vps-posts.csv`, 92 lines) before
this doc was written: migration returned
`(True, '...bak-20261129-121251')`, the backup was byte-identical
to the original (`cmp` clean), all 92 lines intact, every old
row's first 10 fields identical, the TFUEL/SOPH rows identical
in full, and the migrated file still reads count=2 with next
plan=contrarian.
