#!/usr/bin/env bash
# Downloads the TripAdvisor European Restaurants dataset from Kaggle
# and uploads it to HDFS at /data/raw/tripadvisor/.
#
# Run once. Re-running skips the download if already in /tmp/kaggle_tripadvisor.
# Requires: kaggle CLI authenticated (~/.kaggle/kaggle.json)

set -e

export JAVA_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
export HADOOP_HOME=/opt/homebrew/opt/hadoop/libexec
export HADOOP_CONF_DIR=$HADOOP_HOME/etc/hadoop
export PATH=/opt/homebrew/opt/hadoop/bin:$HADOOP_HOME/bin:$JAVA_HOME/bin:/opt/anaconda3/bin:$PATH

KAGGLE_DATASET="stefanoleone992/tripadvisor-european-restaurants"
LOCAL_STAGING="/tmp/kaggle_tripadvisor"
HDFS_TARGET="/data/raw/tripadvisor"

# ── 1. Download from Kaggle ──────────────────────────────────────────────────
if [ -d "$LOCAL_STAGING" ] && ls "$LOCAL_STAGING"/*.csv &>/dev/null; then
  echo "Staging dir already has CSV files — skipping download."
else
  echo "Downloading dataset from Kaggle..."
  mkdir -p "$LOCAL_STAGING"
  kaggle datasets download -d "$KAGGLE_DATASET" -p "$LOCAL_STAGING" --unzip
  echo "Download complete."
fi

echo ""
echo "Files in staging:"
ls -lh "$LOCAL_STAGING"

# ── 2. Check HDFS is up ───────────────────────────────────────────────────────
echo ""
echo "Checking HDFS..."
hdfs dfs -ls / > /dev/null 2>&1 || { echo "ERROR: HDFS not reachable. Run scripts/start_hdfs.sh first."; exit 1; }

# ── 3. Create HDFS target directory ───────────────────────────────────────────
hdfs dfs -mkdir -p "$HDFS_TARGET"
echo "HDFS target: $HDFS_TARGET"

# ── 4. Upload CSVs ────────────────────────────────────────────────────────────
echo ""
echo "Uploading files to HDFS..."
for f in "$LOCAL_STAGING"/*.csv; do
  fname=$(basename "$f")
  if hdfs dfs -test -e "$HDFS_TARGET/$fname" 2>/dev/null; then
    echo "  SKIP (already exists): $fname"
  else
    echo "  Uploading: $fname"
    hdfs dfs -put "$f" "$HDFS_TARGET/$fname"
  fi
done

echo ""
echo "Done. HDFS contents:"
hdfs dfs -ls "$HDFS_TARGET"

# Clean up local staging to free disk space (data is safely in HDFS)
echo ""
echo "Removing local staging dir to reclaim disk space..."
rm -rf "$LOCAL_STAGING"
echo "Local staging removed."
